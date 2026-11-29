"""Configuración común de pytest: los eventos de log de las pruebas van a una carpeta temporal."""

import pytest

import logger


@pytest.fixture(autouse=True)
def logs_temporales(tmp_path, monkeypatch):
    """Redirige logs_sistema.jsonl a tmp_path para no ensuciar el archivo real del proyecto."""
    ruta = tmp_path / "logs_sistema.jsonl"
    monkeypatch.setattr(logger, "RUTA_LOGS", ruta)
    return ruta
