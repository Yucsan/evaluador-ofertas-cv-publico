"""Carga y validación de `perfil.yaml` (RF-18, RF-19, diseño §4.5).

El perfil se lee con `yaml.safe_load` y se valida con `Perfil.model_validate`.
Cualquier problema lanza `ErrorPerfil` con todos los errores encontrados, cada
uno con el campo y el motivo, por ejemplo "`tecnologias[2].evidencia`: falta la
evidencia". Así el programa puede terminar sin procesar ofertas (RF-18).

No reutiliza `cli.leer_archivo_ofertas` para que `cli.py` pueda importar este
módulo sin una importación circular.
"""

import hashlib
from pathlib import Path

import yaml
from pydantic import ValidationError

from evaluador.modelos import Perfil


class ErrorPerfil(Exception):
    """El perfil no es válido. `errores` tiene todos los mensajes, para el usuario."""

    def __init__(self, ruta: Path, errores: list[str]):
        super().__init__(f"perfil no válido en '{ruta}':\n" + "\n".join(f"- {e}" for e in errores))
        self.ruta = ruta
        self.errores = errores


def _ruta_campo(loc: tuple) -> str:
    """Convierte la posición de Pydantic en texto: ('tecnologias', 2, 'evidencia') -> 'tecnologias[2].evidencia'."""
    texto = ""
    for parte in loc:
        texto += f"[{parte}]" if isinstance(parte, int) else (f".{parte}" if texto else str(parte))
    return texto


def _motivo(error: dict) -> str:
    """Traduce un error de Pydantic a un motivo en español."""
    tipo = error["type"]
    loc = error["loc"]
    campo = loc[-1] if loc else ""
    valor = error.get("input")
    if tipo == "missing":
        return "falta la evidencia" if campo == "evidencia" else "falta el campo"
    if tipo == "string_too_short":
        return "la evidencia no puede estar vacía" if campo == "evidencia" else "no puede estar vacío"
    if tipo == "extra_forbidden":
        return "sección desconocida" if len(loc) == 1 else "campo no permitido"
    if tipo == "literal_error":
        return f"valor no válido {valor!r}; se espera uno de: {error['ctx']['expected']}"
    if tipo == "string_pattern_mismatch":
        if campo == "id":
            return f"solo puede tener minúsculas, números y guiones (hay {valor!r})"
        return f"tiene que tener el formato AAAA-MM, por ejemplo 2023-04 (hay {valor!r})"
    if tipo == "string_type":
        return f"tiene que ser un texto (hay {valor!r})"
    if tipo in ("int_type", "int_parsing", "int_from_float"):
        return f"tiene que ser un número entero (hay {valor!r})"
    if tipo in ("float_type", "float_parsing"):
        return f"tiene que ser un número (hay {valor!r})"
    if tipo == "greater_than_equal":
        return f"tiene que ser mayor o igual que {error['ctx']['ge']} (hay {valor!r})"
    if tipo == "list_type":
        return "tiene que ser una lista (usa [] si está vacía)"
    if tipo in ("model_type", "dict_type", "model_attributes_type"):
        return "tiene que ser un mapa de claves y valores"
    if tipo == "value_error":
        return str(error["ctx"]["error"]) if "ctx" in error else error["msg"]
    return error["msg"]  # pragma: no cover (tipos de error no previstos)


def describir_errores(error: ValidationError) -> list[str]:
    """Convierte los errores de Pydantic en líneas del tipo "`campo`: motivo"."""
    lineas = []
    for detalle in error.errors():
        campo = _ruta_campo(detalle["loc"])
        motivo = _motivo(detalle)
        lineas.append(f"`{campo}`: {motivo}" if campo else motivo)
    return lineas


def cargar_perfil(ruta: str | Path) -> Perfil:
    """Lee y valida el perfil. Lanza `ErrorPerfil` si no se puede leer o no es válido."""
    return cargar_perfil_con_huella(ruta)[0]


def cargar_perfil_con_huella(ruta: str | Path) -> tuple[Perfil, str]:
    """Como `cargar_perfil`, con la huella SHA-256 de los mismos bytes que se han cargado (RF-114)."""
    ruta = Path(ruta)
    try:
        leido = ruta.read_bytes()
        contenido = leido.decode("utf-8-sig")
    except FileNotFoundError:
        raise ErrorPerfil(ruta, [f"el archivo '{ruta}' no existe."]) from None
    except UnicodeDecodeError as error:
        raise ErrorPerfil(
            ruta, [f"el archivo '{ruta}' no es UTF-8 válido (byte no válido en la posición {error.start})."]
        ) from None
    except OSError as error:
        if ruta.is_dir():
            raise ErrorPerfil(ruta, [f"'{ruta}' es una carpeta, no un archivo."]) from None
        motivo = error.strerror or type(error).__name__
        raise ErrorPerfil(ruta, [f"el archivo '{ruta}' no se puede leer ({motivo})."]) from None

    try:
        datos = yaml.safe_load(contenido)
    except yaml.YAMLError as error:
        marca = getattr(error, "problem_mark", None)
        posicion = f" (línea {marca.line + 1}, columna {marca.column + 1})" if marca else ""
        motivo = getattr(error, "problem", None) or str(error)
        raise ErrorPerfil(ruta, [f"el archivo no es YAML válido{posicion}: {motivo}."]) from None

    if datos is None:
        raise ErrorPerfil(ruta, ["el perfil está vacío."])
    if not isinstance(datos, dict):
        raise ErrorPerfil(ruta, ["el perfil tiene que ser un mapa con las secciones (tecnologias, idiomas, etc.)."])

    try:
        perfil = Perfil.model_validate(datos)
    except ValidationError as error:
        raise ErrorPerfil(ruta, describir_errores(error)) from None
    errores = _errores_tecnologias_de_proyectos(perfil)
    if errores:
        raise ErrorPerfil(ruta, errores)
    return perfil, hashlib.sha256(leido).hexdigest()


def _errores_tecnologias_de_proyectos(perfil: Perfil) -> list[str]:
    """Cada id de `proyectos[].tecnologias` tiene que ser de una tecnología del perfil (RF-50)."""
    ids_tecnologias = {t.id for t in perfil.tecnologias}
    ids_otros = {e.id for _, _, e in perfil.elementos()} - ids_tecnologias
    errores = []
    for i, proyecto in enumerate(perfil.proyectos):
        for j, id_ in enumerate(proyecto.tecnologias):
            if id_ in ids_tecnologias:
                continue
            motivo = "no es una tecnología" if id_ in ids_otros else "no existe en el perfil"
            errores.append(f"`proyectos[{i}].tecnologias[{j}]`: el id {id_!r} {motivo}")
    return errores
