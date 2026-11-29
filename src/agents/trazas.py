"""Bitácora de auditoría: una línea JSON por turno del agente en trazas_agente.jsonl."""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.agents.herramientas_waterislife import NIVEL_RIESGO

CAMPOS_PERSONALES = {"nombre", "correo", "mensaje"}
LARGO_MAXIMO_OBSERVACION = 500


def enmascarar(campo: str, valor: Any) -> Any:
    """Oculta datos personales: 'kenny@mail.com' -> 'k***@mail.com', 'Kenny' -> 'K***'."""
    if campo not in CAMPOS_PERSONALES or not isinstance(valor, str) or not valor:
        return valor
    if campo == "correo" and "@" in valor:
        usuario, dominio = valor.split("@", 1)
        return f"{usuario[:1]}***@{dominio}"
    if campo == "mensaje":
        return f"[{len(valor)} caracteres ocultos]"
    return f"{valor[:1]}***"


def preparar_accion(herramienta: str, argumentos: Any, observacion: Any) -> dict:
    """Arma el registro de una llamada a herramienta, con su riesgo y sin datos personales."""
    if isinstance(argumentos, dict):
        argumentos = {k: enmascarar(k, v) for k, v in argumentos.items()}
    return {
        "herramienta": herramienta,
        "nivel_riesgo": NIVEL_RIESGO.get(herramienta, "desconocido"),
        "argumentos": argumentos,
        "observacion": str(observacion)[:LARGO_MAXIMO_OBSERVACION],
    }


def registrar_traza(
    session_id: str,
    prompt_usuario: str,
    herramientas_usadas: list[dict],
    respuesta: str,
    aprobaciones: list[dict] | None = None,
    metricas: dict | None = None,
    estado: str = "ok",
    ruta: str = "trazas_agente.jsonl",
) -> dict:
    """Agrega (modo 'a', acumulativo) una línea JSON con lo ocurrido en el turno."""
    registro = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "session_id": session_id,
        "estado": estado,
        "prompt_usuario": prompt_usuario,
        "herramientas_usadas": herramientas_usadas,
        "aprobaciones": aprobaciones or [],
        "respuesta": respuesta,
        "metricas": metricas or {},
    }
    archivo = Path(ruta)
    archivo.parent.mkdir(parents=True, exist_ok=True)
    with archivo.open("a", encoding="utf-8") as salida:
        salida.write(json.dumps(registro, ensure_ascii=False) + "\n")
    return registro
