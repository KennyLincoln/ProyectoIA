"""Gate 2: punto de entrada único del servicio RAG de WATERisLIFE, de punta a punta.

Pasos: 1) abre o actualiza el índice persistido (sin reconstruirlo si nada cambió),
2) responde una consulta estándar con citas y traza de auditoría, 3) demuestra la
supervisión humana: una consulta de donación corporativa pausa el grafo con interrupt()
y se reanuda con Command(resume=...). Cada evento sale en JSON con su trace_id.

Uso (desde la carpeta raíz del proyecto, con el venv activo):
    python servicio_rag.py                   # Gemini real (necesita GEMINI_API_KEY en .env)
    python servicio_rag.py --simulado        # sin API: embeddings y modelo simulados
    python servicio_rag.py "¿Tu pregunta?"   # consulta propia
    python servicio_rag.py --aprobar         # aprueba la supervisión sin preguntar
"""

import argparse
import json
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path[:0] = [str(RAIZ / "src"), str(RAIZ)]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(RAIZ / ".env")

PREGUNTA_ESTANDAR = "¿Cómo puedo donar a WATERisLIFE?"
PREGUNTA_SENSIBLE = "Quiero registrar una donación corporativa de mi empresa para WATERisLIFE."
CARPETA_SIMULADA = RAIZ / "vectorstore_simulado"


def preparar_componentes(simulado: bool, carpeta: Path | None = None) -> tuple:
    """Devuelve (store, modelo, resumen_indice). En modo simulado no usa la API."""
    import indexar_corpus as ic
    from logger import iniciar_traza, log_evento
    from orquestador_gate2 import ModeloSimulado
    from recuperacion import cargar_vectorstore

    if simulado:
        from langchain_core.embeddings import DeterministicFakeEmbedding
        embeddings, modelo = DeterministicFakeEmbedding(size=768), ModeloSimulado()
        carpeta = carpeta or CARPETA_SIMULADA
    else:
        embeddings, modelo = ic.crear_embeddings(ic.cargar_clave_api()), None
        carpeta = carpeta or ic.CARPETA_VECTORSTORE

    iniciar_traza()
    chunks = ic.dividir_en_chunks(ic.cargar_documentos())
    resumen = ic.actualizar_indice(chunks, ic.generar_ids(chunks), embeddings, carpeta,
                                   pausa_entre_lotes=0 if simulado else 65)
    log_evento("INFO", resumen["estado"], modo="simulado" if simulado else "real",
               carpeta=Path(carpeta).name, **{k: v for k, v in resumen.items() if k != "estado"})
    return cargar_vectorstore(embeddings, carpeta), modelo, resumen


def decidir(aprobar: bool | None) -> bool:
    """Decisión humana: la del parámetro, o la que escribas en consola. Sin consola: rechaza."""
    if aprobar is not None:
        return aprobar
    if not (sys.stdin and sys.stdin.isatty()):
        print("Sin consola interactiva: la respuesta NO se aprueba (valor seguro).")
        return False
    respuesta = input("¿Aprobar la respuesta propuesta? Escribe s para sí o n para no: ")
    return respuesta.strip().lower() in {"s", "si", "sí"}


def ejecutar(pregunta: str = PREGUNTA_ESTANDAR, simulado: bool = False,
             aprobar: bool | None = None, carpeta: Path | None = None) -> dict:
    """Corre el servicio completo y devuelve {'indice', 'respuesta', 'supervision'}."""
    from orquestador_gate2 import construir_grafo, ejecutar_consulta, resolver_supervision

    if simulado:
        print("MODO SIMULADO: embeddings y modelo falsos, sin llamadas a la API (tokens estimados).")
    store, modelo, resumen = preparar_componentes(simulado, carpeta)
    app = construir_grafo(store=store, modelo=modelo)

    respuesta, config = ejecutar_consulta(app, pregunta)
    if respuesta["estado"] == "esperando_supervision":
        respuesta = resolver_supervision(app, config, decidir(aprobar))
    print("--- respuesta completa del servicio ---")
    print(json.dumps(respuesta, ensure_ascii=False, indent=2))
    if respuesta["estado"] == "grounded" and not respuesta["fuentes"]:
        raise SystemExit("ERROR: una respuesta grounded debe citar al menos una fuente.")

    print("\n--- punto de supervisión humana (LangGraph interrupt + Command) ---")
    pausado, config = ejecutar_consulta(app, PREGUNTA_SENSIBLE)
    if pausado["estado"] != "esperando_supervision":
        print(f"No hubo pausa (supervisión: {pausado['supervision']}). "
              "Revisa HUMAN_IN_THE_LOOP_ENABLED en tu .env.")
        final = pausado
    else:
        print("pausado, pendiente:", json.dumps(pausado["pendiente"], ensure_ascii=False))
        final = resolver_supervision(app, config, decidir(aprobar))
    print("estado final:", json.dumps({k: final[k] for k in ("trace_id", "estado", "supervision",
                                                             "respuesta")}, ensure_ascii=False))
    print("Proceso terminado sin errores.")
    return {"indice": resumen, "respuesta": respuesta, "supervision": final}


def main() -> None:
    """Lee los argumentos de la terminal y ejecuta el servicio."""
    parser = argparse.ArgumentParser(description="Servicio RAG de WATERisLIFE (Gate 2).")
    parser.add_argument("pregunta", nargs="*", help="pregunta a responder")
    parser.add_argument("--simulado", action="store_true", help="corre sin API")
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument("--aprobar", action="store_true", help="aprueba la supervisión humana")
    grupo.add_argument("--rechazar", action="store_true", help="rechaza la supervisión humana")
    args = parser.parse_args()

    simulado = args.simulado
    clave = os.getenv("GEMINI_API_KEY", "").strip()
    if not simulado and (not clave or clave == "tu_llave_aqui"):
        print("No hay GEMINI_API_KEY en .env: se usa el MODO SIMULADO.")
        simulado = True
    aprobar = True if args.aprobar else (False if args.rechazar else None)
    try:
        ejecutar(" ".join(args.pregunta) or PREGUNTA_ESTANDAR, simulado=simulado, aprobar=aprobar)
    except Exception as error:
        # El detalle técnico ya quedó en logs_sistema.jsonl (evento error_capturado).
        # Aquí solo se muestra un aviso claro, sin datos sensibles, y se sale con código 1.
        from logger import clasificar_error

        info = clasificar_error(error)
        print(f"ERROR ({info['tipo']}, categoría {info['categoria']}): {info['accion_sugerida']}",
              file=sys.stderr)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
