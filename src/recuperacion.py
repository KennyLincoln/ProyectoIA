"""Bloque 26: recuperación semántica y prompt dinámico con fuentes citadas (WATERisLIFE).

Se reconecta a la base vectorial que creó src/indexar_corpus.py (sin re-indexar),
busca los k fragmentos más parecidos, arma el prompt y pide a Gemini una respuesta
que cite cada fuente entre corchetes, por ejemplo [doc03_donaciones.md].

Uso (desde la carpeta raíz del proyecto, con el venv activo):
    python src/recuperacion.py
    python src/recuperacion.py "¿Cómo puedo donar a WATERisLIFE?"
"""

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Literal

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from pydantic import BaseModel

from clients.reintentos import con_reintento
from indexar_corpus import CARPETA_VECTORSTORE, cargar_clave_api, crear_embeddings
from gobernanza import MENSAJE_REVISION, interrumpir_para_supervision
from logger import clasificar_error, iniciar_traza, log_evento
from prompts import obtener_prompt_sistema
from seguridad import MENSAJE_BLOQUEO, filtrar_fragmentos, sanitizar_entrada

# gemini-1.5-flash ya no existe; usamos el modelo vigente del proyecto.
MODELO_LLM = os.getenv("LLM_MODEL") or os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"
MENSAJE_SIN_CONTEXTO = (
    "No tengo información suficiente en las fuentes autorizadas de WATERisLIFE "
    "para responder a esta consulta."
)
# Precios de referencia de clase (USD por millón de tokens); verifícalos antes del Gate 2.
PRECIO_ENTRADA_1M = 0.30
PRECIO_SALIDA_1M = 2.50

# El texto del prompt ya no vive aquí: está versionado en src/prompts/ (Bloque 32).
# PROMPT_VERSION en el .env elige cuál se usa (v2 por defecto).


class Fuente(BaseModel):
    """Documento de origen que respalda la respuesta."""

    fuente: str
    titulo: str
    url: str


class RespuestaConsulta(BaseModel):
    """Salida estructurada de responder_consulta(), validada con Pydantic."""

    pregunta: str
    respuesta: str
    fuentes: list[Fuente]
    estado: Literal["grounded", "insufficient_context", "bloqueado", "pendiente_revision"]


def cargar_vectorstore(embeddings: Embeddings | None = None,
                       carpeta: Path = CARPETA_VECTORSTORE) -> Chroma:
    """Se reconecta a Chroma en disco. No llama a from_documents: no re-indexa."""
    if not Path(carpeta).exists():
        raise FileNotFoundError(
            f"No existe '{Path(carpeta).name}/'. Ejecuta primero: python src/indexar_corpus.py"
        )
    if embeddings is None:
        embeddings = crear_embeddings(cargar_clave_api())
    return Chroma(persist_directory=str(carpeta), embedding_function=embeddings)


def buscar_contexto(pregunta: str, k: int = 3, store: Chroma | None = None) -> list[Document]:
    """Devuelve los k fragmentos más parecidos, con sus metadatos fuente, titulo y url.

    similarity_search llama a la API de embeddings para convertir la pregunta en vector:
    por eso va dentro de con_reintento (backoff exponencial ante 429 o fallas 5xx).
    """
    if not pregunta or not pregunta.strip():
        raise ValueError("La pregunta no puede estar vacía.")
    if k < 1:
        raise ValueError("k debe ser un entero mayor o igual a 1.")
    store = store or cargar_vectorstore()
    return con_reintento(lambda: store.similarity_search(pregunta, k=k))


def construir_prompt_dinamico(pregunta: str, docs: list[Document],
                              version: str | None = None) -> str:
    """Arma el prompt (versión de PROMPT_VERSION o la indicada) con cada fragmento etiquetado."""
    bloques = [
        f"[fuente: {d.metadata.get('fuente')}] [titulo: {d.metadata.get('titulo')}] "
        f"[url: {d.metadata.get('url')}]\n{d.page_content}"
        for d in docs
    ]
    return obtener_prompt_sistema(version)["plantilla"].format(
        mensaje_sin_contexto=MENSAJE_SIN_CONTEXTO,
        contexto="\n\n".join(bloques),
        pregunta=pregunta.strip(),
    )


def extraer_fuentes(docs: list[Document]) -> list[Fuente]:
    """Lista de fuentes sin repetir, en el orden en que se recuperaron."""
    vistas: dict[str, Fuente] = {}
    for d in docs:
        nombre = d.metadata.get("fuente", "")
        if nombre and nombre not in vistas:
            vistas[nombre] = Fuente(fuente=nombre, titulo=d.metadata.get("titulo", ""),
                                    url=d.metadata.get("url", ""))
    return list(vistas.values())


def citas_en_respuesta(respuesta: str) -> set[str]:
    """Nombres de archivo citados entre corchetes, por ejemplo [doc02_proyectos_agua.md] o [reporte_2024.pdf]."""
    return set(re.findall(r"\[([^\[\]]+?\.(?:md|txt|pdf))\]", respuesta))


def crear_modelo() -> Any:
    """Crea el modelo de chat de Gemini con la clave del .env."""
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(model=MODELO_LLM, api_key=cargar_clave_api(),
                                  temperature=0, max_retries=0, timeout=30)


def responder_consulta(pregunta: str, k: int = 3, store: Chroma | None = None,
                       modelo: Any | None = None) -> dict:
    """Flujo completo: seguridad -> buscar -> prompt versionado -> Gemini -> citas -> supervisión.

    Todos los eventos de la consulta comparten un trace_id (Bloque 31): consulta_recibida,
    documentos_recuperados, consumo_llm y, si algo falla, error_capturado.
    """
    iniciar_traza()
    log_evento("INFO", "consulta_recibida", k=k, largo_pregunta=len(pregunta or ""))
    try:
        return _responder(pregunta, k, store, modelo)
    except Exception as error:
        log_evento("ERROR", "error_capturado", **clasificar_error(error))
        raise


def _responder(pregunta: str, k: int, store: Chroma | None, modelo: Any | None) -> dict:
    """Cuerpo de responder_consulta; separado para capturar y clasificar cualquier error."""
    _, segura = sanitizar_entrada(pregunta)
    if not segura:
        # Se corta antes de buscar o llamar a Gemini: un ataque no gasta tokens.
        bloqueada = RespuestaConsulta(pregunta=pregunta, respuesta=MENSAJE_BLOQUEO,
                                      fuentes=[], estado="bloqueado")
        _registrar(bloqueada, None, None, None, None)
        return bloqueada.model_dump()

    inicio = time.perf_counter()
    docs = buscar_contexto(pregunta, k=k, store=store)
    latencia_busqueda = round((time.perf_counter() - inicio) * 1000, 1)
    docs, descartados = filtrar_fragmentos(docs)
    log_evento("INFO", "documentos_recuperados", k=k, cantidad=len(docs),
               fuentes=[d.metadata.get("fuente") for d in docs], descartados=descartados,
               latencia_busqueda_ms=latencia_busqueda)

    sin_contexto = RespuestaConsulta(pregunta=pregunta, respuesta=MENSAJE_SIN_CONTEXTO,
                                     fuentes=[], estado="insufficient_context")
    latencia_llm, uso, prompt_info = None, None, None
    if not docs:
        resultado = sin_contexto
    else:
        prompt_info = obtener_prompt_sistema()
        prompt = construir_prompt_dinamico(pregunta, docs, prompt_info["version"])
        modelo = modelo or crear_modelo()
        inicio = time.perf_counter()
        mensaje = con_reintento(lambda: modelo.invoke(prompt))
        latencia_llm = round((time.perf_counter() - inicio) * 1000, 1)
        # Gemini 3 puede devolver el contenido como lista de partes; .text lo une en un solo texto.
        texto = (mensaje.text if hasattr(mensaje, "text") else str(mensaje.content)).strip()
        uso = getattr(mensaje, "usage_metadata", None) or {}

        fuentes = extraer_fuentes(docs)
        citadas = citas_en_respuesta(texto)
        validas = {f.fuente for f in fuentes}
        if MENSAJE_SIN_CONTEXTO in texto or not citadas or not citadas <= validas:
            # Sin evidencia, sin citas o con una fuente inventada: no se arriesga una alucinación.
            resultado = sin_contexto
        else:
            resultado = RespuestaConsulta(pregunta=pregunta, respuesta=texto, estado="grounded",
                                          fuentes=[f for f in fuentes if f.fuente in citadas])

    # Bloque 32, human-in-the-loop: consultas sensibles o inciertas esperan a una persona.
    decision = interrumpir_para_supervision(pregunta, resultado.respuesta, resultado.estado)
    if not decision["aprobado"]:
        resultado = RespuestaConsulta(pregunta=pregunta, respuesta=MENSAJE_REVISION,
                                      fuentes=[], estado="pendiente_revision")
    _registrar(resultado, latencia_busqueda, latencia_llm, uso, prompt_info)
    return resultado.model_dump()


def _registrar(resultado: RespuestaConsulta, latencia_busqueda: float | None,
               latencia_llm: float | None, uso: dict | None, prompt_info: dict | None) -> None:
    """Evento consumo_llm: estado, versión del prompt, latencias, tokens y costo. Sin la pregunta."""
    entrada = (uso or {}).get("input_tokens")
    salida = (uso or {}).get("output_tokens")
    costo = None
    if entrada is not None and salida is not None:
        costo = round(entrada / 1e6 * PRECIO_ENTRADA_1M + salida / 1e6 * PRECIO_SALIDA_1M, 8)
    log_evento("INFO", "consumo_llm", modelo=MODELO_LLM, estado=resultado.estado,
               prompt_version=(prompt_info or {}).get("version"),
               prompt_huella=(prompt_info or {}).get("huella"),
               fuentes=[f.fuente for f in resultado.fuentes],
               latencia_busqueda_ms=latencia_busqueda, latencia_llm_ms=latencia_llm,
               tokens_entrada=entrada, tokens_salida=salida, costo_usd_estimado=costo)


def ver_fragmentos(pregunta: str, k: int = 3, store: Chroma | None = None) -> None:
    """Diagnóstico: muestra qué chunks recupera una pregunta, sin llamar a Gemini."""
    store = store or cargar_vectorstore()
    for doc, distancia in store.similarity_search_with_score(pregunta, k=k):
        texto = doc.page_content.replace("\n", " ")[:120]
        print(f"- {doc.metadata.get('fuente')} | distancia {distancia:.3f} | {texto}")


def main() -> None:
    """Prueba manual: una pregunta del corpus y otra fuera del corpus (o la que pases)."""
    if sys.argv[1:2] == ["--ver-fragmentos"]:
        ver_fragmentos(" ".join(sys.argv[2:]) or "¿Qué proyectos de filtración tiene WATERisLIFE?")
        return
    preguntas = sys.argv[1:] or [
        "¿Qué proyectos de filtración tiene WATERisLIFE en comunidades?",
        "¿Cuál es la cotización bursátil de la ONG?",
    ]
    store = cargar_vectorstore()
    for pregunta in preguntas:
        print(json.dumps(responder_consulta(pregunta, store=store), ensure_ascii=False, indent=2))

    print("\nPara correr las pruebas del flujo RAG (sin gastar API):")
    print("  python -m pytest tests/test_recuperacion.py tests/test_seguridad.py "
          "tests/test_logger.py tests/test_gobernanza.py tests/test_prompts.py -v")

if __name__ == "__main__":
    main()
