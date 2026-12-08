"""Pruebas del Bloque 24 sin gastar API: usan embeddings falsos de LangChain."""

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding

import indexar_corpus as ic


def test_carga_cinco_documentos_con_metadatos():
    documentos = ic.cargar_documentos()
    base = [d for d in documentos if d.metadata["fuente"] in ic.METADATOS]
    assert len(base) == 5
    assert [d.metadata["fuente"] for d in documentos[:5]] == list(ic.METADATOS)  # base primero
    for doc in documentos:
        assert {"fuente", "titulo", "url", "idioma", "categoria", "fecha"} <= set(doc.metadata)
    for doc in base:
        assert doc.metadata["url"].startswith("https://waterislife.org")


def test_chunks_respetan_tamano_y_conservan_metadatos():
    chunks = ic.dividir_en_chunks(ic.cargar_documentos())
    assert len(chunks) > 5
    assert all(len(c.page_content) <= ic.CHUNK_SIZE for c in chunks)
    assert all("url" in c.metadata for c in chunks)


def test_no_quedan_titulos_sueltos_ni_linea_fuente():
    chunks = ic.dividir_en_chunks(ic.cargar_documentos())
    assert all(len(c.page_content) >= ic.LARGO_MINIMO_CHUNK for c in chunks)
    assert not any("Fuente:" in c.page_content for c in chunks)
    assert any("filtración" in c.page_content and c.metadata["fuente"] == "doc02_proyectos_agua.md"
               for c in chunks)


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


def test_reiniciar_bloqueado_vacia_la_coleccion(tmp_path, monkeypatch):
    """Simula la carpeta bloqueada de Windows: no se borra, pero queda sin chunks duplicados."""
    carpeta = tmp_path / "vectorstore"
    embeddings = DeterministicFakeEmbedding(size=32)
    chunks = ic.dividir_en_chunks(ic.cargar_documentos())
    ids = ic.generar_ids(chunks)
    ic.indexar(chunks, ids, embeddings, carpeta)

    def bloqueado(*args, **kwargs):
        raise PermissionError("[WinError 5] Acceso denegado")

    monkeypatch.setattr(ic.shutil, "rmtree", bloqueado)
    assert ic.reiniciar_vectorstore(carpeta, espera=0) is True
    ic.indexar(chunks, ids, embeddings, carpeta)
    assert ic.verificar_persistencia(embeddings, carpeta) == len(chunks)


def test_documento_extra_se_indexa_con_metadatos(tmp_path):
    """Gate 2: un .md agregado a la carpeta del corpus se carga después de los 5 base."""
    for nombre in ic.METADATOS:
        (tmp_path / nombre).write_text((ic.CARPETA_CORPUS / nombre).read_text(encoding="utf-8"),
                                       encoding="utf-8")
    (tmp_path / "corpus_maestro.md").write_text(
        "# Corpus maestro\nFuente: https://waterislife.org/about/\n\nTexto nuevo de prueba.",
        encoding="utf-8")
    documentos = ic.cargar_documentos(tmp_path)
    extra = documentos[-1]
    assert len(documentos) == 6
    assert extra.metadata["fuente"] == "corpus_maestro.md"
    assert extra.metadata["titulo"] == "Corpus maestro"
    assert extra.metadata["url"] == "https://waterislife.org/about/"
    assert "Fuente:" not in extra.page_content


def test_actualizacion_incremental_reutiliza_y_solo_toca_lo_que_cambio(tmp_path):
    """Bloque 25: la segunda corrida no recalcula nada; un cambio toca solo ese chunk."""
    carpeta = tmp_path / "vectorstore"
    embeddings = DeterministicFakeEmbedding(size=32)
    chunks = ic.dividir_en_chunks(ic.cargar_documentos())
    ids = ic.generar_ids(chunks)

    primera = ic.actualizar_indice(chunks, ids, embeddings, carpeta)
    assert primera["estado"] == "indice_creado" and primera["agregados"] == len(chunks)

    segunda = ic.actualizar_indice(chunks, ids, embeddings, carpeta)
    assert segunda["estado"] == "indice_reutilizado"
    assert segunda["sin_cambios"] == len(chunks) and segunda["total"] == len(chunks)

    chunks[0].page_content += " Texto actualizado."
    nuevo = chunks[0].model_copy()
    nuevo.page_content = "Documento nuevo agregado al final del corpus, con texto suficiente."
    tercera = ic.actualizar_indice(chunks[:-1] + [nuevo] + [chunks[-1]],
                                   ids + [f"doc_{len(ids)}"], embeddings, carpeta)
    assert tercera["estado"] == "indice_actualizado"
    assert tercera["actualizados"] == 2  # el chunk 0 cambiado y el penúltimo id ahora es otro texto
    assert tercera["agregados"] == 1
    assert tercera["total"] == len(chunks) + 1

    cuarta = ic.actualizar_indice(chunks[:-1], ids[:-1], embeddings, carpeta)
    assert cuarta["eliminados"] == 2 and cuarta["total"] == len(chunks) - 1


def test_metadatos_extra_json_asigna_url_e_idioma(tmp_path):
    """Gate 2: los PDF reciben título y url desde metadatos_extra.json."""
    import json

    for nombre in ic.METADATOS:
        (tmp_path / nombre).write_text((ic.CARPETA_CORPUS / nombre).read_text(encoding="utf-8"),
                                       encoding="utf-8")
    (tmp_path / "reporte.txt").write_text("Our water projects serve the community.",
                                          encoding="utf-8")
    (tmp_path / ic.ARCHIVO_METADATOS_EXTRA).write_text(json.dumps(
        {"reporte.txt": {"titulo": "Reporte 2024", "url": "https://waterislife.org/impact/"}}),
        encoding="utf-8")
    extra = ic.cargar_documentos(tmp_path)[-1]
    assert extra.metadata["titulo"] == "Reporte 2024"
    assert extra.metadata["url"] == "https://waterislife.org/impact/"
    assert extra.metadata["idioma"] == "en"  # detectado: el texto está en inglés


def test_archivo_de_metadatos_del_proyecto_es_json_valido():
    import json

    datos = json.loads((ic.CARPETA_CORPUS / ic.ARCHIVO_METADATOS_EXTRA).read_text(encoding="utf-8"))
    for meta in datos.values():
        assert meta["url"].startswith("https://waterislife.org/")
