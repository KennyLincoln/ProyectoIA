"""Configuración común de pytest para que las pruebas sean repetibles y no toquen archivos reales."""

import pytest

import logger


@pytest.fixture(autouse=True)
def logs_temporales(tmp_path, monkeypatch):
    """Redirige logs_sistema.jsonl a tmp_path para no ensuciar el archivo real del proyecto."""
    ruta = tmp_path / "logs_sistema.jsonl"
    monkeypatch.setattr(logger, "RUTA_LOGS", ruta)
    return ruta


@pytest.fixture(autouse=True)
def entorno_de_pruebas(monkeypatch):
    """Usa siempre el prompt por defecto (v2) y apaga la pausa humana salvo que el test la active.

    Las pruebas de tests/test_gobernanza.py la encienden con monkeypatch.setenv cuando la evalúan.
    """
    monkeypatch.delenv("PROMPT_VERSION", raising=False)
    monkeypatch.setenv("HUMAN_IN_THE_LOOP_ENABLED", "false")


@pytest.fixture(autouse=True)
def corpus_base_en_pruebas(monkeypatch, tmp_path_factory):
    """Las pruebas usan solo los 5 documentos base, aunque agregues PDF al corpus.

    Así siguen siendo rápidas (indexar cientos de fragmentos de PDF en cada prueba tarda
    minutos en Windows) y no dependen de qué archivos extra tengas en tu carpeta.
    Las pruebas que pasan su propia carpeta (por ejemplo tmp_path) no se ven afectadas.
    """
    import shutil

    import indexar_corpus as ic

    original = ic.cargar_documentos.__wrapped__ if hasattr(ic.cargar_documentos, "__wrapped__") \
        else ic.cargar_documentos
    carpeta_base = tmp_path_factory.getbasetemp() / "corpus_base"
    if not carpeta_base.exists():
        carpeta_base.mkdir()
        for nombre in ic.METADATOS:
            shutil.copy(ic.CARPETA_CORPUS / nombre, carpeta_base / nombre)

    def cargar_solo_base(carpeta=ic.CARPETA_CORPUS):
        if carpeta == ic.CARPETA_CORPUS:
            return original(carpeta_base)
        return original(carpeta)

    cargar_solo_base.__wrapped__ = original
    monkeypatch.setattr(ic, "cargar_documentos", cargar_solo_base)
