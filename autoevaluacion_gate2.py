"""Gate 2: autoevaluación con la función de la primera lección de la unidad.

Los puntajes por dimensión son tu estimación honesta (0-100): revísalos y ajústalos.
Los 4 criterios no compensables NO se escriben a mano: se confirman corriendo la prueba
correspondiente de tests/test_gate2.py, así cada True tiene evidencia.

Uso (desde la carpeta raíz del proyecto, con el venv activo):
    python autoevaluacion_gate2.py
"""

import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent

pesos = {
    "pipeline_funcional": 0.25, "recuperacion_citacion": 0.15,
    "costo_latencia": 0.10, "personalizacion": 0.15,
    "observabilidad": 0.15, "seguridad_gobernanza": 0.20,
}

# Estimación honesta (0-100) y su justificación. Cámbiala si tu revisión dice otra cosa.
mi_puntaje = {
    # servicio_rag.py corre de punta a punta, el índice se reutiliza y se actualiza por partes.
    "pipeline_funcional": 90,
    # Métricas propias (11 casos): k=3 da precision 0,533, recall 0,783 y F1 0,623. El corpus es chico.
    "recuperacion_citacion": 80,
    # Corridas reales documentadas en registros_latencia_costo.jsonl (Bloque 28).
    "costo_latencia": 90,
    # decision_personalizacion_modelo.md compara RAG, fine-tuning, PEFT y soft-prompting con datos propios.
    "personalizacion": 85,
    # Logs JSON con trace_id en todas las etapas, también después de reanudar el grafo.
    "observabilidad": 90,
    # El filtro usa patrones (un ataque reescrito puede pasar), compensado con el prompt v2 y las citas.
    "seguridad_gobernanza": 85,
}

# Cada criterio no compensable se confirma con su prueba.
PRUEBAS_NO_COMPENSABLES = {
    "pipeline_corre_de_punta_a_punta": "test_pipeline_corre_de_punta_a_punta",
    "respuestas_citan_fuente": "test_respuestas_citan_fuente",
    "logs_sin_contenido_crudo": "test_logs_sin_contenido_crudo",
    "supervision_humana_funciona": "test_supervision_humana_funciona",
}


def promedio_ponderado(puntajes: dict, pesos: dict) -> float:
    """Suma de puntaje por peso de cada dimensión."""
    return sum(puntajes[d] * pesos[d] for d in pesos)


def confirmar_no_compensables() -> dict[str, bool]:
    """Corre cada prueba por separado y devuelve True solo si pasó."""
    resultados = {}
    for criterio, prueba in PRUEBAS_NO_COMPENSABLES.items():
        proceso = subprocess.run(
            [sys.executable, "-m", "pytest", f"tests/test_gate2.py::{prueba}", "-q"],
            cwd=RAIZ, capture_output=True, text=True)
        resultados[criterio] = proceso.returncode == 0
    return resultados


def main() -> None:
    """Imprime el promedio, los no compensables y si estás listo para entregar."""
    promedio = promedio_ponderado(mi_puntaje, pesos)
    no_compensables = confirmar_no_compensables()
    for criterio, ok in no_compensables.items():
        print(f"{criterio:<35} {'OK' if ok else 'FALLA'}")
    todos_ok = all(no_compensables.values())
    print(f"\npromedio: {promedio:.1f}, no compensables OK? {todos_ok}")
    if promedio >= 80 and todos_ok:
        print("Listo para entregar.")
    else:
        print("Todavía no estás listo: corrige lo que falla antes de entregar.")


if __name__ == "__main__":
    main()
