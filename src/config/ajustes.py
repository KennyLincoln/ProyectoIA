"""Configuración del agente WATERisLIFE leída desde variables de entorno (.env).

Nunca se escribe una API key en el código: se lee de GEMINI_API_KEY.
"""

import os

from dotenv import load_dotenv
from pydantic import BaseModel, Field, SecretStr

# gemini-1.5-flash fue apagado por Google en 2025; usamos un modelo vigente.
MODELO_POR_DEFECTO = "gemini-3.5-flash-lite"


class Ajustes(BaseModel):
    """Valores validados que necesita el agente para ejecutarse."""

    gemini_api_key: SecretStr = Field(min_length=1)
    modelo: str = Field(default=MODELO_POR_DEFECTO, min_length=1)
    ruta_trazas: str = Field(default="trazas_agente.jsonl", min_length=1)
    max_iteraciones: int = Field(default=4, ge=1, le=10)
    herramientas_desactivadas: list[str] = Field(default_factory=list)


def _leer_lista(valor: str | None) -> list[str]:
    """Convierte 'a, b' en ['a', 'b'] ignorando espacios y vacíos."""
    if not valor:
        return []
    return [parte.strip() for parte in valor.split(",") if parte.strip()]


def cargar_ajustes() -> Ajustes:
    """Carga el .env y devuelve los ajustes; falla con un mensaje claro si falta la clave."""
    load_dotenv()
    clave = os.getenv("GEMINI_API_KEY", "").strip()
    if not clave or clave == "tu_llave_aqui":
        raise ValueError(
            "Falta GEMINI_API_KEY. Copia .env.example como .env y escribe tu clave real."
        )
    return Ajustes(
        gemini_api_key=SecretStr(clave),
        modelo=os.getenv("GEMINI_MODEL", MODELO_POR_DEFECTO).strip() or MODELO_POR_DEFECTO,
        ruta_trazas=os.getenv("TRAZAS_AGENTE_PATH", "trazas_agente.jsonl"),
        max_iteraciones=int(os.getenv("AGENTE_MAX_ITERACIONES", "4")),
        herramientas_desactivadas=_leer_lista(os.getenv("HERRAMIENTAS_DESACTIVADAS")),
    )
