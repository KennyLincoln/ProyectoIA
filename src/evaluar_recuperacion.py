"""Bloque 27: mide la calidad de la recuperación con Precisión@k, Recall@k y F1.

Usa preguntas propias de WATERisLIFE (data/evaluacion_recuperacion_waterislife.json)
con los IDs de chunk que deberían aparecer (doc_0, doc_1...), asignados en el Bloque 24.

Uso (desde la carpeta raíz del proyecto, con el venv activo):
    python src/evaluar_recuperacion.py
"""

import json
import logging
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger("waterislife.evaluacion")

RAIZ = Path(__file__).resolve().parents[1]
RUTA_CASOS = RAIZ / "data" / "evaluacion_recuperacion_waterislife.json"
RUTA_RESULTADOS = RAIZ / "docs" / "resultados_evaluacion_recuperacion.json"
VALORES_K = (1, 3, 5)


# ---------- Métricas puras (sin API) ----------

def precision_at_k(ids_recuperados: list[str], ids_relevantes: set[str]) -> float:
    """De lo que se recuperó, qué fracción es relevante. Sin recuperados devuelve 0.0."""
    if not ids_recuperados:
        return 0.0
    aciertos = sum(1 for i in ids_recuperados if i in ids_relevantes)
    return aciertos / len(ids_recuperados)


def recall_at_k(ids_recuperados: list[str], ids_relevantes: set[str]) -> float | None:
    """De lo relevante, qué fracción se recuperó. Sin relevantes devuelve None (no aplica)."""
    if not ids_relevantes:
        return None
    return len(ids_relevantes & set(ids_recuperados)) / len(ids_relevantes)


def f1_score(precision: float, recall: float | None) -> float | None:
    """Media armónica 2*p*r/(p+r). None si el recall no aplica; 0.0 si ambos son 0."""
    if recall is None:
        return None
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def promediar(valores: list[float | None]) -> float | None:
    """Promedio ignorando los None; si no queda ninguno devuelve None (sin dividir por cero)."""
    validos = [v for v in valores if v is not None]
    if not validos:
        return None
    return sum(validos) / len(validos)


# ---------- Casos de evaluación ----------

def cargar_casos(ruta: Path = RUTA_CASOS) -> list[dict]:
    """Lee los casos y arma ids_relevantes (set) desde las claves de 'relevantes'."""
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    return [{"pregunta": c["pregunta"], "ids_relevantes": set(c["relevantes"]),
             "evidencia": c["relevantes"]} for c in datos]


# ---------- Evaluación ----------

def validar_evidencia(casos: list[dict], textos_por_id: dict[str, str]) -> list[str]:
    """Comprueba que cada frase de evidencia siga dentro del chunk que dice el JSON.

    Si el corpus o el chunking cambian, los ids pueden moverse; esta revisión lo detecta
    antes de calcular métricas con un ground truth desactualizado.
    """
    errores = []
    for caso in casos:
        for id_chunk, frase in caso["evidencia"].items():
            if frase not in textos_por_id.get(id_chunk, ""):
                errores.append(f"{id_chunk}: no contiene {frase!r} ({caso['pregunta'][:40]}...)")
    return errores


def recuperar_ids(retriever: Any, casos: list[dict]) -> list[list[str]]:
    """Consulta el retriever una vez por pregunta y guarda los IDs en orden (c.id)."""
    return [[c.id for c in retriever.invoke(caso["pregunta"])] for caso in casos]


def calcular_metricas(ids_por_caso: list[list[str]], casos: list[dict], k: int) -> dict:
    """Métricas por caso y promedios para un k, recortando a los primeros k IDs."""
    detalle = []
    for caso, ids in zip(casos, ids_por_caso):
        recuperados = ids[:k]
        relevantes = caso["ids_relevantes"]
        # Pregunta sin respuesta en el corpus: no hay chunk correcto, se excluye del promedio.
        precision = precision_at_k(recuperados, relevantes) if relevantes else None
        recall = recall_at_k(recuperados, relevantes)
        detalle.append({
            "pregunta": caso["pregunta"], "recuperados": recuperados,
            "relevantes": sorted(relevantes), "precision": precision, "recall": recall,
            "f1": f1_score(precision, recall) if precision is not None else None,
        })
    return {
        "k": k,
        "precision": promediar([d["precision"] for d in detalle]),
        "recall": promediar([d["recall"] for d in detalle]),
        "f1": promediar([d["f1"] for d in detalle]),
        "casos_evaluados": sum(1 for d in detalle if d["recall"] is not None),
        "casos_sin_respuesta": sum(1 for d in detalle if d["recall"] is None),
        "detalle": detalle,
    }


def evaluar_recuperacion(retriever: Any, casos: list[dict], k: int = 3) -> dict:
    """Evalúa un retriever con un k: invoca, toma [c.id for c in chunks][:k] y promedia."""
    return calcular_metricas(recuperar_ids(retriever, casos), casos, k)


def imprimir_tabla(resultados: list[dict]) -> None:
    """Muestra el trade-off de k: el recall sube y la precisión baja."""
    print(f"\n{'k':>3} | {'Precisión':>9} | {'Recall':>7} | {'F1':>6}")
    print("-" * 36)
    for r in resultados:
        print(f"{r['k']:>3} | {r['precision']:>9.3f} | {r['recall']:>7.3f} | {r['f1']:>6.3f}")
    mejor = max(resultados, key=lambda r: r["f1"])
    print(f"\nMejor equilibrio (mayor F1): k={mejor['k']}")
    print(f"Casos evaluados: {resultados[0]['casos_evaluados']} | "
          f"sin respuesta en el corpus (excluidos): {resultados[0]['casos_sin_respuesta']}")


def main() -> None:
    """Se conecta a vectorstore/, recupera una vez con k=5 y compara k=1, 3 y 5."""
    from recuperacion import cargar_vectorstore

    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    casos = cargar_casos()
    store = cargar_vectorstore()
    contenido = store.get()
    errores = validar_evidencia(casos, dict(zip(contenido["ids"], contenido["documents"])))
    if errores:
        print("ATENCIÓN: el ground truth no coincide con el índice actual:")
        for error in errores:
            print(f"  - {error}")
    retriever = store.as_retriever(search_kwargs={"k": max(VALORES_K)})

    inicio = time.perf_counter()
    ids_por_caso = recuperar_ids(retriever, casos)  # una sola consulta por pregunta
    latencia_ms = round((time.perf_counter() - inicio) * 1000, 1)

    resultados = [calcular_metricas(ids_por_caso, casos, k) for k in VALORES_K]
    imprimir_tabla(resultados)

    RUTA_RESULTADOS.parent.mkdir(exist_ok=True)
    RUTA_RESULTADOS.write_text(json.dumps(
        {"latencia_recuperacion_ms": latencia_ms, "consultas": len(casos), "resultados": resultados},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Detalle guardado en docs/{RUTA_RESULTADOS.name}")

    print("\nPara probar: python -m pytest tests/test_evaluar_recuperacion.py -v")

if __name__ == "__main__":
    main()
