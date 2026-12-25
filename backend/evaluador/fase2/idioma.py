"""Detección del idioma de una oferta con código (RF-41, diseño §4.3, T35).

Se cuentan palabras frecuentes de cada idioma (por palabras completas, sobre el texto normalizado, sin tildes
ni mayúsculas) y señales del texto **original**: ñ, tildes propias del español, «¿» y «¡», y terminaciones como
-ción o -ing. No se usa el LLM. Con textos cortos bastan pocas apariciones; si no hay señales suficientes
o no hay mayoría clara, el resultado es `indeterminado` y la carta se redacta en los dos idiomas.
"""

import re
from typing import Literal

from evaluador.modelos import Aviso
from evaluador.texto import normalizar

Idioma = Literal["es", "en"]
Detectado = Literal["es", "en", "indeterminado"]

# Apariciones mínimas de un idioma para considerarlo detectado: textos largos y cortos (menos de
# `PALABRAS_TEXTO_CORTO` palabras). La ventaja necesaria sobre el otro idioma es la misma (diseño §4.3).
MINIMO_APARICIONES = 10
MINIMO_APARICIONES_CORTO = 3
PALABRAS_TEXTO_CORTO = 40
VENTAJA = 1.5

# Palabras frecuentes ya normalizadas. Se evitan las que existen en los dos idiomas
# («a», «no», «me», «he»…) porque no distinguen.
PALABRAS_ES = frozenset(
    {
        "de", "la", "el", "y", "en", "que", "los", "las", "un", "una", "para", "con", "por",
        "del", "se", "es", "su", "al", "lo", "como", "mas", "o", "nuestro", "nuestra", "nuestros",
        "equipo", "trabajo", "experiencia", "empresa", "buscamos", "ofrecemos", "sobre", "entre",
        "sin", "tambien", "esta", "este", "son", "ser", "tiene", "tener", "puesto", "desde",
        "hasta", "conocimientos", "habilidades", "requisitos",
        "oferta", "contrato", "jornada", "salario", "busca", "necesitamos", "contratamos", "ofrece",
        "estamos", "somos", "tus", "tu", "pero", "muy", "todos", "cada", "donde", "hay", "han",
        "anos", "persona", "personas", "valorable", "imprescindible", "incorporar", "incorporacion",
        "trabajar", "buscas", "tienes", "nos", "si", "otros", "otras", "sera", "seras", "podras",
        "formacion", "desarrollo", "gestion", "proyectos", "clientes", "buen", "ambiente",
    }
)
PALABRAS_EN = frozenset(
    {
        "the", "and", "of", "to", "in", "for", "with", "is", "are", "we", "you", "our", "will",
        "be", "on", "as", "or", "an", "that", "this", "have", "from", "your", "by", "at", "work",
        "team", "experience", "company", "looking", "offer", "role", "about", "into", "also",
        "their", "they", "who", "what", "join", "skills", "requirements", "knowledge",
        "job", "hiring", "salary", "position", "can", "has", "not", "all", "if", "but", "more",
        "other", "us", "it", "how", "one", "new", "years", "year", "please", "apply", "strong",
        "ability", "working", "good", "best", "well", "been", "was", "were", "would", "should",
        "must", "seeking", "hire", "while", "within", "across", "we're", "responsibilities",
    }
)

# Señales de otros idiomas (francés, alemán, italiano, portugués): evitan que un texto largo en francés gane
# como español por compartir «de», «la» o «en». Solo se usan en textos largos.
PALABRAS_OTROS = frozenset(
    {
        "le", "les", "des", "est", "pour", "nous", "vous", "et", "dans", "der", "die", "das", "und", "ist",
        "ich", "wir", "sie", "il", "della", "che", "per", "sono", "uma", "os", "nao", "voce", "avec", "une",
    }
)

_PALABRA = re.compile(r"[^\W_]+")
_SENALES_ES = re.compile(r"[ñáíóú¿¡]")
_SENALES_OTROS = re.compile(r"[àâçèêëîïôùûœäößãõ]")
_TERMINACION_ES = re.compile(r"\b\w+ci(?:ó|o)n(?:es)?\b")
_TERMINACION_EN = re.compile(r"\b\w{3,}ing\b")


def _contar(palabras: list[str], vocabulario: frozenset[str]) -> int:
    return sum(1 for p in palabras if p in vocabulario)


def _aviso_indeterminado() -> Aviso:
    return Aviso(
        codigo="idioma_indeterminado",
        mensaje="No se pudo detectar el idioma de la oferta: se redactan una carta en español y otra en inglés.",
    )


def _aviso_no_soportado() -> Aviso:
    return Aviso(
        codigo="idioma_no_soportado",
        mensaje="La oferta no parece estar en español ni en inglés; se trata como inglés.",
    )


def detectar_idioma(texto: str) -> tuple[Detectado, list[Aviso]]:
    """Devuelve el idioma de la carta (`es`, `en` o `indeterminado`) y los avisos de la detección.

    - Un idioma gana si tiene al menos 1,5 veces las apariciones del otro y el mínimo (10 en textos largos,
      3 en textos de menos de 40 palabras). Las apariciones suman palabras frecuentes y señales del texto.
    - Texto largo sin llegar al mínimo en ninguno: `en` con el aviso `idioma_no_soportado`.
    - En otro caso (sin señales o sin mayoría clara): `indeterminado` con el aviso `idioma_indeterminado`.
    """
    palabras = _PALABRA.findall(normalizar(texto))
    corto = len(palabras) < PALABRAS_TEXTO_CORTO
    minimo = MINIMO_APARICIONES_CORTO if corto else MINIMO_APARICIONES
    original = texto.lower()
    es = _contar(palabras, PALABRAS_ES) + len(_SENALES_ES.findall(original)) + len(_TERMINACION_ES.findall(original))
    en = _contar(palabras, PALABRAS_EN) + len(_TERMINACION_EN.findall(original))
    otros = _contar(palabras, PALABRAS_OTROS) + len(_SENALES_OTROS.findall(original))

    if not corto and otros >= minimo and otros > max(es, en):
        return "en", [_aviso_no_soportado()]
    if es >= minimo and es >= VENTAJA * en:
        return "es", []
    if en >= minimo and en >= VENTAJA * es:
        return "en", []
    if not corto and es < minimo and en < minimo:
        return "en", [_aviso_no_soportado()]
    return "indeterminado", [_aviso_indeterminado()]
