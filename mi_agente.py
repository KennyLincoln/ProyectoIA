"""Punto de entrada del agente WATERisLIFE (Bloque 23): ejecuta preguntas y guarda trazas.

Uso:
    python mi_agente.py                       # corre las 3 preguntas de demostración
    python mi_agente.py --pregunta "¿Cómo dono?"
"""

import argparse
import logging

from src.agents.agente_waterislife import construir_ejecutor, construir_llm, ejecutar_turno
from src.agents.herramientas_waterislife import obtener_herramientas
from src.config.ajustes import cargar_ajustes

PREGUNTAS_DEMO = [
    "¿Dónde desarrolla proyectos WATERisLIFE?",
    "How can I donate to WATERisLIFE?",
    "Quiero registrar una intención de donación de 500 USD. Me llamo Ana Pérez y mi correo es ana@example.com.",
]


def mostrar(resultado) -> None:
    """Imprime en pantalla lo que hizo el agente en el turno."""
    print(f"\nUSUARIO: {resultado.prompt_usuario}")
    if not resultado.herramientas_usadas:
        print("HERRAMIENTAS: ninguna")
    for accion in resultado.herramientas_usadas:
        print(f"HERRAMIENTA: {accion['herramienta']} (riesgo {accion['nivel_riesgo']})")
    for decision in resultado.aprobaciones:
        print(f"APROBACIÓN: {'sí' if decision['aprobado'] else 'no'}")
    print(f"ASISTENTE: {resultado.respuesta}")
    m = resultado.metricas
    print(
        f"MÉTRICAS: estado={resultado.estado} tokens={m['tokens_entrada']}+{m['tokens_salida']} "
        f"latencia={m['latencia_s']}s costo≈USD {m['costo_estimado_usd']}"
    )


def main() -> None:
    """Lee argumentos, arma el agente y ejecuta cada pregunta."""
    parser = argparse.ArgumentParser(description="Agente bilingüe WATERisLIFE")
    parser.add_argument("--pregunta", help="Una pregunta; si no se indica, corre la demostración.")
    parser.add_argument("--sesion", default="demo_core23", help="Identificador de la sesión.")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    for ruidoso in ("httpx", "google_genai", "google_genai.models"):
        logging.getLogger(ruidoso).setLevel(logging.WARNING)

    try:
        ajustes = cargar_ajustes()
    except ValueError as error:
        print(f"Error de configuración: {error}")
        raise SystemExit(1)
    herramientas = obtener_herramientas(ajustes.herramientas_desactivadas)
    if ajustes.herramientas_desactivadas:
        print(f"Herramientas desactivadas por configuración: {ajustes.herramientas_desactivadas}")
    llm = construir_llm(ajustes).bind_tools(herramientas)
    ejecutor = construir_ejecutor(llm, herramientas, ajustes.max_iteraciones)

    print(f"Modelo: {ajustes.modelo} | Trazas: {ajustes.ruta_trazas}")
    for pregunta in [args.pregunta] if args.pregunta else PREGUNTAS_DEMO:
        resultado = ejecutar_turno(ejecutor, pregunta, args.sesion, ajustes.modelo, ajustes.ruta_trazas)
        mostrar(resultado)
    print(f"\nTrazas agregadas en {ajustes.ruta_trazas}")


if __name__ == "__main__":
    main()
