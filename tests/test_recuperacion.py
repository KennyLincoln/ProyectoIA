"""Pruebas del Bloque 26 sin gastar API: embeddings falsos y un Gemini simulado."""

import os
import re

import pytest
from langchain_chroma import Chroma
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.messages import AIMessage

import indexar_corpus as ic
import recuperacion as rec


def test_contenido_en_partes_de_gemini_3_se_lee_bien(carpeta, embeddings):
    """Gemini 3 puede devolver content como lista de partes; igual debe quedar grounded."""

    class GeminiPartes(GeminiFalso):
        def invoke(self, prompt):
            texto = super().invoke(prompt).content
            return AIMessage(content=[{"type": "text", "text": texto}])

    store = rec.cargar_vectorstore(embeddings, carpeta)
    resultado = rec.responder_consulta("¿Qué proyectos tiene?", store=store, modelo=GeminiPartes())
    assert resultado["estado"] == "grounded"
    assert resultado["respuesta"].startswith("WATERisLIFE")


class GeminiFalso:
    """Simula a Gemini: cita la primera fuente del prompt o devuelve un texto fijo."""

    def __init__(self, texto: str | None = None) -> None:
        self.texto = texto
        self.prompts: list[str] = []

    def invoke(self, prompt: str) -> AIMessage:
        self.prompts.append(prompt)
        if self.texto is None:
            primera = re.search(r"\[fuente: ([^\]]+)\]", prompt).group(1)
            contenido = f"WATERisLIFE trabaja con filtración y energía solar [{primera}]."
        else:
            contenido = self.texto
        return AIMessage(content=contenido,
                         usage_metadata={"input_tokens": 300, "output_tokens": 25, "total_tokens": 325})


@pytest.fixture
def embeddings():
    return DeterministicFakeEmbedding(size=32)


@pytest.fixture
def carpeta(tmp_path, embeddings):
    """Crea un vectorstore temporal con el corpus real (embeddings falsos)."""
    destino = tmp_path / "vectorstore"
    chunks = ic.dividir_en_chunks(ic.cargar_documentos())
    ic.indexar(chunks, ic.generar_ids(chunks), embeddings, destino)
    return destino


def test_recuperacion_conecta_sin_reindexar(carpeta, embeddings, monkeypatch):
    def prohibido(*args, **kwargs):
        raise AssertionError("La consulta no debe re-indexar")

    monkeypatch.setattr(Chroma, "from_documents", prohibido)
    store = rec.cargar_vectorstore(embeddings, carpeta)
    assert store._collection.count() == len(ic.dividir_en_chunks(ic.cargar_documentos()))
    docs = rec.buscar_contexto("¿Qué proyectos tiene?", k=3, store=store)
    assert len(docs) == 3
    assert {"fuente", "titulo", "url"} <= set(docs[0].metadata)


def test_respuesta_incluye_citas_y_fuentes(carpeta, embeddings):
    store = rec.cargar_vectorstore(embeddings, carpeta)
    gemini = GeminiFalso()
    resultado = rec.responder_consulta("¿Qué proyectos de agua tiene WATERisLIFE?",
                                       store=store, modelo=gemini)
    assert set(resultado) == {"pregunta", "respuesta", "fuentes", "estado"}
    assert resultado["estado"] == "grounded"
    assert re.search(r"\[[^\[\]]+\.(md|txt|pdf)\]", resultado["respuesta"])
    assert resultado["fuentes"][0]["url"].startswith("https://waterislife.org")
    assert "[fuente: doc0" in gemini.prompts[0] and rec.MENSAJE_SIN_CONTEXTO in gemini.prompts[0]


def test_pregunta_sin_contexto_devuelve_insufficient_context(carpeta, embeddings):
    store = rec.cargar_vectorstore(embeddings, carpeta)
    resultado = rec.responder_consulta("¿Cuál es la cotización bursátil de la ONG?", store=store,
                                       modelo=GeminiFalso(rec.MENSAJE_SIN_CONTEXTO))
    assert resultado["estado"] == "insufficient_context"
    assert resultado["respuesta"] == rec.MENSAJE_SIN_CONTEXTO
    assert resultado["fuentes"] == []


@pytest.mark.parametrize("texto", ["Respuesta sin ninguna cita.", "Dato inventado [doc99_falso.md]."])
def test_respuesta_sin_cita_o_con_fuente_inventada_no_se_acepta(carpeta, embeddings, texto):
    store = rec.cargar_vectorstore(embeddings, carpeta)
    resultado = rec.responder_consulta("¿Cómo puedo donar?", store=store, modelo=GeminiFalso(texto))
    assert resultado["estado"] == "insufficient_context"


def test_pregunta_vacia_da_error(carpeta, embeddings):
    with pytest.raises(ValueError):
        rec.buscar_contexto("   ", store=rec.cargar_vectorstore(embeddings, carpeta))


def test_sin_vectorstore_avisa_que_hay_que_indexar(tmp_path, embeddings):
    with pytest.raises(FileNotFoundError, match="indexar_corpus"):
        rec.cargar_vectorstore(embeddings, tmp_path / "no_existe")


@pytest.mark.skipif(not ic.CARPETA_VECTORSTORE.exists() or not os.getenv("GEMINI_API_KEY"),
                    reason="Requiere haber ejecutado python src/indexar_corpus.py")
def test_vectorstore_real_se_reconecta():
    """Se reconecta a tu vectorstore/ real y cuenta chunks; contar no gasta API."""
    assert rec.cargar_vectorstore()._collection.count() > 0
