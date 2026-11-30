# Checklist de entrega del Gate 2: WATERisLIFE

**Proyecto:** asistente RAG de WATERisLIFE (Gemini `gemini-3.5-flash-lite`, embeddings `gemini-embedding-001`, Chroma, LangGraph).
**Repositorio:** https://github.com/KennyLincoln/ProyectoIA

Esta es la versión del proyecto de la plantilla `docs/checklist_gate2.MD`. Cada punto dice dónde está la evidencia y con qué comando se comprueba.

## Los 4 criterios no compensables

Se comprueban todos juntos, sin API, con `python -m pytest tests/test_gate2.py -v`.

| Criterio | Prueba |
|---|---|
| El pipeline corre de punta a punta | `test_pipeline_corre_de_punta_a_punta` |
| Cada respuesta cita su fuente | `test_respuestas_citan_fuente` |
| Los logs no exponen contenido crudo sensible | `test_logs_sin_contenido_crudo` |
| El punto de supervisión humana funciona de verdad | `test_supervision_humana_funciona` |

## 1. Pipeline RAG funcional (25 %)

- [x] El corpus se indexa y el índice queda guardado para reutilizarlo: `src/indexar_corpus.py` (`actualizar_indice`). La segunda corrida muestra `indice_reutilizado` y solo se recalculan los chunks que cambiaron.
- [x] El sistema recupera y genera de punta a punta: `python servicio_rag.py` termina con `Proceso terminado sin errores.`

## 2. Seguridad, versionado y gobernanza (20 %)

- [x] Filtro contra prompt injection probado: `src/seguridad.py`, `tests/test_seguridad.py` y `test_inyeccion_se_bloquea_sin_gastar_tokens`.
- [x] Registro de versiones del prompt con la versión activa: `src/prompts/__init__.py` (`python src/prompts/__init__.py`).
- [x] Matriz de riesgos propia: `matriz_riesgos_ia.md` (7 riesgos, y cada riesgo ALTO con su punto de supervisión).
- [x] Supervisión humana con `interrupt()` y `Command(resume=...)` corriendo: `src/orquestador_gate2.py`.

## 3. Calidad de recuperación y citación (15 %)

- [x] Precisión y exhaustividad sobre preguntas del propio corpus: `python src/evaluar_recuperacion.py` (11 casos). Con k=3: precision 0,533, recall 0,783 y F1 0,623. Detalle en `docs/resultados_evaluacion_recuperacion.json`.
- [x] Las respuestas citan `[docXX.md]` y cada fuente trae título y url para abrirla.

## 4. Personalización justificada (15 %)

- [x] `decision_personalizacion_modelo.md`: RAG frente a fine-tuning, PEFT y soft-prompting, con las métricas propias de los Bloques 27 y 28.

## 5. Observabilidad y trazabilidad (15 %)

- [x] Logs JSON en `logs_sistema.jsonl`, con API keys, correos y teléfonos ocultos y sin el texto de las preguntas: `src/logger.py`.
- [x] Un mismo `trace_id` en `consulta_recibida`, `documentos_recuperados`, `consumo_llm` y `consulta_finalizada`, también después de reanudar el grafo.
- [x] El consumo de tokens queda registrado según el modo: real con Gemini, o simulado con `python servicio_rag.py --simulado`, que lo indica en pantalla.

## 6. Costo, latencia y checklist operativo (10 %)

- [x] Latencia por etapa y costo por consulta: `src/registro_rag.py` y `registros_latencia_costo.jsonl` (corridas reales del Bloque 28).
- [x] El README explica cómo instalar, indexar y consultar: sección "Gate 2: de cero a una consulta".

## Opcionales

- [x] Uso de LangGraph: `src/orquestador_gate2.py`.
- [x] Agente con memoria y aprobación humana: `mi_agente.py` (Bloque 23).

## Autoevaluación

`python autoevaluacion_gate2.py` calcula el promedio ponderado con la estimación de cada dimensión y confirma los 4 no compensables corriendo sus pruebas.
