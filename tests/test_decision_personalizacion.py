"""Prueba del Bloque 30: el documento de decisión existe y tiene las secciones clave."""

from pathlib import Path

import pytest

RUTA_DOC = Path(__file__).resolve().parents[1] / "decision_personalizacion_modelo.md"


@pytest.fixture(scope="module")
def texto() -> str:
    assert RUTA_DOC.exists(), "Falta decision_personalizacion_modelo.md en la raíz del proyecto"
    return RUTA_DOC.read_text(encoding="utf-8").lower()


def test_documento_tiene_titulo_de_decision(texto):
    assert texto.startswith("# decisión") or texto.startswith("# decision")


@pytest.mark.parametrize("clave", ["matriz", "rag", "fine-tuning", "peft", "soft-prompting", "k=3"])
def test_documento_contiene_claves(texto, clave):
    assert clave in texto


def test_documento_tiene_las_4_secciones(texto):
    for seccion in ("## 1.", "## 2.", "## 3.", "## 4."):
        assert seccion in texto


def test_documento_usa_las_metricas_reales(texto):
    for cifra in ("0,623", "0,783", "0,533", "512", "827"):
        assert cifra in texto
