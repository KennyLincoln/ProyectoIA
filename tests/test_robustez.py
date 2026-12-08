"""Refuerzo antes de FastAPI: PDF ignorados, reintentos en la búsqueda, errores registrados
y salida validada con Pydantic. Todo sin API (embeddings y modelo simulados).

    python -m pytest tests/test_robustez.py -v
"""

import json
from pathlib import Path

import pytest
from langchain_core.documents import Document
from pydantic import ValidationError

import servicio_rag
from clients.reintentos import es_error_transitorio
from orquestador_gate2 import (ModeloSimulado, RespuestaServicio, construir_grafo,
                               ejecutar_consulta, resolver_supervision)
from recuperacion import buscar_contexto

RAIZ = Path(__file__).resolve().parents[1]


def _eventos(ruta: Path) -> list[dict]:
    """Lee logs_sistema.jsonl (el temporal de la prueba) como lista de eventos."""
    return [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines()]


# --- Arreglo 1: los PDF del corpus nunca se suben a GitHub ---------------------------------

def test_gitignore_excluye_pdf_del_corpus():
    reglas = (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "data/waterislife_corpus/*.pdf" in reglas
    assert "data/**/*.pdf" in reglas  # también la copia confidencial del Form 990
    assert ".env" in reglas


# --- Arreglo 2: similarity_search usa con_reintento ----------------------------------------

class StoreInestable:
    """Store falso: las primeras `fallas` búsquedas responden 429, después funciona."""

    def __init__(self, fallas: int, error: Exception):
        self.fallas, self.error, self.llamadas = fallas, error, 0

    def similarity_search(self, pregunta: str, k: int = 3) -> list[Document]:
        self.llamadas += 1
        if self.llamadas <= self.fallas:
            raise self.error
        return [Document(page_content="texto", metadata={"fuente": "doc03_donaciones.md"})]


@pytest.fixture
def sin_esperas(monkeypatch):
    """Evita que las pruebas duerman 2, 4, 8 s entre reintentos."""
    monkeypatch.setattr("clients.reintentos.time.sleep", lambda segundos: None)


def test_busqueda_reintenta_ante_rate_limit(sin_esperas):
    # Así llega un 429 desde los embeddings de Gemini (GoogleGenerativeAIError genérico).
    error = RuntimeError("Error embedding content (RESOURCE_EXHAUSTED): 429 RESOURCE_EXHAUSTED.")
    store = StoreInestable(fallas=2, error=error)
    docs = buscar_contexto("¿Cómo puedo donar?", k=1, store=store)
    assert store.llamadas == 3 and docs[0].metadata["fuente"] == "doc03_donaciones.md"


def test_busqueda_no_reintenta_clave_invalida(sin_esperas):
    error = RuntimeError("Error embedding content (INVALID_ARGUMENT): 400 API key not valid.")
    store = StoreInestable(fallas=5, error=error)
    with pytest.raises(RuntimeError, match="API key not valid"):
        buscar_contexto("¿Cómo puedo donar?", k=1, store=store)
    assert store.llamadas == 1  # reintentar una clave mala no sirve: falla de inmediato


@pytest.mark.parametrize("mensaje, esperado", [
    ("429 RESOURCE_EXHAUSTED", True),
    ("Error embedding content: 503 UNAVAILABLE", True),
    ("504 DEADLINE_EXCEEDED", True),
    ("400 API key not valid", False),
    ("La pregunta no puede estar vacía.", False),
])
def test_error_transitorio_por_mensaje(mensaje, esperado):
    assert es_error_transitorio(RuntimeError(mensaje)) is esperado


# --- Arreglo 3: el orquestador registra error_capturado y relanza --------------------------

@pytest.fixture
def store_simulado(tmp_path):
    store, _, _ = servicio_rag.preparar_componentes(simulado=True,
                                                    carpeta=tmp_path / "vectorstore_simulado")
    return store


def test_error_del_modelo_se_registra_con_trace_id(store_simulado, logs_temporales):
    class ModeloRoto:
        def invoke(self, prompt):
            raise ValueError("Falta GEMINI_API_KEY en el .env")

    app = construir_grafo(store=store_simulado, modelo=ModeloRoto())
    with pytest.raises(ValueError):
        ejecutar_consulta(app, "¿Cómo puedo donar a WATERisLIFE?")

    eventos = _eventos(logs_temporales)
    errores = [e for e in eventos if e["evento"] == "error_capturado"]
    assert len(errores) == 1
    error = errores[0]
    assert error["etapa"] == "ejecutar_consulta" and error["tipo"] == "ValueError"
    assert error["categoria"] == "autenticacion"
    recibida = next(e for e in eventos if e["evento"] == "consulta_recibida")
    assert error["trace_id"] == recibida["trace_id"]  # mismo trace_id que la consulta
    assert "donar" not in json.dumps(error)  # sin la pregunta cruda


def test_error_al_reanudar_supervision_se_registra(store_simulado, logs_temporales, monkeypatch):
    monkeypatch.setenv("HUMAN_IN_THE_LOOP_ENABLED", "true")
    app = construir_grafo(store=store_simulado, modelo=ModeloSimulado())
    pausado, config = ejecutar_consulta(app, "Quiero registrar una donación corporativa")
    assert pausado["estado"] == "esperando_supervision"

    with pytest.raises(TimeoutError):
        resolver_supervision(_AppQueFalla(app), config, aprobar=True)
    errores = [e for e in _eventos(logs_temporales) if e["evento"] == "error_capturado"]
    assert len(errores) == 1
    assert errores[0]["etapa"] == "resolver_supervision" and errores[0]["categoria"] == "red"
    assert errores[0]["trace_id"] == pausado["trace_id"]  # la traza sobrevive a la pausa


class _AppQueFalla:
    """Envuelve el grafo real y hace fallar invoke, como si el servidor no respondiera a tiempo."""

    def __init__(self, app):
        self.app = app

    def invoke(self, *args, **kwargs):
        raise TimeoutError("Se agotó el tiempo esperando al servidor")

    def get_state(self, config):
        return self.app.get_state(config)


def test_servicio_muestra_error_claro_y_sale_con_codigo_1(monkeypatch, capsys):
    def falla(*args, **kwargs):
        raise TimeoutError("La llamada a Gemini superó 30 s")

    monkeypatch.setattr(servicio_rag, "ejecutar", falla)
    monkeypatch.setattr("sys.argv", ["servicio_rag.py", "--simulado"])
    with pytest.raises(SystemExit) as salida:
        servicio_rag.main()
    assert salida.value.code == 1
    assert "ERROR (TimeoutError, categoría red)" in capsys.readouterr().err


# --- Arreglo 4: salida final validada con Pydantic -----------------------------------------

def test_salida_del_servicio_cumple_el_modelo(store_simulado):
    app = construir_grafo(store=store_simulado, modelo=ModeloSimulado())
    resultado, _ = ejecutar_consulta(app, "¿Cómo puedo donar a WATERisLIFE?")
    validado = RespuestaServicio.model_validate(resultado)  # no lanza ValidationError
    assert validado.estado == "grounded" and validado.fuentes
    assert validado.pendiente is None


def test_modelo_rechaza_estado_inventado():
    with pytest.raises(ValidationError):
        RespuestaServicio(trace_id="t", thread_id="h", respuesta="hola", estado="inventado",
                          supervision="no_requerida")


def test_modelo_rechaza_respuesta_faltante():
    with pytest.raises(ValidationError):
        RespuestaServicio(trace_id="t", thread_id="h", estado="grounded",
                          supervision="no_requerida")
