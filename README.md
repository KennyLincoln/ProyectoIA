# Proyecto WIL — Especialización en Desarrollo con IA Generativa (Accenture)

WIL es una miniaplicación en Python orientada a WATERisLIFE, una ONG
que trabaja por el acceso a agua segura, saneamiento e higiene.

El objetivo es preparar un asistente que pueda orientar a personas
interesadas en donar, conocer el impacto de sus aportes y consultar
información de transparencia.

En esta primera etapa, el programa ejecuta preguntas de prueba desde
la terminal y utiliza la API de Gemini para obtener respuestas.
Una API permite que nuestro programa se comunique con un servicio externo.

## Qué hace el proyecto

El proyecto permite:

- Enviar preguntas a un modelo de inteligencia artificial.
- Recibir y procesar respuestas en formato JSON.
- Comprobar que las respuestas tengan la estructura esperada.
- Comparar modelos según su tiempo de respuesta y costo estimado.
- Mostrar mensajes cuando ocurre un error.

JSON es una forma de organizar información mediante nombres y valores.
Por ejemplo, una respuesta del asistente puede tener esta estructura:

```json
{
    "respuesta": "Puedes conocer las opciones para donar en el sitio de WATERisLIFE."
}
```

## Cómo empezar

Antes de comenzar, necesitas:

- **Python 3:** permite ejecutar el programa.
- **Git:** permite descargar el proyecto desde GitHub.
- **Visual Studio Code:** permite abrir y editar sus archivos.
- **Una API key de Gemini:** es la credencial que autoriza las consultas al servicio.
- **Conexión a internet:** necesaria para instalar dependencias y consultar la API.

En VS Code, abre **Terminal → Nueva terminal**.
Ejecuta los comandos correspondientes a tu sistema operativo, uno por uno.

### Para Windows — PowerShell

1. Descarga el proyecto y entra en su carpeta:

```powershell
git clone https://github.com/KennyLincoln/ProyectoIA.git
cd ProyectoIA
```

2. Crea y activa un entorno virtual:

```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1
```

El entorno virtual mantiene las librerías de este proyecto separadas
de las utilizadas por otros proyectos. Al activarlo, aparecerá
`(venv)` al inicio de la terminal.

3. Instala las dependencias y crea el archivo de configuración:

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### Para macOS / Linux / WSL

1. Descarga el proyecto y entra en su carpeta:

```bash
git clone https://github.com/KennyLincoln/ProyectoIA.git
cd ProyectoIA
```

2. Crea y activa un entorno virtual:

```bash
python3 -m venv venv
source venv/bin/activate
```

3. Instala las dependencias y crea el archivo de configuración:

```bash
python -m pip install -r requirements.txt
cp .env.example .env
```

### Configurar la API key

Abre el archivo `.env` en VS Code y escribe tu clave de Gemini:

```dotenv
GEMINI_API_KEY=tu_clave_de_gemini
```

Reemplaza `tu_clave_de_gemini` por tu credencial real y guarda el archivo.

La plantilla `.env.example` debe contener el mismo nombre de variable,
pero sin una clave real:

```dotenv
GEMINI_API_KEY=
```

El archivo `.env` es personal y debe permanecer excluido de GitHub
mediante `.gitignore`.

## Cómo ejecutar el proyecto

Mantén el entorno virtual activado y ejecuta los comandos desde la
carpeta principal del proyecto, donde está este README.

### Probar las preguntas de WATERisLIFE

```bash
python src/consistencia.py
```

El programa envía tres preguntas de prueba: una sobre donaciones,
otra sobre impacto y otra sobre transparencia. Cada pregunta se
prueba tres veces.

La terminal muestra cuántas respuestas cumplieron la validación.
El resultado obtenido en la prueba con `gemini-3.5-flash-lite` fue:

```text
Donaciones: 3/3 respuestas válidas
Impacto: 3/3 respuestas válidas
Transparencia: 3/3 respuestas válidas
```

Los resultados se guardan en:

`src/prompts/registro_resultados.json`

Si el programa termina con un error, revisa la salida de la terminal:
el archivo JSON podría conservar los resultados de una ejecución anterior.

### Comparar los modelos

```bash
python src/evaluacion_modelos.py
```

Este programa realiza cuatro solicitudes por modelo y muestra:

- La respuesta generada.
- La latencia: cuánto tarda en responder.
- El costo estimado de la solicitud.
- Los promedios de las solicitudes exitosas.

### Agente WATERisLIFE con límites de autonomía (Bloque 23)

El agente bilingüe responde preguntas sobre WATERisLIFE en español o en inglés.
Usa tres herramientas, y la única de riesgo alto (`procesar_donacion_o_contacto`)
se detiene a pedir la aprobación de un operador en la consola antes de registrar
cualquier dato. Las reglas están en
[limites_autonomia_agente.md](limites_autonomia_agente.md).

Ejecuta las tres preguntas de demostración:

```bash
python mi_agente.py
```

Para hacer una sola pregunta:

```bash
python mi_agente.py --pregunta "¿Cómo puedo donar?"
```

Qué deberías ver:

- Para cada pregunta, la herramienta usada y su riesgo, la respuesta y una línea de métricas
  (tokens, latencia y costo estimado).
- En la tercera pregunta, un recuadro **APROBACIÓN HUMANA REQUERIDA**. Escribe `s` y pulsa
  Enter para aprobar; cualquier otra respuesta la rechaza.
- Al final, `Trazas agregadas en trazas_agente.jsonl`. Cada turno agrega una línea JSON a
  ese archivo, sin borrar las anteriores, y con el nombre y el correo ocultos.

Para desactivar una herramienta sin tocar el código (plan de contingencia), escribe en `.env`:

```dotenv
HERRAMIENTAS_DESACTIVADAS=procesar_donacion_o_contacto
```

Pruebas del agente, que no usan la API ni gastan tokens:

```bash
python -m pytest tests/test_agente_waterislife.py -v
```

### Indexar el corpus de WATERisLIFE en Chroma (Bloque 24)

El corpus autorizado son 5 documentos Markdown en `data/waterislife_corpus/`, resumidos de waterislife.org (revisado el 29/11/2026). El script `src/indexar_corpus.py` los divide en chunks de 300 caracteres (solapamiento 40), calcula embeddings reales con `models/gemini-embedding-001` y los guarda en `vectorstore/`. Al reindexar borra `vectorstore/` para no duplicar chunks, y al final se reconecta al índice para contar los chunks sin volver a llamar a la API.

Windows PowerShell, desde la carpeta raíz y con el venv activo:

```powershell
python src/indexar_corpus.py                  # usa la API de Gemini
python -m pytest tests/test_indexar_corpus.py -v   # pruebas sin API
```

La carpeta `vectorstore/` se genera al ejecutar y está en `.gitignore`. `pysqlite3-binary` solo se instala en Linux; en Windows no hace falta.

### Preguntar al RAG con fuentes citadas (Bloque 26)

`src/recuperacion.py` se reconecta a `vectorstore/` sin re-indexar, busca los 3 fragmentos más parecidos y pide a Gemini una respuesta que cite cada fuente entre corchetes, por ejemplo `[doc03_donaciones.md]`. Devuelve un diccionario con `pregunta`, `respuesta`, `fuentes` (fuente, título y url) y `estado`. Si no hay evidencia, si Gemini no cita o si cita una fuente que no se recuperó, el estado es `insufficient_context` y la respuesta es: "No tengo información suficiente en las fuentes autorizadas de WATERisLIFE para responder a esta consulta."

Windows PowerShell, con el venv activo y después de haber ejecutado `python src/indexar_corpus.py`:

```powershell
python -m pytest tests/test_recuperacion.py -v                 # pruebas sin API
python src/recuperacion.py                                     # 2 preguntas de ejemplo (usa API)
python src/recuperacion.py "¿Cómo puedo donar a WATERisLIFE?"  # tu propia pregunta
```

### Evaluar la recuperación: Precisión@k, Recall@k y F1 (Bloque 27)

`data/evaluacion_recuperacion_waterislife.json` tiene 11 preguntas propias de WATERisLIFE. Para cada una indica los IDs de chunk correctos (`doc_0`, `doc_1`...) asignados en el Bloque 24, junto con una frase que ese chunk debe contener; una prueba comprueba que los IDs sigan calzando si se cambia el corpus. Una pregunta no tiene respuesta en el corpus: su recall es `None` y se excluye de los promedios.

`src/evaluar_recuperacion.py` consulta `vectorstore/` una sola vez por pregunta con k=5 y calcula las métricas para k=1, 3 y 5 recortando la lista, para no gastar cuota de más. Imprime una tabla con el trade-off de k y guarda el detalle en `docs/resultados_evaluacion_recuperacion.json`.

Windows PowerShell, con el venv activo y después de `python src/indexar_corpus.py`:

```powershell
python -m pytest tests/test_evaluar_recuperacion.py -v   # pruebas (una usa la API si hay vectorstore/ y clave)
python src/evaluar_recuperacion.py                       # tabla k=1, 3, 5 (usa la API de embeddings)
```

Si cambias los documentos del corpus, vuelve a indexar y revisa los IDs del JSON.

### Registrar latencia, tokens y costo del RAG (Bloque 28)

`src/registro_rag.py` mide con `time.perf_counter()` las 3 etapas de cada consulta por separado: `embed_query` (la pregunta se convierte en vector con la API), `busqueda_vectorial` (búsqueda local en Chroma con ese vector) y `generacion` (Gemini redacta la respuesta). Lee los tokens reales de `usage_metadata`, estima el costo y agrega cada consulta como una línea JSON a `registros_latencia_costo.jsonl` (modo append).

Windows PowerShell, con el venv activo y después de `python src/indexar_corpus.py`:

```powershell
python -m pytest tests/test_registro_rag.py -v   # pruebas sin API
python src/registro_rag.py                       # 4 consultas reales: 3 con k=3 y una con k=6
```

El costo usa precios de referencia de clase (USD 0,30 entrada y 2,50 salida por millón de tokens); verifícalos con la tarifa vigente de Gemini. El registro guarda el texto de la pregunta: usa solo preguntas de prueba sin datos personales.

### Dataset para personalización con PEFT (Bloque 29)

Los hechos de WATERisLIFE se resuelven con RAG (Bloques 24-28), porque cambian y deben venir del corpus. La personalización (PEFT con adapters) se reserva para un problema de comportamiento: que un clasificador de mensajes responda siempre el mismo JSON `{"intencion", "prioridad", "idioma"}`. Fine-tuning completo es más caro y lento de iterar, y soft-prompting no está disponible en la API gestionada de Gemini.

`src/dataset_tuning.py` tiene 15 ejemplos etiquetados (3 por intención: `donacion`, `proyectos`, `contacto`, `voluntariado`, `fuera_de_dominio`). Valida la estructura, revisa el balance, rompe una copia a propósito para mostrar que el validador detecta los errores, muestra la configuración PEFT de `google.genai` **sin enviar ningún entrenamiento** y exporta `data/dataset_tuning_waterislife.jsonl`.

Windows PowerShell, con el venv activo (no usa la API):

```powershell
python -m pytest tests/test_dataset_tuning.py -v
python src/dataset_tuning.py
```

### Decisión de personalización: RAG vs fine-tuning vs PEFT (Bloque 30)

`decision_personalizacion_modelo.md` (en la raíz) compara RAG, fine-tuning completo, PEFT y soft-prompting, y justifica con las métricas reales de los Bloques 27 y 28 por qué la capa factual de WATERisLIFE usa RAG con k=3. También describe cuándo se sumaría un adapter PEFT para clasificar intenciones. Para comprobar su estructura:

```powershell
python -m pytest tests/test_decision_personalizacion.py -v
```

## Estructura de carpetas y archivos

| Archivo o carpeta | Para qué sirve |
|---|---|
| `src/consumir_gemini.py` | Prepara solicitudes, consulta la API y procesa sus respuestas. |
| `src/consistencia.py` | Comprueba las respuestas del banco de prompts. |
| `src/evaluacion_modelos.py` | Compara el tiempo de respuesta y costo de los modelos. |
| `src/prompts/` | Contiene las instrucciones para la IA y los resultados de las pruebas. |
| `mi_agente.py` | Punto de entrada del agente WATERisLIFE (Bloque 23). |
| `src/agents/` | Agente, herramientas, aprobación humana, trazas y métricas. |
| `src/config/ajustes.py` | Lee y valida la configuración del `.env`. |
| `src/clients/reintentos.py` | Reintentos con espera exponencial ante errores pasajeros de la API. |
| `limites_autonomia_agente.md` | Riesgo de cada herramienta, aprobación humana, revisión de trazas y contingencia. |
| `trazas_agente.jsonl` | Bitácora de auditoría del agente: una línea JSON por turno. |
| `docs/` | Contiene el diagrama de arquitectura y las decisiones técnicas. |
| `tests/` | Carpeta reservada para pruebas del proyecto. |
| `requirements.txt` | Lista las librerías que necesita el programa. |
| `.env.example` | Muestra qué variables de configuración se necesitan, sin claves reales. |
| `.gitignore` | Indica qué archivos y carpetas no deben subirse a GitHub. |

El módulo de consumo de API separa tres funciones principales:

- `armar_peticion`: prepara la solicitud.
- `enviar_peticion`: envía la solicitud a Gemini.
- `extraer_texto`: obtiene el texto generado por el modelo.

La función `parsear_respuestas_json` permite procesar y validar
la estructura de la respuesta.

[Ver diagrama de arquitectura](docs/diagrama_arquitectura.png)

## Actualización de la elección de modelo para el Gate 1

El documento [decision-arquitectura.md](docs/decision-arquitectura.md)
se conserva como evidencia de la actividad Core entregada.

Este README registra una comparación posterior y la elección actualizada
del modelo para el banco de prompts de WIL.

### Comparación realizada

Se realizaron cuatro solicitudes por modelo, usando la misma pregunta
y la misma instrucción de sistema.

La pregunta utilizada fue: `¿Cual es la latencia`.

| Criterio | gemini-3.6-flash | gemini-3.5-flash-lite |
|---|---|---|
| Entrada: USD por millón de tokens de texto | 0.75 | 0.30 |
| Salida: USD por millón de tokens, incluyendo razonamiento | 3.75 | 2.50 |
| Latencia promedio informada por el programa | 8.37 segundos | 2.38 segundos |
| Costo promedio estimado por solicitud | USD 0.001506 | USD 0.000102 |
| Solicitudes exitosas | 4 de 4 | 4 de 4 |
| Calidad observada | Respuestas claras y relacionadas con la pregunta | Respuestas claras y relacionadas con la pregunta |

**Fuente de las tarifas:**

[Google — Gemini Developer API pricing](https://ai.google.dev/gemini-api/docs/pricing)

Los costos son estimaciones calculadas con las tarifas de
**Standard, Paid Tier**. No representan necesariamente cargos
realizados en la cuenta utilizada.

### Modelo seleccionado

Elegí **gemini-3.5-flash-lite** porque, en esta prueba,
respondió más rápido y presentó un menor costo estimado.

Ambos modelos completaron las cuatro solicitudes. Además, Lite
obtuvo nueve respuestas válidas de nueve intentos en la prueba
independiente del banco de prompts de WATERisLIFE.

### Limitaciones

La comparación incluyó solamente cuatro solicitudes por modelo y una
pregunta general sobre latencia. Por lo tanto, sus resultados no
garantizan el mismo rendimiento en todas las situaciones.

La prueba del banco de prompts comprueba la estructura JSON de las
respuestas; no demuestra por sí sola que toda la información generada
sea correcta.

## Reglas que se mantienen durante todo el programa

- Ninguna contraseña, API key o token real debe subirse a GitHub.
- `.env` y el entorno virtual deben estar excluidos mediante `.gitignore`.
- `.env.example` se comparte sin credenciales reales.
- Cada proyecto utiliza su propio entorno virtual.
- Las librerías necesarias deben registrarse en `requirements.txt`.
- Los cambios del proyecto deben quedar registrados en Git.

## Registro del ensayo de instalación limpia

### Registro del 24/10/2026

- **Encontrado:** el repositorio se clonó satisfactoriamente.

### Comprobaciones realizadas durante la preparación

En el entorno de trabajo se comprobó lo siguiente:

- La librería `python-dotenv` se importa correctamente.
- El programa encuentra la variable `GEMINI_API_KEY`.
- Los tres prompts de WATERisLIFE obtuvieron 3/3 respuestas válidas cada uno.
- La comparación actualizada completó cuatro solicitudes por cada modelo.

Estas comprobaciones corresponden al entorno de trabajo.
Para completar el ensayo de instalación limpia, falta verificar y
registrar la instalación y ejecución en una copia nueva del repositorio,
siguiendo únicamente las instrucciones de este README.

**Estado del ensayo completo: pendiente de verificación documentada.**