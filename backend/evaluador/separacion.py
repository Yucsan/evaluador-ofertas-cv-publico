"""Bloque 1: separación del archivo de ofertas (RF-02 a RF-06, RF-08 y RF-09; diseño §4.2).

Solo código, sin LLM (D4). Depende únicamente de `texto.py` y `modelos.py`.
"""

import re

from evaluador.modelos import Aviso, OfertaDescartada, OfertaSeparada, Separacion
from evaluador.texto import aparece, normalizar, normalizar_url

# Cabecera de oferta (RF-02), aplicada línea a línea y sin distinguir mayúsculas.
CABECERA = re.compile(r"^\s*===\s*empresa\s*:\s*(.*?)\s*===\s*$", re.IGNORECASE)
# Línea que separa ofertas cuando no hay ninguna cabecera (RF-97): solo 5 guiones o más.
SEPARADOR = re.compile(r"^\s*-{5,}\s*$")
EMPRESA_DESCONOCIDA = "Desconocida"
PREFIJO_URL = "URL:"
ESQUEMAS_VALIDOS = ("http://", "https://")
# Por debajo de este número de caracteres la oferta puede estar cortada (RF-06).
MINIMO_CARACTERES_OFERTA = 300


def _quitar_lineas_vacias_extremos(lineas: list[str]) -> list[str]:
    """Quita las líneas vacías (o de solo espacios) del principio y del final (RF-04)."""
    inicio, fin = 0, len(lineas)
    while inicio < fin and not lineas[inicio].strip():
        inicio += 1
    while fin > inicio and not lineas[fin - 1].strip():
        fin -= 1
    return lineas[inicio:fin]


def _extraer_url(lineas: list[str]) -> tuple[str | None, list[str]]:
    """Separa la línea `URL:` (sin distinguir mayúsculas) si es la primera no vacía tras la cabecera (RF-03).

    Devuelve el valor escrito tras `URL:` (o `None` si no hay línea URL) y las
    líneas restantes, que forman el texto.
    """
    for i, linea in enumerate(lineas):
        if not linea.strip():
            continue
        contenido = linea.strip()
        # La etiqueta se reconoce sin distinguir mayúsculas: URL:, url:, Url: (RF-03, D19).
        if contenido[: len(PREFIJO_URL)].upper() == PREFIJO_URL:
            return contenido[len(PREFIJO_URL) :].strip(), lineas[i + 1 :]
        break
    return None, lineas


def _bloques_sin_cabecera(lineas: list[str]) -> list[list[str]]:
    """Parte las líneas por las de guiones y quita los bloques vacíos (RF-97)."""
    bloques: list[list[str]] = [[]]
    for linea in lineas:
        if SEPARADOR.match(linea):
            bloques.append([])
        else:
            bloques[-1].append(linea)
    return [bloque for bloque in bloques if any(linea.strip() for linea in bloque)]


def separar(texto: str, minimo_caracteres: int = MINIMO_CARACTERES_OFERTA) -> Separacion:
    """Separa el contenido del archivo de ofertas en ofertas validadas.

    Las ofertas se numeran por el orden en el archivo, empezando en 1; las
    descartadas conservan su número. Sin ninguna cabecera, separan las líneas de
    guiones y la empresa queda como «Desconocida» (RF-97 y RF-98).
    """
    # RF-01: se acepta BOM y saltos \r\n.
    lineas = texto.removeprefix("﻿").replace("\r\n", "\n").split("\n")

    cabeceras: list[tuple[int, str]] = []
    for i, linea in enumerate(lineas):
        coincidencia = CABECERA.match(linea)
        if coincidencia:
            cabeceras.append((i, coincidencia.group(1).strip()))

    separacion = Separacion()

    # RF-05: texto antes de la primera cabecera (sin cabeceras no hay preámbulo).
    fin_preambulo = cabeceras[0][0] if cabeceras else 0
    ignoradas = sum(1 for linea in lineas[:fin_preambulo] if linea.strip())
    if ignoradas:
        separacion.avisos_generales.append(
            Aviso(
                codigo="texto_antes_cabecera",
                mensaje=(
                    "Se ha ignorado 1 línea con texto antes de la primera cabecera."
                    if ignoradas == 1
                    else f"Se han ignorado {ignoradas} líneas con texto antes de la primera cabecera."
                ),
            )
        )

    urls_vistas: dict[str, int] = {}
    contenidos_vistos: dict[tuple[str, str], int] = {}

    # Cada bloque es la empresa de su cabecera y las líneas que le siguen.
    sin_cabecera = not cabeceras
    if sin_cabecera:
        bloques = [(EMPRESA_DESCONOCIDA, bloque) for bloque in _bloques_sin_cabecera(lineas)]
    else:
        finales = [indice for indice, _ in cabeceras[1:]] + [len(lineas)]
        parejas = zip(cabeceras, finales, strict=True)
        bloques = [(empresa, lineas[indice + 1 : fin]) for (indice, empresa), fin in parejas]

    for numero, (empresa, lineas_bloque) in enumerate(bloques, start=1):

        def descartar(motivo: str, numero: int = numero, empresa: str = empresa) -> None:
            separacion.descartadas.append(OfertaDescartada(numero=numero, empresa=empresa, motivo=motivo))

        # RF-02: cabecera sin nombre de empresa.
        if not empresa:
            descartar("cabecera sin nombre de empresa")
            continue

        url_escrita, cuerpo = _extraer_url(lineas_bloque)
        texto_oferta = "\n".join(_quitar_lineas_vacias_extremos(cuerpo))

        # RF-06: oferta vacía.
        if not texto_oferta:
            detalle = "solo tiene la línea URL" if sin_cabecera else "no hay texto después de la cabecera"
            descartar(f"oferta vacía: {detalle}")
            continue

        avisos: list[Aviso] = []

        # RF-03: la URL tiene que empezar por http:// o https://.
        url: str | None = None
        if url_escrita is not None:
            if url_escrita.lower().startswith(ESQUEMAS_VALIDOS):
                url = url_escrita
            else:
                avisos.append(
                    Aviso(
                        codigo="url_no_valida",
                        mensaje=f"URL no válida (no empieza por http:// o https://): '{url_escrita}'.",
                    )
                )

        # RF-06 y RF-09: URL duplicada tras normalizarla.
        if url is not None:
            clave_url = normalizar_url(url)
            if clave_url in urls_vistas:
                descartar(f"URL duplicada de la oferta {urls_vistas[clave_url]}")
                continue
            urls_vistas[clave_url] = numero

        # RF-06: avisos de la oferta.
        if len(texto_oferta) < minimo_caracteres:
            avisos.append(
                Aviso(
                    codigo="cortada",
                    mensaje=(
                        f"Posiblemente cortada: tiene {len(texto_oferta)} caracteres "
                        f"(mínimo {minimo_caracteres})."
                    ),
                )
            )
        if not sin_cabecera and not aparece(empresa, texto_oferta):
            avisos.append(
                Aviso(codigo="empresa_no_encontrada", mensaje=f"La empresa '{empresa}' no aparece en el texto.")
            )
        clave_contenido = (normalizar(empresa), normalizar(texto_oferta))
        if clave_contenido in contenidos_vistos:
            avisos.append(
                Aviso(
                    codigo="posible_duplicada",
                    mensaje=f"Posible duplicada de la oferta {contenidos_vistos[clave_contenido]}.",
                )
            )
        else:
            contenidos_vistos[clave_contenido] = numero

        separacion.ofertas.append(
            OfertaSeparada(
                numero=numero,
                empresa=empresa,
                url=url,
                texto=texto_oferta,
                avisos=avisos,
                sin_cabecera=sin_cabecera,
            )
        )

    return separacion
