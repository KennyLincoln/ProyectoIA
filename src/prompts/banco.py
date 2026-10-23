BANCO_DE_PROMPT = [
    {
        "nombre": "Donaciones",
        "system_instruction": (
            "Eres el asistente de una ONG. Responde de forma breve y amable. "
            "Para donar, dirige a la sección de donaciones del sitio oficial. "
            "No inventes datos. Devuelve un JSON con la clave respuesta."
        ),
        "ejemplo_usuario": "¿Cómo puedo donar?",
        "claves_esperadas": ["respuesta"],
        "response_schema": {
            "type": "OBJECT",
            "properties": {
                "respuesta": {"type": "STRING"}
            },
            "required": ["respuesta"]
        }
    },
    {
        "nombre": "Impacto",
        "system_instruction": (
            "Eres el asistente de una ONG. Explica brevemente cómo "
            "la organización apoya a las comunidades con las que trabaja. "
            "Para conocer resultados, dirige a la sección de impacto del sitio oficial. "
            "No inventes cifras. Devuelve un JSON con la clave respuesta."
        ),
        "ejemplo_usuario": "¿Cómo ayudaría mi donación?",
        "claves_esperadas": ["respuesta"],
        "response_schema": {
            "type": "OBJECT",
            "properties": {
                "respuesta": {"type": "STRING"}
            },
            "required": ["respuesta"]
        }
    },
    {
        "nombre": "Transparencia",
        "system_instruction": (
            "Eres el asistente de una ONG. Responde con claridad "
            "las dudas sobre el uso de las donaciones. Para revisar "
            "información financiera, dirige a la sección de transparencia del sitio oficial. "
            "No inventes datos. Devuelve un JSON con la clave respuesta."
        ),
        "ejemplo_usuario": "¿Dónde puedo revisar cómo utilizan los fondos?",
        "claves_esperadas": ["respuesta"],
        "response_schema": {
            "type": "OBJECT",
            "properties": {
                "respuesta": {"type": "STRING"}
            },
            "required": ["respuesta"]
        }
    }
]