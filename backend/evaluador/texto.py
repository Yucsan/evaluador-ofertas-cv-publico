"""Utilidades de texto: normalizar texto y URL, y buscar citas (diseño §4.1)."""

import re
import unicodedata
from urllib.parse import urlsplit, urlunsplit

# Parámetros de seguimiento que se quitan al normalizar una URL (RF-09).
# Además se quita cualquier parámetro que empiece por PREFIJO_UTM.
PARAMETROS_SEGUIMIENTO = frozenset({"refId", "trackingId", "trk", "eBP", "currentJobId"})
PREFIJO_UTM = "utm_"

# Caracteres que forman parte de una palabra al buscar palabras completas. Además de
# letras y dígitos, «+» y «#», para que «C» no esté dentro de «C++» ni de «C#». El
# punto no: «Inglés nivel B2» está dentro de «Inglés nivel B2.» y «Node» dentro de «Node.js».
_LETRA = r"[^\W_]|[+#]"


def normalizar(t: str) -> str:
    """Quita tildes (NFKD), pasa a minúsculas y deja un solo espacio entre palabras."""
    descompuesto = unicodedata.normalize("NFKD", t)
    sin_tildes = "".join(c for c in descompuesto if not unicodedata.combining(c))
    return " ".join(sin_tildes.lower().split())


def aparece(cita: str, texto: str) -> bool:
    """Indica si la cita normalizada está contenida en el texto normalizado.

    Una cita vacía o de solo espacios nunca cuenta como literal (guardrail de D3).
    """
    cita_normalizada = normalizar(cita)
    return bool(cita_normalizada) and cita_normalizada in normalizar(texto)


def contiene_palabras(texto: str, parte: str) -> bool:
    """Indica si `parte` está en `texto` como palabras completas (los dos ya normalizados).

    Así «Java» no está dentro de «JavaScript», ni «Go» dentro de «Google Cloud».
    Lo usan las métricas de extracción (D24) y los candidatos de la comparación.
    """
    if not parte or not texto:
        return False
    patron = rf"(?<!{_LETRA}){re.escape(parte)}(?!{_LETRA})"
    return re.search(patron, texto) is not None


def _es_seguimiento(parametro: str) -> bool:
    """Indica si un par `clave=valor` de la query es un parámetro de seguimiento."""
    clave = parametro.split("=", 1)[0]
    return clave in PARAMETROS_SEGUIMIENTO or clave.startswith(PREFIJO_UTM)


def normalizar_url(u: str) -> str:
    """Normaliza una URL para comparar duplicados (RF-09).

    Pasa esquema y dominio a minúsculas, quita el fragmento, los parámetros de
    seguimiento y la `/` final de la ruta. Los demás parámetros se conservan
    tal cual y en su orden. Solo sirve para comparar: la oferta guarda la URL original.
    """
    partes = urlsplit(u.strip())
    parametros = [p for p in partes.query.split("&") if p and not _es_seguimiento(p)]
    ruta = partes.path.rstrip("/")
    return urlunsplit((partes.scheme.lower(), partes.netloc.lower(), ruta, "&".join(parametros), ""))
