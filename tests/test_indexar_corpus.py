"""Pruebas del Bloque 24 sin gastar API: usan embeddings falsos de LangChain."""

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding

import indexar_corpus as ic


def test_carga_cinco_documentos_con_metadatos():
    documentos = ic.cargar_documentos()
    assert len(documentos) == 5
    for doc in documentos:
        assert {"fuente", "titulo", "url", "idioma"} <= set(doc.metadata)
        assert doc.metadata["url"].startswith("https://waterislife.org")


def test_chunks_respetan_tamano_y_conservan_metadatos():
    chunks = ic.dividir_en_chunks(ic.cargar_documentos())
    assert len(chunks) > 5
    assert all(len(c.page_content) <= ic.CHUNK_SIZE for c in chunks)
    assert all("url" in c.metadata for c in chunks)


def test_ids_son_unicos():
    ids = ic.generar_ids(ic.dividir_en_chunks(ic.cargar_documentos()))
    assert ids[0] == "doc_0"
    assert len(ids) == len(set(ids))


def test_falta_clave_lanza_error(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        ic.cargar_clave_api()


def test_reindexar_no_duplica_y_persistencia_se_verifica(tmp_path):
    carpeta = tmp_path / "vectorstore"
    embeddings = DeterministicFakeEmbedding(size=32)
    chunks = ic.dividir_en_chunks(ic.cargar_documentos())
    ids = ic.generar_ids(chunks)

    ic.indexar(chunks, ids, embeddings, carpeta)
    ic.indexar(chunks, ids, embeddings, carpeta)  # mismos IDs: no se duplican
    assert ic.verificar_persistencia(embeddings, carpeta) == len(chunks)


def test_reiniciar_borra_la_carpeta(tmp_path):
    carpeta = tmp_path / "vectorstore"
    carpeta.mkdir()
    assert ic.reiniciar_vectorstore(carpeta) is True
    assert not carpeta.exists()
    assert ic.reiniciar_vectorstore(carpeta) is False
