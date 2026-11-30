"""Pruebas del Bloque 27. Las métricas y el dataset se prueban sin API."""

import os

import pytest
from langchain_core.documents import Document

import evaluar_recuperacion as ev
import indexar_corpus as ic


class RetrieverFalso:
    """Devuelve siempre los mismos chunks, como si fuera Chroma."""

    def __init__(self, ids: list[str]) -> None:
        self.ids = ids

    def invoke(self, pregunta: str) -> list[Document]:
        return [Document(id=i, page_content="texto") for i in self.ids]


def test_precision_recall_matematica_pura():
    recuperados = ["doc_5", "doc_9", "doc_20"]
    relevantes = {"doc_5"}
    assert ev.precision_at_k(recuperados, relevantes) == pytest.approx(0.333, abs=1e-3)
    assert ev.recall_at_k(recuperados, relevantes) == 1.0
    assert ev.f1_score(1 / 3, 1.0) == pytest.approx(0.5)


def test_caso_borde_sin_relevantes_devuelve_none():
    assert ev.recall_at_k(["doc_1"], set()) is None
    assert ev.f1_score(0.0, None) is None
    assert ev.promediar([1.0, None, 0.5]) == 0.75
    assert ev.promediar([None, None]) is None


def test_retriever_vacio_y_f1_sin_aciertos():
    assert ev.precision_at_k([], {"doc_1"}) == 0.0
    assert ev.recall_at_k([], {"doc_1"}) == 0.0
    assert ev.f1_score(0.0, 0.0) == 0.0


def test_trade_off_de_k_con_retriever_falso():
    casos = [{"pregunta": "p", "ids_relevantes": {"doc_1"}},
             {"pregunta": "sin respuesta", "ids_relevantes": set()}]
    retriever = RetrieverFalso(["doc_1", "doc_7", "doc_8", "doc_9", "doc_10"])
    k1 = ev.evaluar_recuperacion(retriever, casos, k=1)
    k5 = ev.evaluar_recuperacion(retriever, casos, k=5)
    assert (k1["precision"], k1["recall"]) == (1.0, 1.0)
    assert (k5["precision"], k5["recall"]) == (0.2, 1.0)  # más ruido, mismo recall
    assert k5["casos_sin_respuesta"] == 1


def test_dataset_usa_ids_reales_del_corpus():
    """Cada ID esperado existe y su chunk contiene la frase de evidencia del JSON."""
    chunks = ic.dividir_en_chunks(ic.cargar_documentos())
    texto_por_id = dict(zip(ic.generar_ids(chunks), (c.page_content for c in chunks)))
    casos = ev.cargar_casos()
    assert len(casos) >= 5
    assert any(not c["ids_relevantes"] for c in casos)
    for caso in casos:
        for chunk_id, frase in caso["evidencia"].items():
            assert frase in texto_por_id[chunk_id], f"{chunk_id} ya no contiene '{frase}'"


@pytest.mark.skipif(not ic.CARPETA_VECTORSTORE.exists() or not os.getenv("GEMINI_API_KEY"),
                    reason="Requiere vectorstore/ y GEMINI_API_KEY (usa la API de embeddings)")
def test_evaluacion_real_vectorstore():
    from recuperacion import cargar_vectorstore

    retriever = cargar_vectorstore().as_retriever(search_kwargs={"k": 3})
    casos = ev.cargar_casos()[:3]  # pocas preguntas para gastar poca cuota
    resultado = ev.evaluar_recuperacion(retriever, casos, k=3)
    assert all(i.startswith("doc_") for d in resultado["detalle"] for i in d["recuperados"])
    assert resultado["precision"] > 0.0 and resultado["recall"] > 0.0


def test_ground_truth_sigue_valido_con_el_corpus_actual():
    """Gate 2: las frases de evidencia siguen en los chunks que indica el JSON."""
    import evaluar_recuperacion as ev
    import indexar_corpus as ic

    chunks = ic.dividir_en_chunks(ic.cargar_documentos())
    textos = dict(zip(ic.generar_ids(chunks), (c.page_content for c in chunks)))
    assert ev.validar_evidencia(ev.cargar_casos(), textos) == []
    assert ev.validar_evidencia([{"pregunta": "x", "evidencia": {"doc_0": "frase inexistente"}}],
                                textos)
