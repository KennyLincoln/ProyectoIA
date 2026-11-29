"""Pruebas del Bloque 31 (logger): trace_id compartido, sanitización y mapeo de errores."""

import json

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding

import indexar_corpus as ic
import logger
import recuperacion as rec
from test_recuperacion import GeminiFalso


def leer_eventos(ruta) -> list[dict]:
    return [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def store(tmp_path):
    embeddings = DeterministicFakeEmbedding(size=32)
    chunks = ic.dividir_en_chunks(ic.cargar_documentos())
    ic.indexar(chunks, ic.generar_ids(chunks), embeddings, tmp_path / "vectorstore")
    return rec.cargar_vectorstore(embeddings, tmp_path / "vectorstore")


def test_trace_id_persiste_en_eventos(logs_temporales):
    trace_id = logger.iniciar_traza()
    assert len(trace_id) == 8
    logger.log_evento("INFO", "consulta_recibida", largo_pregunta=10)
    logger.log_evento("INFO", "documentos_recuperados", k=3)
    eventos = leer_eventos(logs_temporales)
    assert [e["trace_id"] for e in eventos] == [trace_id, trace_id]
    assert {"timestamp", "trace_id", "nivel", "evento"} <= set(eventos[0])
    assert logger.iniciar_traza() != trace_id  # cada consulta tiene su propio trace_id


def test_consulta_completa_comparte_trace_id(store, logs_temporales):
    rec.responder_consulta("¿Qué proyectos tiene WATERisLIFE?", store=store, modelo=GeminiFalso())
    eventos = leer_eventos(logs_temporales)
    nombres = [e["evento"] for e in eventos]
    assert nombres == ["consulta_recibida", "documentos_recuperados", "consumo_llm"]
    assert len({e["trace_id"] for e in eventos}) == 1
    assert eventos[-1]["tokens_entrada"] == 300


def test_error_capturado_queda_en_la_misma_traza(store, logs_temporales):
    class GeminiCaido:
        def invoke(self, prompt):
            raise PermissionError("acceso denegado")

    with pytest.raises(PermissionError):
        rec.responder_consulta("¿Cómo puedo donar?", store=store, modelo=GeminiCaido())
    eventos = leer_eventos(logs_temporales)
    error = eventos[-1]
    assert error["evento"] == "error_capturado" and error["nivel"] == "ERROR"
    assert error["categoria"] == "entorno"
    assert error["trace_id"] == eventos[0]["trace_id"]


def test_clasificar_error_diccionario():
    casos = [
        (TimeoutError("timeout"), "red", "reintentar con backoff exponencial"),
        (ValueError("Falta GEMINI_API_KEY en el .env"), "autenticacion",
         "revisar GEMINI_API_KEY, no reintentar"),
        (RuntimeError("429 RESOURCE_EXHAUSTED"), "cuota", "esperar y reintentar con backoff"),
        (RuntimeError("400 API key not valid. Please pass a valid API key."), "autenticacion",
         "revisar GEMINI_API_KEY, no reintentar"),
        (RuntimeError("sqlite3 version 3.31 is not supported"), "entorno",
         "instalar pysqlite3-binary"),
        (ModuleNotFoundError("No module named 'chromadb'"), "entorno",
         "instalar dependencia faltante"),
        (PermissionError("[WinError 5] Acceso denegado"), "entorno",
         "revisar permisos de escritura"),
        (RuntimeError("Collection expecting embedding with dimension of 3072, got 32"),
         "consistencia_indice", "reindexar con el mismo modelo de embeddings"),
    ]
    for excepcion, categoria, accion in casos:
        resultado = logger.clasificar_error(excepcion)
        assert resultado["categoria"] == categoria, excepcion
        assert resultado["accion_sugerida"] == accion
        assert resultado["tipo"] == type(excepcion).__name__


def test_value_error_de_entrada_no_culpa_a_la_api_key():
    resultado = logger.clasificar_error(ValueError("La pregunta no puede estar vacía."))
    assert resultado["categoria"] == "entrada"
    assert logger.clasificar_error(KeyError("x"))["categoria"] == "desconocido"


def test_metadatos_sensibles_se_ocultan(logs_temporales, monkeypatch):
    clave_falsa = "AIza" + "X" * 35
    monkeypatch.setenv("GEMINI_API_KEY", "clave-secreta-de-prueba-123")
    logger.iniciar_traza()
    logger.log_evento("INFO", "prueba", api_key="lo-que-sea", tokens_entrada=512,
                      detalle=f"clave {clave_falsa} y clave-secreta-de-prueba-123",
                      contacto="persona@ejemplo.com, +56 9 1234 5678")
    texto = logs_temporales.read_text(encoding="utf-8")
    for secreto in (clave_falsa, "clave-secreta-de-prueba-123", "lo-que-sea",
                    "persona@ejemplo.com", "1234 5678"):
        assert secreto not in texto
    evento = leer_eventos(logs_temporales)[0]
    assert evento["api_key"] == "***"
    assert evento["tokens_entrada"] == 512  # los conteos de tokens no se ocultan
    assert "[EMAIL_OCULTO]" in evento["contacto"]


def test_nivel_invalido_lanza_error():
    with pytest.raises(ValueError):
        logger.log_evento("CHISME", "x")
