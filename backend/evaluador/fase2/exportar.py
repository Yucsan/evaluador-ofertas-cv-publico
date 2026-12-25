"""Exportación del CV y la carta a .docx y PDF (RF-54, RF-55; diseño §4.7).

El .docx se genera con `python-docx` (una columna, sin tablas ni imágenes) y el PDF se obtiene de ese
mismo .docx con LibreOffice sin interfaz. Todo archivo se escribe primero con un nombre temporal y
después se renombra, para no dejar archivos a medias.
"""

import os
import re
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from pypdf import PdfReader

from evaluador.fase2.cv import Linea
from evaluador.modelos import Aviso
from evaluador.texto import normalizar

FUENTE = "Calibri"
TAMANO_TEXTO = 11
TAMANO_TITULO = 13
MARGEN_CM = 2
# CV con textos fijos (D51, RF-108), una columna en azul oscuro: (nombre, título, texto, margen en cm).
NORMAL = (TAMANO_TITULO, TAMANO_TITULO, TAMANO_TEXTO, MARGEN_CM)
EN_COLOR = (18, 11.5, 10, 1.5)
AZUL = RGBColor(0x1F, 0x3A, 0x7A)


@dataclass
class Exportado:
    """Resultado de exportar un documento: rutas, páginas del PDF (si hay) y avisos."""

    docx: Path
    pdf: Path | None = None
    paginas: int | None = None
    avisos: list[Aviso] = field(default_factory=list)


# --- Nombres de archivo -----------------------------------------------------------------------


def nombre_archivo(tipo: str, empresa: str, identificador: str, extension: str = "docx") -> str:
    """`<tipo>_<empresa>_<identificador>.<extension>`, con la empresa normalizada (CP-119).

    Los caracteres no alfanuméricos pasan a `_` sin repetirlos ni dejarlos en los extremos.
    """
    limpia = re.sub(r"[^a-z0-9]+", "_", normalizar(empresa)).strip("_")
    partes = [tipo, limpia, identificador] if limpia else [tipo, identificador]
    return f"{'_'.join(partes)}.{extension}"


# --- .docx ------------------------------------------------------------------------------------


def _estilo(
    doc, nombre: str, tamano: float, negrita: bool = False, antes: int = 0, despues: int = 2, sangria: bool = False
):
    estilo = doc.styles.add_style(nombre, WD_STYLE_TYPE.PARAGRAPH)
    estilo.font.name = FUENTE
    estilo.font.size = Pt(tamano)
    estilo.font.bold = negrita
    estilo.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), FUENTE)
    formato = estilo.paragraph_format
    formato.space_before = Pt(antes)
    formato.space_after = Pt(despues)
    if sangria:
        formato.left_indent = Cm(0.5)
        formato.first_line_indent = Cm(-0.4)
    return estilo


def _documento(color: bool = False):
    nombre, titulo, texto, margen = EN_COLOR if color else NORMAL
    doc = Document()
    for seccion in doc.sections:
        seccion.page_width = Cm(21)
        seccion.page_height = Cm(29.7)
        seccion.left_margin = seccion.right_margin = Cm(margen)
        seccion.top_margin = seccion.bottom_margin = Cm(margen)
    estilos = [
        _estilo(doc, "Nombre CV", nombre, negrita=True, despues=2),
        _estilo(doc, "Titulo CV", titulo, negrita=True, antes=7 if color else 10, despues=2 if color else 3),
        _estilo(doc, "Texto CV", texto, despues=0 if color else 2),
        _estilo(doc, "Vineta CV", texto, despues=0 if color else 2, sangria=True),
    ]
    _estilo(doc, "Carta", TAMANO_TEXTO, despues=10)
    if color:
        for estilo in estilos:
            estilo.paragraph_format.line_spacing = 1.0
        estilos[0].font.color.rgb = estilos[1].font.color.rgb = AZUL
        _raya_debajo(estilos[1])
        estilos[2].paragraph_format.tab_stops.add_tab_stop(Cm(21 - 2 * margen), WD_TAB_ALIGNMENT.RIGHT)
    return doc


def _raya_debajo(estilo) -> None:
    """Raya fina bajo los títulos de sección: es un borde del párrafo, no una tabla ni una imagen."""
    borde = OxmlElement("w:pBdr")
    raya = OxmlElement("w:bottom")
    for clave, valor in (("val", "single"), ("sz", "6"), ("space", "1"), ("color", str(AZUL))):
        raya.set(qn(f"w:{clave}"), valor)
    borde.append(raya)
    propiedades = estilo.element.get_or_add_pPr()
    propiedades.insert_element_before(borde, "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc", "w:outlineLvl")


def _enlazar(parrafo, texto: str, destino: str) -> None:
    """Añade un hipervínculo en azul."""
    enlace = OxmlElement("w:hyperlink")
    enlace.set(qn("r:id"), parrafo.part.relate_to(destino, RELATIONSHIP_TYPE.HYPERLINK, is_external=True))
    run = parrafo.add_run(texto)
    run.font.color.rgb = AZUL
    enlace.append(run._r)
    parrafo._p.append(enlace)


def _escribir(parrafo, linea: Linea) -> None:
    """La línea con su negrita, cursiva, enlaces y la fecha alineada a la derecha."""

    def texto(trozo: str) -> None:
        if trozo:
            parrafo.add_run(trozo).italic = linea.cursiva or None

    resto = linea.izquierda
    if linea.negrita and resto.startswith(linea.negrita):
        parrafo.add_run(linea.negrita).bold = True
        resto = resto.removeprefix(linea.negrita)
    for visible, destino in linea.enlaces:
        antes, encontrado, despues = resto.partition(visible)
        if encontrado:
            texto(antes)
            _enlazar(parrafo, visible, destino)
            resto = despues
    texto(resto)
    if linea.fecha:
        parrafo.add_run(f"\t{linea.fecha}")


def _guardar(doc, ruta: Path) -> Path:
    """Guarda en un archivo temporal de la misma carpeta y lo renombra."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporal = tempfile.mkstemp(dir=ruta.parent, prefix=".tmp_", suffix=".docx")
    os.close(descriptor)
    try:
        doc.save(temporal)
        os.replace(temporal, ruta)
    finally:
        Path(temporal).unlink(missing_ok=True)
    return ruta


def docx_cv(secciones: list[tuple[str, list[str]]], ruta: Path, color: bool = False) -> Path:
    """.docx del CV a partir de `textos_cv`. La sección sin título es la cabecera (nombre y contacto)."""
    doc = _documento(color)
    for titulo, lineas in secciones:
        if titulo:
            doc.add_paragraph(titulo, style="Titulo CV")
        for i, linea in enumerate(lineas):
            es_nombre = not titulo and i == 0
            estilo = "Nombre CV" if es_nombre else "Vineta CV" if linea.startswith("• ") else "Texto CV"
            if color and isinstance(linea, Linea):
                _escribir(doc.add_paragraph(style=estilo), linea)
            else:
                doc.add_paragraph(linea, style=estilo)
    return _guardar(doc, Path(ruta))


def docx_carta(texto: str, ruta: Path) -> Path:
    """.docx de la carta: un párrafo por bloque separado por línea en blanco."""
    doc = _documento()
    for bloque in re.split(r"\n\s*\n", texto.strip()):
        if bloque.strip():
            doc.add_paragraph(bloque.strip(), style="Carta")
    return _guardar(doc, Path(ruta))


# --- PDF --------------------------------------------------------------------------------------


def a_pdf(ruta_docx: Path, soffice: str, timeout: int = 120) -> tuple[Path | None, Aviso | None]:
    """Convierte el .docx a PDF junto a él con LibreOffice. Error o tiempo agotado: `(None, aviso sin_pdf)`."""
    ruta_docx = Path(ruta_docx)
    destino = ruta_docx.with_suffix(".pdf")

    def sin_pdf(motivo: str) -> tuple[None, Aviso]:
        return None, Aviso(codigo="sin_pdf", mensaje=f"No se generó el PDF ({motivo}); se guardó solo el .docx.")

    try:
        # El perfil de usuario de LibreOffice va en el temporal del sistema; la salida, junto al destino
        # (misma unidad), para que `os.replace` no falle entre unidades distintas en Windows.
        with (
            tempfile.TemporaryDirectory(prefix="evaluador_lo_", ignore_cleanup_errors=True) as perfil_usuario,
            tempfile.TemporaryDirectory(
                dir=ruta_docx.parent, prefix=".tmp_pdf_", ignore_cleanup_errors=True
            ) as carpeta_salida,
        ):
            salida = Path(carpeta_salida)
            orden = [
                soffice,
                f"-env:UserInstallation={Path(perfil_usuario).as_uri()}",
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(salida),
                str(ruta_docx),
            ]
            try:
                proceso = subprocess.Popen(orden, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)  # noqa: S603
            except FileNotFoundError:
                return sin_pdf(f"no se encuentra LibreOffice: «{soffice}»")
            try:
                stdout, stderr = proceso.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                _matar_arbol(proceso)
                return sin_pdf(f"LibreOffice tardó más de {timeout} s")
            generado = salida / destino.name
            if proceso.returncode != 0 or not generado.exists():
                detalle = (stderr or stdout or "").strip().splitlines()
                return sin_pdf(
                    f"LibreOffice falló (código {proceso.returncode}){': ' + detalle[-1] if detalle else ''}"
                )
            os.replace(generado, destino)
    except OSError as error:
        return sin_pdf(f"no se pudo generar o mover el PDF: {error}")
    return destino, None


def _matar_arbol(proceso: subprocess.Popen) -> None:
    """Mata el proceso y sus hijos (en Windows `soffice.exe` lanza `soffice.bin`)."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proceso.pid)], capture_output=True, check=False)
    else:
        proceso.kill()
    proceso.communicate()


def paginas(pdf: Path) -> int:
    """Número de páginas del PDF."""
    return len(PdfReader(str(pdf)).pages)


def aviso_cv_largo(n_paginas: int, maximo: int) -> Aviso | None:
    """Aviso `cv_largo` si el CV pasa del máximo de páginas (RF-54). No se recorta solo."""
    if n_paginas <= maximo:
        return None
    return Aviso(
        codigo="cv_largo",
        mensaje=f"El CV tiene {n_paginas} páginas (máximo recomendado: {maximo}).",
    )


# --- Exportación completa ---------------------------------------------------------------------


def _con_pdf(docx: Path, soffice: str, timeout: int) -> Exportado:
    pdf, aviso = a_pdf(docx, soffice, timeout)
    resultado = Exportado(docx=docx, pdf=pdf)
    if aviso:
        resultado.avisos.append(aviso)
    return resultado


def exportar_cv(
    secciones: list[tuple[str, list[str]]],
    carpeta: Path,
    empresa: str,
    identificador: str,
    soffice: str,
    max_paginas: int = 2,
    timeout: int = 120,
    avisar: Callable[[str], None] | None = None,
    color: bool = False,
    versiones: list[tuple[str, list[tuple[str, list[str]]]]] | None = None,
    de_partida: int = 0,
) -> Exportado:
    """Guarda el .docx y el PDF del CV en `carpeta`, cuenta páginas y añade `cv_largo` si hace falta.

    `versiones` (RF-107) van de la más completa a la más corta, `(qué quita, contenido)`, y `secciones` es la de
    `de_partida`: se guarda la más completa que quepa en `max_paginas`. Sin PDF no se puede contar y se queda la
    de partida.

    `avisar` (RF-82) recibe el texto de cada paso justo antes de hacerlo: el .docx y la conversión a PDF.
    """
    if avisar:
        avisar("Guardando el CV (.docx)")
    carpeta = Path(carpeta)
    nombre = nombre_archivo("cv", empresa, identificador)
    if versiones is None:
        docx = docx_cv(secciones, carpeta / nombre, color)
        if avisar:
            avisar("Convirtiendo el CV a PDF")
        resultado = _con_pdf(docx, soffice, timeout)
        _contar(resultado)
    else:
        if avisar:
            avisar("Convirtiendo el CV a PDF")
        resultado = _ajustar(versiones, de_partida, carpeta / nombre, soffice, max_paginas, timeout, color)
    if resultado.pdf is not None and resultado.paginas is not None:
        aviso = aviso_cv_largo(resultado.paginas, max_paginas)
        if aviso:
            resultado.avisos.append(aviso)
    return resultado


def _contar(resultado: Exportado) -> None:
    if resultado.pdf is None:
        return
    try:
        resultado.paginas = paginas(resultado.pdf)
    except Exception as error:  # noqa: BLE001 - pypdf lanza varios tipos de error
        resultado.avisos.append(
            Aviso(codigo="paginas_desconocidas", mensaje=f"No se pudieron contar las páginas del PDF: {error}")
        )


def _ajustar(
    versiones: list[tuple[str, list[tuple[str, list[str]]]]],
    de_partida: int,
    ruta: Path,
    soffice: str,
    max_paginas: int,
    timeout: int,
    color: bool,
) -> Exportado:
    """Búsqueda binaria de la versión más completa que cabe: con 8 versiones, como máximo 4 conversiones a PDF.

    Vale porque cada versión está contenida en la anterior. Los intentos se hacen en una carpeta temporal y solo
    se mueve a su sitio la versión elegida.
    """
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ruta.parent, prefix=".tmp_cv_", ignore_cleanup_errors=True) as temporal:
        hechos: dict[int, Exportado] = {}
        desde, hasta = 0, len(versiones)  # la primera que cabe está en [desde, hasta]
        i = de_partida
        while desde < hasta:
            docx = docx_cv(versiones[i][1], Path(temporal) / str(i) / ruta.name, color)
            intento = hechos[i] = _con_pdf(docx, soffice, timeout)
            _contar(intento)
            if intento.paginas is None:
                break
            if intento.paginas <= max_paginas:
                hasta = i
            else:
                desde = i + 1
            i = (desde + hasta) // 2
        caben = [k for k, r in hechos.items() if r.paginas is not None and r.paginas <= max_paginas]
        if caben:
            elegida = min(caben)
        elif desde == len(versiones):  # no cabe ni la más corta
            elegida = len(versiones) - 1
        else:  # falló LibreOffice o el recuento
            elegida = de_partida
        intento = hechos[elegida]
        os.replace(intento.docx, ruta)
        resultado = Exportado(docx=ruta, paginas=intento.paginas, avisos=intento.avisos)
        if intento.pdf is not None:
            resultado.pdf = ruta.with_suffix(".pdf")
            os.replace(intento.pdf, resultado.pdf)
    quitado = [versiones[k][0] for k in range(de_partida + 1, elegida + 1) if versiones[k][1] != versiones[k - 1][1]]
    if quitado:
        mensaje = f"Para que quepa el CV se ha quitado: {'; '.join(quitado)}."
        resultado.avisos.append(Aviso(codigo="cv_recortado", mensaje=mensaje))
    return resultado


def exportar_carta(
    texto: str,
    carpeta: Path,
    empresa: str,
    identificador: str,
    soffice: str,
    timeout: int = 120,
    tipo: str = "carta",
    avisar: Callable[[str], None] | None = None,
) -> Exportado:
    """Guarda el .docx y el PDF de la carta en `carpeta`. `tipo` es `carta` o `carta_alternativa` (RF-41).

    `avisar` (RF-82) recibe el texto de cada paso justo antes de hacerlo.
    """
    nombre = "la carta alternativa" if tipo == "carta_alternativa" else "la carta"
    if avisar:
        avisar(f"Guardando {nombre} (.docx)")
    docx = docx_carta(texto, Path(carpeta) / nombre_archivo(tipo, empresa, identificador))
    if avisar:
        avisar(f"Convirtiendo {nombre} a PDF")
    return _con_pdf(docx, soffice, timeout)
