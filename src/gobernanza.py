"""Bloque 32: supervisión humana (human-in-the-loop) e indicadores de la matriz de riesgos.

Antes de entregar una respuesta, el asistente revisa si necesita a una persona:
- la consulta es transaccional o delicada (donación corporativa, convenio, datos bancarios), o
- el sistema no tiene evidencia suficiente (estado "insufficient_context").
En esos casos se pausa y pide aprobación en consola con esperar_aprobacion(), la misma
función del agente del Bloque 23 (src/agents/aprobacion.py). Sin consola interactiva (tests,
procesos automáticos o la futura API) la respuesta NO se aprueba: es el valor seguro.

Uso (desde la carpeta raíz del proyecto, con el venv activo):
    python src/gobernanza.py
"""

import json
import os
from collections import Counter
from pathlib import Path
from typing import Callable

from agents.aprobacion import esperar_aprobacion
from logger import RAIZ, log_evento
from seguridad import normalizar

# Frases que marcan una consulta transaccional o con datos delicados (sin tildes, minúsculas).
PALABRAS_SENSIBLES = (
    "donacion corporativa", "donacion empresarial", "corporate donation",
    "convenio", "acuerdo de colaboracion", "alianza corporativa", "partnership agreement",
    "datos bancarios", "cuenta bancaria", "numero de cuenta", "bank account",
    "tarjeta de credito", "credit card", "reembolso", "refund",
)
# Estados de respuesta que indican incertidumbre y piden intervención humana.
ESTADOS_INCIERTOS = {"insufficient_context"}

MENSAJE_REVISION = ("Tu consulta necesita la revisión de una persona del equipo de WATERisLIFE. "
                    "Puedes escribir a info@waterislife.org.")
CARPETA_CORPUS = RAIZ / "data" / "waterislife_corpus"


def supervision_activada() -> bool:
    """Lee HUMAN_IN_THE_LOOP_ENABLED del .env. Por defecto está activada (lo más seguro)."""
    return os.getenv("HUMAN_IN_THE_LOOP_ENABLED", "true").strip().lower() not in {"false", "0", "no"}


def motivos_supervision(pregunta: str, estado_respuesta: str) -> list[str]:
    """Lista los motivos por los que la consulta necesita a una persona (vacía si no necesita)."""
    texto = normalizar(pregunta or "")
    motivos = [f"consulta_sensible:{frase}" for frase in PALABRAS_SENSIBLES if frase in texto]
    if estado_respuesta in ESTADOS_INCIERTOS:
        motivos.append(f"incertidumbre:{estado_respuesta}")
    return motivos


def evaluar_necesidad_supervision(pregunta: str, estado_respuesta: str) -> bool:
    """True si la consulta es sensible o la respuesta quedó en estado de incertidumbre."""
    return bool(motivos_supervision(pregunta, estado_respuesta))


def interrumpir_para_supervision(pregunta: str, respuesta_propuesta: str,
                                 estado_respuesta: str = "grounded",
                                 lector: Callable[[str], str] = input,
                                 es_interactivo: bool | None = None) -> dict:
    """Punto de interrupción human-in-the-loop: pausa y espera la decisión de un operador.

    Devuelve {"requiere_supervision", "aprobado", "estado", "motivos"}. El estado puede ser
    "no_requerida", "desactivada" (HUMAN_IN_THE_LOOP_ENABLED=false), "aprobada" o "rechazada".
    Registra cada paso en logs_sistema.jsonl sin copiar el texto de la pregunta.
    """
    motivos = motivos_supervision(pregunta, estado_respuesta)
    if not motivos:
        return {"requiere_supervision": False, "aprobado": True, "estado": "no_requerida",
                "motivos": []}
    if not supervision_activada():
        log_evento("WARNING", "supervision_humana_omitida", motivos=motivos,
                   razon="HUMAN_IN_THE_LOOP_ENABLED=false")
        return {"requiere_supervision": True, "aprobado": True, "estado": "desactivada",
                "motivos": motivos}

    log_evento("INFO", "supervision_humana_solicitada", motivos=motivos,
               largo_pregunta=len(pregunta or ""))
    accion = (f"Motivos: {', '.join(motivos)}\nPregunta: {pregunta}\n"
              f"Respuesta propuesta: {respuesta_propuesta[:500]}")
    aprobado = esperar_aprobacion(accion, lector=lector, es_interactivo=es_interactivo)
    estado = "aprobada" if aprobado else "rechazada"
    log_evento("INFO" if aprobado else "WARNING", "supervision_humana_resuelta",
               motivos=motivos, aprobado=aprobado)
    return {"requiere_supervision": True, "aprobado": aprobado, "estado": estado,
            "motivos": motivos}


def verificar_vigencia_indice(carpeta_vectorstore: Path | None = None,
                              carpeta_corpus: Path = CARPETA_CORPUS) -> dict:
    """Indicador del riesgo de corpus desactualizado: ¿algún documento cambió después de indexar?"""
    if carpeta_vectorstore is None:
        from indexar_corpus import CARPETA_VECTORSTORE
        carpeta_vectorstore = CARPETA_VECTORSTORE
    carpeta_vectorstore = Path(carpeta_vectorstore)
    if not carpeta_vectorstore.exists():
        return {"indice_existe": False, "desactualizado": True, "documentos_nuevos": []}
    fecha_indice = max(p.stat().st_mtime for p in carpeta_vectorstore.rglob("*"))
    nuevos = sorted(p.name for p in Path(carpeta_corpus).glob("*.md")
                    if p.stat().st_mtime > fecha_indice)
    return {"indice_existe": True, "desactualizado": bool(nuevos), "documentos_nuevos": nuevos}


def resumen_indicadores(ruta_logs: Path | None = None) -> dict:
    """Calcula los indicadores de monitoreo de la matriz de riesgos leyendo logs_sistema.jsonl."""
    if ruta_logs is None:
        import logger
        ruta_logs = logger.RUTA_LOGS
    ruta_logs = Path(ruta_logs)
    eventos = []
    if ruta_logs.exists():
        for linea in ruta_logs.read_text(encoding="utf-8").splitlines():
            try:
                eventos.append(json.loads(linea))
            except json.JSONDecodeError:
                continue
    por_evento = Counter(e.get("evento") for e in eventos)
    consumos = [e for e in eventos if e.get("evento") == "consumo_llm"]
    estados = Counter(e.get("estado") for e in consumos)
    errores = Counter(e.get("categoria") for e in eventos if e.get("evento") == "error_capturado")
    costo = sum(e.get("costo_usd_estimado") or 0 for e in consumos)
    total = len(consumos)
    return {
        "consultas": total,
        "prompt_injection_bloqueados": por_evento["prompt_injection_bloqueado"],
        "fragmentos_descartados": por_evento["fragmento_sospechoso_descartado"],
        "tasa_insufficient_context": round(estados["insufficient_context"] / total, 3) if total else None,
        "errores_por_categoria": dict(errores),
        "costo_total_usd": round(costo, 6),
        "supervisiones_solicitadas": por_evento["supervision_humana_solicitada"],
        "supervisiones_rechazadas": sum(1 for e in eventos if e.get("evento") == "supervision_humana_resuelta"
                                        and not e.get("aprobado")),
        "versiones_prompt": dict(Counter(e.get("prompt_version") for e in consumos if e.get("prompt_version"))),
    }


def main() -> None:
    """Demostración sin API: qué consultas piden supervisión e indicadores actuales."""
    ejemplos = [("¿Cómo puedo donar a WATERisLIFE?", "grounded"),
                ("Quiero registrar una donación corporativa de mi empresa", "grounded"),
                ("¿Me pasan sus datos bancarios para transferir?", "grounded"),
                ("¿Cuál es la cotización bursátil de la ONG?", "insufficient_context")]
    print(f"Supervisión humana activada: {supervision_activada()}\n")
    for pregunta, estado in ejemplos:
        motivos = motivos_supervision(pregunta, estado)
        print(f"{'PIDE HUMANO' if motivos else 'automática '} | {pregunta} | {motivos}")
    print("\nVigencia del índice:", verificar_vigencia_indice())
    print("Indicadores de la matriz (logs_sistema.jsonl):")
    print(json.dumps(resumen_indicadores(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
