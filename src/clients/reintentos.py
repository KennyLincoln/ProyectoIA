"""Reintentos con espera exponencial (exponential backoff) para llamadas a la API de IA."""

import logging
import random
import re
import time
from typing import Callable, TypeVar

from langchain_core.exceptions import (
    ModelAPIError,
    ModelConnectionError,
    ModelRateLimitError,
    ModelTimeoutError,
)

logger = logging.getLogger("waterislife.reintentos")

T = TypeVar("T")

# Errores pasajeros: límite de tasa (429), fallas del servidor (5xx), red y tiempo agotado.
ERRORES_TRANSITORIOS: tuple[type[BaseException], ...] = (
    ModelRateLimitError,
    ModelAPIError,
    ModelConnectionError,
    ModelTimeoutError,
    TimeoutError,
    ConnectionError,
)


# Los embeddings de Gemini envuelven el error HTTP en GoogleGenerativeAIError, una clase
# genérica: solo el texto dice si fue un 429 o un 503, por ejemplo
# "Error embedding content (RESOURCE_EXHAUSTED): 429 RESOURCE_EXHAUSTED ...".
PATRON_TRANSITORIO = re.compile(
    r"\b(429|500|502|503|504)\b|resource_exhausted|rate limit|unavailable|deadline_exceeded",
    re.IGNORECASE,
)


def es_error_transitorio(error: BaseException) -> bool:
    """Indica si vale la pena reintentar (sí ante 429/5xx/red; no ante clave inválida)."""
    if isinstance(error, ERRORES_TRANSITORIOS):
        return True
    # Una clave inválida (400 INVALID_ARGUMENT) no coincide: reintentarla no sirve.
    return bool(PATRON_TRANSITORIO.search(str(error)))


def calcular_espera(intento: int, espera_base: float, espera_maxima: float) -> float:
    """Espera de 2, 4, 8... segundos (con tope) más un 10 % aleatorio (jitter)."""
    espera = min(espera_base * (2 ** (intento - 1)), espera_maxima)
    return espera + random.uniform(0, espera * 0.1)


def con_reintento(
    funcion: Callable[[], T],
    intentos: int = 3,
    espera_base: float = 2.0,
    espera_maxima: float = 30.0,
    dormir: Callable[[float], None] = time.sleep,
) -> T:
    """Ejecuta `funcion`; si falla por un error transitorio, reintenta con backoff."""
    for intento in range(1, intentos + 1):
        try:
            return funcion()
        except Exception as error:
            if not es_error_transitorio(error) or intento == intentos:
                raise
            espera = calcular_espera(intento, espera_base, espera_maxima)
            logger.warning(
                "Intento %s de %s falló (%s). Reintentando en %.1f s.",
                intento, intentos, type(error).__name__, espera,
            )
            dormir(espera)
    raise RuntimeError("No se pudo completar la llamada.")  # pragma: no cover
