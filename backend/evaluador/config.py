"""Configuración del evaluador (diseño §5, «Configuración (`config.py`)»).

Los valores por defecto están en el modelo `Config`. `--config` acepta un TOML
opcional que sobrescribe solo las claves que indique. Una clave desconocida o un
valor de tipo incorrecto es un error con un mensaje claro: una errata en el TOML
(por ejemplo, `umbral_verdee`) no debe ignorarse en silencio, porque cambiaría
el semáforo sin que el usuario lo sepa.

El modelo y la URL de Ollama se resuelven con la precedencia
argumento > variable de entorno (`OLLAMA_MODEL`, `OLLAMA_URL`) > TOML > valor por defecto.
La URL no es una clave del TOML (no está en la tabla del diseño).
"""

import os
import shutil
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from evaluador.modelos import CategoriaRequisito

OLLAMA_URL_POR_DEFECTO = "http://localhost:11434"
VARIABLE_MODELO = "OLLAMA_MODEL"
VARIABLE_URL = "OLLAMA_URL"


_SOFFICE_WINDOWS = Path("C:/Program Files/LibreOffice/program/soffice.exe")


def _soffice_por_defecto() -> str:
    """`soffice`, o la ruta habitual de Windows si existe y `soffice` no está en el PATH."""
    if shutil.which("soffice") is None and _SOFFICE_WINDOWS.exists():
        return str(_SOFFICE_WINDOWS)
    return "soffice"


class ErrorConfig(Exception):
    """La configuración no se puede usar. El mensaje es para el usuario."""


class Config(BaseModel):
    """Valores configurables con su valor por defecto (tabla del diseño §5).

    `strict=True`: no se convierten tipos (por ejemplo, `"70"` o `true` no valen
    como entero). `extra="forbid"`: una clave desconocida es un error.
    """

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    modelo: str = Field(default="qwen3.5:9b", min_length=1)
    comparacion: Literal["codigo", "llm"] = "codigo"
    num_ctx: int = Field(default=8192, gt=0)
    num_predict: int = Field(default=3000, gt=0)
    max_caracteres_oferta: int = Field(default=16000, gt=0)
    max_intentos: int = Field(default=2, ge=1)
    umbral_verde: int = Field(default=80, ge=0, le=100)
    umbral_ambar: int = Field(default=50, ge=0, le=100)
    valor_parcial: float = Field(default=0.5, ge=0, le=1)
    max_huecos_verde: int = Field(default=1, ge=0)
    categorias_eliminatorias: list[CategoriaRequisito] = ["idioma", "formacion"]
    minimo_caracteres_oferta: int = Field(default=300, ge=0)
    # Fase 2 (diseño_fase2 §6)
    temperatura_redaccion: float = Field(default=0.4, ge=0, le=2)
    max_redacciones: int = Field(default=3, ge=1)
    carta_min_palabras: int = Field(default=150, ge=1)
    carta_max_palabras: int = Field(default=350, ge=1)
    resumen_min_palabras: int = Field(default=30, ge=1)
    resumen_max_palabras: int = Field(default=70, ge=1)
    cv_max_tareas: int = Field(default=4, ge=1)
    cv_max_tecnologias: int = Field(default=30, ge=1)
    cv_max_proyectos: int = Field(default=4, ge=0)
    cv_max_certificaciones: int = Field(default=6, ge=0)
    cv_max_competencias: int = Field(default=8, ge=1)  # D46, RF-87
    cv_max_paginas: int = Field(default=2, ge=1)
    cv_anios_compacto: int = Field(default=10, ge=0)
    soffice: str = Field(default_factory=_soffice_por_defecto, min_length=1)
    puerto: int = Field(default=8000, ge=1, le=65535)
    # Idioma de la carta y del CV. `None`: se detecta por la oferta. Para forzarlo, añade al TOML de `--config`
    # (por ejemplo `config.toml`) la línea `idioma_forzado = "es"` (o `"en"`); sin detección ni carta alternativa.
    idioma_forzado: Literal["es", "en"] | None = None

    @model_validator(mode="after")
    def _umbrales_ordenados(self) -> Self:
        if self.umbral_ambar > self.umbral_verde:
            raise ValueError(
                f"umbral_ambar ({self.umbral_ambar}) no puede ser mayor que umbral_verde ({self.umbral_verde})"
            )
        if self.carta_min_palabras > self.carta_max_palabras:
            raise ValueError("carta_min_palabras no puede ser mayor que carta_max_palabras")
        if self.resumen_min_palabras > self.resumen_max_palabras:
            raise ValueError("resumen_min_palabras no puede ser mayor que resumen_max_palabras")
        return self


# Traducción de los tipos de error de Pydantic más habituales en un TOML.
_MENSAJES = {
    "extra_forbidden": "clave desconocida",
    "int_type": "tiene que ser un número entero",
    "float_type": "tiene que ser un número",
    "string_type": "tiene que ser un texto",
    "list_type": "tiene que ser una lista",
    "literal_error": "valor no permitido",
    "greater_than": "valor demasiado pequeño",
    "greater_than_equal": "valor demasiado pequeño",
    "less_than_equal": "valor demasiado grande",
    "string_too_short": "no puede estar vacío",
}


def _describir_errores(error: ValidationError) -> str:
    """Convierte los errores de Pydantic en líneas del tipo "`clave`: motivo"."""
    lineas = []
    for detalle in error.errors():
        clave = ".".join(str(parte) for parte in detalle["loc"])
        if detalle["type"] == "value_error":
            motivo = str(detalle["ctx"]["error"]) if "ctx" in detalle else detalle["msg"]
        else:
            motivo = _MENSAJES.get(detalle["type"], detalle["msg"])
            if detalle["type"] != "extra_forbidden":
                motivo += f" (valor: {detalle['input']!r})"
        lineas.append(f"`{clave}`: {motivo}" if clave else motivo)
    return "; ".join(lineas)


def cargar_config(ruta: Path | None = None) -> Config:
    """Devuelve la configuración: los valores por defecto, sobrescritos por el TOML si se indica.

    Lanza `ErrorConfig` si el archivo no existe, no es un TOML válido, tiene
    claves desconocidas o valores incorrectos.
    """
    if ruta is None:
        return Config()
    try:
        with ruta.open("rb") as archivo:
            datos = tomllib.load(archivo)
    except FileNotFoundError:
        raise ErrorConfig(f"el archivo de configuración '{ruta}' no existe.") from None
    except tomllib.TOMLDecodeError as error:
        raise ErrorConfig(f"el archivo de configuración '{ruta}' no es un TOML válido: {error}") from None
    except OSError as error:
        raise ErrorConfig(f"no se puede leer el archivo de configuración '{ruta}': {error}") from None
    try:
        return Config.model_validate(datos)
    except ValidationError as error:
        raise ErrorConfig(f"configuración no válida en '{ruta}': {_describir_errores(error)}") from None


def _de_entorno(nombre: str, entorno: Mapping[str, str] | None) -> str | None:
    """Valor de una variable de entorno; vacía o de solo espacios cuenta como no definida."""
    valor = (os.environ if entorno is None else entorno).get(nombre, "").strip()
    return valor or None


def resolver_modelo(argumento: str | None, config: Config, entorno: Mapping[str, str] | None = None) -> str:
    """Modelo a usar: `--modelo` > `OLLAMA_MODEL` > TOML > valor por defecto (RF-10)."""
    return argumento or _de_entorno(VARIABLE_MODELO, entorno) or config.modelo


def resolver_url(argumento: str | None, entorno: Mapping[str, str] | None = None) -> str:
    """URL de Ollama: `--ollama-url` > `OLLAMA_URL` > valor por defecto (RF-10)."""
    return argumento or _de_entorno(VARIABLE_URL, entorno) or OLLAMA_URL_POR_DEFECTO
