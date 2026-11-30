"""Bloque 31: logging estructurado en JSON con trace_id y clasificación de errores.

Cada consulta abre una "traza" con iniciar_traza(). Todos los eventos que se registren
después con log_evento() llevan el mismo trace_id, así se puede seguir una consulta
completa (consulta_recibida -> documentos_recuperados -> consumo_llm / error_capturado)
en la consola y en el archivo logs_sistema.jsonl.

Antes de escribir, los metadatos se sanitizan: se ocultan API keys, correos y teléfonos.

Uso (desde la carpeta raíz del proyecto, con el venv activo):
    python src/logger.py
"""

import json
import os
import re
import sys
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
RUTA_LOGS = RAIZ / os.getenv("LOGS_SISTEMA_PATH", "logs_sistema.jsonl")

# ContextVar: guarda el trace_id de la consulta en curso. Cada hilo o tarea asíncrona
# (por ejemplo, cada petición de la futura API FastAPI) ve su propio valor.
TRACE_ID: ContextVar[str | None] = ContextVar("trace_id", default=None)

NIVELES_VALIDOS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
OCULTO = "***"

# Claves de metadatos cuyo valor nunca se escribe (api_key, token, password, etc.).
# Se compara la clave completa: "tokens_entrada" (conteo de tokens) NO es un secreto.
CLAVES_SENSIBLES = re.compile(
    r"^(.*_)?(api[_-]?key|token|access_token|secret|password|contrasena|clave)$", re.I)
# Patrones que se enmascaran dentro de cualquier texto.
PATRONES_SENSIBLES = [
    (re.compile(r"AIza[0-9A-Za-z_\-]{35}"), "[API_KEY_OCULTA]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL_OCULTO]"),
    (re.compile(r"\+?\d[\d\s().-]{7,}\d"), "[TELEFONO_OCULTO]"),
]

# Diccionario de errores: categoría y acción sugerida para cada falla conocida.
# Las claves son nombres de excepción o fragmentos del mensaje de error.
MAPPING_ERRORES: dict[str, dict[str, str]] = {
    "TimeoutError": {"categoria": "red", "accion_sugerida": "reintentar con backoff exponencial"},
    "ValueError": {"categoria": "autenticacion",
                   "accion_sugerida": "revisar GEMINI_API_KEY, no reintentar"},
    "429": {"categoria": "cuota", "accion_sugerida": "esperar y reintentar con backoff"},
    "API key not valid": {"categoria": "autenticacion",
                          "accion_sugerida": "revisar GEMINI_API_KEY, no reintentar"},
    "sqlite3": {"categoria": "entorno", "accion_sugerida": "instalar pysqlite3-binary"},
    "ModuleNotFoundError": {"categoria": "entorno",
                            "accion_sugerida": "instalar dependencia faltante"},
    "PermissionError": {"categoria": "entorno", "accion_sugerida": "revisar permisos de escritura"},
    "InvalidArgumentError": {"categoria": "consistencia_indice",
                             "accion_sugerida": "reindexar con el mismo modelo de embeddings"},
    "dimension": {"categoria": "consistencia_indice",
                  "accion_sugerida": "reindexar con el mismo modelo de embeddings"},
}
# Un ValueError solo es de autenticación si habla de la clave; si no, es una entrada inválida
# (por ejemplo "La pregunta no puede estar vacía"), y no queremos mandar a revisar la API key.
PISTAS_AUTENTICACION = ("gemini_api_key", "api key", "api_key", "clave")
ERROR_ENTRADA = {"categoria": "entrada", "accion_sugerida": "revisar la consulta o los parámetros"}
ERROR_DESCONOCIDO = {"categoria": "desconocido",
                     "accion_sugerida": "revisar el traceback y el log con este trace_id"}


def iniciar_traza() -> str:
    """Crea un trace_id nuevo de 8 caracteres y lo deja activo para esta consulta."""
    trace_id = uuid.uuid4().hex[:8]
    TRACE_ID.set(trace_id)
    return trace_id


def fijar_traza(trace_id: str) -> None:
    """Vuelve a activar un trace_id existente (por ejemplo, al reanudar un grafo pausado)."""
    TRACE_ID.set(trace_id)


def obtener_trace_id() -> str | None:
    """Devuelve el trace_id activo, o None si no se ha iniciado una traza."""
    return TRACE_ID.get()


def sanitizar(valor: Any) -> Any:
    """Recorre textos, listas y diccionarios ocultando API keys, correos y teléfonos."""
    if isinstance(valor, dict):
        return {k: OCULTO if CLAVES_SENSIBLES.match(str(k)) else sanitizar(v)
                for k, v in valor.items()}
    if isinstance(valor, (list, tuple, set)):
        return [sanitizar(v) for v in valor]
    if isinstance(valor, str):
        clave_real = os.getenv("GEMINI_API_KEY")
        if clave_real and len(clave_real) > 8:
            valor = valor.replace(clave_real, "[API_KEY_OCULTA]")
        for patron, reemplazo in PATRONES_SENSIBLES:
            valor = patron.sub(reemplazo, valor)
        return valor
    if valor is None or isinstance(valor, (bool, int, float)):
        return valor
    return sanitizar(str(valor))


def log_evento(nivel: str, evento: str, **metadatos: Any) -> dict:
    """Escribe un evento JSON en la consola (stderr) y en logs_sistema.jsonl. Lo devuelve."""
    nivel = nivel.upper()
    if nivel not in NIVELES_VALIDOS:
        raise ValueError(f"Nivel de log no válido: {nivel!r}. Usa uno de {sorted(NIVELES_VALIDOS)}.")
    registro = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "trace_id": obtener_trace_id(),
        "nivel": nivel,
        "evento": evento,
        **sanitizar(metadatos),
    }
    linea = json.dumps(registro, ensure_ascii=False)
    print(linea, file=sys.stderr)
    try:
        with open(RUTA_LOGS, "a", encoding="utf-8") as archivo:
            archivo.write(linea + "\n")
    except OSError as error:  # Un fallo al escribir el log nunca debe tumbar la consulta.
        print(f"No se pudo escribir {RUTA_LOGS.name}: {error}", file=sys.stderr)
    return registro


def clasificar_error(excepcion: BaseException) -> dict[str, str]:
    """Devuelve tipo, categoría, acción sugerida y mensaje (sanitizado) de una excepción."""
    tipo = type(excepcion).__name__
    mensaje = str(excepcion)
    mensaje_min = mensaje.lower()
    resultado = None

    # 1) Primero el mensaje: es más específico (un ValueError puede decir "API key not valid").
    if "429" in mensaje or "resource_exhausted" in mensaje_min or "rate limit" in mensaje_min:
        resultado = MAPPING_ERRORES["429"]
    elif "api key not valid" in mensaje_min:
        resultado = MAPPING_ERRORES["API key not valid"]
    elif "sqlite3" in mensaje_min:
        resultado = MAPPING_ERRORES["sqlite3"]
    elif "dimension" in mensaje_min:
        resultado = MAPPING_ERRORES["dimension"]

    # 2) Después el tipo, recorriendo la herencia (ModuleNotFoundError hereda de ImportError).
    if resultado is None:
        for clase in type(excepcion).__mro__:
            nombre = clase.__name__
            if nombre == "ValueError":
                es_clave = any(p in mensaje_min for p in PISTAS_AUTENTICACION)
                resultado = MAPPING_ERRORES["ValueError"] if es_clave else ERROR_ENTRADA
                break
            if nombre in MAPPING_ERRORES:
                resultado = MAPPING_ERRORES[nombre]
                break

    resultado = resultado or ERROR_DESCONOCIDO
    return {"tipo": tipo, **resultado, "mensaje": sanitizar(mensaje)[:300]}


def main() -> None:
    """Demostración sin API: una traza con tres eventos y la clasificación de errores típicos."""
    trace_id = iniciar_traza()
    print(f"Traza iniciada: {trace_id}")
    log_evento("INFO", "consulta_recibida", largo_pregunta=27)
    log_evento("INFO", "documentos_recuperados", k=3, fuentes=["doc03_donaciones.md"])
    try:
        raise TimeoutError("La llamada a Gemini superó 30 s")
    except TimeoutError as error:
        log_evento("ERROR", "error_capturado", **clasificar_error(error))

    print("\nClasificación de errores frecuentes:")
    ejemplos = [TimeoutError("timeout"), ValueError("Falta GEMINI_API_KEY en el .env"),
                RuntimeError("429 RESOURCE_EXHAUSTED"), ModuleNotFoundError("No module named 'x'"),
                PermissionError("WinError 5"), ValueError("La pregunta no puede estar vacía.")]
    for error in ejemplos:
        datos = clasificar_error(error)
        print(f"  {datos['tipo']:<20} -> {datos['categoria']:<20} {datos['accion_sugerida']}")
    print(f"\nEventos guardados en {RUTA_LOGS.name}")


if __name__ == "__main__":
    main()
