"""Punto de supervisión humana: pausa el agente hasta que un operador apruebe en consola."""

import sys
from datetime import datetime, timezone
from typing import Callable

# Aprobaciones del turno actual; el agente las vacía al empezar cada turno.
registro_aprobaciones: list[dict] = []

RESPUESTAS_AFIRMATIVAS = {"s", "si", "sí"}


def esperar_aprobacion(
    accion: str,
    lector: Callable[[str], str] = input,
    es_interactivo: bool | None = None,
) -> bool:
    """Muestra la acción y espera 's' del operador. Cualquier otra respuesta la rechaza.

    Si no hay una consola interactiva (por ejemplo, un proceso automático),
    la acción se rechaza: nadie puede aprobarla.
    """
    if es_interactivo is None:
        es_interactivo = sys.stdin is not None and sys.stdin.isatty()
    if not es_interactivo:
        print("Sin consola interactiva: acción NO aprobada.")
        return False

    print("\n" + "=" * 60)
    print("APROBACIÓN HUMANA REQUERIDA")
    print(accion)
    print("=" * 60)
    try:
        respuesta = lector("¿Aprobar? Escribe s para sí o n para no y pulsa Enter: ")
    except (EOFError, KeyboardInterrupt):
        print("\nSin respuesta: acción NO aprobada.")
        return False
    aprobado = respuesta.strip().lower() in RESPUESTAS_AFIRMATIVAS
    print("Aprobado por el operador." if aprobado else "Rechazado por el operador.")
    return aprobado


def registrar_aprobacion(herramienta: str, resumen: dict, aprobado: bool) -> None:
    """Guarda en memoria quién decidió qué, para copiarlo luego en la traza."""
    registro_aprobaciones.append({
        "herramienta": herramienta,
        "resumen": resumen,
        "aprobado": aprobado,
        "momento": datetime.now(timezone.utc).isoformat(),
    })
