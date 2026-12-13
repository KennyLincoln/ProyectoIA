# ProyectoIA · Especialización en Desarrollo con IA Generativa

**Skillnest · Accenture Chile · CCHIA · 2026**
Kenny Bugueño Sotelo · [Portafolio](https://kennylincoln.github.io/) · [LinkedIn](https://www.linkedin.com/in/klbs/)

Repositorio con mis ejercicios clase a clase de la Especialización, desde el 08/10/2026.
Cada carpeta guarda el código y la evidencia de una etapa del programa: consumir un modelo de lenguaje, controlar sus respuestas, construir agentes y RAG, medir y proteger el sistema, y publicarlo como API en contenedores.

Los ejercicios usan **datos de práctica genéricos**. No contienen información de empresas ni de clientes.

---

## 🗺️ Recorrido del programa

El programa tiene **3 módulos** y avanza por **gates** (entregas evaluadas en vivo: clonar, instalar y ejecutar).

### 🤖 Módulo 1 · Habilitación técnica

| Unidad | Qué practiqué | Dónde está |
|---|---|---|
| U1.2 Setup técnico | Git, entorno virtual, variables de entorno y primera petición HTTP autenticada | `.env.example`, `.gitignore`, `docs/Evidencia_peticion_autenticada.png` |
| U1.3 Python para integración | Módulo que consume la API de Gemini, con funciones reutilizables, excepciones y validación | `src/consumir_gemini.py` |
| U1.4 Arquitectura y modelos | Diagrama de la miniaplicación y comparación de modelos por **costo y latencia** | `docs/diagrama_arquitectura.png`, `docs/decision-arquitectura.md`, `src/evaluacion_modelos.py` |
| U1.5 Prompt engineering | Prompt de sistema con **salida JSON** y banco de prompts validado | `src/prompts/`, `src/consistencia.py` |
| U1.6 Gate 1 | Miniaplicación funcional, verificada desde cero | Este README |

### 🧠 Módulo 2 · Construcción de componentes IA

| Unidad | Qué practiqué | Dónde está |
|---|---|---|
| U2.1 Consumo avanzado de APIs | Cliente modular con **reintentos, backoff, rate limits** y costo por operación, con pruebas unitarias | `src/cliente.py`, `docs/registro_rate_limit.md`, `tests/test_cliente.py` |
| U2.2 Pipeline de texto y NLP | Limpieza y tokenización, métricas sobre salidas propias y sus límites | `src/pipeline_texto.py`, `src/pipeline_limpieza.py`, `src/precision.py`, `docs/limites_metricas.md` |
| U2.3 LangChain y orquestación | Chain de tres pasos, **enrutamiento condicional** y manejo de errores por paso | `src/cadena_tres_pasos.py`, `src/enrutamiento.py`, `src/bifurcacion.py` |
| U2.4 Agentes | Agentes con **herramientas**, herramienta personalizada, **memoria** y traza de decisión | `src/agente_con_herramientas.py`, `src/agente_con_memoria.py`, `docs/trazas_agente.jsonl` |
| U2.5 RAG y bases vectoriales | Chunking, embeddings, **indexación en Chroma**, recuperación con fuente citada, **precisión y exhaustividad**, latencia y costo | `src/rag_indexer.py`, `src/recuperacion.py`, `src/evaluador_rag.py`, `registro_latencia_costo_rag.jsonl` |
| U2.6 Personalización de modelos | Laboratorio y decisión entre RAG, fine-tuning, PEFT y soft-prompting | `src/laboratorio_dataset.py`, `src/tuning_opciones.py`, `docs/decision_personalizacion.md` |
| U2.7 Observabilidad y seguridad | Logging estructurado, mitigación de **prompt injection**, matriz de riesgos y versionado de prompts | `src/logs_rag.py`, `src/prevencion_prompt_inyection.py`, `docs/matriz_riesgos.md`, `src/versionado_prompt_langgraph.py` |
| U2.8 Gate 2 | Servicio IA modular con RAG: indexar, recuperar y responder | `docs/checklist_gate2.MD` |

### 🚀 Módulo 3 · Integración profesional

| Tema | Qué practiqué | Dónde está |
|---|---|---|
| API | **FastAPI** con esquemas Pydantic, contratos y errores 404/422 estandarizados; cliente externo | `api/`, `APIs/` |
| Contenedores | **Docker** y **Docker Compose** para la API y su interfaz | `api/Dockerfile`, `api/compose.yml` |
| Pruebas | Pruebas de la API con **pytest** | `APIs/tests/` |

## 🛠️ Stack

`Python` · `Gemini API` · `LangChain` · `LangGraph` · `Chroma` · `RAG` · `FastAPI` · `Pydantic` · `Uvicorn` · `Docker` · `Docker Compose` · `pytest` · `Git`

---

## ▶️ Cómo ejecutarlo

Necesitas **Python 3**, **Git** y una **API key de Gemini**.

### Windows · PowerShell

```powershell
git clone https://github.com/KennyLincoln/ProyectoIA.git
cd ProyectoIA
py -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### macOS / Linux

```bash
git clone https://github.com/KennyLincoln/ProyectoIA.git
cd ProyectoIA
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Abre `.env` y escribe tu clave:

```dotenv
GEMINI_API_KEY=tu_clave_de_gemini
```

`.env` está excluido en `.gitignore`: la clave nunca se sube a GitHub.

### Ejemplos

```bash
python src/consistencia.py        # Valida las respuestas JSON del banco de prompts
python src/evaluacion_modelos.py  # Compara modelos por latencia y costo
python -m pytest -q               # Ejecuta las pruebas
```

La API de la Unidad 3 se ejecuta desde `api/` con `uvicorn main:app --reload` o con Docker Compose (`docker compose up`, con Docker Desktop abierto).

---

## 📊 Evidencia: elección de modelo
