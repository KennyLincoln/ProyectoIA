"""Las 3 herramientas del agente WATERisLIFE, con su nivel de riesgo y validación Pydantic."""

import json
from typing import Literal

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field

from src.agents.aprobacion import esperar_aprobacion, registrar_aprobacion
from src.agents.conocimiento_waterislife import buscar_fragmentos

# Clasificación usada por el documento limites_autonomia_agente.md y por las trazas.
NIVEL_RIESGO: dict[str, str] = {
    "buscar_conocimiento_waterislife": "bajo",
    "entregar_enlaces_oficiales": "bajo",
    "procesar_donacion_o_contacto": "alto",
}

# Única lista de URLs que el agente puede entregar (lista blanca).
ENLACES_OFICIALES: dict[str, str] = {
    "donar": "https://waterislife.org/donate/",
    "contacto": "https://waterislife.org/contact-us",
    "transparencia": "https://waterislife.org/financials/",
    "impacto": "https://waterislife.org/impact/",
    "alianzas": "https://waterislife.org/partners/",
    "sitio": "https://waterislife.org/",
}

# Solicitudes registradas en esta ejecución (simulación en memoria, no se guardan en disco).
solicitudes_registradas: list[dict] = []


class ArgumentosBusqueda(BaseModel):
    """Entrada de buscar_conocimiento_waterislife."""

    consulta: str = Field(min_length=3, max_length=300, description="Pregunta del usuario.")


class ArgumentosEnlaces(BaseModel):
    """Entrada de entregar_enlaces_oficiales."""

    categoria: Literal["donar", "contacto", "transparencia", "impacto", "alianzas", "sitio"] = Field(
        description="donar=donate, contacto=contact, transparencia=financials, "
                    "impacto=impact, alianzas=partners, sitio=website."
    )


class ArgumentosSolicitud(BaseModel):
    """Entrada de procesar_donacion_o_contacto; todos los datos los da el usuario."""

    tipo: Literal["donacion", "contacto"] = Field(description="Intención de donación o pedido de contacto.")
    nombre: str = Field(min_length=2, max_length=100, description="Nombre de la persona u organización.")
    correo: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", description="Correo de contacto.")
    monto_usd: float | None = Field(default=None, gt=0, le=1_000_000, description="Monto estimado en USD, si lo dio.")
    mensaje: str = Field(default="", max_length=500, description="Comentario breve del usuario.")


@tool(args_schema=ArgumentosBusqueda)
def buscar_conocimiento_waterislife(consulta: str) -> str:
    """Busca información autorizada sobre WATERisLIFE (misión, dónde trabaja, uso de donaciones).
    Solo lectura: no modifica datos. Úsala antes de responder preguntas sobre la ONG.
    """
    fragmentos = buscar_fragmentos(consulta)
    if not fragmentos:
        return "SIN_CONTEXTO: no hay información autorizada para esta consulta. No inventes datos."
    return json.dumps(
        [{"texto": f["texto"], "fuente": f["fuente"]} for f in fragmentos], ensure_ascii=False
    )


@tool(args_schema=ArgumentosEnlaces)
def entregar_enlaces_oficiales(categoria: str) -> str:
    """Devuelve la URL oficial de WATERisLIFE para donar, contacto, transparencia, impacto,
    alianzas o el sitio. Solo lectura. Nunca entregues URLs que no vengan de esta herramienta.
    """
    return json.dumps({"categoria": categoria, "url": ENLACES_OFICIALES[categoria]}, ensure_ascii=False)


@tool(args_schema=ArgumentosSolicitud)
def procesar_donacion_o_contacto(
    tipo: str, nombre: str, correo: str, monto_usd: float | None = None, mensaje: str = ""
) -> str:
    """RIESGO ALTO. Registra una intención de donación o un pedido de contacto con datos
    personales. Requiere aprobación humana en consola. No cobra dinero: el pago se hace
    solo en el enlace oficial de donación. Úsala solo si el usuario lo pide y dio nombre y correo.
    """
    correo_normalizado = correo.strip().lower()
    for previa in solicitudes_registradas:
        if previa["tipo"] == tipo and previa["correo"] == correo_normalizado:
            return "DUPLICADO: ya existe una solicitud igual en esta ejecución. No se repite."

    monto = f"USD {monto_usd:,.2f}" if monto_usd else "sin monto"
    resumen = {"tipo": tipo, "monto_usd": monto_usd}
    aprobado = esperar_aprobacion(
        f"SIMULACIÓN: registrar {tipo} de '{nombre}' <{correo_normalizado}> ({monto}).\n"
        f"Mensaje: {mensaje or '(sin mensaje)'}"
    )
    registrar_aprobacion("procesar_donacion_o_contacto", resumen, aprobado)
    if not aprobado:
        return "NO_APROBADO: el operador no aprobó el registro. No se guardó ningún dato."

    solicitudes_registradas.append({
        "tipo": tipo, "nombre": nombre, "correo": correo_normalizado,
        "monto_usd": monto_usd, "mensaje": mensaje,
    })
    return (
        f"REGISTRADO (simulación): solicitud de {tipo} aprobada por un operador. "
        f"Para donar, la persona debe usar {ENLACES_OFICIALES['donar']}."
    )


TODAS_LAS_HERRAMIENTAS: list[BaseTool] = [
    buscar_conocimiento_waterislife,
    entregar_enlaces_oficiales,
    procesar_donacion_o_contacto,
]



def explicar_error_validacion(error: Exception) -> str:
    """Devuelve al modelo qué campo es inválido, para que pida el dato correcto al usuario."""
    return f"ERROR_VALIDACION: argumentos inválidos, pide el dato correcto al usuario. Detalle: {error}"


for _herramienta in TODAS_LAS_HERRAMIENTAS:
    # Si el modelo manda argumentos inválidos o la herramienta falla, el agente recibe
    # el error como texto en vez de caerse.
    _herramienta.handle_validation_error = explicar_error_validacion
    _herramienta.handle_tool_error = True


def obtener_herramientas(desactivadas: list[str] | None = None) -> list[BaseTool]:
    """Devuelve las herramientas activas; las de `desactivadas` se quitan (plan de contingencia)."""
    desactivadas = desactivadas or []
    desconocidas = set(desactivadas) - set(NIVEL_RIESGO)
    if desconocidas:
        raise ValueError(f"Herramientas desconocidas en HERRAMIENTAS_DESACTIVADAS: {sorted(desconocidas)}")
    return [h for h in TODAS_LAS_HERRAMIENTAS if h.name not in desactivadas]
