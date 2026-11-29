"""Base de conocimiento autorizada de WATERisLIFE y búsqueda local por palabras clave.

Los fragmentos resumen textos del sitio oficial waterislife.org (revisado el 2026-11-29).
Deben validarse con la ONG antes de usarse en producción. En el Gate 2 esta
búsqueda se reemplazará por recuperación semántica con Chroma + embeddings.
"""

import re
import unicodedata

FRAGMENTOS: list[dict] = [
    {
        "texto": "WATERisLIFE es una organización sin fines de lucro que trabaja por el "
                 "acceso a agua segura, saneamiento e higiene (WASH). Su lema es "
                 "'Water is not a resource. It is life.'",
        "claves": "mision mission que es what is ong ngo organizacion organization agua water",
        "fuente": "https://waterislife.org/",
    },
    {
        "texto": "WATERisLIFE implementa soluciones WASH lideradas por la comunidad: "
                 "filtración, energía solar, infraestructura y mentoría, junto a las "
                 "personas que viven en esas comunidades.",
        "claves": "soluciones solutions filtros filtration filtracion solar infraestructura "
                  "infrastructure mentoria mentorship que hace what does",
        "fuente": "https://waterislife.org/",
    },
    {
        "texto": "WATERisLIFE ha trabajado junto a comunidades vulnerables de África y "
                 "América Latina, y en años recientes ha llevado agua segura a más de "
                 "190.000 personas. Tiene oficinas en Chile, Kenia y México.",
        "claves": "donde where paises countries africa latinoamerica latin america kenia "
                  "kenya chile mexico oficinas offices proyectos projects impacto impact personas",
        "fuente": "https://waterislife.org/where-we-work/",
    },
    {
        "texto": "WATERisLIFE está registrada en Estados Unidos como organización sin fines "
                 "de lucro 501(c)(3), con EIN 93-3658629.",
        "claves": "501c3 impuestos tax deducible deductible legal registro registered ein",
        "fuente": "https://waterislife.org/",
    },
    {
        "texto": "Las donaciones ayudan a construir sistemas de agua sostenibles, entregar "
                 "ayuda de emergencia y fortalecer a las comunidades. Quien dona puede "
                 "elegir la campaña a la que va su aporte, por ejemplo una campaña en Kenia.",
        "claves": "donar donate donacion donation aporte uso use dinero money campana "
                  "campaign destino emergencia emergency",
        "fuente": "https://waterislife.org/donate/",
    },
    {
        "texto": "WATERisLIFE trabaja con fundaciones, empresas, marcas, startups e "
                 "instituciones gubernamentales. Publica niveles de alianza anual desde "
                 "USD 5.000, USD 10.000 y USD 20.000 o más.",
        "claves": "alianza alianzas partner partners partnership empresa empresas company "
                  "corporate corporativa fundacion foundation",
        "fuente": "https://waterislife.org/partners/",
    },
    {
        "texto": "Según WATERisLIFE, 4.400 millones de personas en el mundo carecen de agua "
                 "segura y saneamiento.",
        "claves": "problema problem crisis mundo world millones billion personas people",
        "fuente": "https://waterislife.org/",
    },
]

PALABRAS_VACIAS = {
    "el", "la", "los", "las", "de", "del", "en", "y", "a", "un", "una", "que", "es",
    "por", "para", "con", "se", "su", "the", "of", "in", "and", "to", "is", "a", "an",
    "does", "do", "how", "como", "cual", "cuales", "wil", "waterislife",
}


def normalizar(texto: str) -> set[str]:
    """Pasa a minúsculas, quita tildes y devuelve el conjunto de palabras útiles."""
    sin_tildes = unicodedata.normalize("NFKD", texto.lower())
    sin_tildes = "".join(c for c in sin_tildes if not unicodedata.combining(c))
    palabras = re.findall(r"[a-z0-9]+", sin_tildes)
    return {p for p in palabras if p not in PALABRAS_VACIAS and len(p) > 1}


def buscar_fragmentos(consulta: str, k: int = 3) -> list[dict]:
    """Devuelve hasta k fragmentos que comparten más palabras con la consulta."""
    palabras_consulta = normalizar(consulta)
    puntuados = []
    for fragmento in FRAGMENTOS:
        vocabulario = normalizar(fragmento["texto"] + " " + fragmento["claves"])
        puntaje = len(palabras_consulta & vocabulario)
        if puntaje > 0:
            puntuados.append((puntaje, fragmento))
    puntuados.sort(key=lambda par: par[0], reverse=True)
    return [fragmento for _, fragmento in puntuados[:k]]
