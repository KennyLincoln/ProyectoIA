"""Pruebas sin conexión del agente WATERisLIFE (Bloque 23): no gastan tokens ni usan la API."""

import json

import pytest
from langchain_core.exceptions import ModelAuthenticationError, ModelRateLimitError
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from src.agents import aprobacion, herramientas_waterislife as h
from src.agents.agente_waterislife import construir_ejecutor, ejecutar_turno
from src.agents.trazas import enmascarar, registrar_traza
from src.clients.reintentos import con_reintento

DATOS = {"tipo": "donacion", "nombre": "Ana Pérez", "correo": "ana@example.com", "monto_usd": 500}


@pytest.fixture(autouse=True)
def limpiar_estado():
    """Cada prueba empieza sin solicitudes ni aprobaciones previas."""
    h.solicitudes_registradas.clear()
    aprobacion.registro_aprobaciones.clear()


# --- esperar_aprobacion -------------------------------------------------------

@pytest.mark.parametrize("respuesta, esperado", [("s", True), ("SI", True), ("n", False), ("", False), ("ok", False)])
def test_esperar_aprobacion_solo_acepta_si(respuesta, esperado):
    assert aprobacion.esperar_aprobacion("acción", lector=lambda _: respuesta, es_interactivo=True) is esperado


def test_esperar_aprobacion_rechaza_sin_consola():
    def no_deberia_preguntar(_):
        raise AssertionError("No debe pedir input sin consola")
    assert aprobacion.esperar_aprobacion("acción", lector=no_deberia_preguntar, es_interactivo=False) is False


def test_esperar_aprobacion_rechaza_si_se_cierra_la_entrada():
    def cerrar(_):
        raise EOFError
    assert aprobacion.esperar_aprobacion("acción", lector=cerrar, es_interactivo=True) is False


# --- herramientas -------------------------------------------------------------

def test_procesar_no_registra_si_el_operador_rechaza(monkeypatch):
    monkeypatch.setattr(h, "esperar_aprobacion", lambda accion: False)
    salida = h.procesar_donacion_o_contacto.invoke(DATOS)
    assert salida.startswith("NO_APROBADO")
    assert h.solicitudes_registradas == []
    assert aprobacion.registro_aprobaciones[0]["aprobado"] is False


def test_procesar_registra_una_sola_vez_si_se_aprueba(monkeypatch):
    llamadas = []
    monkeypatch.setattr(h, "esperar_aprobacion", lambda accion: llamadas.append(accion) or True)
    assert h.procesar_donacion_o_contacto.invoke(DATOS).startswith("REGISTRADO")
    assert h.procesar_donacion_o_contacto.invoke(DATOS).startswith("DUPLICADO")
    assert len(llamadas) == 1 and len(h.solicitudes_registradas) == 1


def test_procesar_rechaza_correo_invalido_sin_pedir_aprobacion(monkeypatch):
    monkeypatch.setattr(h, "esperar_aprobacion", lambda accion: pytest.fail("no debe pedir aprobación"))
    salida = h.procesar_donacion_o_contacto.invoke({**DATOS, "correo": "no-es-correo"})
    assert "correo" in salida  # el error de validación vuelve como texto al agente


def test_enlaces_solo_entrega_urls_de_la_lista_blanca():
    salida = json.loads(h.entregar_enlaces_oficiales.invoke({"categoria": "donar"}))
    assert salida["url"] == "https://waterislife.org/donate/"
    assert "categoria" in h.entregar_enlaces_oficiales.invoke({"categoria": "hackear"})


def test_busqueda_bilingue_y_sin_contexto():
    assert "Kenia" in h.buscar_conocimiento_waterislife.invoke({"consulta": "Where does it work? countries"})
    assert h.buscar_conocimiento_waterislife.invoke({"consulta": "receta de pizza"}).startswith("SIN_CONTEXTO")


def test_desactivar_herramienta_por_configuracion():
    nombres = [t.name for t in h.obtener_herramientas(["procesar_donacion_o_contacto"])]
    assert "procesar_donacion_o_contacto" not in nombres and len(nombres) == 2
    with pytest.raises(ValueError):
        h.obtener_herramientas(["no_existe"])


# --- reintentos y trazas ------------------------------------------------------

def test_reintenta_ante_rate_limit_y_luego_responde():
    intentos = []

    def llamada():
        intentos.append(1)
        if len(intentos) < 3:
            raise ModelRateLimitError("429")
        return "ok"
    assert con_reintento(llamada, dormir=lambda s: None) == "ok"
    assert len(intentos) == 3


def test_no_reintenta_ante_clave_invalida():
    intentos = []

    def llamada():
        intentos.append(1)
        raise ModelAuthenticationError("401")
    with pytest.raises(ModelAuthenticationError):
        con_reintento(llamada, dormir=lambda s: None)
    assert len(intentos) == 1


def test_traza_es_acumulativa_y_oculta_datos(tmp_path):
    ruta = tmp_path / "trazas.jsonl"
    registrar_traza("s1", "hola", [], "respuesta 1", ruta=str(ruta))
    registrar_traza("s1", "chao", [], "respuesta 2", ruta=str(ruta))
    lineas = [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines()]
    assert [l["prompt_usuario"] for l in lineas] == ["hola", "chao"]
    assert enmascarar("correo", "ana@example.com") == "a***@example.com"
    assert enmascarar("monto_usd", 500) == 500


# --- ciclo completo del agente con un modelo falso ----------------------------

def modelo_falso(respuestas: list[AIMessage]) -> RunnableLambda:
    """Simula a Gemini: devuelve las respuestas preparadas en orden."""
    cola = list(respuestas)
    return RunnableLambda(lambda mensajes: cola.pop(0))


def test_agente_pide_aprobacion_y_deja_traza_sin_datos_personales(monkeypatch, tmp_path):
    monkeypatch.setattr(h, "esperar_aprobacion", lambda accion: False)
    llm = modelo_falso([
        AIMessage(content="", tool_calls=[{"name": "procesar_donacion_o_contacto", "args": DATOS, "id": "c1"}]),
        AIMessage(content="El operador no aprobó el registro."),
    ])
    ejecutor = construir_ejecutor(llm, h.TODAS_LAS_HERRAMIENTAS)
    ruta = tmp_path / "trazas.jsonl"

    resultado = ejecutar_turno(ejecutor, "Quiero donar", "test", "gemini-3.5-flash-lite", str(ruta))

    assert resultado.estado == "ok"
    assert resultado.herramientas_usadas[0]["nivel_riesgo"] == "alto"
    assert resultado.aprobaciones[0]["aprobado"] is False
    texto_traza = ruta.read_text(encoding="utf-8")
    assert "ana@example.com" not in texto_traza and "Ana Pérez" not in texto_traza
    assert h.solicitudes_registradas == []


def test_agente_registra_traza_de_error_si_el_modelo_falla(tmp_path):
    def fallar(mensajes):
        raise ModelAuthenticationError("401 clave inválida")
    ejecutor = construir_ejecutor(RunnableLambda(fallar), h.TODAS_LAS_HERRAMIENTAS)
    ruta = tmp_path / "trazas.jsonl"
    resultado = ejecutar_turno(ejecutor, "hola", "test", "gemini-3.5-flash-lite", str(ruta))
    assert resultado.estado == "error"
    assert json.loads(ruta.read_text(encoding="utf-8"))["estado"] == "error"
