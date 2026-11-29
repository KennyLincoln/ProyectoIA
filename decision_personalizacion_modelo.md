# Decisión de personalización del modelo: RAG para la capa factual de WATERisLIFE

**Proyecto:** asistente RAG de la ONG WATERisLIFE (Especialización en IA Generativa, Accenture / Skillnest)
**Bloque:** 30, Actividad Core
**Fecha:** 29/11/2026
**Modelo de generación:** `gemini-3.5-flash-lite` (el curso menciona `gemini-1.5-flash`, pero Google lo retiró)
**Modelo de embeddings:** `models/gemini-embedding-001`

**Decisión:** la capa factual del asistente usa **RAG**. Fine-tuning completo, PEFT y soft-prompting **no** se usan para enseñar hechos de la ONG. PEFT queda reservado para un posible clasificador de intenciones (escenario híbrido, sección 4).

---

## 1. Contexto de negocio y requisitos no negociables

### El asistente

Un asistente para donantes, aliados y personas interesadas que responde preguntas sobre WATERisLIFE: quiénes son, qué proyectos hacen, dónde trabajan, cómo donar y cómo contactarlos. El objetivo es que funcione en español e inglés. Hoy el corpus autorizado está en español (5 documentos en `data/waterislife_corpus/`, resumidos de waterislife.org el 29/11/2026), y la versión en inglés se agregará con documentos propios en ese idioma.

### Requisitos no negociables

| # | Requisito | Cómo se cumple hoy |
|---|---|---|
| R1 | Cero alucinaciones: no inventar cifras, enlaces ni programas | El prompt obliga a usar solo el contexto recuperado (`src/recuperacion.py`) |
| R2 | Citar el documento de origen en cada respuesta | Citas entre corchetes, por ejemplo `[doc02_proyectos_agua.md]`, más título y URL oficial en `fuentes` |
| R3 | Derivar a enlaces oficiales de donación y contacto | El corpus solo contiene `waterislife.org/donate/`, `/contact-us` e `info@waterislife.org`; el asistente nunca recibe pagos |
| R4 | Reconocer la incertidumbre | Si no hay evidencia, o si Gemini no cita o cita una fuente que no se recuperó, el estado es `insufficient_context` con un mensaje seguro |
| R5 | Actualizar la información sin costo de entrenamiento | Editar un `.md` y ejecutar `python src/indexar_corpus.py` |

La información de la ONG cambia con frecuencia: campañas de donación (por ejemplo, la campaña de Kenia), países y beneficiarios por año, niveles de alianza e informes 990 anuales. Por eso el dinamismo de los datos es el criterio que más pesa.

---

## 2. Matriz comparativa de personalización

| Criterio | **RAG (elegida)** | Fine-tuning completo | PEFT (LoRA / adapters) | Soft-prompting |
|---|---|---|---|---|
| **Dinamismo de los datos** | Alto: un cambio se refleja al reindexar (segundos, sin entrenar) | Bajo: cada cambio exige reentrenar todos los parámetros | Bajo: cada cambio exige reentrenar el adapter | Medio: hay que reentrenar los vectores del prompt |
| **Trazabilidad y citación** | Sí: cita `[docXX.md]` + título + URL, y se puede verificar | No: el conocimiento queda memorizado en los pesos, sin fuente | No: igual que fine-tuning | No |
| **Control de alucinación** | Alto: responde solo con el contexto y tiene `insufficient_context` | Bajo/medio: puede mezclar datos memorizados y desactualizados | Bajo/medio: igual que fine-tuning | Medio |
| **Costo de cómputo** | Bajo: pago por token en cada consulta (~USD 0,00047 por consulta medida) | Muy alto: entrenamiento intensivo en GPU / Vertex AI | Medio: entrena solo una fracción de los parámetros | Bajo, pero solo en modelos de pesos abiertos |
| **Esfuerzo de ingeniería y mantenimiento** | Bajo: mantener 5 `.md`, el índice Chroma y el set de evaluación | Alto: pipeline de datos etiquetados, re-entrenamiento y re-evaluación | Medio: dataset etiquetado y re-entrenamiento del adapter | Medio: no está disponible en la API gestionada de Gemini |
| **Para qué sirve de verdad** | Conocimiento factual que cambia | Comportamiento muy específico con datasets grandes | Tono, formato o clasificación consistente | Ajustes de comportamiento en modelos abiertos |

**Error que se evita:** usar fine-tuning o PEFT para "enseñarle al modelo" los proyectos, cifras o enlaces de WATERisLIFE. Esos datos cambian, y un modelo que los memoriza no puede citarlos ni actualizarse sin volver a entrenar.

### Aplicación del método del curso

Con el criterio de puntaje de la ayudantía (`src/decision.py`), respondido para WATERisLIFE:

| Pregunta del método | Respuesta para WATERisLIFE | Efecto |
|---|---|---|
| ¿La información cambia seguido? | Sí (campañas, beneficiarios, informes anuales) | RAG +3 |
| ¿El problema es de formato o tono? | No en la capa factual | — |
| ¿Hay un dataset grande y de calidad? | No: 15 ejemplos (Bloque 29), lejos de los ~200 orientativos | — |
| ¿Presupuesto limitado o se necesita iterar rápido? | Sí (proyecto académico, ONG) | RAG +2, PEFT +1 |
| ¿Se necesitan múltiples variantes del modelo? | No | — |

**Resultado:** RAG 5, PEFT 1, Fine-tuning completo 0.

---

## 3. Justificación técnica de RAG con datos del proyecto

Todas las cifras provienen de ejecuciones reales sobre el índice `vectorstore/` (27 chunks de 300 caracteres con solapamiento de 40).

### 3.1 Calidad de recuperación y elección de k=3 (Bloque 27)

Evaluación con 11 preguntas propias (`data/evaluacion_recuperacion_waterislife.json`): 10 con respuesta en el corpus y 1 sin respuesta, que se excluye de los promedios. Fuente: `docs/resultados_evaluacion_recuperacion.json`.

| k | Precisión@k | Recall@k | F1 |
|---|---|---|---|
| 1 | 0,800 | 0,433 | 0,550 |
| **3** | **0,533** | **0,783** | **0,623** |
| 5 | 0,360 | 0,867 | 0,501 |

- Con **k=1** el primer chunk suele ser correcto (precisión 0,80), pero se pierde más de la mitad de la evidencia, porque la mayoría de las preguntas necesita 2 o 3 chunks.
- Con **k=3** se recupera el 78 % de la evidencia y se obtiene el **mejor F1 (0,623)**. Se fija k=3 en `src/recuperacion.py`.
- Con **k=5** el recall sube solo 8 puntos (0,78 → 0,87), pero la precisión cae 17 puntos (0,53 → 0,36). Casi 2 de cada 3 chunks serían ruido para Gemini.

Esta medición solo es posible con RAG: un modelo con fine-tuning o PEFT no expone qué fragmento usó, así que no se puede medir precisión ni recall de la evidencia.

### 3.2 Latencia por etapa (Bloque 28)

Cuatro consultas reales registradas en `registros_latencia_costo.jsonl` (3 con k=3 y la primera repetida con k=6):

| Consulta | k | embed_query (ms) | busqueda_vectorial (ms) | generacion (ms) | % generación | Estado |
|---|---|---|---|---|---|---|
| Proyectos de agua y filtración | 3 | 1.090,3 | 36,7 | 1.536,2 | 57,7 % | grounded |
| Cómo donar | 3 | 387,9 | 2,8 | 1.535,0 | 79,7 % | grounded |
| Cómo contactar | 3 | 347,3 | 2,4 | 943,3 | 73,0 % | grounded |
| Proyectos de agua y filtración | 6 | 370,6 | 3,2 | 893,0 | 70,5 % | grounded |

- **La búsqueda en Chroma es prácticamente inmediata:** 2,4 a 36,7 ms. El valor de 36,7 ms corresponde a la primera consulta, que abre la base en disco. Siempre es menos del 1,4 % del tiempo total.
- **La generación es el cuello de botella:** fue la etapa más lenta en las 4 de 4 consultas (893 a 1.536 ms, entre 58 % y 80 % del total).
- La capa de recuperación agrega muy poca latencia. Un modelo con fine-tuning ahorraría como máximo la búsqueda (milisegundos) y la vectorización de la pregunta, pero perdería las citas y la actualización inmediata.

### 3.3 Tokens y costo

Costo estimado con precios de referencia de clase (USD 0,30 por millón de tokens de entrada y 2,50 por millón de salida; deben verificarse con la tarifa vigente de `gemini-3.5-flash-lite`):

| Consulta | k | input_tokens | output_tokens | Costo estimado (USD) |
|---|---|---|---|---|
| Proyectos | 3 | 512 | 65 | 0,000316 |
| Donar | 3 | 500 | 122 | 0,000455 |
| Contactar | 3 | 516 | 192 | 0,000635 |
| Proyectos | 6 | 827 | 65 | 0,000411 |

- **Costo promedio con k=3: ~USD 0,00047 por consulta**, es decir, alrededor de **USD 0,47 por cada 1.000 consultas**. No hay costo fijo de entrenamiento.
- **Impacto de k:** la misma pregunta pasa de 512 a 827 tokens de entrada al subir de k=3 a k=6 (+61,5 %), y su costo sube de 0,000316 a 0,000411 USD (+30 %). Sumado a la caída de precisión de la sección 3.1, esto confirma mantener k=3.
- El costo de embeddings de la pregunta no está incluido en esta estimación.
- **Fine-tuning y PEFT no se ejecutaron**, para no generar costos de entrenamiento. Su costo se evalúa de forma cualitativa: requieren horas de cómputo en Vertex AI en cada actualización de datos, más el trabajo de etiquetar y validar un dataset (Bloque 29).

---

## 4. Escenario de arquitectura híbrida (RAG + PEFT)

RAG resuelve **qué** se responde (los hechos con su fuente). PEFT puede ayudar a decidir **cómo** se procesa cada mensaje. En el Capstone final se justificaría combinar ambos así:

```
Mensaje del usuario
   │
   ▼
[1] Clasificador de intenciones con adapter PEFT (Bloque 29)
    salida fija: {"intencion", "prioridad", "idioma"}
   │
   ├── fuera_de_dominio ──► respuesta segura, sin gastar en RAG
   │
   └── donacion / proyectos / contacto / voluntariado
         │
         ▼
[2] Pipeline RAG factual (Bloques 24-28)
    recuperación k=3 en Chroma → Gemini con citas → grounded / insufficient_context
         │
         ▼
[3] Enrutamiento por prioridad: "alta" (donaciones, alianzas) se deriva
    a los enlaces oficiales y a supervisión humana (Bloque 23)
```

### Condiciones para activar el adapter PEFT

Se entrenaría el clasificador PEFT **solo si** se cumplen estas condiciones medibles:

1. **Hay un defecto de formato medido:** en una muestra de al menos 20 respuestas reales del clasificador hecho solo con prompt, al menos 3 no respetan el JSON `{"intencion", "prioridad", "idioma"}`.
2. **Hay un dataset suficiente:** del orden de 200 ejemplos reales revisados y balanceados, separados en entrenamiento y evaluación. Hoy hay 15 ejemplos validados en `data/dataset_tuning_waterislife.jsonl`, que sirven para ensayar el proceso, no para entrenar.
3. **El volumen lo justifica:** suficientes mensajes como para que filtrar `fuera_de_dominio` antes del RAG ahorre tokens y latencia de generación, que es la etapa más cara y lenta (sección 3.2).
4. **El adapter no guarda hechos:** el adapter solo clasifica. Las respuestas factuales siguen saliendo del RAG con citas.

### Qué no cambia en ningún escenario

- Los datos de la ONG (proyectos, cifras, campañas, enlaces) viven en el corpus y se actualizan reindexando.
- Toda respuesta factual debe ser `grounded` con citas verificables, o `insufficient_context`.

---

## Evidencia y archivos relacionados

| Evidencia | Archivo |
|---|---|
| Corpus autorizado | `data/waterislife_corpus/doc01..doc05.md` |
| Indexación y persistencia (Bloques 24-25) | `src/indexar_corpus.py` |
| Recuperación con citas (Bloque 26) | `src/recuperacion.py` |
| Precisión, recall y F1 (Bloque 27) | `src/evaluar_recuperacion.py`, `docs/resultados_evaluacion_recuperacion.json` |
| Latencia, tokens y costo (Bloque 28) | `src/registro_rag.py`, `registros_latencia_costo.jsonl` |
| Dataset del clasificador PEFT (Bloque 29) | `src/dataset_tuning.py`, `data/dataset_tuning_waterislife.jsonl` |
