"""Medición de tokens, latencia y costo estimado de cada turno del agente."""

import json
import logging
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

# USD por millón de tokens (entrada, salida). Tarifas Standard/Paid Tier tomadas de
# https://ai.google.dev/gemini-api/docs/pricing y registradas en el README.
PRECIOS_USD_POR_MILLON: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.6-flash": (0.75, 3.75),
}

logger = logging.getLogger("waterislife.agente")


class MedidorUso(BaseCallbackHandler):
    """Suma los tokens de todas las llamadas al modelo durante un turno."""

    def __init__(self) -> None:
        self.tokens_entrada = 0
        self.tokens_salida = 0
        self.llamadas_modelo = 0

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        """LangChain llama a este método cada vez que el modelo termina de responder."""
        self.llamadas_modelo += 1
        for generaciones in response.generations:
            for generacion in generaciones:
                uso = getattr(getattr(generacion, "message", None), "usage_metadata", None) or {}
                self.tokens_entrada += uso.get("input_tokens", 0)
                self.tokens_salida += uso.get("output_tokens", 0)


def estimar_costo(modelo: str, tokens_entrada: int, tokens_salida: int) -> float | None:
    """Costo estimado en USD; None si el modelo no tiene tarifa registrada."""
    precios = PRECIOS_USD_POR_MILLON.get(modelo)
    if precios is None:
        return None
    entrada, salida = precios
    return round((tokens_entrada * entrada + tokens_salida * salida) / 1_000_000, 6)


def resumir_metricas(modelo: str, medidor: MedidorUso, latencia_s: float) -> dict:
    """Arma el diccionario de métricas del turno y lo escribe en el log."""
    metricas = {
        "modelo": modelo,
        "llamadas_modelo": medidor.llamadas_modelo,
        "tokens_entrada": medidor.tokens_entrada,
        "tokens_salida": medidor.tokens_salida,
        "latencia_s": round(latencia_s, 3),
        "costo_estimado_usd": estimar_costo(modelo, medidor.tokens_entrada, medidor.tokens_salida),
    }
    if metricas["costo_estimado_usd"] is None:
        logger.warning("Sin tarifa registrada para %s; costo no estimado.", modelo)
    logger.info(json.dumps({"evento": "metricas_turno", **metricas}, ensure_ascii=False))
    return metricas
