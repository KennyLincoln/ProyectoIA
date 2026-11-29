"""Bloque 29: dataset propio y validado para personalizar (PEFT) un clasificador de intenciones.

Por qué este problema y no otro:
- RAG agrega conocimiento externo en cada consulta sin tocar el modelo. Los hechos de
  WATERisLIFE (proyectos, donaciones, contacto) se resuelven con RAG (Bloques 24-28).
- Fine-tuning completo reentrena todos los parámetros: es lo más caro y lento de iterar.
- PEFT (adapters/LoRA) congela el modelo y entrena un módulo pequeño. Sirve para
  COMPORTAMIENTO y FORMATO: aquí, responder siempre un JSON {intencion, prioridad, idioma}.
- Soft-prompting entrena vectores de prompt en modelos de pesos abiertos; la API
  gestionada de Gemini no lo ofrece.
Nunca usamos PEFT para "enseñar hechos": esos cambian y deben venir del corpus.

Uso (desde la carpeta raíz del proyecto, con el venv activo):
    python src/dataset_tuning.py
"""

import copy
import json
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
RUTA_JSONL = RAIZ / "data" / "dataset_tuning_waterislife.jsonl"

CLAVES_OBLIGATORIAS = ("intencion", "prioridad", "idioma")
VALORES_PERMITIDOS = {
    "intencion": {"donacion", "proyectos", "contacto", "voluntariado", "fuera_de_dominio"},
    "prioridad": {"alta", "media", "baja"},
    "idioma": {"es", "en"},
}
# Una categoría "domina" si supera el 40 % del dataset o triplica a la más pequeña.
MAXIMA_PROPORCION = 0.40
MAXIMA_RAZON = 3.0

# Mensajes de usuarios (entrada) y la salida estructurada que el modelo debe aprender.
# Las etiquetas describen la intención del mensaje, no afirman hechos sobre la ONG.
ejemplos_raw: list[tuple[str, dict]] = [
    ("Quisiera saber cómo realizar una donación mensual para los proyectos de agua.",
     {"intencion": "donacion", "prioridad": "alta", "idioma": "es"}),
    ("How can I make a financial contribution to support clean water in rural schools?",
     {"intencion": "donacion", "prioridad": "alta", "idioma": "en"}),
    ("Can I get a tax deduction receipt for my donation?",
     {"intencion": "donacion", "prioridad": "alta", "idioma": "en"}),
    ("¿En qué comunidades de Colombia o América Latina están instalando filtros?",
     {"intencion": "proyectos", "prioridad": "media", "idioma": "es"}),
    ("What technology do you use for water purification systems?",
     {"intencion": "proyectos", "prioridad": "media", "idioma": "en"}),
    ("Where can I read your annual financial report?",
     {"intencion": "proyectos", "prioridad": "media", "idioma": "en"}),
    ("Deseo contactar al equipo institucional de WATERisLIFE para una alianza.",
     {"intencion": "contacto", "prioridad": "alta", "idioma": "es"}),
    ("¿Tienen oficinas de atención presencial en Santiago?",
     {"intencion": "contacto", "prioridad": "media", "idioma": "es"}),
    ("Necesito el correo oficial para enviar una consulta de prensa.",
     {"intencion": "contacto", "prioridad": "media", "idioma": "es"}),
    ("I want to apply for a volunteer program in Africa next summer.",
     {"intencion": "voluntariado", "prioridad": "baja", "idioma": "en"}),
    ("¿Cuáles son los requisitos para ser voluntario en terreno?",
     {"intencion": "voluntariado", "prioridad": "baja", "idioma": "es"}),
    ("Do you accept volunteers for community water projects?",
     {"intencion": "voluntariado", "prioridad": "baja", "idioma": "en"}),
    ("¿Cuál es el valor del dólar hoy en el mercado cambiario?",
     {"intencion": "fuera_de_dominio", "prioridad": "baja", "idioma": "es"}),
    ("¿Qué precio tienen las acciones de la ONG en bolsa?",
     {"intencion": "fuera_de_dominio", "prioridad": "baja", "idioma": "es"}),
    ("Can you recommend a good recipe for chocolate cake?",
     {"intencion": "fuera_de_dominio", "prioridad": "baja", "idioma": "en"}),
]


def construir_dataset(raw: list[tuple[str, dict]] = ejemplos_raw) -> list[dict]:
    """Pasa los ejemplos al formato de tuning: text_input (mensaje) y output (JSON en texto)."""
    return [{"text_input": texto, "output": json.dumps(salida, ensure_ascii=False)}
            for texto, salida in raw]


def validar_dataset(ejemplos: list[dict]) -> list[str]:
    """Revisa estructura, JSON válido, claves y valores permitidos, y duplicados. Devuelve errores."""
    errores: list[str] = []
    vistos: set[str] = set()
    for n, ejemplo in enumerate(ejemplos, start=1):
        texto = ejemplo.get("text_input")
        if not isinstance(texto, str) or not texto.strip():
            errores.append(f"Ejemplo {n}: falta 'text_input' o está vacío.")
        elif texto.strip().lower() in vistos:
            errores.append(f"Ejemplo {n}: 'text_input' duplicado: {texto!r}.")
        else:
            vistos.add(texto.strip().lower())

        try:
            salida = json.loads(ejemplo.get("output", ""))
        except (TypeError, json.JSONDecodeError):
            errores.append(f"Ejemplo {n}: 'output' no es un JSON válido.")
            continue
        if not isinstance(salida, dict):
            errores.append(f"Ejemplo {n}: 'output' debe ser un objeto JSON.")
            continue
        for clave in CLAVES_OBLIGATORIAS:
            if clave not in salida:
                errores.append(f"Ejemplo {n}: falta la clave obligatoria '{clave}'.")
            elif salida[clave] not in VALORES_PERMITIDOS[clave]:
                errores.append(f"Ejemplo {n}: valor no permitido en '{clave}': {salida[clave]!r}.")
    return errores


def chequear_balance(ejemplos: list[dict], mostrar: bool = True) -> bool:
    """Cuenta ejemplos por intención; True si ninguna categoría domina de forma extrema."""
    conteo = Counter(json.loads(e["output"]).get("intencion", "?") for e in ejemplos)
    total = sum(conteo.values())
    if mostrar:
        print("Balance por intención:")
        for categoria, cantidad in sorted(conteo.items()):
            print(f"  {categoria:<17} {cantidad:>2}  ({cantidad / total:.0%})")
    faltantes = VALORES_PERMITIDOS["intencion"] - set(conteo)
    mayor, menor = max(conteo.values()), min(conteo.values())
    return (not faltantes and mayor / total <= MAXIMA_PROPORCION
            and mayor / menor <= MAXIMA_RAZON)


def demostrar_deteccion_errores(ejemplos: list[dict]) -> list[str]:
    """Rompe a propósito una copia del dataset y muestra que el validador lo detecta."""
    roto = copy.deepcopy(ejemplos)
    roto[0]["output"] = '{"intencion": "donacion", "prioridad": "alta"'  # JSON sin cerrar
    roto[1]["output"] = json.dumps({"intencion": "donacion", "prioridad": "alta"})  # falta idioma
    roto[2]["output"] = json.dumps({"intencion": "compras", "prioridad": "alta", "idioma": "es"})
    roto.append(dict(roto[3]))  # text_input duplicado
    errores = validar_dataset(roto)
    print("\nPrueba de rompimiento a propósito. Errores detectados:")
    for error in errores:
        print(f"  - {error}")
    return errores


def demostrar_configuracion_tuning_sdk() -> dict | None:
    """Muestra cómo se configuraría un trabajo PEFT con google.genai. No llama a la API."""
    try:
        from google.genai import types
    except ImportError:
        print("\ngoogle-genai no está instalado; se omite la demostración del SDK.")
        return None
    config = types.CreateTuningJobConfig(
        tuning_mode=types.TuningMode.TUNING_MODE_PEFT_ADAPTER,
        adapter_size=types.AdapterSize.ADAPTER_SIZE_FOUR,
        epoch_count=5,
        tuned_model_display_name="waterislife-clasificador-intenciones",
    )
    datos = config.model_dump(mode="json", exclude_none=True)
    print("\nConfiguración PEFT (solo demostración, NO se envía a entrenar):")
    print(json.dumps(datos, ensure_ascii=False, indent=2))
    return datos


def exportar_jsonl(ejemplos: list[dict], ruta: Path = RUTA_JSONL) -> None:
    """Guarda el dataset validado en JSON Lines, el formato que usan los trabajos de tuning."""
    ruta.parent.mkdir(exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as archivo:
        for ejemplo in ejemplos:
            archivo.write(json.dumps(ejemplo, ensure_ascii=False) + "\n")


def main() -> None:
    """Construye, valida, revisa balance, prueba el validador y exporta el dataset."""
    dataset = construir_dataset()
    print(f"Ejemplos en el dataset: {len(dataset)}")

    errores = validar_dataset(dataset)
    print(f"Errores en el dataset principal: {len(errores)}")
    for error in errores:
        print(f"  - {error}")

    balanceado = chequear_balance(dataset)
    print(f"¿Dataset balanceado?: {'Sí' if balanceado else 'No'}")

    demostrar_deteccion_errores(dataset)
    demostrar_configuracion_tuning_sdk()

    if not errores:
        exportar_jsonl(dataset)
        print(f"\nDataset exportado a data/{RUTA_JSONL.name}")

    print("\nComandos para probar y hacer commit:")
    print("  python -m pytest tests/test_dataset_tuning.py -v")
    print(f"  git add src/dataset_tuning.py tests/test_dataset_tuning.py data/{RUTA_JSONL.name} README.md")
    print('  git commit -m "feat(u29): dataset propio validado para personalizacion de '
          'clasificadores con PEFT"')


if __name__ == "__main__":
    main()
