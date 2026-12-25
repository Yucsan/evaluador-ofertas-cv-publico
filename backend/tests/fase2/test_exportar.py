"""Tests de la exportación (T23, RF-54 y RF-55). Datos ficticios; los archivos van solo a `tmp_path`."""

import shutil
import unicodedata
from datetime import date
from pathlib import Path

import pytest
from construir import req
from docx import Document
from evaluador.config import Config
from evaluador.fase2 import exportar
from evaluador.fase2.cv import armar_cv, textos_cv
from evaluador.fase2.exportar import (
    a_pdf,
    aviso_cv_largo,
    docx_carta,
    docx_cv,
    exportar_carta,
    exportar_cv,
    nombre_archivo,
    paginas,
)
from evaluador.fase2.modelos import OfertaFase2
from evaluador.perfil import cargar_perfil
from pypdf import PdfReader, PdfWriter

PERFIL = cargar_perfil(Path(__file__).parent / "datos" / "perfil_cv.yaml")
CONFIG = Config()
SOFFICE = CONFIG.soffice
hay_soffice = shutil.which(SOFFICE) is not None or Path(SOFFICE).exists()
libreoffice = pytest.mark.libreoffice
sin_soffice = pytest.mark.skipif(not hay_soffice, reason="LibreOffice (soffice) no está disponible")


def _normalizar(texto: str) -> str:
    """Espacios normalizados y ligaduras/compatibilidad unificadas, para comparar .docx y PDF."""
    return " ".join(unicodedata.normalize("NFKC", texto).split())


def _texto_docx(ruta: Path) -> str:
    return _normalizar("\n".join(p.text for p in Document(str(ruta)).paragraphs))


def _texto_pdf(ruta: Path) -> str:
    return _normalizar("\n".join(p.extract_text() for p in PdfReader(str(ruta)).pages))


def _secciones_cv():
    oferta = OfertaFase2(
        identificador="abc123def456",
        numero=1,
        empresa="Empresa Ficticia",
        url=None,
        puesto="Desarrollador",
        texto="Oferta ficticia.",
        color="verde",
        puntuacion=90,
        requisitos=[req("Python")],
        modo_comparacion="codigo",
    )
    cv = armar_cv(oferta, PERFIL, CONFIG, date(2026, 12, 14))
    return textos_cv(cv, PERFIL, "es", resumen="Resumen ficticio de la persona candidata.")


# --- CP-119 ---------------------------------------------------------------------------------


def test_cp119_nombre_archivo_cafe_co():
    assert nombre_archivo("cv", "Café & Co", "abc123def456") == "cv_cafe_co_abc123def456.docx"


def test_cp119_nombre_archivo_carta_sin_guiones_bajos_repetidos():
    assert nombre_archivo("carta", "  Ñandú -- S.L.  ", "abc123def456", "pdf") == "carta_nandu_s_l_abc123def456.pdf"


# --- .docx ----------------------------------------------------------------------------------


def test_cp115_docx_cv_una_columna_sin_tablas_ni_imagenes(tmp_path):
    ruta = docx_cv(_secciones_cv(), tmp_path / "cv.docx")
    doc = Document(str(ruta))
    assert doc.tables == []
    assert len(doc.inline_shapes) == 0
    seccion = doc.sections[0]
    assert round(seccion.left_margin.cm, 1) == 2.0
    assert round(seccion.top_margin.cm, 1) == 2.0
    texto = _texto_docx(ruta)
    assert PERFIL.contacto is not None
    assert PERFIL.contacto.nombre in texto
    assert "Experiencia" in texto
    assert "•" in texto


def test_cp115_docx_no_deja_archivos_temporales(tmp_path):
    docx_cv(_secciones_cv(), tmp_path / "cv.docx")
    assert [p.name for p in tmp_path.iterdir()] == ["cv.docx"]


def test_cp115_docx_carta_un_parrafo_por_bloque(tmp_path):
    ruta = docx_carta(
        "Hola,\n\nPrimer párrafo.\n\nSegundo párrafo.\n\nSaludos,\n\nPersona Ficticia", tmp_path / "c.docx"
    )
    parrafos = [p.text for p in Document(str(ruta)).paragraphs if p.text]
    assert parrafos == ["Hola,", "Primer párrafo.", "Segundo párrafo.", "Saludos,", "Persona Ficticia"]


# --- páginas y avisos -----------------------------------------------------------------------


def _pdf_con_paginas(ruta: Path, n: int) -> Path:
    escritor = PdfWriter()
    for _ in range(n):
        escritor.add_blank_page(width=595, height=842)
    with ruta.open("wb") as f:
        escritor.write(f)
    return ruta


def test_cp117_paginas_cuenta_las_del_pdf(tmp_path):
    assert paginas(_pdf_con_paginas(tmp_path / "a.pdf", 3)) == 3


def test_cp117_aviso_cv_largo_solo_si_pasa_del_maximo():
    assert aviso_cv_largo(2, 2) is None
    aviso = aviso_cv_largo(3, 2)
    assert aviso is not None
    assert aviso.codigo == "cv_largo"


# --- PDF ------------------------------------------------------------------------------------


def test_cp116_sin_soffice_se_guarda_el_docx_y_aviso_sin_pdf(tmp_path):
    resultado = exportar_cv(
        _secciones_cv(), tmp_path, "Empresa Ficticia", "abc123def456", "no-existe-soffice-xyz", CONFIG.cv_max_paginas
    )
    assert resultado.docx == tmp_path / "cv_empresa_ficticia_abc123def456.docx"
    assert resultado.docx.exists()
    assert resultado.pdf is None
    assert resultado.paginas is None
    assert [a.codigo for a in resultado.avisos] == ["sin_pdf"]
    assert "no-existe-soffice-xyz" in resultado.avisos[0].mensaje


def test_cp116_a_pdf_sin_soffice_devuelve_aviso(tmp_path):
    docx = docx_cv(_secciones_cv(), tmp_path / "cv.docx")
    pdf, aviso = a_pdf(docx, "no-existe-soffice-xyz")
    assert pdf is None
    assert aviso is not None
    assert aviso.codigo == "sin_pdf"
    assert docx.exists()


def test_cp116_carta_sin_soffice(tmp_path):
    resultado = exportar_carta("Hola.\n\nCuerpo.\n\nAdiós.", tmp_path, "Empresa Ficticia", "abc123def456", "no-existe")
    assert resultado.docx.name == "carta_empresa_ficticia_abc123def456.docx"
    assert resultado.pdf is None
    assert [a.codigo for a in resultado.avisos] == ["sin_pdf"]


@libreoffice
@sin_soffice
def test_cp115_texto_del_docx_y_del_pdf_coincide(tmp_path):
    docx = docx_cv(_secciones_cv(), tmp_path / "cv.docx")
    pdf, aviso = a_pdf(docx, SOFFICE)
    assert aviso is None
    assert pdf == tmp_path / "cv.pdf"
    assert _texto_docx(docx) == _texto_pdf(pdf)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["cv.docx", "cv.pdf"]


@libreoffice
@sin_soffice
def test_cp117_cv_de_tres_paginas_avisa_cv_largo(tmp_path):
    lineas = [f"• Tarea ficticia número {i} con texto de relleno para ocupar espacio." for i in range(100)]
    resultado = exportar_cv(
        [("Experiencia", lineas)], tmp_path, "Empresa Ficticia", "abc123def456", SOFFICE, CONFIG.cv_max_paginas
    )
    assert resultado.pdf is not None
    assert resultado.paginas >= 3
    assert [a.codigo for a in resultado.avisos] == ["cv_largo"]


@libreoffice
@sin_soffice
def test_cp117_cv_corto_no_avisa(tmp_path):
    resultado = exportar_cv(
        _secciones_cv(), tmp_path, "Empresa Ficticia", "abc123def456", SOFFICE, CONFIG.cv_max_paginas
    )
    assert resultado.paginas is not None
    assert resultado.paginas <= 2
    assert resultado.avisos == []


@libreoffice
@sin_soffice
def test_cp116_carta_con_pdf(tmp_path):
    resultado = exportar_carta("Hola.\n\nCuerpo.\n\nAdiós.", tmp_path, "Café & Co", "abc123def456", SOFFICE)
    assert resultado.pdf == tmp_path / "carta_cafe_co_abc123def456.pdf"
    assert resultado.pdf.exists()
    assert resultado.avisos == []


@libreoffice
@sin_soffice
def test_cp116_fallo_al_mover_el_pdf_da_sin_pdf_y_conserva_el_docx(tmp_path, monkeypatch):
    def falla(origen, destino):
        raise OSError(17, "Imposible mover el archivo a otra unidad de disco")

    monkeypatch.setattr(exportar.os, "replace", falla)
    docx = tmp_path / "cv.docx"
    # El .docx se guarda con `os.replace`: se escribe antes de aplicar el fallo.
    monkeypatch.undo()
    docx_cv(_secciones_cv(), docx)
    monkeypatch.setattr(exportar.os, "replace", falla)
    pdf, aviso = a_pdf(docx, SOFFICE)
    assert pdf is None
    assert aviso is not None
    assert aviso.codigo == "sin_pdf"
    assert docx.exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["cv.docx"]


def test_cp115_pdf_ilegible_no_lanza_y_avisa(tmp_path, monkeypatch):
    def hay_pdf(ruta, soffice, timeout=120):
        pdf = ruta.with_suffix(".pdf")
        pdf.write_bytes(b"no es un pdf")
        return pdf, None

    monkeypatch.setattr(exportar, "a_pdf", hay_pdf)
    resultado = exportar_cv(_secciones_cv(), tmp_path, "Empresa Ficticia", "abc123def456", "x")
    assert resultado.paginas is None
    assert [a.codigo for a in resultado.avisos] == ["paginas_desconocidas"]
