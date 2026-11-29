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
