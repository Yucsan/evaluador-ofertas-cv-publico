"""Tests de los enfoques del CV en el servidor, parte pura (T39, D46, RF-83, RF-85, RF-87 y RF-88).

Cubre CP-195 a CP-205, CP-219 y CP-221. Datos ficticios, sin LLM.
"""

from pathlib import Path

import pytest
from construir import req
from evaluador.config import Config
from evaluador.fase2.enfoques import (
    ENFOQUE_GENERAL,
    avisos_enfoques,
    competencias_sugeridas,
    detectar_enfoque,
    enfoques_de,
)
from evaluador.fase2.modelos import CVArmado, OfertaFase2
from evaluador.fase2.vocabulario import cargar_vocabulario
from evaluador.modelos import Perfil
from evaluador.perfil import ErrorPerfil, cargar_perfil

DATOS = Path(__file__).parent / "datos"
PERFIL = cargar_perfil(DATOS / "perfil_enfoques.yaml")
VOCABULARIO = cargar_vocabulario()


def oferta(puesto: str, requisitos) -> OfertaFase2:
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


def perfil_con(**cambios) -> Perfil:
    return PERFIL.model_copy(update=cambios)


def perfil_dict(**extra) -> dict:
    base = {
        "tecnologias": [{"id": "python", "nombre": "Python", "evidencia": "x", "nivel": "basico"}],
        "experiencia": [
            {
                "id": "exp-a",
                "nombre": "A",
                "evidencia": "x",
                "puesto": "P",
                "empresa": "E",
                "desde": "2020-01",
                "etiquetas": ["cocina"],
                "otra": True,
            }
        ],
    }
    return {**base, **extra}


# --- Carga del perfil (RF-83) -----------------------------------------------------------------------


def test_cp195_dos_enfoques_con_el_mismo_id(tmp_path):
    ruta = tmp_path / "p.yaml"
    ruta.write_text(
        "enfoques:\n  - {id: a, nombre: A}\n  - {id: a, nombre: Otro}\n",
        encoding="utf-8",
    )
    with pytest.raises(ErrorPerfil) as error:
        cargar_perfil(ruta)
    assert any("enfoques[1].id" in e for e in error.value.errores)


def test_cp196_seccion_desconocida_en_un_enfoque(tmp_path):
    ruta = tmp_path / "p.yaml"
    ruta.write_text("enfoques:\n  - {id: a, nombre: A, secciones: [experiencia, fotos]}\n", encoding="utf-8")
    with pytest.raises(ErrorPerfil) as error:
        cargar_perfil(ruta)
    assert any("enfoques[0].secciones" in e for e in error.value.errores)


def test_cp196_seccion_repetida_en_un_enfoque(tmp_path):
    ruta = tmp_path / "p.yaml"
    ruta.write_text("enfoques:\n  - {id: a, nombre: A, secciones: [idiomas, idiomas]}\n", encoding="utf-8")
    with pytest.raises(ErrorPerfil) as error:
        cargar_perfil(ruta)
    assert any("enfoques[0].secciones" in e and "repetida" in e for e in error.value.errores)


def test_cp197_tecnologias_con_valor_no_permitido(tmp_path):
    ruta = tmp_path / "p.yaml"
    ruta.write_text("enfoques:\n  - {id: a, nombre: A, tecnologias: algunas}\n", encoding="utf-8")
    with pytest.raises(ErrorPerfil) as error:
        cargar_perfil(ruta)
    assert any("enfoques[0].tecnologias" in e for e in error.value.errores)


def test_rf83_campo_desconocido_en_un_enfoque(tmp_path):
    ruta = tmp_path / "p.yaml"
    ruta.write_text("enfoques:\n  - {id: a, nombre: A, color: rojo}\n", encoding="utf-8")
    with pytest.raises(ErrorPerfil) as error:
        cargar_perfil(ruta)
    assert any("enfoques[0].color" in e for e in error.value.errores)


def test_rf83_los_ids_de_enfoques_no_cuentan_como_ids_del_perfil():
    perfil = Perfil.model_validate(perfil_dict(enfoques=[{"id": "python", "nombre": "Python"}]))
    # Un enfoque con el mismo id que una tecnología no es un id repetido: no es un elemento del perfil.
    assert [e.id for e in perfil.enfoques] == ["python"]
    assert [e.id for _, _, e in perfil.elementos()] == ["python", "exp-a"]


def test_cp198_perfil_sin_general_recibe_el_de_la_app():
    enfoques = enfoques_de(PERFIL)
    assert [e.id for e in enfoques] == ["desarrollo", "operario", "general"]
    general = enfoques[-1]
    assert general == ENFOQUE_GENERAL and general.nombre == "General" and general.titular is None
    assert general.principales == [] and general.tecnologias == "relevantes"
    assert general.secciones == [
        "experiencia",
        "competencias",
        "formacion",
        "tecnologias",
        "certificaciones",
        "idiomas",
    ]
    assert general.competencias_sugeridas == [
        "Trabajo en equipo",
        "Puntualidad",
        "Organización",
        "Responsabilidad",
        "Capacidad de aprendizaje",
        "Comunicación",
    ]


def test_cp199_perfil_con_su_propio_general():
    propio = {"id": "general", "nombre": "Mi general", "secciones": ["idiomas"]}
    perfil = Perfil.model_validate(perfil_dict(enfoques=[{"id": "a", "nombre": "A"}, propio]))
    enfoques = enfoques_de(perfil)
    assert [e.id for e in enfoques] == ["a", "general"]
    assert enfoques[1].nombre == "Mi general" and enfoques[1].secciones == ["idiomas"]


def test_rf83_sin_enfoques_no_hay_lista():
    assert enfoques_de(Perfil.model_validate(perfil_dict())) == []


# --- Detección (RF-85) ------------------------------------------------------------------------------


def test_cp200_mozo_de_almacen_detecta_operario():
    o = oferta("Mozo/a de almacén", [req("Experiencia en almacén"), req("Picking", ids=["python"]), req("PDA")])
    assert detectar_enfoque(o, PERFIL, VOCABULARIO) == ("operario", 6)  # 3 del puesto + 3 requisitos


def test_cp201_desarrollador_con_python_y_react_detecta_desarrollo():
    o = oferta("Desarrollador web", [req("Python"), req("React", ids=["react"])])
    # 3 por el puesto y 1 por cada requisito de tecnología (no hay palabra clave en los requisitos).
    assert detectar_enfoque(o, PERFIL, VOCABULARIO) == ("desarrollo", 5)


def test_cp202_sin_coincidencias_detecta_general():
    o = oferta("Camarero", [req("Simpatía", ids=["comp-equipo"])])
    assert detectar_enfoque(o, PERFIL, VOCABULARIO) == ("general", 0)


def test_cp203_empate_gana_el_primero_del_perfil():
    o = oferta("Programador de almacén", [])  # 3 puntos para cada uno
    assert detectar_enfoque(o, PERFIL, VOCABULARIO) == ("desarrollo", 3)
    invertido = perfil_con(enfoques=list(reversed(PERFIL.enfoques)))
    assert detectar_enfoque(o, invertido, VOCABULARIO) == ("operario", 3)


def test_cp204_palabra_clave_normalizada():
    o = oferta("Otro", [req("Manejo de ALMACEN", ids=["comp-equipo"])])
    assert detectar_enfoque(o, PERFIL, VOCABULARIO) == ("operario", 1)


def test_cp205_palabra_clave_solo_como_palabra_completa():
    o = oferta("Otro", [req("PDAs avanzadas", ids=["comp-equipo"])])
    assert detectar_enfoque(o, PERFIL, VOCABULARIO) == ("general", 0)


def test_rf85_un_requisito_con_palabra_clave_y_tecnologia_suma_una_vez():
    o = oferta("Otro", [req("Software en Python", ids=["python"])])
    assert detectar_enfoque(o, PERFIL, VOCABULARIO) == ("desarrollo", 1)


def test_rf85_tecnologia_del_vocabulario_sin_respaldo_del_perfil():
    o = oferta("Otro", [req("Kubernetes", estado="hueco")])
    assert detectar_enfoque(o, PERFIL, VOCABULARIO) == ("desarrollo", 1)


def test_rf85_solo_cuenta_tecnologias_con_la_opcion_activada():
    o = oferta("Otro", [req("Python"), req("React", ids=["react"])])
    sin_contar = perfil_con(enfoques=[e.model_copy(update={"contar_tecnologias": False}) for e in PERFIL.enfoques])
    assert detectar_enfoque(o, sin_contar, VOCABULARIO) == ("general", 0)


# --- Competencias sugeridas (RF-87) ------------------------------------------------------------------


def test_cp219_sugerida_ya_en_el_perfil_no_se_repite():
    operario = PERFIL.enfoques[1]
    assert competencias_sugeridas(operario, PERFIL) == ["Puntualidad", "Seguir procedimientos de seguridad"]
    # También por alias, sin tildes ni mayúsculas.
    con_alias = operario.model_copy(update={"competencias_sugeridas": ["TRABAJO COLABORATIVO", "Orden"]})
    assert competencias_sugeridas(con_alias, PERFIL) == ["Orden"]


def test_rf87_sin_la_seccion_competencias_no_hay_sugeridas():
    desarrollo = PERFIL.enfoques[0].model_copy(update={"competencias_sugeridas": ["Orden"]})
    assert "competencias" not in desarrollo.secciones
    assert competencias_sugeridas(desarrollo, PERFIL) == []
    assert competencias_sugeridas(None, PERFIL) == []


# --- Avisos (RF-88) ----------------------------------------------------------------------------------


def test_cp221_avisos_etiqueta_sin_enfoque_otra_ignorado_y_enfoque_no_detectable():
    perfil = Perfil.model_validate(
        perfil_dict(enfoques=[{"id": "cocina_x", "nombre": "Sin palabras", "principales": ["sala"]}])
    )
    codigos = [a.codigo for a in avisos_enfoques(perfil)]
    assert "etiqueta_sin_enfoque" in codigos
    assert "otra_ignorado" in codigos
    assert "enfoque_no_detectable" in codigos
    assert "principal_sin_puestos" in codigos  # «sala» no tiene puestos


def test_rf88_titular_ignorado_y_puesto_sin_etiquetas():
    datos = perfil_dict(contacto={"nombre": "Ana Ficticia", "titular": "Algo"}, enfoques=[{"id": "a", "nombre": "A"}])
    datos["experiencia"][0]["etiquetas"] = []
    codigos = [a.codigo for a in avisos_enfoques(Perfil.model_validate(datos))]
    assert "titular_ignorado" in codigos and "puesto_sin_etiquetas" in codigos


def test_rf88_el_enfoque_general_no_avisa_de_no_detectable_y_sin_enfoques_no_hay_avisos():
    assert "enfoque_no_detectable" not in [a.codigo for a in avisos_enfoques(PERFIL)]
    assert avisos_enfoques(Perfil.model_validate(perfil_dict())) == []


def test_rf88_perfil_de_pruebas_solo_avisa_del_titular():
    assert [a.codigo for a in avisos_enfoques(PERFIL)] == ["titular_ignorado"]


# --- CVArmado y configuración ------------------------------------------------------------------------


def test_cp194_cv_guardado_antes_de_d46_sigue_cargando():
    cv = CVArmado.model_validate({"experiencia": ["a"], "tareas": {"a": [0]}, "avisos": []})
    assert cv.enfoque is None and cv.titular_editado is None and cv.sin_titular is False
    assert cv.competencias == [] and cv.competencias_marcadas == []
    assert CVArmado.model_validate({"competencias": ["x"]}).competencias == ["x"]


def test_rf87_cv_max_competencias_por_defecto_8():
    assert Config().cv_max_competencias == 8
