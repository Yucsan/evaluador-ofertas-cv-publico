"""Tests del CV armado con enfoques (T39, D46, RF-83 a RF-87).

Cubre CP-186 (actualizado), CP-194, CP-206 a CP-213, CP-217 y CP-218. Datos ficticios, sin LLM.
"""

import json
from datetime import date
from pathlib import Path

import pytest
from construir import req
from evaluador.config import Config
from evaluador.fase2.cv import armar_cv, elementos_perfil, secciones_cv, textos_cv
from evaluador.fase2.modelos import CVArmado, OfertaFase2
from evaluador.fase2.vocabulario import cargar_vocabulario
from evaluador.perfil import cargar_perfil

DATOS = Path(__file__).parent / "datos"
PERFIL = cargar_perfil(DATOS / "perfil_enfoques.yaml")
HOY = date(2026, 12, 14)
LIMITES = Config()
VOCABULARIO = cargar_vocabulario()


def oferta(requisitos, puesto="Desarrollador") -> OfertaFase2:
    return OfertaFase2(
        identificador="abc123def456",
        numero=1,
        empresa="Empresa Ficticia",
        url=None,
        puesto=puesto,
        texto="Oferta ficticia.",
        color="verde",
        puntuacion=90,
        requisitos=requisitos,
        modo_comparacion="codigo",
    )


def con_enfoque(perfil, id_, **cambios):
    enfoques = [e.model_copy(update=cambios) if e.id == id_ else e for e in perfil.enfoques]
    return perfil.model_copy(update={"enfoques": enfoques})


def arma(of, perfil=PERFIL, enfoque=None):
    return armar_cv(of, perfil, LIMITES, HOY, "es", enfoque, VOCABULARIO)


def titulos(cv, perfil=PERFIL, of=None):
    return [t for t, _ in textos_cv(cv, perfil, "es", "Resumen ficticio.", of)]


# --- CP-194: un perfil sin enfoques sale igual que antes ----------------------------------------------


def test_cp194_perfil_sin_enfoques_sale_exactamente_como_antes():
    """El dorado se generó con el código de D44, antes de tocar nada de D46."""
    dorado = json.loads((DATOS / "cv_sin_enfoques_dorado.json").read_text(encoding="utf-8"))
    perfil = cargar_perfil(DATOS / "perfil_sin_enfoques.yaml")
    assert not perfil.enfoques
    requisitos = [
        req("Python", ids=["python"]),
        req("SQL", ids=["sql"], tipo="deseable"),
        req("Trabajo en equipo", ids=["trabajo-equipo"], tipo="deseable"),
        req("Go", "hueco"),
    ]
    of = oferta(requisitos, puesto="Programador de datos")
    cv = armar_cv(of, perfil, LIMITES, HOY, "es")
    datos = cv.model_dump(mode="json")
    nuevos = {
        "enfoque": None,
        "enfoque_detectado": None,
        "puntuacion_enfoque": None,
        "titular_editado": None,
        "sin_titular": False,
        "competencias": [],
        "competencias_marcadas": [],
    }
    for clave, valor in nuevos.items():
        assert datos.pop(clave) == valor
    assert datos == dorado["cv"]  # mismos ids, tareas y compactos
    actuales = [[c, t, lineas] for c, t, lineas in secciones_cv(cv, perfil, "es", "Resumen ficticio.", of)]
    assert actuales == dorado["secciones"]  # mismas secciones, orden y textos
    assert "Competencias" not in [t for _, t, _ in actuales]


def test_cp194_perfil_sin_enfoques_solo_el_titular_es_editable():
    perfil = cargar_perfil(DATOS / "perfil_sin_enfoques.yaml")
    of = oferta([req("Python", ids=["python"])])
    cv = armar_cv(of, perfil, LIMITES, HOY).model_copy(update={"titular_editado": "Programadora de datos"})
    assert textos_cv(cv, perfil, "es", oferta=of)[0][1][1] == "Programadora de datos"
    cv = cv.model_copy(update={"sin_titular": True})
    assert len(textos_cv(cv, perfil, "es", oferta=of)[0][1]) == 2  # nombre y datos de contacto


def test_cp194_cv_de_perfil_sin_enfoques_ignora_competencias_guardadas():
    perfil = cargar_perfil(DATOS / "perfil_sin_enfoques.yaml")
    cv = armar_cv(oferta([req("Python", ids=["python"])]), perfil, LIMITES, HOY)
    antiguo = cv.model_copy(update={"competencias": ["trabajo-equipo"], "competencias_marcadas": ["Otra"]})
    assert "Competencias" not in titulos(antiguo, perfil)


# --- Enfoque elegido y detectado ----------------------------------------------------------------------


def test_rf85_el_cv_guarda_el_enfoque_detectado_su_puntuacion_y_el_elegido():
    of = oferta([req("Almacén", ids=["comp-equipo"])], puesto="Mozo de almacén")
    cv = arma(of)
    assert (cv.enfoque, cv.enfoque_detectado, cv.puntuacion_enfoque) == ("operario", "operario", 4)
    cv = arma(of, enfoque="desarrollo")
    assert (cv.enfoque, cv.enfoque_detectado, cv.puntuacion_enfoque) == ("desarrollo", "operario", 4)


def test_rf83_un_enfoque_que_no_existe_es_un_error():
    with pytest.raises(ValueError, match="(?i)existe"):
        arma(oferta([req("Python")]), enfoque="inventado")


# --- Reparto de puestos (RF-84) -----------------------------------------------------------------------


def test_cp206_operario_electricista_en_experiencia_con_tareas_y_desarrollo_en_otras():
    cv = arma(oferta([req("Almacén", ids=["comp-equipo"])], puesto="Mozo de almacén"))
    assert cv.experiencia == ["exp-almacen", "exp-electricidad"]
    assert cv.otras == ["exp-dev"]
    assert "exp-electricidad" in cv.tareas and "exp-dev" not in cv.tareas
    secciones = {c: lineas for c, _, lineas in secciones_cv(cv, PERFIL, "es")}
    assert "• Tendido de cableado en obra." in secciones["experiencia"]
    assert secciones["otras"] == ["Desarrolladora | Alfa Ficticia | ene 2024 – actualidad"]  # una línea, sin tareas


def test_cp207_enfoque_sin_principales_todo_en_experiencia_sin_otras():
    perfil = con_enfoque(PERFIL, "operario", principales=[])
    cv = arma(oferta([req("Almacén", ids=["comp-equipo"])], puesto="Mozo de almacén"), perfil)
    assert cv.experiencia == ["exp-dev", "exp-almacen", "exp-electricidad"]  # del más reciente al más antiguo
    assert cv.otras == []
    assert "Otras experiencias" not in titulos(cv, perfil)


def test_rf84_si_otras_no_esta_en_secciones_esos_puestos_no_salen():
    perfil = con_enfoque(PERFIL, "operario", secciones=["experiencia", "idiomas"])
    cv = arma(oferta([req("Almacén", ids=["comp-equipo"])], puesto="Mozo de almacén"), perfil)
    assert cv.otras == []
    lineas = [linea for _, ls in textos_cv(cv, perfil, "es") for linea in ls]
    assert not any("Desarrolladora" in linea for linea in lineas)


def test_rf84_elementos_perfil_reparte_segun_el_enfoque():
    operario = PERFIL.enfoques[1]
    elementos = elementos_perfil(PERFIL, operario)
    assert [e["id"] for e in elementos["experiencia"]] == ["exp-almacen", "exp-electricidad"]
    assert [e["id"] for e in elementos["otras"]] == ["exp-dev"]
    assert elementos["proyectos"] == []  # el enfoque no tiene la sección


# --- Secciones (RF-83) --------------------------------------------------------------------------------


def test_cp208_enfoque_sin_proyectos_no_tiene_la_seccion():
    cv = arma(oferta([req("Python")]), enfoque="operario")
    assert "Proyectos" not in titulos(cv)
    assert cv.proyectos == []
    assert "Proyectos" in titulos(arma(oferta([req("Python")]), enfoque="desarrollo"))


def test_cp209_secciones_en_el_orden_del_enfoque():
    of = oferta([req("Python", ids=["python"])])
    cv = arma(of, enfoque="desarrollo")
    assert titulos(cv, of=of) == [
        "",
        "Resumen profesional",
        "Formación",
        "Competencias técnicas",
        "Proyectos",
        "Experiencia",
        "Otras experiencias",
        "Idiomas",
    ]
    perfil = con_enfoque(PERFIL, "desarrollo", secciones=["idiomas", "experiencia", "formacion"])
    cv = arma(of, perfil, "desarrollo")
    assert titulos(cv, perfil, of) == ["", "Resumen profesional", "Idiomas", "Experiencia", "Formación"]


def test_rf83_enfoque_sin_secciones_usa_el_orden_de_rf49_sin_competencias():
    perfil = con_enfoque(PERFIL, "desarrollo", secciones=None)
    of = oferta([req("Python", ids=["python"]), req("Equipo", ids=["comp-equipo"])])
    cv = arma(of, perfil, "desarrollo")
    assert titulos(cv, perfil, of) == [
        "", "Resumen profesional", "Formación", "Competencias técnicas", "Proyectos",
        "Experiencia", "Otras experiencias", "Idiomas",
    ]  # fmt: skip
    assert cv.competencias == []


def test_cp210_tecnologias_relevantes_sin_ninguna_relevante_no_sale_la_seccion():
    perfil = con_enfoque(PERFIL, "desarrollo", tecnologias="relevantes")
    cv = arma(oferta([req("Equipo", ids=["comp-equipo"])]), perfil, "desarrollo")
    assert cv.tecnologias == []
    assert "Competencias técnicas" not in titulos(cv, perfil)


def test_rf87_tecnologias_relevantes_solo_las_que_respaldan_un_requisito():
    perfil = con_enfoque(PERFIL, "desarrollo", tecnologias="relevantes")
    cv = arma(oferta([req("React", ids=["react"]), req("SQL", "hueco")]), perfil, "desarrollo")
    assert cv.tecnologias == ["react"]


def test_cp211_tecnologias_ninguna_no_sale_aunque_este_en_secciones():
    perfil = con_enfoque(PERFIL, "desarrollo", tecnologias="ninguna")
    cv = arma(oferta([req("Python", ids=["python"])]), perfil, "desarrollo")
    assert "tecnologias" in perfil.enfoques[0].secciones
    assert cv.tecnologias == [] and "Competencias técnicas" not in titulos(cv, perfil)


# --- Titular (RF-81, RF-86) ---------------------------------------------------------------------------


def _cabecera(cv, perfil=PERFIL, of=None):
    return textos_cv(cv, perfil, "es", oferta=of)[0][1]


def test_rf81_titular_del_enfoque_con_tecnologias_relevantes():
    of = oferta([req("Python", ids=["python"])])
    cabecera = _cabecera(arma(of, enfoque="desarrollo"), of=of)
    assert cabecera[1] == "Desarrolladora de software | Python"
    assert "Titular antiguo" not in " ".join(cabecera)


def test_rf86_las_tecnologias_del_titular_solo_si_el_enfoque_tiene_la_seccion():
    perfil = con_enfoque(PERFIL, "desarrollo", tecnologias="ninguna")
    of = oferta([req("Python", ids=["python"])])
    assert _cabecera(arma(of, perfil, "desarrollo"), perfil, of)[1] == "Desarrolladora de software"
    perfil = con_enfoque(PERFIL, "desarrollo", secciones=["experiencia"])
    assert _cabecera(arma(of, perfil, "desarrollo"), perfil, of)[1] == "Desarrolladora de software"


def test_cp212_enfoque_sin_titular_no_tiene_la_linea():
    cv = arma(oferta([req("Python")]), enfoque="operario")
    cabecera = _cabecera(cv)
    assert len(cabecera) == 2 and cabecera[0] == "Marta Ejemplo Quiroga"
    assert "Titular antiguo" not in " ".join(cabecera)


def test_cp213_titular_editado_sustituye_la_linea_entera_sin_tecnologias():
    of = oferta([req("Python", ids=["python"])])
    cv = arma(of, enfoque="desarrollo").model_copy(update={"titular_editado": "Mozo de almacén"})
    assert _cabecera(cv, of=of)[1] == "Mozo de almacén"


def test_cp214_sin_titular_quita_la_linea_aunque_haya_titular_editado():
    of = oferta([req("Python", ids=["python"])])
    cv = arma(of, enfoque="desarrollo").model_copy(update={"titular_editado": "Otro", "sin_titular": True})
    cabecera = _cabecera(cv, of=of)
    assert len(cabecera) == 2 and "Otro" not in " ".join(cabecera)


# --- Competencias (RF-87) -----------------------------------------------------------------------------


def test_cp217_competencias_sugeridas_sin_marcar_no_salen():
    cv = arma(oferta([req("Equipo", ids=["comp-equipo"])]), enfoque="operario")
    assert cv.competencias_marcadas == []
    lineas = {t: ls for t, ls in textos_cv(cv, PERFIL, "es")}
    assert lineas["Competencias"] == ["Trabajo en equipo"]
    assert "Puntualidad" not in " ".join(lineas["Competencias"])


def test_cp218_competencia_del_perfil_primero_y_las_marcadas_despues():
    cv = arma(oferta([req("Equipo", ids=["comp-equipo"])]), enfoque="operario")
    cv = cv.model_copy(update={"competencias_marcadas": ["Puntualidad", "Seguir procedimientos de seguridad"]})
    lineas = {t: ls for t, ls in textos_cv(cv, PERFIL, "es")}
    assert lineas["Competencias"] == ["Trabajo en equipo, Puntualidad, Seguir procedimientos de seguridad"]


def test_rf87_las_competencias_del_perfil_respetan_cv_max_competencias():
    muchas = [{"id": f"c{i}", "nombre": f"Competencia {i}", "evidencia": "x"} for i in range(12)]
    perfil = PERFIL.model_copy(
        update={"competencias": [type(PERFIL.competencias[0]).model_validate(c) for c in muchas]}
    )
    requisitos = [req(f"Req {i}", ids=[f"c{i}"]) for i in range(12)]
    cv = armar_cv(oferta(requisitos), perfil, LIMITES, HOY, "es", "operario", VOCABULARIO)
    assert cv.competencias == [f"c{i}" for i in range(8)]
    cv = armar_cv(oferta(requisitos), perfil, Config(cv_max_competencias=3), HOY, "es", "operario", VOCABULARIO)
    assert cv.competencias == ["c0", "c1", "c2"]


def test_rf87_competencias_en_ingles_se_llaman_skills():
    cv = arma(oferta([req("Equipo", ids=["comp-equipo"])]), enfoque="operario")
    assert "Skills" in [t for t, _ in textos_cv(cv, PERFIL, "en")]


# --- CP-186 actualizado -------------------------------------------------------------------------------


def test_cp186_todo_el_texto_del_cv_esta_en_el_perfil_salvo_titulos_titular_resumen_y_sugeridas():
    of = oferta([req("Equipo", ids=["comp-equipo"]), req("Python", ids=["python"])], puesto="Mozo de almacén")
    cv = arma(of, enfoque="operario").model_copy(
        update={"titular_editado": "Titular del usuario", "competencias_marcadas": ["Puntualidad"]}
    )
    permitido = {"Titular del usuario", "Resumen ficticio.", "Puntualidad"}
    for _, _, e in PERFIL.elementos():
        permitido |= {
            getattr(e, c) for c in ("nombre", "puesto", "empresa", "titulo", "centro", "emisor") if hasattr(e, c)
        }
        permitido |= set(getattr(e, "tareas", []))
    for titulo, lineas in textos_cv(cv, PERFIL, "es", "Resumen ficticio.", of):
        for linea in lineas:
            for trozo in linea.removeprefix("• ").split(" | "):
                for parte in trozo.split(", ") if titulo == "Competencias" else [trozo]:
                    assert parte in permitido or any(c.isdigit() for c in parte) or titulo == "", (titulo, parte)


def test_cvarmado_acepta_los_campos_nuevos():
    cv = CVArmado(enfoque="operario", competencias_marcadas=["Orden"], sin_titular=True)
    assert CVArmado.model_validate(cv.model_dump()) == cv
