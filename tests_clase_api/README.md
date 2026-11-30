# Pruebas de clase que no corren con `pytest -v`

Estas pruebas vienen de las clases y ayudantías. Se movieron aquí, sin borrarlas, para que `python -m pytest -v` (que solo revisa la carpeta `tests/`) termine en verde:

- `test_cadena_tres_pasos.py`, `test_enrutamiento.py`, `test_orquestacion.py` y `test_pipeline.py`: llaman a la API de Gemini apenas se importan, así que gastan cuota y fallan sin clave o sin conexión.
- `test_rag_gobernanza.py`: es de la ayudantía de Sebastián (ejemplo de la tienda). Prueba funciones de su versión de `indexar_corpus.py` y `registro_rag.py`, que en este proyecto se reemplazaron por las de WATERisLIFE. Sus archivos (`src/matriz_riesgos.py`, `src/decision.py`, `docs/matriz_riesgos.md`, etc.) siguen en el repositorio.

Para correr una a mano, con tu clave en `.env`:

```powershell
python -m pytest tests_clase_api/test_pipeline.py -v
```
