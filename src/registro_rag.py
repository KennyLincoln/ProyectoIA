"""Bloque 28: registra la latencia por etapa, los tokens y el costo del flujo RAG de WATERisLIFE.

Cada consulta mide 3 etapas por separado (embed_query, busqueda_vectorial y generacion)
con time.perf_counter() y se agrega como una línea JSON a registros_latencia_costo.jsonl.

Uso (desde la carpeta raíz del proyecto, con el venv activo):
    python src/registro_rag.py
"""

import json
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from langchain_chroma import Chroma

from clients.reintentos import con_reintento
from recuperacion import (
    MENSAJE_SIN_CONTEXTO,
    MODELO_LLM,
    PRECIO_ENTRADA_1M,
    PRECIO_SALIDA_1M,
    cargar_vectorstore,
    citas_en_respuesta,
    construir_prompt_dinamico,
    crear_modelo,
    extraer_fuentes,
)

RAIZ = Path(__file__).resolve().parents[1]
RUTA_JSONL = RAIZ / "registros_latencia_costo.jsonl"
ETAPAS = ("embed_query", "busqueda_vectorial", "generacion")


@contextmanager
def medir(tiempos: dict[str, float], etapa: str) -> Iterator[None]:
    """Cronómetro de una etapa: guarda en tiempos[etapa] los milisegundos que tardó."""
    inicio = time.perf_counter()
    try:
        yield
    finally:
        tiempos[etapa] = round((time.perf_counter() - inicio) * 1000, 1)


def calcular_costo(input_tokens: int | None, output_tokens: int | None) -> float | None:
    """Costo estimado en USD con los precios de referencia de clase (sin tokens: None)."""
    if input_tokens is None or output_tokens is None:
        return None
    return round(input_tokens / 1e6 * PRECIO_ENTRADA_1M + output_tokens / 1e6 * PRECIO_SALIDA_1M, 8)


def guardar_jsonl(registro: dict, ruta_jsonl: Path | str = RUTA_JSONL) -> None:
    """Agrega el registro como una sola línea al final del archivo (modo 'a', no borra nada)."""
    with open(ruta_jsonl, "a", encoding="utf-8") as archivo:
        archivo.write(json.dumps(registro, ensure_ascii=False) + "\n")


def registrar_consulta(pregunta: str, k: int = 3, ruta_jsonl: Path | str = RUTA_JSONL,
                       store: Chroma | None = None, modelo: Any | None = None) -> dict:
    """Ejecuta el flujo RAG midiendo cada etapa y guarda el registro en JSON Lines."""
    if not pregunta or not pregunta.strip():
        raise ValueError("La pregunta no puede estar vacía.")
    registro: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "trace_id": uuid.uuid4().hex[:12],
        "pregunta": pregunta,
        "k": k,
        "modelo": MODELO_LLM,
    }
    store = store or cargar_vectorstore()
    modelo = modelo or crear_modelo()
    tiempos: dict[str, float] = {}

    # Etapa 1: convertir la pregunta en vector (llamada a la API de embeddings).
    with medir(tiempos, "embed_query"):
        vector = con_reintento(lambda: store.embeddings.embed_query(pregunta))

    # Etapa 2: búsqueda local en Chroma con ese vector (no vuelve a llamar a la API).
    with medir(tiempos, "busqueda_vectorial"):
        docs = store.similarity_search_by_vector(vector, k=k)

    # Etapa 3: Gemini redacta la respuesta con el contexto recuperado.
    prompt = construir_prompt_dinamico(pregunta, docs)
    with medir(tiempos, "generacion"):
        mensaje = con_reintento(lambda: modelo.invoke(prompt))

    uso = getattr(mensaje, "usage_metadata", None) or {}
    texto = (mensaje.text if hasattr(mensaje, "text") else str(mensaje.content)).strip()
    citadas = citas_en_respuesta(texto)
    validas = {f.fuente for f in extraer_fuentes(docs)}
    grounded = bool(citadas) and citadas <= validas and MENSAJE_SIN_CONTEXTO not in texto

    registro.update({
        "tiempos_ms": tiempos,
        "tiempo_total_ms": round(sum(tiempos.values()), 1),
        "etapa_mas_lenta": max(tiempos, key=tiempos.get),
        "tokens": {
            "input_tokens": uso.get("input_tokens"),
            "output_tokens": uso.get("output_tokens"),
            "total_tokens": uso.get("total_tokens"),
        },
        "costo_usd_estimado": calcular_costo(uso.get("input_tokens"), uso.get("output_tokens")),
        "chunks_recuperados": [d.id for d in docs],
        "estado": "grounded" if grounded else "insufficient_context",
    })
    guardar_jsonl(registro, ruta_jsonl)
    return registro


def imprimir_resumen(registros: list[dict]) -> None:
    """Tabla de tiempos y tokens por consulta, y verificación del cuello de botella."""
    print(f"\n{'k':>2} | {'embed':>7} | {'búsqueda':>8} | {'generación':>10} | "
          f"{'in_tok':>6} | {'out_tok':>7} | pregunta")
    print("-" * 80)
    for r in registros:
        t, tok = r["tiempos_ms"], r["tokens"]
        print(f"{r['k']:>2} | {t['embed_query']:>7.1f} | {t['busqueda_vectorial']:>8.1f} | "
              f"{t['generacion']:>10.1f} | {tok['input_tokens']!s:>6} | {tok['output_tokens']!s:>7} | "
              f"{r['pregunta'][:30]}")
    lentas = [r["etapa_mas_lenta"] for r in registros]
    print(f"\nEtapa más lenta: generacion en {lentas.count('generacion')} de {len(registros)} consultas.")


def main() -> None:
    """3 preguntas con k=3 y la primera repetida con k=6 para ver el impacto en tokens."""
    preguntas = [
        "¿Qué proyectos de agua y filtración tiene WATERisLIFE?",
        "¿Cómo puedo donar a WATERisLIFE?",
        "¿Cómo contacto a WATERisLIFE?",
    ]
    store = cargar_vectorstore()
    modelo = crear_modelo()
    registros = [registrar_consulta(p, k=3, store=store, modelo=modelo) for p in preguntas]
    registros.append(registrar_consulta(preguntas[0], k=6, store=store, modelo=modelo))
    imprimir_resumen(registros)

    k3, k6 = registros[0]["tokens"]["input_tokens"], registros[-1]["tokens"]["input_tokens"]
    print(f"Misma pregunta: input_tokens con k=3 = {k3} | con k=6 = {k6}")
    print(f"Registros agregados a {RUTA_JSONL.name}")

    print("\nComandos para probar y hacer commit:")
    print("  python -m pytest tests/test_registro_rag.py -v")
    print("  git add src/registro_rag.py registros_latencia_costo.jsonl tests/test_registro_rag.py README.md")
    print('  git commit -m "feat(u28): agrega instrumentacion de latencia y costo del flujo RAG '
          'para WATERisLIFE"')


if __name__ == "__main__":
    main()
