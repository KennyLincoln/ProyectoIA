"""Pruebas del Bloque 28 sin gastar API: embeddings falsos y un Gemini simulado."""

import json
import time

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.messages import AIMessage

import indexar_corpus as ic
import recuperacion as rec
import registro_rag as rr


class GeminiFalso:
    """Simula a Gemini: tarda un poco y cuenta tokens según el largo del prompt."""

    def invoke(self, prompt: str) -> AIMessage:
        time.sleep(0.05)  # la red siempre es más lenta que la búsqueda local
        fuente = prompt.split("[fuente: ", 1)[1].split("]", 1)[0]
        entrada = len(prompt) // 4
        return AIMessage(content=f"Respuesta de prueba [{fuente}].",
                         usage_metadata={"input_tokens": entrada, "output_tokens": 20,
                                         "total_tokens": entrada + 20})


@pytest.fixture
def store(tmp_path):
    embeddings = DeterministicFakeEmbedding(size=32)
    carpeta = tmp_path / "vectorstore"
    chunks = ic.dividir_en_chunks(ic.cargar_documentos())
    ic.indexar(chunks, ic.generar_ids(chunks), embeddings, carpeta)
    return rec.cargar_vectorstore(embeddings, carpeta)


def test_instrumentacion_genera_archivo_jsonl(store, tmp_path):
    ruta = tmp_path / "registros.jsonl"
    rr.registrar_consulta("¿Cómo puedo donar?", store=store, modelo=GeminiFalso(), ruta_jsonl=ruta)
    rr.registrar_consulta("¿Cómo contacto a la ONG?", store=store, modelo=GeminiFalso(), ruta_jsonl=ruta)
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    assert len(lineas) == 2  # modo append: no borra la consulta anterior
    fila = json.loads(lineas[0])
    assert {"timestamp", "pregunta", "k", "tiempos_ms", "tiempo_total_ms", "tokens"} <= set(fila)


def test_desglose_etapas_existentes(store, tmp_path):
    registro = rr.registrar_consulta("¿Qué proyectos tiene?", store=store, modelo=GeminiFalso(),
                                     ruta_jsonl=tmp_path / "r.jsonl")
    assert set(registro["tiempos_ms"]) == set(rr.ETAPAS)
    assert registro["etapa_mas_lenta"] == "generacion"
    assert registro["costo_usd_estimado"] > 0


def test_impacto_k_en_input_tokens(store, tmp_path):
    ruta = tmp_path / "r.jsonl"
    k3 = rr.registrar_consulta("¿Qué proyectos tiene?", k=3, store=store, modelo=GeminiFalso(), ruta_jsonl=ruta)
    k6 = rr.registrar_consulta("¿Qué proyectos tiene?", k=6, store=store, modelo=GeminiFalso(), ruta_jsonl=ruta)
    assert len(k6["chunks_recuperados"]) == 6
    assert k6["tokens"]["input_tokens"] > k3["tokens"]["input_tokens"]


def test_medir_registra_milisegundos():
    tiempos: dict[str, float] = {}
    with rr.medir(tiempos, "etapa"):
        time.sleep(0.01)
    assert tiempos["etapa"] >= 10


def test_pregunta_vacia_da_error(store, tmp_path):
    with pytest.raises(ValueError):
        rr.registrar_consulta("  ", store=store, modelo=GeminiFalso(), ruta_jsonl=tmp_path / "r.jsonl")
