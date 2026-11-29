"""Pruebas del Bloque 29: el dataset es válido, está balanceado y el validador atrapa errores."""

import json

import dataset_tuning as dt


def test_dataset_contiene_al_menos_12_ejemplos():
    assert len(dt.ejemplos_raw) >= 12


def test_validar_dataset_retorna_lista_vacia():
    assert dt.validar_dataset(dt.construir_dataset()) == []


def test_validador_detecta_ejemplo_corrupto():
    dataset = dt.construir_dataset()
    dataset[0]["output"] = '{"intencion": "donacion"'  # JSON mal formado
    dataset[1]["output"] = json.dumps({"intencion": "donacion", "prioridad": "alta"})
    errores = dt.validar_dataset(dataset)
    assert any("no es un JSON válido" in e for e in errores)
    assert any("falta la clave obligatoria 'idioma'" in e for e in errores)


def test_validador_detecta_duplicados_y_valores_no_permitidos():
    dataset = dt.construir_dataset()
    dataset.append(dict(dataset[0]))
    dataset[2]["output"] = json.dumps({"intencion": "compras", "prioridad": "alta", "idioma": "es"})
    errores = dt.validar_dataset(dataset)
    assert any("duplicado" in e for e in errores)
    assert any("valor no permitido en 'intencion'" in e for e in errores)


def test_balance_detecta_categoria_dominante():
    assert dt.chequear_balance(dt.construir_dataset(), mostrar=False) is True
    sesgado = dt.construir_dataset(dt.ejemplos_raw + [
        (f"Quiero donar {i}", {"intencion": "donacion", "prioridad": "alta", "idioma": "es"})
        for i in range(10)])
    assert dt.chequear_balance(sesgado, mostrar=False) is False


def test_demostraciones_no_llaman_a_la_api(capsys):
    assert len(dt.demostrar_deteccion_errores(dt.construir_dataset())) >= 4
    config = dt.demostrar_configuracion_tuning_sdk()
    assert config is None or config["tuning_mode"] == "TUNING_MODE_PEFT_ADAPTER"
