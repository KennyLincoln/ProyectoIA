"""Bloques 24 y 25: indexa el corpus autorizado de WATERisLIFE y lo persiste en Chroma.

Desde el Gate 2 la indexación es incremental: si vectorstore/ ya tiene chunks, solo se
calculan embeddings para los chunks nuevos o modificados y se borran los que ya no existen.
Así no se reconstruye el índice en cada corrida ni se paga de nuevo por lo que no cambió.

Además de los 5 documentos base, se indexa cualquier .md, .txt o .pdf extra que pongas en
data/waterislife_corpus/ (por ejemplo, el corpus maestro de NotebookLM o los reportes anuales).

Uso (desde la carpeta raíz del proyecto, con el venv activo):
    python src/indexar_corpus.py               # actualización incremental (recomendado)
    python src/indexar_corpus.py --desde-cero  # borra vectorstore/ y reindexa todo
"""

# Parche SQLite: Chroma necesita sqlite3 >= 3.35. Si el sistema trae uno antiguo
# y está instalado pysqlite3-binary (solo Linux), se usa ese en su lugar.
try:
    __import__("pysqlite3")
    import sys

    sys.modules["sqlite3"] = sys.modules.pop("pysqlite3")
except ImportError:
    pass

import argparse
import hashlib
import json
import logging
import os
import re
import shutil
import stat
import time
from datetime import date
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from clients.reintentos import con_reintento
from logger import log_evento

logger = logging.getLogger("waterislife.indexador")

RAIZ = Path(__file__).resolve().parents[1]
CARPETA_CORPUS = RAIZ / "data" / "waterislife_corpus"
load_dotenv(RAIZ / ".env")
CARPETA_VECTORSTORE = RAIZ / os.getenv("VECTORSTORE_DIR", "vectorstore")
MODELO_EMBEDDINGS = os.getenv("EMBEDDING_MODEL", "models/gemini-embedding-001")
CHUNK_SIZE = 300
CHUNK_OVERLAP = 40
LARGO_MINIMO_CHUNK = 60  # un chunk más corto (por ejemplo, solo un título) no aporta evidencia

EXTENSIONES_EXTRA = (".md", ".txt", ".pdf")
# Metadatos opcionales de los documentos extra (título, url, idioma, categoría, fecha),
# útil para los PDF, a los que no se les puede agregar una línea "Fuente:".
ARCHIVO_METADATOS_EXTRA = "metadatos_extra.json"
PALABRAS_INGLES = {"the", "and", "of", "to", "in", "our", "with", "for", "water", "community"}
PALABRAS_ESPANOL = {"el", "la", "de", "que", "en", "los", "las", "con", "para", "agua"}
# Fecha en que se redactaron los 5 documentos base a partir de waterislife.org (Bloque 24).
FECHA_CAPTURA_BASE = "2026-11-29"

# Metadatos de cada documento autorizado: título, enlace oficial, idioma, categoría y fecha.
METADATOS: dict[str, dict[str, str]] = {
    "doc01_mision.md": {
        "titulo": "Misión, visión y modelo de intervención",
        "url": "https://waterislife.org/",
        "idioma": "es",
        "categoria": "mision",
        "fecha": FECHA_CAPTURA_BASE,
    },
    "doc02_proyectos_agua.md": {
        "titulo": "Proyectos de agua, filtración y saneamiento",
        "url": "https://waterislife.org/where-we-work/",
        "idioma": "es",
        "categoria": "proyectos",
        "fecha": FECHA_CAPTURA_BASE,
    },
    "doc03_donaciones.md": {
        "titulo": "Cómo donar y transparencia",
        "url": "https://waterislife.org/donate/",
        "idioma": "es",
        "categoria": "donaciones",
        "fecha": FECHA_CAPTURA_BASE,
    },
    "doc04_contacto_ong.md": {
        "titulo": "Contacto oficial y alianzas institucionales",
        "url": "https://waterislife.org/contact-us",
        "idioma": "es",
        "categoria": "contacto",
        "fecha": FECHA_CAPTURA_BASE,
    },
    "doc05_preguntas_frecuentes.md": {
        "titulo": "Preguntas frecuentes: voluntariado y uso de fondos",
        "url": "https://waterislife.org/financials/",
        "idioma": "es",
        "categoria": "preguntas_frecuentes",
        "fecha": FECHA_CAPTURA_BASE,
    },
}


def cargar_clave_api() -> str:
    """Lee GEMINI_API_KEY desde .env; lanza un error claro si falta."""
    clave = os.getenv("GEMINI_API_KEY", "").strip()
    if not clave or clave == "tu_llave_aqui":
        raise ValueError(
            "Falta GEMINI_API_KEY. Copia .env.example como .env y escribe tu clave real."
        )
    return clave


def limpiar_markdown(texto: str) -> str:
    """Quita la línea 'Fuente:' (ya va en los metadatos) y pega cada título a su párrafo.

    Así el splitter no deja títulos sueltos como chunks sin contenido.
    """
    lineas = [l for l in texto.splitlines() if not l.startswith("Fuente:")]
    limpio = "\n".join(lineas)
    limpio = re.sub(r"^(#{1,6} .+)\n\s*\n", r"\1\n", limpio, flags=re.MULTILINE)
    return re.sub(r"\n{3,}", "\n\n", limpio).strip()


def cargar_documentos(carpeta: Path = CARPETA_CORPUS) -> list[Document]:
    """Lee los 5 documentos base y luego los extra (.md, .txt, .pdf) de la carpeta del corpus.

    El orden importa: primero los 5 base, así sus ids (doc_0, doc_1, ...) no cambian cuando
    agregas documentos nuevos, y la evaluación del Bloque 27 sigue siendo válida.
    """
    documentos: list[Document] = []
    for nombre, meta in METADATOS.items():
        ruta = carpeta / nombre
        if not ruta.exists():
            raise FileNotFoundError(f"No se encontró el documento del corpus: {ruta}")
        documentos.append(Document(
            page_content=limpiar_markdown(ruta.read_text(encoding="utf-8")),
            metadata={"fuente": nombre, **meta},
        ))
    extra = cargar_metadatos_extra(carpeta)
    for ruta in sorted(Path(carpeta).rglob("*")):
        if ruta.suffix.lower() in EXTENSIONES_EXTRA and ruta.name not in METADATOS:
            documento = cargar_documento_extra(ruta, extra.get(ruta.name, {}))
            if documento is not None:
                documentos.append(documento)
    return documentos


def cargar_metadatos_extra(carpeta: Path = CARPETA_CORPUS) -> dict[str, dict]:
    """Lee metadatos_extra.json de la carpeta del corpus, si existe: {archivo: {titulo, url, ...}}."""
    ruta = Path(carpeta) / ARCHIVO_METADATOS_EXTRA
    if not ruta.exists():
        return {}
    return json.loads(ruta.read_text(encoding="utf-8"))


def detectar_idioma(texto: str) -> str:
    """Estimación simple: cuenta palabras frecuentes en inglés y en español."""
    palabras = re.findall(r"[a-záéíóúñ]+", texto[:5000].lower())
    ingles = sum(p in PALABRAS_INGLES for p in palabras)
    espanol = sum(p in PALABRAS_ESPANOL for p in palabras)
    return "en" if ingles > espanol else "es"


@lru_cache(maxsize=32)
def _texto_pdf(ruta: str, _modificado: float) -> str:
    """Extrae el texto de un PDF. Se guarda en memoria: leer un PDF grande tarda varios segundos."""
    from pypdf import PdfReader

    logging.getLogger("pypdf").setLevel(logging.ERROR)  # avisos de fuentes que no afectan el texto
    return "\n\n".join(pagina.extract_text() or "" for pagina in PdfReader(ruta).pages)


def cargar_documento_extra(ruta: Path, meta: dict | None = None) -> Document | None:
    """Lee un documento agregado por ti.

    La url sale de metadatos_extra.json o, en un .md/.txt, de una línea 'Fuente: https://...'.
    """
    if ruta.suffix.lower() == ".pdf":
        try:
            texto = _texto_pdf(str(ruta), ruta.stat().st_mtime)
        except ImportError:
            logger.warning("Se omite %s: instala pypdf para leer PDF (pip install pypdf).", ruta.name)
            return None
    else:
        texto = ruta.read_text(encoding="utf-8")
    if not texto.strip():
        logger.warning("Se omite %s: no tiene texto legible.", ruta.name)
        return None
    meta = meta or {}
    url = re.search(r"^Fuente:\s*(https?://\S+)", texto, flags=re.MULTILINE)
    titulo = re.search(r"^#\s+(.+)$", texto, flags=re.MULTILINE)
    return Document(
        page_content=limpiar_markdown(texto),
        metadata={
            "fuente": ruta.name,
            "titulo": meta.get("titulo") or (titulo.group(1).strip() if titulo
                                             else ruta.stem.replace("_", " ")),
            "url": meta.get("url") or (url.group(1) if url else ""),
            "idioma": meta.get("idioma") or detectar_idioma(texto),
            "categoria": meta.get("categoria") or ("reporte" if ruta.suffix.lower() == ".pdf"
                                                    else "complementario"),
            "fecha": meta.get("fecha") or date.fromtimestamp(ruta.stat().st_mtime).isoformat(),
        },
    )


def dividir_en_chunks(documentos: list[Document]) -> list[Document]:
    """Divide los textos en chunks de 300 caracteres con 40 de solapamiento.

    Descarta los trozos muy cortos (títulos o restos de frase) que no sirven como evidencia.
    """
    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    chunks = splitter.split_documents(documentos)
    return [c for c in chunks if len(c.page_content) >= LARGO_MINIMO_CHUNK]


def generar_ids(chunks: list[Document]) -> list[str]:
    """Genera un identificador único por chunk: doc_0, doc_1, ..."""
    return [f"doc_{i}" for i in range(len(chunks))]


def crear_embeddings(clave: str) -> Embeddings:
    """Crea el modelo de embeddings de Gemini."""
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    return GoogleGenerativeAIEmbeddings(model=MODELO_EMBEDDINGS, google_api_key=clave)


def _quitar_solo_lectura(funcion, ruta, _error) -> None:
    """Windows/OneDrive: si un archivo quedó de solo lectura, le quita esa marca y reintenta."""
    os.chmod(ruta, stat.S_IWRITE)
    funcion(ruta)


def _vaciar_coleccion(carpeta: Path) -> None:
    """Plan B: si la carpeta no se puede borrar, vacía la colección por dentro de Chroma."""
    Chroma(persist_directory=str(carpeta)).delete_collection()


def reiniciar_vectorstore(carpeta: Path = CARPETA_VECTORSTORE, intentos: int = 3,
                          espera: float = 1.0) -> bool:
    """Borra vectorstore/ antes de reindexar para no duplicar chunks.

    En Windows (sobre todo dentro de OneDrive) una carpeta puede quedar bloqueada un
    momento: se reintenta, y si sigue bloqueada se vacía la colección en vez de borrarla.
    """
    if not carpeta.exists():
        return False
    for intento in range(1, intentos + 1):
        try:
            shutil.rmtree(carpeta, onexc=_quitar_solo_lectura)
            return True
        except PermissionError as error:
            if intento < intentos:
                time.sleep(espera)
                continue
            logger.warning("No se pudo borrar %s (%s). Se vaciará la colección.", carpeta, error)
    try:
        _vaciar_coleccion(carpeta)
    except Exception as error:
        raise PermissionError(
            f"No se pudo limpiar '{carpeta.name}/'. Cierra otras terminales o programas de "
            "Python que la estén usando, pausa la sincronización de OneDrive y vuelve a intentar."
        ) from error
    return True


def indexar(chunks: list[Document], ids: list[str], embeddings: Embeddings,
            carpeta: Path = CARPETA_VECTORSTORE) -> Chroma:
    """Calcula los embeddings (con reintentos ante rate limit) y los guarda en disco."""
    return con_reintento(lambda: Chroma.from_documents(
        documents=chunks,
        embedding=embeddings,
        ids=ids,
        persist_directory=str(carpeta),
    ))


def huella_chunk(chunk: Document) -> str:
    """Hash corto del texto y la fuente de un chunk: si cambia, el chunk se vuelve a indexar."""
    base = f"{chunk.metadata.get('fuente', '')}|{chunk.page_content}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:16]


def actualizar_indice(chunks: list[Document], ids: list[str], embeddings: Embeddings,
                      carpeta: Path = CARPETA_VECTORSTORE,
                      pausa_entre_lotes: float = 65) -> dict:
    """Actualización incremental (Bloque 25): reutiliza el índice y solo toca lo que cambió.

    - id nuevo -> se agrega (se calcula su embedding).
    - id existente con otra huella -> se reemplaza.
    - id que ya no existe en el corpus -> se borra.
    - id con la misma huella -> no se toca (no gasta API).
    Se indexa en lotes de 50 con `pausa_entre_lotes` segundos entre lotes para no superar
    el límite de la capa gratuita de Gemini. Con embeddings simulados se usa 0 (no hay API).
    Devuelve el estado: indice_creado, indice_actualizado o indice_reutilizado.
    """
    store = Chroma(persist_directory=str(carpeta), embedding_function=embeddings)
    actuales = store.get(include=["metadatas"])
    previas = {i: (m or {}).get("huella") for i, m in zip(actuales["ids"], actuales["metadatas"])}

    por_agregar: list[Document] = []
    ids_por_agregar: list[str] = []
    cambiados: list[str] = []
    for chunk, id_chunk in zip(chunks, ids):
        huella = huella_chunk(chunk)
        if previas.get(id_chunk) == huella:
            continue
        if id_chunk in previas:
            cambiados.append(id_chunk)
        por_agregar.append(Document(page_content=chunk.page_content,
                                    metadata={**chunk.metadata, "huella": huella}))
        ids_por_agregar.append(id_chunk)
    vigentes = set(ids)
    eliminados = [i for i in previas if i not in vigentes]

    if cambiados or eliminados:
        store.delete(ids=cambiados + eliminados)
    if por_agregar:
        LOTE = 50
        for i in range(0, len(por_agregar), LOTE):
            docs_lote = por_agregar[i:i + LOTE]
            ids_lote = ids_por_agregar[i:i + LOTE]
            con_reintento(lambda: store.add_documents(docs_lote, ids=ids_lote))
            print(f"Lote {i // LOTE + 1} indexado ({i + len(docs_lote)}/{len(por_agregar)})")
            if i + LOTE < len(por_agregar) and pausa_entre_lotes > 0:
                time.sleep(pausa_entre_lotes)

    if not previas:
        estado = "indice_creado"
    elif por_agregar or eliminados:
        estado = "indice_actualizado"
    else:
        estado = "indice_reutilizado"
    return {
        "estado": estado,
        "agregados": len(por_agregar) - len(cambiados),
        "actualizados": len(cambiados),
        "eliminados": len(eliminados),
        "sin_cambios": len(chunks) - len(por_agregar),
        "total": store._collection.count(),
    }


def verificar_persistencia(embeddings: Embeddings, carpeta: Path = CARPETA_VECTORSTORE) -> int:
    """Se reconecta al índice guardado y cuenta los chunks, sin volver a indexar."""
    store = Chroma(persist_directory=str(carpeta), embedding_function=embeddings)
    total = store._collection.count()
    print(f"Verificación: {total} chunks persistidos en '{carpeta.name}/' (sin recalcular embeddings).")
    return total


def main() -> None:
    """Ingesta: cargar, dividir y actualizar el índice (incremental o desde cero) y verificar."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description="Indexa el corpus de WATERisLIFE en Chroma.")
    parser.add_argument("--desde-cero", action="store_true",
                        help="borra vectorstore/ y vuelve a calcular todos los embeddings")
    args = parser.parse_args()
    clave = cargar_clave_api()

    documentos = cargar_documentos()
    chunks = dividir_en_chunks(documentos)
    ids = generar_ids(chunks)
    print(f"Documentos cargados: {len(documentos)} | Chunks generados: {len(chunks)}")

    if args.desde_cero and reiniciar_vectorstore():
        print("Se eliminó la carpeta vectorstore/ anterior para reindexar desde cero.")

    embeddings = crear_embeddings(clave)
    inicio = time.perf_counter()
    resumen = actualizar_indice(chunks, ids, embeddings)
    latencia_ms = round((time.perf_counter() - inicio) * 1000, 1)
    log_evento("INFO", "indexacion_corpus", modelo_embeddings=MODELO_EMBEDDINGS,
               documentos=len(documentos), chunks=len(chunks), latencia_ms=latencia_ms, **resumen)
    print(f"Resultado: {resumen['estado']} | agregados {resumen['agregados']}, actualizados "
          f"{resumen['actualizados']}, eliminados {resumen['eliminados']}, sin cambios "
          f"{resumen['sin_cambios']}")

    verificar_persistencia(embeddings)
    print("\nSiguiente paso: python servicio_rag.py")

if __name__ == "__main__":
    main()
