"""Gate 2: revisa el entorno antes de la corrida final de servicio_rag.py.

Muestra la versión de cada paquete, si GEMINI_API_KEY está definida (sin imprimirla nunca)
y si el índice persistido existe y tiene chunks. Termina con código 1 si falta algo.

Uso (desde la carpeta raíz del proyecto, con el venv activo):
    python verificar_entorno.py
"""

import os
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
PAQUETES = ["langchain-core", "langchain-chroma", "chromadb", "langgraph", "langchain-google-genai",
            "langchain-text-splitters", "pydantic", "python-dotenv"]
OPCIONALES = ["pypdf"]  # solo si agregas reportes en PDF al corpus
VARIABLES = ["GEMINI_API_KEY"]


def main() -> int:
    """Imprime el diagnóstico y devuelve 0 si todo está listo, 1 si falta algo."""
    try:
        from dotenv import load_dotenv
        load_dotenv(RAIZ / ".env")
    except ImportError:
        pass
    indice_dir = RAIZ / os.getenv("VECTORSTORE_DIR", "vectorstore")

    problemas: list[str] = []
    print("Python:", sys.version.split()[0])
    if sys.version_info < (3, 12):
        # numpy 2.5.4 (requirements.txt) exige Python 3.12 o superior.
        problemas.append("usar Python 3.12 o superior")

    for paquete in PAQUETES:
        try:
            print(f"{paquete}: {version(paquete)}")
        except PackageNotFoundError:
            print(f"{paquete}: NO instalado")
            problemas.append(f"instalar {paquete}")
    for paquete in OPCIONALES:
        try:
            print(f"{paquete} (opcional): {version(paquete)}")
        except PackageNotFoundError:
            print(f"{paquete} (opcional): no instalado, los PDF del corpus se omitirán")

    for nombre in VARIABLES:
        valor = os.getenv(nombre, "").strip()
        estado = "definida" if valor and valor != "tu_llave_aqui" else "FALTA"
        print(f"{nombre}: {estado}")  # nunca se imprime el valor
        if estado == "FALTA":
            problemas.append(f"definir {nombre} en el archivo .env")

    if indice_dir.is_dir() and any(indice_dir.iterdir()):
        print(f"indice en {indice_dir.name}/: ok")
    else:
        print(f"indice en {indice_dir.name}/: NO existe o está vacío")
        problemas.append("indexar el corpus con: python src/indexar_corpus.py")

    print()
    if problemas:
        print("Pendiente: " + "; ".join(problemas))
        return 1
    print("Entorno listo para la corrida final")
    return 0


if __name__ == "__main__":
    sys.exit(main())
