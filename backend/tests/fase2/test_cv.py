"""Tests del CV adaptado (T22, RF-49, RF-52, RF-53 y RF-56). Datos ficticios, sin LLM."""

import re
from datetime import date
from pathlib import Path

import pytest
from construir import req
from evaluador.config import Config
from evaluador.fase2.cv import AREAS, armar_cv, elementos_perfil, textos_cv
from evaluador.fase2.modelos import CVArmado, OfertaFase2
from evaluador.modelos import Perfil
from evaluador.perfil import ErrorPerfil, cargar_perfil

HOY = date(2026, 12, 14)
PERFIL = cargar_perfil(Path(__file__).parent / "datos" / "perfil_cv.yaml")
LIMITES = Config()


def oferta(requisitos) -> OfertaFase2:
    return OfertaFase2(
        identificador="abc123def456",
        numero=1,
        empresa="Empresa Ficticia",
        url=None,
        puesto="Desarrollador",
        texto="Oferta ficticia.",
        color="verde",
        puntuacion=90,
        requisitos=requisitos,
        modo_comparacion="codigo",
    )


def test_cp106_tecnologias_relevante_primera_y_maximo_30():
    cv = armar_cv(oferta([req("Python")]), PERFIL, LIMITES, HOY)
    assert len(PERFIL.tecnologias) == 20
    assert cv.tecnologias[0] == "python"
    assert len(cv.tecnologias) == 20  # el perfil tiene menos que el máximo (30)
    assert LIMITES.cv_max_tecnologias == 30
    # Tras las relevantes, el orden es por nivel: avanzado (git) antes que básico.
    assert cv.tecnologias[1] == "git"


def test_cp106_obligatorias_antes_que_deseables():
    requisitos = [req("Docker", ids=["docker"], tipo="deseable"), req("SQL", ids=["sql"], tipo="obligatorio")]
    cv = armar_cv(oferta(requisitos), PERFIL, LIMITES, HOY)
    assert cv.tecnologias[:2] == ["sql", "docker"]


def test_cp107_tareas_relevantes_primero_y_cuatro_en_total():
    cv = armar_cv(oferta([req("Python")]), PERFIL, LIMITES, HOY)
    assert cv.tareas["exp-alfa"] == [1, 3, 0, 2]
    assert len(cv.tareas["exp-alfa"]) == 4


def test_cp107_tareas_respetan_el_limite_configurado():
    limites = Config(cv_max_tareas=3)
    cv = armar_cv(oferta([req("Python")]), PERFIL, limites, HOY)
    assert cv.tareas["exp-alfa"] == [1, 3, 0]


def test_cp108_puesto_no_relevante_de_hace_mas_de_10_anios_es_compacto():
    cv = armar_cv(oferta([req("Python")]), PERFIL, LIMITES, HOY)
    assert "exp-gamma" in cv.compactos
    assert "exp-gamma" not in cv.tareas
    assert "exp-gamma" in cv.experiencia
    lineas = dict(textos_cv(cv, PERFIL, "es"))["Experiencia"]
    assert "Técnico de sistemas | Gamma Ficticia | ene 2008 – jun 2012" in lineas
    assert not any("Soporte a usuarios" in linea for linea in lineas)


def test_cp108_puesto_relevante_antiguo_no_es_compacto():
    cv = armar_cv(oferta([req("Soporte", ids=["exp-gamma"])]), PERFIL, LIMITES, HOY)
    assert "exp-gamma" not in cv.compactos
    assert cv.tareas["exp-gamma"] == [0]


def test_cp108_puesto_reciente_no_relevante_conserva_tareas():
    cv = armar_cv(oferta([req("Python")]), PERFIL, LIMITES, HOY)
    assert "exp-beta" not in cv.compactos
    assert cv.tareas["exp-beta"] == [0, 1]


def test_cp109_experiencia_del_mas_reciente_al_mas_antiguo():
    # En el perfil el orden es gamma, alfa, beta, y gamma es el único relevante.
    cv = armar_cv(oferta([req("Soporte", ids=["exp-gamma"])]), PERFIL, LIMITES, HOY)
    assert cv.experiencia == ["exp-alfa", "exp-beta", "exp-gamma"]


def test_cp110_competencia_blanda_no_sale_en_el_cv():
    # CP-110 (D44): sin enfoques en el perfil las competencias blandas no salen, ni siquiera las relevantes.
    cv = armar_cv(oferta([req("Comp", ids=["comp-1"])]), PERFIL, LIMITES, HOY)
    assert cv.competencias == []
    todos = [linea for _, lineas in textos_cv(cv, PERFIL, "es") for linea in lineas]
    assert not any("Competencia ficticia" in linea for linea in todos)
    assert "Competencias" not in dict(textos_cv(cv, PERFIL, "es"))


def test_cp111_perfil_sin_proyectos_no_hay_seccion_ni_error():
    perfil = PERFIL.model_copy(update={"proyectos": []})
    cv = armar_cv(oferta([req("Python")]), perfil, LIMITES, HOY)
    assert cv.proyectos == []
    assert "Proyectos" not in dict(textos_cv(cv, perfil, "es"))


def test_proyectos_relevantes_primero_y_maximo_4():
    cv = armar_cv(oferta([req("Proyecto", ids=["proy-5"])]), PERFIL, LIMITES, HOY)
    assert len(cv.proyectos) == 4
    assert cv.proyectos[0] == "proy-5"


def test_cp184_certificaciones_solo_las_relevantes():
    cv = armar_cv(oferta([req("Cert", ids=["cert-1"])]), PERFIL, LIMITES, HOY)
    assert cv.certificaciones == ["cert-1"]
    assert len(PERFIL.certificaciones) == 7


def test_cp184_sin_certificaciones_relevantes_no_hay_seccion():
    cv = armar_cv(oferta([req("Python")]), PERFIL, LIMITES, HOY)
    assert cv.certificaciones == []
    assert "Certificaciones" not in dict(textos_cv(cv, PERFIL, "es"))


def test_certificaciones_relevantes_con_maximo_6():
    ids = [f"cert-{k}" for k in range(1, 8)]
    cv = armar_cv(oferta([req(f"C{k}", ids=[i]) for k, i in enumerate(ids, 1)]), PERFIL, LIMITES, HOY)
    assert len(cv.certificaciones) == 6


def test_formacion_mas_reciente_primero_e_idiomas_todos():
    cv = armar_cv(oferta([req("Python")]), PERFIL, LIMITES, HOY)
    assert cv.formacion == ["form-2", "form-1"]
    assert cv.idiomas == ["ingles", "gallego"]


def test_hueco_no_hace_relevante_a_nadie():
    cv = armar_cv(oferta([req("Rust", estado="hueco")]), PERFIL, LIMITES, HOY)
    assert cv.tecnologias[0] != "rust"


def test_cp114_oferta_en_ingles_titulos_en_ingles_y_aviso_cv_sin_traducir():
    cv = armar_cv(oferta([req("Python")]), PERFIL, LIMITES, HOY, idioma="en")
    assert [a.codigo for a in cv.avisos] == ["cv_sin_traducir"]
    titulos = [titulo for titulo, _ in textos_cv(cv, PERFIL, "en")]
    assert "Experience" in titulos
    assert "Technical skills" in titulos
    assert "Experiencia" not in titulos


def test_cp114_oferta_en_espanol_titulos_en_espanol_sin_aviso():
    cv = armar_cv(oferta([req("Python")]), PERFIL, LIMITES, HOY, idioma="es")
    assert cv.avisos == []
    titulos = [titulo for titulo, _ in textos_cv(cv, PERFIL, "es")]
    assert titulos[:5] == ["", "Formación", "Competencias técnicas", "Proyectos", "Experiencia"]


def test_resumen_va_tras_la_cabecera_si_se_pasa():
    cv = armar_cv(oferta([req("Python")]), PERFIL, LIMITES, HOY)
    secciones = textos_cv(cv, PERFIL, "es", resumen="Resumen de prueba.")
    assert secciones[1] == ("Resumen profesional", ["Resumen de prueba."])
    assert textos_cv(cv, PERFIL, "en", resumen="Test.")[1][0] == "Professional summary"


def test_cabecera_con_los_datos_de_contacto():
    cv = armar_cv(oferta([req("Python")]), PERFIL, LIMITES, HOY)
    titulo, lineas = textos_cv(cv, PERFIL, "es")[0]
    assert titulo == ""
    assert lineas == ["Marta Ejemplo Quiroga", "Ciudad Ficticia | marta@ejemplo.invalid"]


def _textos_del_perfil(perfil: Perfil = PERFIL) -> set[str]:
    textos: set[str] = set()

    def recorrer(valor):
        if isinstance(valor, str):
            textos.add(valor)
        elif isinstance(valor, int | float):
            textos.add(str(valor))
        elif isinstance(valor, dict):
            for v in valor.values():
                recorrer(v)
        elif isinstance(valor, list):
            for v in valor:
                recorrer(v)

    recorrer(perfil.model_dump())
    return textos


def test_cp118_todo_texto_del_cv_sale_del_perfil():
    requisitos = [req("Python"), req("Soporte", ids=["exp-gamma"]), req("Comp", ids=["comp-1"])]
    cv = armar_cv(oferta(requisitos), PERFIL, LIMITES, HOY)
    permitido = _textos_del_perfil()
    mes = "(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)"
    fecha = re.compile(rf"^{mes} \d{{4}} – ({mes} \d{{4}}|actualidad)$")
    areas = tuple(AREAS["es"].values())
    for titulo, lineas in textos_cv(cv, PERFIL, "es"):
        for linea in lineas:
            linea = linea.removeprefix("• ")
            if titulo == "Competencias técnicas":
                area, _, nombres = linea.partition(": ")
                assert area in areas
                linea = nombres
            for trozo in linea.split(" | "):
                for parte in trozo.split(", ") if titulo in ("Proyectos", "Competencias técnicas") else [trozo]:
                    assert parte in permitido or fecha.match(parte), f"«{parte}» ({titulo}) no está en el perfil"


def test_cv_armado_registra_ids_para_rf56():
    cv = armar_cv(oferta([req("Python")]), PERFIL, LIMITES, HOY)
    assert isinstance(cv, CVArmado)
    assert cv.model_dump().keys() >= {
        "experiencia", "proyectos", "tecnologias", "formacion",
        "certificaciones", "idiomas", "otras", "tareas", "compactos", "avisos",
        "competencias",
    }  # fmt: skip
    assert cv.competencias == []


# --- T36 (D43): mes en los proyectos ---


def _proyecto_ficticio(id_: str, anio: int, mes: int | None):
    return PERFIL.proyectos[0].model_copy(update={"id": id_, "nombre": f"Nombre {id_}", "anio": anio, "mes": mes})


def test_cp168_proyectos_ordenados_por_anio_y_mes_sin_mes_al_final():
    proyectos = [
        _proyecto_ficticio("m-sin", 2026, None),
        _proyecto_ficticio("m-3", 2026, 3),
        _proyecto_ficticio("m-11", 2026, 11),
    ]
    perfil = PERFIL.model_copy(update={"proyectos": proyectos})
    cv = armar_cv(oferta([req("Python")]), perfil, LIMITES, HOY)
    assert cv.proyectos == ["m-11", "m-3", "m-sin"]


def test_cp169_linea_del_proyecto_con_mes_y_sin_mes():
    proyectos = [_proyecto_ficticio("m-11", 2026, 11), _proyecto_ficticio("m-sin", 2025, None)]
    perfil = PERFIL.model_copy(update={"proyectos": proyectos})
    cv = armar_cv(oferta([req("Python")]), perfil, LIMITES, HOY)
    cabeceras = [linea for _, lineas in textos_cv(cv, perfil, "es") for linea in lineas if linea.startswith("Nombre ")]
    assert any(" | nov 2026" in linea for linea in cabeceras)  # D44: mes en letras en el CV
    assert any(linea.endswith(" | 2025") or " | 2025 | " in linea for linea in cabeceras)


# --- T37 (D44): CV centrado en desarrollo ---


def _con(perfil: Perfil, **cambios) -> Perfil:
    return perfil.model_copy(update=cambios)


def _puesto(id_: str, desde: str, hasta: str | None, otra: bool):
    return PERFIL.experiencia[0].model_copy(
        update={"id": id_, "puesto": f"Puesto {id_}", "empresa": f"Empresa {id_}", "desde": desde, "hasta": hasta,
                "otra": otra, "tareas": [f"Tarea de {id_}."]}
    )  # fmt: skip


def _tec(id_: str, nombre: str, area: str | None, nivel: str = "intermedio"):
    return PERFIL.tecnologias[0].model_copy(update={"id": id_, "nombre": nombre, "area": area, "nivel": nivel})


def test_cp171_otra_por_defecto_false_y_se_carga(tmp_path):
    ruta = tmp_path / "perfil.yaml"
    ruta.write_text(
        "experiencia:\n"
        "  - {id: a, nombre: A, evidencia: x, puesto: P, empresa: E, desde: 2020-01, otra: true}\n"
        "  - {id: b, nombre: B, evidencia: x, puesto: P, empresa: E, desde: 2021-01}\n",
        encoding="utf-8",
    )
    perfil = cargar_perfil(ruta)
    assert [e.otra for e in perfil.experiencia] == [True, False]


def test_cp172_experiencia_y_otras_experiencias_en_dos_secciones():
    puestos = [
        _puesto("p1", "2023-01", None, False),
        _puesto("p2", "2020-01", "2022-12", False),
        _puesto("p3", "2018-01", "2019-12", False),
        _puesto("o1", "2017-01", "2017-12", True),
        _puesto("o3", "2015-01", "2016-12", True),
        _puesto("o2", "2016-01", "2016-06", True),
    ]
    perfil = _con(PERFIL, experiencia=puestos)
    cv = armar_cv(oferta([req("Python")]), perfil, LIMITES, HOY)
    assert cv.experiencia == ["p1", "p2", "p3"]
    assert cv.otras == ["o1", "o3", "o2"]
    assert set(cv.tareas) == {"p1", "p2", "p3"}
    secciones = dict(textos_cv(cv, perfil, "es"))
    assert len(secciones["Experiencia"]) == 6  # 3 puestos con su tarea
    assert secciones["Otras experiencias"] == [
        "Puesto o1 | Empresa o1 | ene 2017 – dic 2017",
        "Puesto o3 | Empresa o3 | ene 2015 – dic 2016",
        "Puesto o2 | Empresa o2 | ene 2016 – jun 2016",
    ]


def test_cp173_sin_puestos_otra_no_hay_seccion_otras():
    cv = armar_cv(oferta([req("Python")]), PERFIL, LIMITES, HOY)
    assert cv.otras == []
    assert "Otras experiencias" not in dict(textos_cv(cv, PERFIL, "es"))
    assert cv.experiencia == ["exp-alfa", "exp-beta", "exp-gamma"]


def test_cp174_area_no_valida_es_error_al_cargar(tmp_path):
    ruta = tmp_path / "perfil.yaml"
    ruta.write_text(
        "tecnologias:\n  - {id: a, nombre: A, evidencia: x, nivel: basico, area: frontend}\n", encoding="utf-8"
    )
    with pytest.raises(ErrorPerfil) as error:
        cargar_perfil(ruta)
    assert "tecnologias[0].area" in str(error.value)


def _perfil_areas() -> Perfil:
    tecnologias = [
        _tec("t-web", "React", "web"),
        _tec("t-prog", "Python", "programacion"),
        _tec("t-prog2", "Java", "programacion", "avanzado"),
        _tec("t-bd", "SQL", "bases_de_datos"),
        _tec("t-sin", "Bash", None),
    ]
    return _con(PERFIL, tecnologias=tecnologias, proyectos=[])


def test_cp175_una_linea_por_area_en_orden_fijo_y_sin_nivel():
    perfil = _perfil_areas()
    cv = armar_cv(oferta([req("Xx", estado="hueco")]), perfil, LIMITES, HOY)
    lineas = dict(textos_cv(cv, perfil, "es"))["Competencias técnicas"]
    assert lineas == [
        "Programación: Java, Python",  # sin relevantes: por nivel (avanzado antes)
        "Desarrollo web: React",
        "Bases de datos: SQL",
        "Otras herramientas: Bash",
    ]
    assert not any(n in linea for linea in lineas for n in ("Básico", "Intermedio", "Avanzado", "|"))
    en = dict(textos_cv(armar_cv(oferta([req("Xx", estado="hueco")]), perfil, LIMITES, HOY, "en"), perfil, "en"))
    assert en["Technical skills"][0] == "Programming: Java, Python"


def test_cp176_tecnologia_sin_area_sale_en_otras_herramientas():
    perfil = _perfil_areas()
    cv = armar_cv(oferta([req("Xx", estado="hueco")]), perfil, LIMITES, HOY)
    lineas = dict(textos_cv(cv, perfil, "es"))["Competencias técnicas"]
    assert "Otras herramientas: Bash" in lineas


def test_cp177_relevante_primero_dentro_de_su_area_y_areas_vacias_no_salen():
    perfil = _perfil_areas()
    cv = armar_cv(oferta([req("Python", ids=["t-prog"])]), perfil, LIMITES, HOY)
    lineas = dict(textos_cv(cv, perfil, "es"))["Competencias técnicas"]
    assert lineas[0] == "Programación: Python, Java"
    assert not any(linea.startswith(("Datos", "Despliegue", "Inteligencia", "Diseño")) for linea in lineas)


def test_cp178_perfil_con_40_tecnologias_maximo_30_y_relevantes_primero():
    tecnologias = [_tec(f"t{k}", f"Tec{k}", "otras", "avanzado") for k in range(39)]
    tecnologias.append(_tec("rel", "Rel", "datos", "basico"))
    perfil = _con(PERFIL, tecnologias=tecnologias, proyectos=[])
    cv = armar_cv(oferta([req("Rel", ids=["rel"])]), perfil, LIMITES, HOY)
    assert len(cv.tecnologias) == 30
    assert cv.tecnologias[0] == "rel"


def _perfil_titular(titular: str | None) -> Perfil:
    contacto = PERFIL.contacto.model_copy(update={"titular": titular})
    tecnologias = [_tec(f"t{k}", f"Tec{k}", "otras") for k in range(1, 6)]
    return _con(PERFIL, contacto=contacto, tecnologias=tecnologias, proyectos=[])


def test_cp180_titular_con_hasta_tres_tecnologias_relevantes():
    perfil = _perfil_titular("Desarrollador de software")
    requisitos = [req(f"Tec{k}", ids=[f"t{k}"]) for k in (1, 2, 3, 4)]
    of = oferta(requisitos)
    cv = armar_cv(of, perfil, LIMITES, HOY)
    lineas = dict(textos_cv(cv, perfil, "es", oferta=of))[""]
    assert lineas[1] == "Desarrollador de software | Tec1 · Tec2 · Tec3"


def test_cp180_obligatorias_antes_en_el_titular():
    perfil = _perfil_titular("Desarrollador de software")
    of = oferta([req("Tec1", ids=["t1"], tipo="deseable"), req("Tec2", ids=["t2"], tipo="obligatorio")])
    cv = armar_cv(of, perfil, LIMITES, HOY)
    assert dict(textos_cv(cv, perfil, "es", oferta=of))[""][1] == "Desarrollador de software | Tec2 · Tec1"


def test_cp180_sin_tecnologias_relevantes_solo_titular_y_sin_titular_sin_linea():
    perfil = _perfil_titular("Desarrollador de software")
    of = oferta([req("Xx", estado="hueco")])
    cv = armar_cv(of, perfil, LIMITES, HOY)
    assert dict(textos_cv(cv, perfil, "es", oferta=of))[""][1] == "Desarrollador de software"
    sin = _perfil_titular(None)
    lineas = dict(textos_cv(cv, sin, "es", oferta=of))[""]
    assert lineas == ["Marta Ejemplo Quiroga", "Ciudad Ficticia | marta@ejemplo.invalid"]


def test_cp181_proyecto_con_linea_de_tecnologias_bajo_la_fecha():
    proyecto = PERFIL.proyectos[0].model_copy(
        update={"id": "p-x", "nombre": "Proyecto X", "anio": 2025, "mes": None, "tecnologias": ["java", "sql"]}
    )
    perfil = _con(PERFIL, proyectos=[proyecto])
    cv = armar_cv(oferta([req("Python")]), perfil, LIMITES, HOY)
    lineas = dict(textos_cv(cv, perfil, "es"))["Proyectos"]
    assert lineas == ["Proyecto X | 2025", "Java, SQL", "• Descripción del proyecto ficticio 1."]


def test_cp182_fechas_con_mes_en_letras_y_actualidad():
    puesto = _puesto("p1", "2026-11", None, False)
    perfil = _con(PERFIL, experiencia=[puesto], proyectos=[])
    for idioma, esperado in (("es", "nov 2026 – actualidad"), ("en", "Nov 2026 – Present")):
        cv = armar_cv(oferta([req("Python")]), perfil, LIMITES, HOY, idioma)
        assert dict(textos_cv(cv, perfil, idioma))[
            "Experiencia" if idioma == "es" else "Experience"
        ][0].endswith(esperado)


def test_cp183_proyecto_con_mes_y_sin_mes():
    proyectos = [_proyecto_ficticio("m-11", 2026, 11), _proyecto_ficticio("m-sin", 2025, None)]
    perfil = _con(PERFIL, proyectos=proyectos)
    cv = armar_cv(oferta([req("Python")]), perfil, LIMITES, HOY)
    cabeceras = [x for x in dict(textos_cv(cv, perfil, "es"))["Proyectos"] if x.startswith("Nombre ")]
    assert cabeceras == ["Nombre m-11 | nov 2026", "Nombre m-sin | 2025"]


def test_cp185_secciones_en_el_orden_de_rf49():
    puestos = [_puesto("p1", "2023-01", None, False), _puesto("o1", "2017-01", "2017-12", True)]
    perfil = _con(PERFIL, experiencia=puestos)
    cv = armar_cv(oferta([req("Python"), req("Cert", ids=["cert-1"])]), perfil, LIMITES, HOY)
    titulos = [t for t, _ in textos_cv(cv, perfil, "es", resumen="Resumen.")]
    assert titulos == [
        "", "Resumen profesional", "Formación", "Competencias técnicas", "Proyectos",
        "Experiencia", "Otras experiencias", "Certificaciones", "Idiomas",
    ]  # fmt: skip


def test_cp186_texto_del_cv_sale_del_perfil_con_otras_y_titular():
    puestos = [_puesto("p1", "2023-01", None, False), _puesto("o1", "2017-01", "2017-12", True)]
    contacto = PERFIL.contacto.model_copy(update={"titular": "Desarrollador de software"})
    perfil = _con(PERFIL, experiencia=puestos, contacto=contacto)
    of = oferta([req("Python")])
    cv = armar_cv(of, perfil, LIMITES, HOY)
    permitido = _textos_del_perfil(perfil)
    for titulo, lineas in textos_cv(cv, perfil, "es", oferta=of):
        if titulo in ("Competencias técnicas", "Proyectos") or titulo == "":
            continue  # cubiertos por CP-118 y CP-175
        for linea in lineas:
            for trozo in linea.removeprefix("• ").split(" | "):
                assert trozo in permitido or re.search(r"\d{4}", trozo), f"«{trozo}» ({titulo})"


def test_elementos_perfil_reparte_los_puestos_por_seccion():
    puestos = [_puesto("p1", "2023-01", None, False), _puesto("o1", "2017-01", "2017-12", True)]
    perfil = _con(PERFIL, experiencia=puestos)
    elementos = elementos_perfil(perfil)
    assert [e["id"] for e in elementos["experiencia"]] == ["p1"]
    assert [e["id"] for e in elementos["otras"]] == ["o1"]
    assert "competencias" not in elementos


def test_cv_guardado_con_competencias_se_puede_leer():
    cv = CVArmado.model_validate({"experiencia": ["a"], "competencias": ["x"]})
    assert cv.experiencia == ["a"]
    assert cv.competencias == ["x"]  # D46: ya no se descartan
