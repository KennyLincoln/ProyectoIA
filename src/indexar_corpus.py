"""Bloque 24: indexa el corpus autorizado de WATERisLIFE y persiste sus embeddings en Chroma.

Uso (desde la carpeta raíz del proyecto, con el venv activo):
    python src/indexar_corpus.py
"""

# Parche SQLite: Chroma necesita sqlite3 >= 3.35. Si el sistema trae uno antiguo
# y está instalado pysqlite3-binary (solo Linux), se usa ese en su lugar.
try:
    __import__("pysqlite3")
    import sys

    sys.modules["sqlite3"] = sys.modules.pop("pysqlite3")
except ImportError:
    pass

import json
import logging
import os
import re
import shutil
import stat
import time
from pathlib import Path

from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from clients.reintentos import con_reintento

logger = logging.getLogger("waterislife.indexador")

RAIZ = Path(__file__).resolve().parents[1]
CARPETA_CORPUS = RAIZ / "data" / "waterislife_corpus"
load_dotenv(RAIZ / ".env")
CARPETA_VECTORSTORE = RAIZ / os.getenv("VECTORSTORE_DIR", "vectorstore")
MODELO_EMBEDDINGS = os.getenv("EMBEDDING_MODEL", "models/gemini-embedding-001")
CHUNK_SIZE = 300
CHUNK_OVERLAP = 40
LARGO_MINIMO_CHUNK = 60  # un chunk más corto (por ejemplo, solo un título) no aporta evidencia

# Metadatos de cada documento autorizado: título, enlace oficial e idioma.
METADATOS: dict[str, dict[str, str]] = {
    "doc01_mision.md": {
        "titulo": "Misión, visión y modelo de intervención",
        "url": "https://waterislife.org/",
        "idioma": "es",
    },
    "doc02_proyectos_agua.md": {
        "titulo": "Proyectos de agua, filtración y saneamiento",
        "url": "https://waterislife.org/where-we-work/",
        "idioma": "es",
    },
    "doc03_donaciones.md": {
        "titulo": "Cómo donar y transparencia",
        "url": "https://waterislife.org/donate/",
        "idioma": "es",
    },
    "doc04_contacto_ong.md": {
        "titulo": "Contacto oficial y alianzas institucionales",
        "url": "https://waterislife.org/contact-us",
        "idioma": "es",
    },
    "doc05_preguntas_frecuentes.md": {
        "titulo": "Preguntas frecuentes: voluntariado y uso de fondos",
        "url": "https://waterislife.org/financials/",
        "idioma": "es",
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
    """Lee los 5 archivos Markdown y les asigna fuente, título, url e idioma."""
    documentos: list[Document] = []
    for nombre, meta in METADATOS.items():
        ruta = carpeta / nombre
        if not ruta.exists():
            raise FileNotFoundError(f"No se encontró el documento del corpus: {ruta}")
        documentos.append(Document(
            page_content=limpiar_markdown(ruta.read_text(encoding="utf-8")),
            metadata={"fuente": nombre, **meta},
        ))
    return documentos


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


def verificar_persistencia(embeddings: Embeddings, carpeta: Path = CARPETA_VECTORSTORE) -> int:
    """Se reconecta al índice guardado y cuenta los chunks, sin volver a indexar."""
    store = Chroma(persist_directory=str(carpeta), embedding_function=embeddings)
    total = store._collection.count()
    print(f"Verificación: {total} chunks persistidos en '{carpeta.name}/' (sin recalcular embeddings).")
    return total


def imprimir_comandos_git() -> None:
    """Muestra los comandos para probar y guardar este bloque en Git."""
    print("\nComandos para probar y hacer commit:")
    print("  python src/indexar_corpus.py")
    print("  git add .gitignore data/ src/indexar_corpus.py requirements.txt")
    print('  git commit -m "feat(u24): indexa corpus de WATERisLIFE con embeddings y '
          'persistencia en Chroma DB"')


def main() -> None:
    """Ejecuta la ingesta completa: cargar, dividir, indexar y verificar."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    clave = cargar_clave_api()

    documentos = cargar_documentos()
    chunks = dividir_en_chunks(documentos)
    ids = generar_ids(chunks)
    print(f"Documentos cargados: {len(documentos)} | Chunks generados: {len(chunks)}")

    if reiniciar_vectorstore():
        print("Se eliminó la carpeta vectorstore/ anterior para reindexar desde cero.")

    embeddings = crear_embeddings(clave)
    inicio = time.perf_counter()
    indexar(chunks, ids, embeddings)
    latencia_ms = round((time.perf_counter() - inicio) * 1000, 1)
    logger.info(json.dumps({
        "evento": "indexacion_corpus",
        "modelo_embeddings": MODELO_EMBEDDINGS,
        "documentos": len(documentos),
        "chunks": len(chunks),
        "caracteres": sum(len(c.page_content) for c in chunks),
        "latencia_ms": latencia_ms,
    }, ensure_ascii=False))

    verificar_persistencia(embeddings)
    imprimir_comandos_git()


if __name__ == "__main__":
    main()
