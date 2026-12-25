"""Carga del vocabulario de tecnologías para el guardián (RF-44, G3 y G4)."""

import re
import unicodedata
from pathlib import Path

from evaluador.texto import contiene_palabras, normalizar

# data/vocabulario_tecnologias.txt en la raíz del repositorio.
RUTA_VOCABULARIO = Path(__file__).resolve().parents[3] / "data" / "vocabulario_tecnologias.txt"


def cargar_vocabulario(ruta: str | Path | None = None) -> list[str]:
    """Lee el vocabulario: un término por línea, normalizado y sin repetidos.

    Se ignoran las líneas vacías y las que empiezan por `#`. Mantiene el orden del archivo.
    Lanza `FileNotFoundError` si el archivo no existe.
    """
    ruta = RUTA_VOCABULARIO if ruta is None else Path(ruta)
    terminos: list[str] = []
    vistos: set[str] = set()
    for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
        if not linea.strip() or linea.lstrip().startswith("#"):
            continue
        termino = normalizar(linea)
        if termino and termino not in vistos:
            vistos.add(termino)
            terminos.append(termino)
    return terminos


# Términos del vocabulario que también son palabras corrientes. Solo cuentan como tecnología
# si en el texto empiezan por mayúscula («Go», «Spring», «R», «REST»); en minúscula («go to»,
# «rest of», «less than») se ignoran. Si el perfil ya los tiene, lo resuelve el guardián.
AMBIGUOS = frozenset(
    {
        "go", "less", "rest", "safe", "solid", "lean", "express", "spring", "chef", "lambda",
        "dynamics", "sketch", "unity", "apache", "oracle", "c", "r",
    }
)  # fmt: skip

# Como `texto._LETRA`: «c» no está dentro de «c++» ni de «c#».
_LETRA = r"[^\W_]|[+#]"


def _sin_tildes(texto: str) -> str:
    """Quita las tildes sin tocar las mayúsculas."""
    descompuesto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in descompuesto if not unicodedata.combining(c))


def _ambiguo_como_tecnologia(termino: str, texto_sin_tildes: str) -> bool:
    """Indica si el término ambiguo aparece escrito con mayúscula inicial como palabra completa."""
    patron = rf"(?<!{_LETRA}){re.escape(termino)}(?!{_LETRA})"
    return any(m.group()[0].isupper() for m in re.finditer(patron, texto_sin_tildes, re.IGNORECASE))


def terminos_en_texto(texto: str, vocabulario: list[str]) -> list[str]:
    """Términos del vocabulario (normalizados) que aparecen en el texto, en el orden del vocabulario.

    Se buscan por palabras completas. Los términos de `AMBIGUOS` solo cuentan si aparecen
    con mayúscula inicial.
    """
    normalizado = normalizar(texto)
    sin_tildes = _sin_tildes(texto)
    encontrados: list[str] = []
    for termino in vocabulario:
        if termino in AMBIGUOS:
            if _ambiguo_como_tecnologia(termino, sin_tildes):
                encontrados.append(termino)
        elif contiene_palabras(normalizado, termino):
            encontrados.append(termino)
    return encontrados
