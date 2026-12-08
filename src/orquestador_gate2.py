"""Gate 2: orquestador del servicio RAG de WATERisLIFE como grafo de estados de LangGraph.

Flujo (cada nodo reutiliza las piezas de los Bloques 24 a 32):

    START -> sanitizar_entrada --(ataque)--> registrar_telemetria -> END
                   | (segura)
                   v
             recuperar_contexto -> generar_respuesta -> evaluar_supervision
                                                         | (sensible o incierta)
                                                         v
                                                 supervision_humana  <- interrupt() pausa aquí
                                                         | Command(resume=True/False)
                                                         v
                                                 registrar_telemetria -> END

- thread_id identifica la ejecución del grafo (InMemorySaver guarda su estado pausado).
- trace_id correlaciona todos los eventos JSON de la consulta, incluso después de reanudar.
- Si algo falla, se registra un evento error_capturado (con su categoría) y el error se relanza.
- La salida pública se valida con el modelo Pydantic RespuestaServicio (será el response_model
  del endpoint de FastAPI en el Módulo 3).

Uso (desde la carpeta raíz del proyecto, con el venv activo):
    python src/orquestador_gate2.py              # igual que python servicio_rag.py
    python src/orquestador_gate2.py --simulado   # sin API: embeddings y modelo simulados
"""

import operator
import sys
import time
import uuid
from typing import Annotated, Any, Literal, TypedDict

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field

from clients.reintentos import con_reintento
from gobernanza import MENSAJE_REVISION, motivos_supervision, supervision_activada
from logger import clasificar_error, fijar_traza, iniciar_traza, log_evento
from prompts import obtener_prompt_sistema
from recuperacion import (MENSAJE_SIN_CONTEXTO, MODELO_LLM, PRECIO_ENTRADA_1M, PRECIO_SALIDA_1M,
                          Fuente, buscar_contexto, citas_en_respuesta, construir_prompt_dinamico,
                          crear_modelo, extraer_fuentes)
from seguridad import MENSAJE_BLOQUEO, filtrar_fragmentos, sanitizar_entrada


class EstadoConsulta(TypedDict, total=False):
    """Estado que el grafo va completando nodo a nodo (y que InMemorySaver guarda al pausar)."""

    pregunta: str
    k: int
    trace_id: str
    thread_id: str
    inicio: float
    fragmentos: list[dict]
    respuesta: str
    fuentes: list[dict]
    estado: str
    prompt_version: str | None
    prompt_huella: str | None
    tokens_entrada: int | None
    tokens_salida: int | None
    costo_usd_estimado: float | None
    motivos: list[str]
    supervision: str
    auditoria: Annotated[list[dict], operator.add]  # cada nodo agrega sus eventos


class RespuestaServicio(BaseModel):
    """Salida pública del servicio, validada con Pydantic antes de entregarla.

    Si falta un campo o un valor no está permitido (por ejemplo, un estado inventado),
    Pydantic lanza ValidationError en vez de devolver datos incompletos.
    """

    trace_id: str
    thread_id: str
    respuesta: str
    fuentes: list[Fuente] = Field(default_factory=list)
    estado: Literal["grounded", "insufficient_context", "bloqueado", "pendiente_revision",
                    "esperando_supervision"]
    prompt_version: str | None = None
    supervision: Literal["no_requerida", "desactivada", "pendiente", "aprobada", "rechazada"]
    auditoria: list[dict[str, Any]] = Field(default_factory=list)
    pendiente: dict[str, Any] | None = None  # solo cuando estado == "esperando_supervision"


class ModeloSimulado:
    """Modelo falso para correr sin API: cita la primera fuente que aparece en el prompt."""

    def invoke(self, prompt: str) -> AIMessage:
        import re

        fuente = re.search(r"\[fuente: ([^\]]+)\]", prompt)
        texto = (f"Según las fuentes de WATERisLIFE, la respuesta está en [{fuente.group(1)}]."
                 if fuente else MENSAJE_SIN_CONTEXTO)
        entrada, salida = len(prompt) // 4, len(texto) // 4
        return AIMessage(content=texto, usage_metadata={
            "input_tokens": entrada, "output_tokens": salida, "total_tokens": entrada + salida})


def _documentos(fragmentos: list[dict]) -> list[Document]:
    """Convierte los fragmentos guardados en el estado de vuelta a Document de LangChain."""
    return [Document(page_content=f["texto"],
                     metadata={"fuente": f["fuente"], "titulo": f["titulo"], "url": f["url"]})
            for f in fragmentos]


def construir_grafo(store: Chroma | None = None, modelo: Any | None = None):
    """Arma y compila el grafo con InMemorySaver. store y modelo se crean al primer uso si faltan."""
    recursos: dict[str, Any] = {"store": store, "modelo": modelo}

    def obtener_store() -> Chroma:
        if recursos["store"] is None:
            from recuperacion import cargar_vectorstore
            recursos["store"] = cargar_vectorstore()
        return recursos["store"]

    def obtener_modelo() -> Any:
        if recursos["modelo"] is None:
            recursos["modelo"] = crear_modelo()
        return recursos["modelo"]

    def sanitizar(estado: EstadoConsulta) -> dict:
        fijar_traza(estado["trace_id"])
        eventos = [log_evento("INFO", "consulta_recibida", thread_id=estado["thread_id"],
                              k=estado["k"], largo_pregunta=len(estado["pregunta"]))]
        _, segura = sanitizar_entrada(estado["pregunta"])
        if segura:
            return {"auditoria": eventos}
        eventos.append(log_evento("WARNING", "consulta_bloqueada", motivo="prompt_injection"))
        return {"estado": "bloqueado", "respuesta": MENSAJE_BLOQUEO, "fuentes": [],
                "auditoria": eventos}

    def recuperar(estado: EstadoConsulta) -> dict:
        fijar_traza(estado["trace_id"])
        inicio = time.perf_counter()
        docs = buscar_contexto(estado["pregunta"], k=estado["k"], store=obtener_store())
        latencia = round((time.perf_counter() - inicio) * 1000, 1)
        docs, descartados = filtrar_fragmentos(docs)
        fragmentos = [{"fuente": d.metadata.get("fuente", ""), "titulo": d.metadata.get("titulo", ""),
                       "url": d.metadata.get("url", ""), "texto": d.page_content} for d in docs]
        evento = log_evento("INFO", "documentos_recuperados", n=len(docs),
                            fuentes=[f["fuente"] for f in fragmentos], descartados=descartados,
                            latencia_busqueda_ms=latencia)
        return {"fragmentos": fragmentos, "auditoria": [evento]}

    def generar(estado: EstadoConsulta) -> dict:
        fijar_traza(estado["trace_id"])
        if not estado["fragmentos"]:
            return {"estado": "insufficient_context", "respuesta": MENSAJE_SIN_CONTEXTO, "fuentes": []}
        docs = _documentos(estado["fragmentos"])
        prompt_info = obtener_prompt_sistema()
        prompt = construir_prompt_dinamico(estado["pregunta"], docs, prompt_info["version"])
        modelo_llm = obtener_modelo()
        inicio = time.perf_counter()
        mensaje = con_reintento(lambda: modelo_llm.invoke(prompt))
        latencia = round((time.perf_counter() - inicio) * 1000, 1)
        texto = (mensaje.text if hasattr(mensaje, "text") else str(mensaje.content)).strip()
        uso = getattr(mensaje, "usage_metadata", None) or {}
        entrada, salida = uso.get("input_tokens"), uso.get("output_tokens")
        costo = (round(entrada / 1e6 * PRECIO_ENTRADA_1M + salida / 1e6 * PRECIO_SALIDA_1M, 8)
                 if entrada is not None and salida is not None else None)

        fuentes = extraer_fuentes(docs)
        citadas = citas_en_respuesta(texto)
        if MENSAJE_SIN_CONTEXTO in texto or not citadas or not citadas <= {f.fuente for f in fuentes}:
            # Sin cita válida no se arriesga una alucinación: respuesta segura.
            estado_respuesta, texto, citas = "insufficient_context", MENSAJE_SIN_CONTEXTO, []
        else:
            estado_respuesta = "grounded"
            citas = [f.model_dump() for f in fuentes if f.fuente in citadas]
        evento = log_evento("INFO", "consumo_llm", modelo=MODELO_LLM,
                            prompt_version=prompt_info["version"], prompt_huella=prompt_info["huella"],
                            input_tokens=entrada, output_tokens=salida, latencia_llm_ms=latencia,
                            costo_usd_estimado=costo)
        return {"estado": estado_respuesta, "respuesta": texto, "fuentes": citas,
                "prompt_version": prompt_info["version"], "prompt_huella": prompt_info["huella"],
                "tokens_entrada": entrada, "tokens_salida": salida, "costo_usd_estimado": costo,
                "auditoria": [evento]}

    def evaluar_supervision(estado: EstadoConsulta) -> dict:
        fijar_traza(estado["trace_id"])
        motivos = motivos_supervision(estado["pregunta"], estado["estado"])
        if not motivos:
            return {"motivos": [], "supervision": "no_requerida"}
        if not supervision_activada():
            evento = log_evento("WARNING", "supervision_humana_omitida", motivos=motivos,
                                razon="HUMAN_IN_THE_LOOP_ENABLED=false")
            return {"motivos": motivos, "supervision": "desactivada", "auditoria": [evento]}
        evento = log_evento("INFO", "supervision_humana_solicitada", motivos=motivos)
        return {"motivos": motivos, "supervision": "pendiente", "auditoria": [evento]}

    def supervision_humana(estado: EstadoConsulta) -> dict:
        # interrupt() detiene el grafo y devuelve este paquete a quien lo invocó. Al reanudar
        # con Command(resume=...), el nodo se ejecuta de nuevo y interrupt() devuelve la decisión.
        decision = interrupt({"motivos": estado["motivos"], "trace_id": estado["trace_id"],
                              "respuesta_propuesta": estado["respuesta"]})
        fijar_traza(estado["trace_id"])
        aprobado = decision is True
        evento = log_evento("INFO" if aprobado else "WARNING", "supervision_humana_resuelta",
                            motivos=estado["motivos"], aprobado=aprobado)
        if aprobado:
            return {"supervision": "aprobada", "auditoria": [evento]}
        return {"supervision": "rechazada", "estado": "pendiente_revision",
                "respuesta": MENSAJE_REVISION, "fuentes": [], "auditoria": [evento]}

    def registrar_telemetria(estado: EstadoConsulta) -> dict:
        fijar_traza(estado["trace_id"])
        evento = log_evento("INFO", "consulta_finalizada", estado=estado["estado"],
                            fuentes=[f["fuente"] for f in estado.get("fuentes", [])],
                            supervision=estado.get("supervision", "no_requerida"),
                            prompt_version=estado.get("prompt_version"),
                            tiempo_total_ms=round((time.time() - estado["inicio"]) * 1000, 1))
        return {"auditoria": [evento]}

    grafo = StateGraph(EstadoConsulta)
    grafo.add_node("sanitizar_entrada", sanitizar)
    grafo.add_node("recuperar_contexto", recuperar)
    grafo.add_node("generar_respuesta", generar)
    grafo.add_node("evaluar_supervision", evaluar_supervision)
    grafo.add_node("supervision_humana", supervision_humana)
    grafo.add_node("registrar_telemetria", registrar_telemetria)
    grafo.add_edge(START, "sanitizar_entrada")
    grafo.add_conditional_edges(
        "sanitizar_entrada",
        lambda e: "registrar_telemetria" if e.get("estado") == "bloqueado" else "recuperar_contexto")
    grafo.add_edge("recuperar_contexto", "generar_respuesta")
    grafo.add_edge("generar_respuesta", "evaluar_supervision")
    grafo.add_conditional_edges(
        "evaluar_supervision",
        lambda e: "supervision_humana" if e.get("supervision") == "pendiente" else "registrar_telemetria")
    grafo.add_edge("supervision_humana", "registrar_telemetria")
    grafo.add_edge("registrar_telemetria", END)
    return grafo.compile(checkpointer=InMemorySaver())


def _resultado(app: Any, config: dict, salida: dict) -> dict:
    """Respuesta pública del servicio, validada con RespuestaServicio y devuelta como dict."""
    estado = app.get_state(config).values
    resultado = {
        "trace_id": estado.get("trace_id"),
        "thread_id": config["configurable"]["thread_id"],
        "respuesta": estado.get("respuesta"),
        "fuentes": estado.get("fuentes", []),
        "estado": estado.get("estado"),
        "prompt_version": estado.get("prompt_version"),
        "supervision": estado.get("supervision", "no_requerida"),
        "auditoria": estado.get("auditoria", []),
    }
    if "__interrupt__" in salida:
        resultado["estado"] = "esperando_supervision"
        resultado["pendiente"] = salida["__interrupt__"][0].value
    return RespuestaServicio.model_validate(resultado).model_dump()


def _registrar_error(error: Exception, etapa: str, thread_id: str,
                     trace_id: str | None = None) -> None:
    """Evento error_capturado: tipo, categoría y acción sugerida, sin la pregunta del usuario."""
    if trace_id:
        fijar_traza(trace_id)
    log_evento("ERROR", "error_capturado", etapa=etapa, thread_id=thread_id,
               **clasificar_error(error))


def ejecutar_consulta(app: Any, pregunta: str, k: int = 3) -> tuple[dict, dict]:
    """Inicia una consulta con thread_id y trace_id nuevos. Devuelve (resultado, config).

    Si la consulta necesita supervisión, el resultado llega con estado "esperando_supervision"
    y "pendiente"; luego hay que llamar a resolver_supervision() con el mismo config.
    """
    if not pregunta or not pregunta.strip():
        raise ValueError("La pregunta no puede estar vacía.")
    config = {"configurable": {"thread_id": f"gate2-{uuid.uuid4().hex[:8]}"}}
    trace_id = iniciar_traza()
    thread_id = config["configurable"]["thread_id"]
    try:
        salida = app.invoke({"pregunta": pregunta, "k": k, "trace_id": trace_id,
                             "thread_id": thread_id, "inicio": time.time(),
                             "fragmentos": [], "auditoria": []}, config=config)
        return _resultado(app, config, salida), config
    except Exception as error:
        # Se registra con el mismo trace_id de la consulta y se relanza: quien llama
        # (servicio_rag.py o, más adelante, FastAPI) decide qué mostrarle al usuario.
        _registrar_error(error, "ejecutar_consulta", thread_id, trace_id)
        raise


def resolver_supervision(app: Any, config: dict, aprobar: bool) -> dict:
    """Reanuda el grafo pausado con la decisión humana: Command(resume=aprobar)."""
    thread_id = config["configurable"]["thread_id"]
    try:
        salida = app.invoke(Command(resume=bool(aprobar)), config=config)
        return _resultado(app, config, salida)
    except Exception as error:
        try:
            trace_id = app.get_state(config).values.get("trace_id")
        except Exception:  # si ni siquiera se puede leer el estado, se registra igual
            trace_id = None
        _registrar_error(error, "resolver_supervision", thread_id, trace_id)
        raise


def main() -> None:
    """Atajo: ejecuta el mismo flujo de punta a punta que servicio_rag.py."""
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import servicio_rag

    servicio_rag.main()


if __name__ == "__main__":
    main()
