# Matriz de riesgos de IA Generativa: asistente RAG de WATERisLIFE (Bloque 32)

**Alcance:** asistente que responde preguntas sobre WATERisLIFE con RAG (Gemini `gemini-3.5-flash-lite`, embeddings `gemini-embedding-001`, Chroma con k=3).
**Fecha:** 2026-11-29. **Responsable:** Kenny.

## Cómo se calcula el nivel

Impacto y probabilidad se puntúan Alto/Alta = 3, Medio/Media = 2 y Bajo/Baja = 1. El nivel es impacto × probabilidad: **ALTO** de 6 a 9, **MEDIO** de 3 a 4 y **BAJO** de 1 a 2. Las probabilidades son estimaciones del equipo para un proyecto de curso, no frecuencias medidas. Los indicadores de monitoreo sirven para corregirlas con datos reales.

Todos los indicadores salen de `logs_sistema.jsonl` y se calculan con `python src/gobernanza.py` (función `resumen_indicadores`), salvo que la tabla diga otra cosa.

## Matriz

| ID | Riesgo | Impacto | Probabilidad | Nivel | Mitigación en código | Indicador de monitoreo | Punto de supervisión humana |
|---|---|---|---|---|---|---|---|
| R1 | Prompt Injection (bypass de reglas) | Alto | Media | ALTO | `src/seguridad.py` (`sanitizar_entrada`) bloquea la pregunta antes de buscar o llamar a Gemini, usando `detectar_prompt_injection`. `src/seguridad.py` (`filtrar_fragmentos`) descarta fragmentos con órdenes escondidas. El prompt v2 delimita el contexto con `<<< >>>` y lo declara datos, no instrucciones. | `prompt_injection_bloqueados` y `fragmentos_descartados`. Revisar a mano cada evento `prompt_injection_bloqueado`. | Cada `prompt_injection_bloqueado` o `fragmento_sospechoso_descartado` lo revisa el responsable de seguridad. Un fragmento descartado queda fuera del prompt hasta que alguien corrige el documento y reindexa. Un cambio del prompt v2 pasa por R6. |
| R2 | Alucinación / Confabulación (respuesta no respaldada por el corpus) | Alto | Media | ALTO | `src/recuperacion.py` (`responder_consulta`) solo entrega `grounded` si la respuesta cita fuentes y todas están entre los fragmentos recuperados. Si no, devuelve `insufficient_context` con el mensaje seguro. k=3 es el mejor F1 medido (0,623) en el Bloque 27. | `tasa_insufficient_context`. Precision, recall y F1 con `python src/evaluar_recuperacion.py` antes de cada entrega. | `src/orquestador_gate2.py` (nodo `supervision_humana`): toda respuesta `insufficient_context` pausa el grafo con `interrupt()` y una persona decide con `resolver_supervision()` si se entrega el mensaje seguro o la responde ella. |
| R3 | Fuga de Datos Sensibles / PII (claves, correos, teléfonos) | Alto | Baja | MEDIO | `src/logger.py` (`sanitizar`) oculta API keys (`AIza…` y el valor real de `GEMINI_API_KEY`), correos, teléfonos y campos como `api_key` o `password` antes de escribir cualquier log. Los eventos no guardan el texto de la pregunta. `.env` está en `.gitignore` y solo se sube `.env.example`. | Búsqueda de `AIza` y `@` en `logs_sistema.jsonl` (debe dar 0 resultados reales). La prueba `test_metadatos_sensibles_se_ocultan` debe pasar. | El custodio de datos revisa una muestra de `logs_sistema.jsonl` antes de cada entrega del repositorio. |
| R4 | Agotamiento de Cuota / Rate Limit (bucle no controlado de consultas) | Medio | Media | MEDIO | `src/clients/reintentos.py` (`con_reintento`) hace como máximo 3 intentos con espera exponencial y solo ante errores pasajeros. `src/logger.py` (`clasificar_error`) marca los 429 como `cuota` con la acción "esperar y reintentar con backoff". El agente del Bloque 23 tiene un tope de 4 iteraciones (`AGENTE_MAX_ITERACIONES`). Una consulta bloqueada no gasta tokens. | `errores_por_categoria["cuota"]` y `costo_total_usd`. Referencia del Bloque 28: unos USD 0,00047 por consulta con k=3. | Si `errores_por_categoria["cuota"]` sube, el responsable pausa las corridas y revisa la cuota en Google AI Studio antes de reintentar. |
| R5 | Desactualización del Corpus (respuestas con fuentes obsoletas) | Medio | Baja | BAJO | `src/indexar_corpus.py` (`reiniciar_vectorstore`) borra el índice y `python src/indexar_corpus.py` lo vuelve a crear desde `data/waterislife_corpus/`. `src/gobernanza.py` (`verificar_vigencia_indice`) avisa si un documento cambió después de la última indexación. Cada documento guarda su `url` de origen para contrastarlo con waterislife.org. | `documentos_nuevos` de `verificar_vigencia_indice` (debe estar vacío). Revisión mensual de las páginas fuente. | Antes de cada entrega, una persona compara las páginas fuente con el corpus y corre `python src/indexar_corpus.py`. |
| R6 | Cambio del prompt del sistema sin control de versión | Medio | Media | MEDIO | `src/prompts/__init__.py` (`obtener_prompt_sistema`) centraliza las versiones v1 y v2 con fecha, autor, cambios y huella. Una versión inexistente en `PROMPT_VERSION` detiene el programa en vez de usar un prompt sin revisar. | `versiones_prompt` y el campo `prompt_huella` de cada evento `consumo_llm`. | Una versión nueva solo se activa después de revisar sus cambios y su huella, cambiando `PROMPT_VERSION` a mano en el `.env`. |
| R7 | Acción transaccional o respuesta incierta entregada sin supervisión humana | Alto | Baja | MEDIO | `src/orquestador_gate2.py` (`construir_grafo`) es el grafo de LangGraph del servicio: pausa con `interrupt()` y se reanuda con `resolver_supervision()`. En la consola, `src/gobernanza.py` (`interrumpir_para_supervision`) usa `src/agents/aprobacion.py` (`esperar_aprobacion`) del Bloque 23. Sin decisión humana la respuesta no se entrega y queda `pendiente_revision`. | `supervisiones_solicitadas` y `supervisiones_rechazadas`. Cualquier evento `supervision_humana_omitida` en producción es una alerta. | `src/orquestador_gate2.py` (nodo `supervision_humana`): donación corporativa, convenio o datos bancarios pausan con `interrupt()`. Solo `Command(resume=True)` entrega la respuesta y `False` la deja `pendiente_revision`. |

## Supervisión humana (human-in-the-loop)

Regla del Gate 2: cada riesgo de nivel **ALTO** (R1 y R2) tiene un punto de supervisión concreto en la última columna. El de R2 y el de R7 corren en el grafo de `src/orquestador_gate2.py` y los comprueba `tests/test_gate2.py`.


- **Cuándo se activa:** la pregunta contiene una frase transaccional o delicada (lista `PALABRAS_SENSIBLES` en `src/gobernanza.py`), o la respuesta quedó en `insufficient_context`.
- **Qué hace:** muestra al operador la pregunta, los motivos y la respuesta propuesta, y espera `s` para aprobar. Cualquier otra respuesta la rechaza.
- **Valor seguro:** sin consola interactiva (tests, procesos automáticos o la futura API) la respuesta no se aprueba. El usuario recibe un mensaje que lo deriva a info@waterislife.org.
- **Interruptor:** `HUMAN_IN_THE_LOOP_ENABLED=false` en el `.env` la desactiva solo para desarrollo. Cada omisión queda registrada como `supervision_humana_omitida`.

## Riesgos que quedan abiertos

- El filtro de prompt injection usa patrones: un ataque redactado de otra forma puede pasar. Por eso se mantienen también las defensas del prompt v2 y la validación de citas.
- `InMemorySaver` guarda la pausa solo mientras el proceso sigue abierto. En la API (Módulo 3) habrá que usar un checkpointer persistente y una cola de revisión con un responsable asignado.
- Los precios por token son de referencia de clase y hay que verificarlos con la tarifa vigente de Gemini.
