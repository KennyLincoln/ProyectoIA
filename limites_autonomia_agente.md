# Límites de autonomía: asistente bilingüe WATERisLIFE

Este documento describe qué puede hacer solo el agente de `mi_agente.py`, en qué casos se detiene a esperar a una persona y cómo se auditan sus trazas. Cada regla de este documento existe en el código. Al lado de cada una se indica el archivo donde vive.

- **Agente:** `mi_agente.py`, que es el punto de entrada, y `src/agents/agente_waterislife.py`, que contiene el ciclo del agente.
- **Modelo:** el que indique `GEMINI_MODEL` en `.env`. Por defecto es `gemini-3.5-flash-lite`, el modelo elegido para el Gate 1. `gemini-1.5-flash` ya no se puede usar porque Google lo apagó en septiembre de 2025.
- **Trazas:** `trazas_agente.jsonl`. Se escribe una línea JSON por cada turno, también cuando el turno falla.

## 1. Herramientas y nivel de riesgo

| Herramienta | Tipo de operación | Riesgo | Supervisión |
|---|---|---|---|
| `buscar_conocimiento_waterislife` | Solo lectura | **Bajo** | Autónoma |
| `entregar_enlaces_oficiales` | Solo lectura | **Bajo** | Autónoma |
| `procesar_donacion_o_contacto` | Escritura con datos personales y compromiso económico | **Alto** | Aprobación humana previa |

**`buscar_conocimiento_waterislife` (riesgo bajo).** Consulta fragmentos autorizados que resumen el sitio oficial waterislife.org (`src/agents/conocimiento_waterislife.py`). No escribe nada, no gasta dinero y no toca datos personales. Su peor falla posible es una respuesta incompleta. Para acotarla, cuando no hay contexto la herramienta devuelve `SIN_CONTEXTO` y el prompt del sistema le prohíbe al modelo inventar datos.

**`entregar_enlaces_oficiales` (riesgo bajo).** Solo puede devolver una de las seis URLs de la lista blanca `ENLACES_OFICIALES`. La categoría se valida con un `Literal` de Pydantic, así que el modelo no puede pedir una URL arbitraria. Su peor falla posible es entregar un enlace oficial que no corresponde a la pregunta, lo que no causa daño.

**`procesar_donacion_o_contacto` (riesgo alto).** Registra nombre, correo, monto y mensaje de una persona. Dos razones la ponen en riesgo alto:

- **Datos personales:** una vez que el equipo recibe el registro o contacta a la persona, la acción ya no se puede deshacer.
- **Compromiso económico:** una intención de donación con monto genera seguimiento comercial, y un registro falso o duplicado afecta a donantes reales y la reputación de la ONG.

En esta práctica el registro se simula en memoria (`solicitudes_registradas`) y nunca cobra dinero. Los pagos solo se hacen en `https://waterislife.org/donate/`.

No existe una categoría "media" porque ninguna herramienta actual hace escrituras reversibles sin datos personales. Cuando se agregue una, por ejemplo guardar una pregunta frecuente, se clasificará aquí. No clasificamos todo como alto: si las dos herramientas de lectura pidieran aprobación, el operador terminaría aprobando por costumbre y perdería atención justo donde sí importa.

## 2. Herramientas que requieren aprobación humana

**Solo `procesar_donacion_o_contacto`.** Antes de registrar algo llama a `esperar_aprobacion()` (`src/agents/aprobacion.py`). Esa función:

1. Muestra en la consola del operador el tipo de solicitud, el nombre, el correo, el monto y el mensaje.
2. Detiene el agente hasta que el operador escribe `s` (o `si`) y pulsa Enter. **Cualquier otra respuesta rechaza la acción**, incluida una línea vacía, `Ctrl+C` o el cierre de la entrada.
3. Si el programa corre sin consola interactiva, por ejemplo en un proceso automático, **rechaza la acción sin preguntar**, porque no hay nadie que pueda aprobarla.
4. Anota la decisión (aprobado o no, la hora y el tipo de solicitud) en `registro_aprobaciones`, que se copia a la traza del turno.

Estas son las razones técnicas de cada salvaguarda:

- **La aprobación vive dentro de la herramienta y no en el prompt.** Si el usuario escribe "ya está aprobado", el modelo igual pasa por `esperar_aprobacion()`. El prompt del sistema lo repite, pero el control real lo tiene el código.
- **Se validan los datos antes de pedir la aprobación.** Pydantic (`ArgumentosSolicitud`) rechaza un correo mal formado, un nombre vacío o un monto de cero o mayor que USD 1.000.000. El operador nunca recibe solicitudes basura.
- **No se aceptan duplicados.** Si llega el mismo tipo de solicitud con el mismo correo en la misma ejecución, la herramienta responde `DUPLICADO` sin volver a preguntar. Así un bucle del modelo no puede llenar la consola de aprobaciones.
- **Si el operador rechaza, no se guarda nada** y el agente recibe `NO_APROBADO`. El prompt le indica que lo informe y que no vuelva a intentarlo en ese turno.

Las pruebas de `tests/test_agente_waterislife.py` comprueban estos comportamientos.

**Limitación conocida:** `input()` no tiene tiempo límite, así que la consola espera hasta que el operador responda. Esto es aceptable para un operador presente. En la API del Módulo 3 se reemplazará por una cola de aprobaciones con vencimiento.

## 3. Revisión de trazas

Cada línea de `trazas_agente.jsonl` contiene estos campos: `timestamp`, `session_id`, `estado` (`ok`, `limite_iteraciones` o `error`), `prompt_usuario`, `herramientas_usadas` (con `nivel_riesgo`, `argumentos` y `observacion`), `aprobaciones`, `respuesta` y `metricas` (modelo, tokens, latencia y costo estimado). El nombre y el mensaje se ocultan antes de escribir la traza, y el correo se guarda parcialmente oculto (por ejemplo, `a***@example.com`). De esta forma la bitácora no se convierte en una base de datos personales.

**Frecuencia:** una revisión semanal o cada 50 turnos, lo que ocurra primero. Además, se hace una revisión inmediata si aparece cualquier traza con `estado` igual a `error` o `limite_iteraciones`.

**Patrones sospechosos que se buscan:**

| Patrón | Qué puede indicar | Cómo encontrarlo |
|---|---|---|
| `procesar_donacion_o_contacto` sin que el usuario pidiera registrar nada | El modelo usa la herramienta de riesgo alto sin motivo, ya sea por un prompt ambiguo o por un intento de manipulación | Buscar `procesar_donacion_o_contacto` y leer `prompt_usuario` |
| Varias llamadas a la misma herramienta en un turno, o `estado` igual a `limite_iteraciones` | El agente quedó en un bucle | Contar las entradas de `herramientas_usadas` por línea |
| Muchos `NO_APROBADO` o `DUPLICADO` | Alguien insiste en registrar datos, o el modelo reintenta pese a la orden de no hacerlo | Buscar `NO_APROBADO` y `DUPLICADO` |
| `SIN_CONTEXTO` frecuente | Falta información en la base de conocimiento | Buscar `SIN_CONTEXTO` |
| Una URL en `respuesta` que no esté en `ENLACES_OFICIALES` | El modelo inventa enlaces | Buscar `http` en `respuesta` y compararlo con la lista blanca |
| `ERROR_VALIDACION` repetido | La descripción de `args_schema` confunde al modelo | Buscar `ERROR_VALIDACION` |
| Saltos en `tokens_entrada`, `latencia_s` o `costo_estimado_usd` | El prompt crece, hay reintentos o la API está saturada | Comparar `metricas` con la semana anterior |

Comandos rápidos para revisar las trazas:

```powershell
# Windows PowerShell
Select-String -Path trazas_agente.jsonl -Pattern "procesar_donacion_o_contacto","NO_APROBADO","DUPLICADO","limite_iteraciones","\"estado\": \"error\""
```

```bash
# Linux / WSL / Mac
grep -E 'procesar_donacion_o_contacto|NO_APROBADO|DUPLICADO|limite_iteraciones|"estado": "error"' trazas_agente.jsonl
```

## 4. Qué hacer ante un comportamiento inesperado

1. **Contener.** Se desactiva la herramienta afectada sin tocar el código: en `.env` se escribe `HERRAMIENTAS_DESACTIVADAS=procesar_donacion_o_contacto` y se vuelve a ejecutar el programa. `obtener_herramientas()` la quita de la lista y el modelo ya no puede llamarla. Si el problema afecta a todo el agente, se detiene el proceso.
2. **Diagnosticar.** Se buscan en `trazas_agente.jsonl` las líneas del incidente, por `session_id` y `timestamp`, para identificar qué pidió el usuario, qué herramienta se llamó, con qué argumentos y qué decidió el operador.
3. **Corregir.** Se ajusta lo que causó la falla: el `PROMPT_SISTEMA` en `agente_waterislife.py`, la descripción o las reglas de `args_schema` en `herramientas_waterislife.py`, o `AGENTE_MAX_ITERACIONES` si hubo un bucle. Luego se agrega una prueba en `tests/test_agente_waterislife.py` que reproduzca el caso.
4. **Validar y reactivar.** Se ejecuta `python -m pytest tests/test_agente_waterislife.py`, luego una prueba manual con `python mi_agente.py --pregunta "<caso del incidente>"`, y se revisa la nueva traza. Solo si todo pasa se quita la herramienta de `HERRAMIENTAS_DESACTIVADAS`, y el cambio queda registrado en un commit.
