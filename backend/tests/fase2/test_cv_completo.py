"""CV más completo, con color y en inglés (D51, T47): RF-105 a RF-108, CP-261 a CP-266. Datos ficticios."""

from pathlib import Path

import pytest
import yaml
from construir import req
from docx import Document
from docx.oxml.ns import qn
from evaluador.config import Config
from evaluador.fase2 import exportar as modulo_exportar
from evaluador.fase2.cv import (
    DE_PARTIDA,
    armar_cv,
    avisos_de_textos,
    textos_cv,
    version_de_partida,
    versiones_cv,
)
from evaluador.fase2.exportar import docx_cv, exportar_cv
from evaluador.fase2.grafo import ContextoGrafo
from evaluador.fase2.modelos import CVArmado, Decision
from evaluador.fase2.servicio import abrir
from evaluador.fase2.vocabulario import cargar_vocabulario
from evaluador.llm import LLMFalso
from evaluador.modelos import Aviso
from evaluador.perfil import ErrorPerfil, cargar_perfil
from falsos import HOY, SIN_SOFFICE, escribir_resultados, oferta_fase2, pdf_falso
from pypdf import PdfWriter

DATOS = Path(__file__).parent / "datos"
PERFIL = DATOS / "perfil_cv_completo.yaml"
INGLES = "We are looking for a developer to join our team and work with the data of our clients."
AZUL = "1F3A7A"


def perfil():
    return cargar_perfil(PERFIL)


def oferta(texto="Buscamos una desarrolladora de software con experiencia en el equipo."):
    requisitos = [req("Python"), req("Certificado", ids=["cert-1"]), req("Equipo", ids=["comp-1"])]
    return oferta_fase2().model_copy(update={"texto": texto, "requisitos": requisitos})


def armar(p, idioma="es", of=None):
    of = of or oferta(INGLES if idioma == "en" else "Buscamos una desarrolladora de software.")
    return armar_cv(of, p, Config(), HOY, idioma, "desarrollo", cargar_vocabulario()), of


def puntos(secciones, titulo="Proyectos"):
    return [x for x in dict(secciones)[titulo] if x.startswith("• ")]


def cambiado(tmp_path, cambio):
    datos = yaml.safe_load(PERFIL.read_text(encoding="utf-8"))
    cambio(datos)
    ruta = tmp_path / "perfil.yaml"
    ruta.write_text(yaml.safe_dump(datos, allow_unicode=True), encoding="utf-8")
    return ruta


def test_cp261_cv_como_texto_y_como_lista():
    p = perfil()
    cv, of = armar(p)
    assert len(cv.proyectos) == 4 and len(cv.tareas["exp-dev"]) == 3
    lineas = puntos(textos_cv(cv, p, "es", None, of))
    assert "• Tres en una línea." in lineas
    assert {"• Uno A.", "• Uno B."} <= set(lineas) and "• Uno C." not in lineas  # de partida, 2 puntos
    assert len(lineas) == 7


def test_cp262_oferta_en_ingles():
    p = perfil()
    cv, of = armar(p, "en")
    secciones = dict(textos_cv(cv, p, "en", "Fictional summary.", of))
    assert secciones[""][1].startswith("Software developer")
    assert "Fictional City" in secciones[""][2]
    assert secciones["Education"] == ["Fictional degree | Universidad Ficticia | 2015"]
    assert secciones["Languages"] == ["Spanish | Native", "English | B2"]
    assert secciones["Certifications"] == ["Fictional certificate | Academia Ficticia | 2020"]
    assert secciones["Skills"] == ["Teamwork"]
    assert secciones["Experience"][0].startswith("Developer | Alfa Ficticia | Jan 2024")
    assert "• Task one." in secciones["Experience"]
    assert any(x.startswith("Warehouse assistant | ") for x in secciones["Other experience"])
    assert secciones["Projects"][0].startswith("one-fictional | ")
    assert "• One A." in secciones["Projects"]
    assert [a.codigo for a in cv.avisos] == []


def test_cp262_en_espanol_no_se_usan_las_traducciones():
    p = perfil()
    cv, of = armar(p)
    todo = " ".join(x for _, ls in textos_cv(cv, p, "es", None, of) for x in ls)
    assert "Developer" not in todo and "Fictional" not in todo


def test_cp263_falta_una_traduccion(tmp_path):
    def cambio(d):
        del d["experiencia"][0]["en"]["puesto"]
        del d["formacion"][0]["en"]
        del d["idiomas"][0]["en"]["nivel"]
        del d["contacto"]["en"]["ciudad"]

    p = cargar_perfil(cambiado(tmp_path, cambio))
    cv, of = armar(p, "en")
    secciones = dict(textos_cv(cv, p, "en", None, of))
    assert secciones["Education"][0].startswith("Grado ficticio")
    assert secciones["Experience"][0].startswith("Desarrolladora | ")
    assert secciones["Languages"][0] == "Spanish | nativo"
    [aviso] = [a for a in cv.avisos if a.codigo == "cv_sin_traducir"]
    for nombrado in ("Desarrolladora en Alfa", "Grado ficticio", "Español", "contacto"):
        assert nombrado in aviso.mensaje
    assert "Inglés" not in aviso.mensaje and "uno-ficticio" not in aviso.mensaje


@pytest.mark.parametrize("tareas", [["Only one."], ["a", "b", "c", "d", "e"]])
def test_cp263_tareas_en_con_otro_numero_es_error(tmp_path, tareas):
    ruta = cambiado(tmp_path, lambda d: d["experiencia"][0]["en"].update(tareas=tareas))
    with pytest.raises(ErrorPerfil) as error:
        cargar_perfil(ruta)
    assert "experiencia[0]" in str(error.value) and "en.tareas" in str(error.value)


def test_cp264_versiones_en_el_orden_de_los_recortes():
    p = perfil()
    cv, of = armar(p)
    versiones = [dict(c) for _, c in versiones_cv(cv, p, "es", None, of)]
    assert len(versiones) == 8 and DE_PARTIDA == 2
    completa, sin_tercero, partida = versiones[:3]
    assert len(puntos(completa.items())) == 13  # 5 proyectos: 3+3+1+3+3
    assert any("cinco-ficticio" in x for x in completa["Proyectos"])
    assert len(puntos(sin_tercero.items())) == 9 and any("cinco-ficticio" in x for x in sin_tercero["Proyectos"])
    assert not any("cinco-ficticio" in x for x in partida["Proyectos"])
    assert dict(textos_cv(cv, p, "es", None, of)) == partida
    assert "Python" in partida["Proyectos"] and "Python" not in versiones[3]["Proyectos"]
    assert "React" in " ".join(versiones[3]["Competencias técnicas"])
    assert "React" not in " ".join(versiones[4]["Competencias técnicas"])
    assert len(puntos(versiones[5].items())) == 4 and puntos(versiones[5].items(), "Experiencia")[1:]
    assert puntos(versiones[6].items(), "Experiencia") == ["• Tarea uno."]
    assert len(puntos(versiones[7].items())) == 3


def test_cp264_no_se_anade_un_proyecto_si_el_usuario_cambio_la_lista():
    p = perfil()
    cv, of = armar(p)
    cv = cv.model_copy(update={"proyectos": cv.proyectos[1:]})
    completa = dict(versiones_cv(cv, p, "es", None, of)[0][1])
    assert not any("cinco-ficticio" in x or "uno-ficticio" in x for x in completa["Proyectos"])


def _exportar(tmp_path, monkeypatch, cabe_desde, versiones=None):
    """Exporta con un LibreOffice simulado: la versión `i` cabe en 1 página si `i >= cabe_desde`."""
    versiones = versiones or [(f"paso {i}", [("", [f"v{i}"])]) for i in range(8)]
    intentos = []

    def falso(ruta_docx, soffice, timeout=120):
        i = int(Document(ruta_docx).paragraphs[0].text[1:])
        intentos.append(i)
        escritor = PdfWriter()
        for _ in range(1 if i >= cabe_desde else 2):
            escritor.add_blank_page(width=595, height=842)
        destino = Path(ruta_docx).with_suffix(".pdf")
        with destino.open("wb") as f:
            escritor.write(f)
        return destino, None

    monkeypatch.setattr(modulo_exportar, "a_pdf", falso)
    r = exportar_cv(
        versiones[DE_PARTIDA][1], tmp_path, "Empresa", "abc", "x", 1, color=True, versiones=versiones,
        de_partida=DE_PARTIDA,
    )  # fmt: skip
    return r, intentos


@pytest.mark.parametrize("cabe_desde", range(9))
def test_cp264_se_queda_la_version_mas_completa_que_cabe(tmp_path, monkeypatch, cabe_desde):
    r, intentos = _exportar(tmp_path, monkeypatch, cabe_desde)
    elegida = min(cabe_desde, 7)
    assert Document(r.docx).paragraphs[0].text == f"v{elegida}"
    assert r.pdf is not None and r.pdf.exists() and r.pdf.stem == r.docx.stem
    assert len(intentos) <= 4 and len(intentos) == len(set(intentos))
    assert sorted(f.name for f in tmp_path.iterdir()) == sorted([r.docx.name, r.pdf.name])
    codigos = [a.codigo for a in r.avisos]
    assert ("cv_recortado" in codigos) == (elegida > DE_PARTIDA)
    assert ("cv_largo" in codigos) == (cabe_desde == 8)
    for a in r.avisos:
        if a.codigo == "cv_recortado":
            assert a.mensaje.endswith(": " + "; ".join(f"paso {i}" for i in range(3, elegida + 1)) + ".")


def test_cp264_el_aviso_solo_nombra_los_pasos_que_quitaron_algo(tmp_path, monkeypatch):
    versiones = [(f"paso {i}", [("", [f"v{i}"])]) for i in range(8)]
    versiones[3] = ("paso que no quita", versiones[2][1])
    versiones[4] = ("paso 4", [("", ["v4"])])
    r, _ = _exportar(tmp_path, monkeypatch, 4, versiones)
    [aviso] = [a for a in r.avisos if a.codigo == "cv_recortado"]
    assert "paso 4" in aviso.mensaje and "no quita" not in aviso.mensaje


def test_cp264_sin_libreoffice_sale_la_version_de_partida(tmp_path, monkeypatch):
    aviso = Aviso(codigo="sin_pdf", mensaje="sin LibreOffice")
    monkeypatch.setattr(modulo_exportar, "a_pdf", lambda *a, **k: (None, aviso))
    versiones = [(f"paso {i}", [("", [f"v{i}"])]) for i in range(8)]
    r = exportar_cv(
        versiones[DE_PARTIDA][1], tmp_path, "Empresa", "abc", "x", 1, versiones=versiones, de_partida=DE_PARTIDA
    )
    assert Document(r.docx).paragraphs[0].text == "v2" and r.pdf is None
    assert [a.codigo for a in r.avisos] == ["sin_pdf"]


def _color(estilo):
    return str(estilo.font.color.rgb) if estilo.font.color.type is not None else None


def test_cp265_docx_con_los_estilos_de_rf108(tmp_path):
    p = perfil()
    cv, of = armar(p)
    doc = Document(docx_cv(textos_cv(cv, p, "es", "Resumen.", of), tmp_path / "cv.docx", color=True))
    assert not doc.tables and not doc.inline_shapes and not doc.element.xpath("//w:drawing | //w:txbxContent")
    assert round(doc.sections[0].left_margin.cm, 1) == 1.5
    assert doc.styles["Texto CV"].font.size.pt == 10
    assert _color(doc.styles["Nombre CV"]) == AZUL and _color(doc.styles["Titulo CV"]) == AZUL
    assert doc.styles["Nombre CV"].font.size.pt >= 16

    parrafos = {x.text.split("\t")[0]: x for x in doc.paragraphs}
    proyecto = parrafos["uno-ficticio | github.com/marta-ficticia/uno"]
    assert proyecto.text.endswith("\t2025") and proyecto.runs[0].text == "uno-ficticio" and proyecto.runs[0].bold
    puesto = parrafos["Desarrolladora | Alfa Ficticia"]
    assert puesto.runs[0].text == "Desarrolladora" and puesto.runs[0].bold
    assert puesto.text.endswith("\tene 2024 – actualidad")
    assert parrafos["Grado ficticio, Universidad Ficticia"].text.endswith("\t2015")
    assert parrafos["Python"].runs[0].italic
    assert doc.styles["Texto CV"].paragraph_format.tab_stops[0].alignment == 2  # derecha

    assert not any("https://" in x.text for x in doc.paragraphs)
    enlaces = doc.element.body.findall(".//" + qn("w:hyperlink"))
    destinos = [doc.part.rels[e.get(qn("r:id"))].target_ref for e in enlaces]
    assert "https://github.com/marta-ficticia/uno" in destinos and "https://marta.ejemplo.invalid" in destinos
    assert all(e.find(".//" + qn("w:color")) is not None for e in enlaces)


def test_cp266_sin_textos_el_cv_es_como_antes(tmp_path):
    p = perfil()
    sin = p.model_copy(update={"textos": None})
    cv, of = armar(sin, "en")
    secciones = textos_cv(cv, sin, "en", None, of)
    assert [a.codigo for a in cv.avisos] == ["cv_sin_traducir"]  # el aviso de antes (RF-53), sin lista
    assert dict(secciones)["Education"][0].startswith("Grado ficticio")
    assert puntos(secciones, "Projects")[0] == "• Descripción larga uno."
    assert any("https://" in x for x in dict(secciones)["Projects"])
    doc = Document(docx_cv(secciones, tmp_path / "cv.docx"))
    assert _color(doc.styles["Titulo CV"]) is None and round(doc.sections[0].left_margin.cm) == 2
    assert not any("\t" in x.text for x in doc.paragraphs)


@pytest.fixture
def servicio_en(tmp_path, monkeypatch):
    """Servicio con una oferta ya generada en inglés, sin LibreOffice ni modelo."""
    monkeypatch.setattr(modulo_exportar, "a_pdf", pdf_falso)
    ruta = cambiado(tmp_path, lambda d: d["enfoques"][0].update(competencias_sugeridas=["Puntualidad"]))
    resultados = escribir_resultados(tmp_path / "evaluacion.json")
    prohibido = LLMFalso([], nombre="prohibido")
    config = Config(soffice=SIN_SOFFICE, idioma_forzado="en")
    ctx = ContextoGrafo(cargar_perfil(ruta), config, prohibido, prohibido, cargar_vocabulario(), hoy=HOY)
    with abrir(tmp_path / "salida", perfil=ruta, resultados=resultados, config=config, contexto=ctx) as s:
        s.generar()
        s.trabajar_cola()
        yield s, s.listar()[0]["identificador"]


def editar(servicio, ident, **cambios):
    cv = CVArmado.model_validate(servicio.ver(ident)["cv"]).model_copy(update=cambios)
    return servicio.decidir(ident, Decision(accion="editar", cv=cv))


def avisos(vista, codigo):
    return [a["mensaje"] for a in vista["cv"]["avisos"] if a["codigo"] == codigo]


def test_cp263_los_avisos_se_recalculan_al_editar_el_cv(servicio_en):
    servicio, ident = servicio_en
    assert avisos(servicio.ver(ident), "cv_sin_traducir") == []
    vista = editar(servicio, ident, competencias_marcadas=["Puntualidad"])
    [aviso] = avisos(vista, "cv_sin_traducir")
    assert "Puntualidad" in aviso
    vista = editar(servicio, ident, competencias_marcadas=[])
    assert avisos(vista, "cv_sin_traducir") == []


def test_cp263_proyecto_sin_cv_se_recalcula_al_editar(tmp_path, monkeypatch):
    p = perfil()
    sin_cv = p.proyectos[0].model_copy(update={"cv": None})
    p = p.model_copy(update={"proyectos": [sin_cv, *p.proyectos[1:]]})
    cv, of = armar(p)
    assert [a.codigo for a in avisos_de_textos(cv, p, "es", of)] == ["proyecto_sin_cv"]
    quitado = cv.model_copy(update={"proyectos": [i for i in cv.proyectos if i != "proy-1"]})
    assert avisos_de_textos(quitado, p, "es", of) == []


@pytest.mark.parametrize("cuantos", [5, 6])
def test_cp264_con_5_o_mas_proyectos_del_usuario_se_recorta_a_4(tmp_path, monkeypatch, cuantos):
    p = perfil()
    p = p.model_copy(update={"proyectos": [*p.proyectos, p.proyectos[4].model_copy(update={"id": "proy-6"})]})
    cv, of = armar(p)
    cv = cv.model_copy(update={"proyectos": [f"proy-{i}" for i in range(1, cuantos + 1)]})
    versiones = versiones_cv(cv, p, "es", None, of)
    partida = version_de_partida(cv)
    assert partida == 1
    assert dict(versiones[partida][1]) == dict(textos_cv(cv, p, "es", None, of))  # la vista previa
    nombres = [x for x in dict(versiones[2][1])["Proyectos"] if "-ficticio" in x]
    assert len(nombres) == 4
    etiqueta = "el quinto proyecto" if cuantos == 5 else "2 proyectos (del quinto en adelante)"
    assert versiones[2][0] == etiqueta

    def falso(ruta_docx, soffice, timeout=120):
        texto = "\n".join(x.text for x in Document(ruta_docx).paragraphs)
        escritor = PdfWriter()
        for _ in range(2 if "cinco-ficticio" in texto else 1):
            escritor.add_blank_page(width=595, height=842)
        destino = Path(ruta_docx).with_suffix(".pdf")
        with destino.open("wb") as f:
            escritor.write(f)
        return destino, None

    monkeypatch.setattr(modulo_exportar, "a_pdf", falso)
    r = exportar_cv(
        versiones[partida][1], tmp_path, "Empresa", "abc", "x", 1, versiones=versiones, de_partida=partida
    )  # fmt: skip
    [aviso] = [a for a in r.avisos if a.codigo == "cv_recortado"]
    assert aviso.mensaje == f"Para que quepa el CV se ha quitado: {etiqueta}."


def test_cp262_empresa_traducida_opcional(tmp_path):
    ruta = cambiado(tmp_path, lambda d: d["experiencia"][0]["en"].update(empresa="Own projects"))
    p = cargar_perfil(ruta)
    cv, of = armar(p, "en")
    secciones = dict(textos_cv(cv, p, "en", None, of))
    assert secciones["Experience"][0].startswith("Developer | Own projects | ")
    assert "Beta Logística Ficticia" in secciones["Other experience"][0]  # sin `en.empresa`, la de siempre
    assert cv.avisos == []
    cv, of = armar(p)
    assert "Alfa Ficticia" in dict(textos_cv(cv, p, "es", None, of))["Experiencia"][0]
