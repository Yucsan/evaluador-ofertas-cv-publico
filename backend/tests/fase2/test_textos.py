"""Textos fijos y CV en 1 página (D50, T45): RF-100 a RF-104, CP-249 a CP-260. Datos ficticios."""

from pathlib import Path

import pytest
import yaml
from construir import req
from docx import Document
from evaluador import prompts
from evaluador.config import Config
from evaluador.fase2 import exportar as modulo_exportar
from evaluador.fase2.cv import armar_cv, ordenar_proyectos, textos_cv
from evaluador.fase2.grafo import ContextoGrafo
from evaluador.fase2.modelos import Decision
from evaluador.fase2.servicio import ErrorServicio, abrir
from evaluador.fase2.textos import textos_fijos
from evaluador.fase2.vocabulario import cargar_vocabulario
from evaluador.llm import LLMFalso
from evaluador.perfil import ErrorPerfil, cargar_perfil
from falsos import (
    HOY,
    SIN_SOFFICE,
    carta_ok,
    contexto,
    escribir_resultados,
    guardian_no,
    oferta_fase2,
    pdf_falso,
    resumen_ok,
)
from pypdf import PdfWriter

PERFIL = Path(__file__).parent / "datos" / "perfil_textos.yaml"


def perfil():
    return cargar_perfil(PERFIL)


def oferta(texto="Buscamos una desarrolladora de software con experiencia en el equipo.", requisitos=None, **cambios):
    base = oferta_fase2()
    cambios.setdefault("puesto", "Desarrolladora de software")
    cambios["requisitos"] = [req("Python")] if requisitos is None else requisitos
    return base.model_copy(update={"texto": texto, **cambios})


def modelo_prohibido():
    def calculo(sistema, usuario, esquema):
        raise AssertionError("no se puede llamar al modelo")

    return LLMFalso(calculo, nombre="prohibido")


@pytest.fixture
def servicio(tmp_path, monkeypatch):
    monkeypatch.setattr(modulo_exportar, "a_pdf", pdf_falso)
    resultados = escribir_resultados(tmp_path / "evaluacion.json")
    prohibido = modelo_prohibido()
    ctx = ContextoGrafo(
        perfil(), Config(soffice=SIN_SOFFICE), prohibido, prohibido, cargar_vocabulario(), hoy=HOY
    )
    s = abrir(tmp_path / "salida", perfil=PERFIL, resultados=resultados, config=ctx.config, contexto=ctx)
    yield s
    s.cerrar()


def generar(s):
    s.generar()
    s.trabajar_cola()
    return s.listar()[0]["identificador"]


def test_cp249_sin_textos_se_genera_como_antes(tmp_path):
    resultados = escribir_resultados(tmp_path / "evaluacion.json")
    redactor = LLMFalso([carta_ok(), resumen_ok()])
    ctx = contexto(redactor, guardian_no())
    sin = Path(__file__).parent / "datos" / "perfil_servicio.yaml"
    with abrir(tmp_path / "s", perfil=sin, resultados=resultados, config=ctx.config, contexto=ctx) as s:
        ident = generar(s)
        vista = s.ver(ident)
    assert vista["carta"]["versiones"][0]["contenido"]["parrafos"]
    assert vista["textos_fijos"] is False
    assert prompts.PROMPT_CARTA  # el redactor se ha usado


def test_cp250_con_textos_no_llama_al_modelo_y_queda_lista(servicio):
    ident = generar(servicio)
    vista = servicio.ver(ident)
    assert vista["estado"] == "en_revision" and vista["textos_fijos"] is True
    assert vista["carta"]["estado"] == "lista" and vista["carta_alternativa"] is None
    texto = vista["carta"]["texto"]
    assert texto.startswith("Hola, equipo de ")
    assert texto.endswith("Un saludo,\n\nMarta Ejemplo Quiroga")
    assert vista["resumen"]["texto"] == "Resumen ficticio de desarrollo."


def test_cp250_editar_y_aprobar_no_llaman_al_modelo(servicio):
    ident = generar(servicio)
    servicio.decidir(ident, Decision(accion="editar", destino="carta", texto="Domino Go y 20 años de Rust."))
    vista = servicio.ver(ident)
    assert vista["carta"]["texto"] == "Domino Go y 20 años de Rust."
    assert vista["avisos"]["carta"] == [] and not vista["requiere_confirmar"]
    assert servicio.decidir(ident, Decision(accion="aprobar"))["estado"] == "aprobada"
    assert servicio.decidir(ident, Decision(accion="reabrir"))["estado"] == "en_revision"


def test_cp250_rehacer_una_oferta_generada_en_el_modo_anterior(tmp_path):
    resultados = escribir_resultados(tmp_path / "evaluacion.json")
    ctx = contexto(LLMFalso([carta_ok(), resumen_ok()]), guardian_no())
    datos = yaml.safe_load(PERFIL.read_text(encoding="utf-8"))
    datos.pop("textos")
    antiguo = tmp_path / "antiguo.yaml"
    antiguo.write_text(yaml.safe_dump(datos, allow_unicode=True), encoding="utf-8")
    with abrir(tmp_path / "s", perfil=antiguo, resultados=resultados, config=ctx.config, contexto=ctx) as s:
        ident = generar(s)
        s.elegir_sesion(perfil=PERFIL)
        s.generar(rehacer=True)
        s.trabajar_cola()
        vista = s.ver(ident)
    assert vista["estado"] == "en_revision" and isinstance(vista["carta"]["versiones"][-1]["contenido"], str)


def test_cp251_oferta_en_ingles_usa_los_textos_en():
    en = oferta("We are looking for a developer to join our team and work with the data of our clients.")
    carta, resumen, idioma = textos_fijos(en, perfil(), "desarrollo")
    assert idioma == "en"
    assert carta.startswith(f"Dear {en.empresa} team,\n\nI am applying for the {en.puesto} role.\n\n")
    assert "I am a fictional developer." in carta and "{" not in carta
    assert resumen == "Fictional development summary."


@pytest.mark.parametrize("empresa", ["Desconocida", "", "  desconocida "])
def test_cp252_empresa_desconocida(empresa):
    carta, _, _ = textos_fijos(oferta(empresa=empresa), perfil(), "desarrollo")
    assert carta.startswith("Hola:\n\n")
    assert "desconocida" not in carta.lower()
    assert "{empresa}" not in carta


def test_cp253_enfoque_sin_proyectos():
    carta, resumen, _ = textos_fijos(oferta(), perfil(), "operario")
    assert "Tengo experiencia en almacén." in carta and "Hice" not in carta
    assert resumen is None


def test_cp254_orden_de_los_proyectos():
    p = perfil()
    ids = [x.id for x in ordenar_proyectos(p, oferta("Con React y Express.", requisitos=[]))]
    # react y express: 1 punto cada uno; a igualdad, el más reciente (2023 antes que 2022).
    assert ids == ["proy-panel", "proy-api", "proy-datos", "proy-viejo"]
    obligatorio = [req("SQL", ids=["sql"])]
    ids = [x.id for x in ordenar_proyectos(p, oferta("Con React.", requisitos=obligatorio))]
    assert ids[:2] == ["proy-datos", "proy-panel"]  # la obligatoria vale doble
    ids = [x.id for x in ordenar_proyectos(p, oferta("Con Python, Express y React.", requisitos=[]))]
    assert ids[0] == "proy-api"  # dos tecnologías
    carta, _, _ = textos_fijos(oferta("Con Python y Express, equipo."), p, "desarrollo")
    assert "Hice una API ficticia para Casa Ficticia SL." in carta
    assert carta.count("Hice") == 2
    assert carta.index("una API") < carta.index("análisis")


def test_cp255_express_en_minusculas_no_cuenta():
    ids = [x.id for x in ordenar_proyectos(perfil(), oferta("I want to express my interest.", requisitos=[]))]
    assert ids == ["proy-datos", "proy-panel", "proy-api", "proy-viejo"]  # solo por fecha


def test_cp256_cv_con_proyectos_cortos_y_aviso():
    p = perfil()
    of = oferta("Con SQL y React en el equipo de la empresa.", requisitos=[])
    cv = armar_cv(of, p, Config(), HOY, "es", "desarrollo", cargar_vocabulario())
    assert cv.proyectos == ["proy-datos", "proy-panel", "proy-api", "proy-viejo"]
    assert all(len(t) <= 3 for t in cv.tareas.values())
    lineas = dict(textos_cv(cv, p, "es", None, of))["Proyectos"]
    assert "• Panel corto." in lineas and "• API corta." in lineas
    assert "• Descripción larga de los datos." in lineas
    assert [a for a in cv.avisos if a.codigo == "proyecto_sin_cv" and "datos-ficticio" in a.mensaje]


def test_cp256_maximo_24_tecnologias_las_relevantes_primero():
    p = perfil()
    extra = [p.tecnologias[0].model_copy(update={"id": f"t{i}", "nombre": f"Tec{i}"}) for i in range(30)]
    p = p.model_copy(update={"tecnologias": [*extra, *p.tecnologias]})
    cv = armar_cv(oferta("Con SQL.", requisitos=[]), p, Config(), HOY, "es", "desarrollo", cargar_vocabulario())
    assert len(cv.tecnologias) == 24 and cv.tecnologias[0] == "sql"


def _pdf_de(paginas_segun):
    intentos = []

    def falso(ruta_docx, soffice, timeout=120):
        texto = "\n".join(p.text for p in Document(ruta_docx).paragraphs)
        intentos.append(texto)
        destino = Path(ruta_docx).with_suffix(".pdf")
        escritor = PdfWriter()
        for _ in range(paginas_segun(texto)):
            escritor.add_blank_page(width=595, height=842)
        with destino.open("wb") as f:
            escritor.write(f)
        return destino, None

    return falso, intentos


def test_cp257_se_recorta_hasta_una_pagina(servicio, monkeypatch):
    ident = generar(servicio)
    falso, intentos = _pdf_de(lambda t: 2 if "Tarea ficticia dos." in t else 1)
    monkeypatch.setattr(modulo_exportar, "a_pdf", falso)
    vista = servicio.decidir(ident, Decision(accion="aprobar"))
    cv = [t for t in intentos if "Desarrolladora de software" in t]
    assert 1 < len(cv) <= 4  # intentos acotados
    exportado = next(servicio.salida.glob("cv_*.docx"))
    assert "Tarea ficticia dos." not in "\n".join(p.text for p in Document(exportado).paragraphs)
    codigos = [a["codigo"] for a in vista["avisos_exportacion"]]
    assert "cv_largo" not in codigos and "cv_recortado" in codigos


def test_cp257_aviso_si_no_cabe(servicio, monkeypatch):
    ident = generar(servicio)
    falso, _ = _pdf_de(lambda t: 2)
    monkeypatch.setattr(modulo_exportar, "a_pdf", falso)
    vista = servicio.decidir(ident, Decision(accion="aprobar"))
    assert "cv_largo" in [a["codigo"] for a in vista["avisos_exportacion"]]


def test_cp258_pedir_cambios_se_rechaza(servicio):
    ident = generar(servicio)
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion="cambios", destino="carta", comentario="más corta"))
    assert error.value.codigo_http == 409 and "textos fijos" in error.value.mensaje


def test_cp259_cambiar_el_enfoque_rehace_los_textos(servicio):
    ident = generar(servicio)
    vista = servicio.decidir(ident, Decision(accion="enfoque", enfoque="operario"))
    assert "Tengo experiencia en almacén." in vista["carta"]["texto"]
    assert vista["resumen"]["estado"] == "fallida" and vista["resumen"]["texto"] is None
    assert vista["cv"]["proyectos"] == []
    assert "sin_resumen" in [a["codigo"] for a in vista["cv"]["avisos"]]
    vista = servicio.decidir(ident, Decision(accion="enfoque", enfoque="desarrollo"))
    assert "Soy desarrolladora ficticia." in vista["carta"]["texto"]
    assert vista["resumen"]["texto"] == "Resumen ficticio de desarrollo."


@pytest.mark.parametrize(
    ("cambio", "ubicacion"),
    [
        (lambda d: d["textos"].update(apertrua={}), "textos.apertrua"),
        (lambda d: d["textos"]["saludo"].update(fr="x"), "textos.saludo.fr"),
        (lambda d: d["proyectos"][0]["cv"].update(fr="x"), "proyectos[0].cv.fr"),
        (lambda d: d["proyectos"][0]["carta"].update(fr="x"), "proyectos[0].carta.fr"),
        (lambda d: d["textos"]["resumen"].update(inventado={"es": "a", "en": "b"}), "textos.resumen.inventado"),
    ],
)
def test_cp260_clave_desconocida_es_error(tmp_path, cambio, ubicacion):
    datos = yaml.safe_load(PERFIL.read_text(encoding="utf-8"))
    cambio(datos)
    ruta = tmp_path / "p.yaml"
    ruta.write_text(yaml.safe_dump(datos, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ErrorPerfil) as error:
        cargar_perfil(ruta)
    assert ubicacion in str(error.value)


def test_cp267_el_proyecto_destacado_sale_siempre_pero_manda_la_tecnologia():
    p = perfil()
    una = oferta("Con Python, equipo.", requisitos=[])
    dos = oferta("Con React y Express.", requisitos=[])
    tres = oferta("Con SQL, React y Express.", requisitos=[])
    assert "proy-viejo" not in [x.id for x in ordenar_proyectos(p, tres)][:3]
    next(x for x in p.proyectos if x.id == "proy-viejo").destacado = True
    # Con un proyecto de la tecnología, el destacado va segundo; con dos o tres, tercero.
    assert [x.id for x in ordenar_proyectos(p, una)][:2] == ["proy-api", "proy-viejo"]
    assert [x.id for x in ordenar_proyectos(p, dos)][:3] == ["proy-panel", "proy-api", "proy-viejo"]
    assert [x.id for x in ordenar_proyectos(p, tres)].index("proy-viejo") == 2
    assert len(ordenar_proyectos(p, tres)) == len(p.proyectos)


def test_cp268_formacion_con_fechas_y_ciudad_en_negrita():
    p = perfil()
    of = oferta("Con SQL.", requisitos=[])
    f = p.formacion[0]
    cv = armar_cv(of, p, Config(), HOY, "es", "desarrollo", cargar_vocabulario())
    cv = cv.model_copy(update={"formacion": [f.id]})

    def linea():
        return next(x for x in dict(textos_cv(cv, p, "es", None, of))["Formación"])

    assert linea().fecha == str(f.anio)
    f.desde, f.hasta, f.ciudad = "2023-09", "2025-09", "Villaficticia"
    assert linea().fecha == "sep 2023 – sep 2025"
    assert linea().negrita == linea().izquierda == f"{f.titulo}, {f.centro}, Villaficticia"
    f.desde, f.hasta = "2023", None
    assert linea().fecha == f"2023 – {f.anio}"
