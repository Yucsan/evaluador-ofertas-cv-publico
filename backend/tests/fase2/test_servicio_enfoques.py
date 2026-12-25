"""Tests de los enfoques en el servicio, la API y la CLI (T39, D46, RF-86, RF-87 y RF-88).

Cubre CP-213, CP-215, CP-217 a CP-221 (servidor) y el uso del enfoque en el prompt y en «Regenerar».
Todo con `LLMFalso`, carpetas temporales y un PDF falso: nunca Ollama real.
"""

from pathlib import Path

import pytest
from construir import req
from docx import Document
from evaluador.api import crear_app
from evaluador.cli import main
from evaluador.fase2 import exportar as modulo_exportar
from evaluador.fase2.enfoques import detectar_enfoque
from evaluador.fase2.guardian import ContextoGuardian, comprobar
from evaluador.fase2.modelos import CVArmado, Decision, FraseLLM
from evaluador.fase2.servicio import ErrorServicio, abrir
from evaluador.fase2.vocabulario import cargar_vocabulario
from evaluador.llm import LLMFalso
from falsos import HOY, PERFIL, carta_ok, contexto, escribir_resultados, oferta_fase2, pdf_falso, resumen_ok
from fastapi.testclient import TestClient

PERFIL_ENFOQUES = Path(__file__).parent / "datos" / "perfil_enfoques.yaml"


@pytest.fixture(autouse=True)
def _pdf_falso(monkeypatch):
    monkeypatch.setattr(modulo_exportar, "a_pdf", pdf_falso)


@pytest.fixture
def abrir_servicio(tmp_path):
    abiertos = []

    def _abrir(respuestas, perfil=PERFIL_ENFOQUES):
        resultados = tmp_path / "evaluacion.json"
        if not resultados.exists():
            escribir_resultados(resultados, verdes=1)
        redactor = LLMFalso(respuestas, nombre="redactor-falso")
        ctx = contexto(redactor)
        servicio = abrir(tmp_path / "salida", perfil=perfil, resultados=resultados, config=ctx.config, contexto=ctx)
        abiertos.append(servicio)
        return servicio, redactor

    yield _abrir
    for servicio in abiertos:
        servicio.cerrar()


def listo(servicio):
    servicio.generar()
    servicio.trabajar_cola()
    return servicio.listar()[0]["identificador"]


def cv_de(servicio, ident) -> CVArmado:
    return CVArmado.model_validate(servicio.ver(ident)["cv"])


# --- Enfoque detectado y GET de la oferta -----------------------------------------------------------------


def test_ver_trae_enfoques_sugeridas_y_titular_base(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = listo(servicio)
    vista = servicio.ver(ident)
    assert vista["cv"]["enfoque"] == "desarrollo" and vista["cv"]["enfoque_detectado"] == "desarrollo"
    assert vista["cv"]["puntuacion_enfoque"] == 4
    assert vista["enfoques"] == [
        {"id": "desarrollo", "nombre": "Desarrollo de software"},
        {"id": "operario", "nombre": "Operario y logística"},
        {"id": "general", "nombre": "General"},
    ]
    assert vista["titular_base"] == "Desarrolladora de software"
    assert vista["competencias_sugeridas"] == []  # desarrollo no lleva la sección Competencias
    assert any(s["clave"] == "tecnologias" for s in vista["textos_cv"])


def test_ver_sin_enfoques_en_el_perfil_no_trae_enfoques(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()], perfil=PERFIL)
    vista = servicio.ver(listo(servicio))
    assert vista["enfoques"] == [] and vista["competencias_sugeridas"] == []
    assert vista["cv"]["enfoque"] is None


# --- CP-215: cambiar el enfoque --------------------------------------------------------------------------


def test_cp215_cambiar_el_enfoque_rearma_el_cv_sin_llamar_al_llm_y_conserva_el_resumen(abrir_servicio):
    servicio, redactor = abrir_servicio([carta_ok(), resumen_ok()])
    ident = listo(servicio)
    antes = servicio.ver(ident)
    llamadas = redactor.llamadas
    vista = servicio.decidir(ident, Decision(accion="enfoque", enfoque="operario"))
    assert redactor.llamadas == llamadas  # sin LLM
    assert vista["estado"] == "en_revision"
    assert vista["cv"]["enfoque"] == "operario" and vista["cv"]["enfoque_detectado"] == "desarrollo"
    assert vista["cv"]["experiencia"] == ["exp-almacen", "exp-electricidad"]
    assert vista["cv"]["otras"] == ["exp-dev"]
    assert vista["resumen"] == antes["resumen"]
    textos = {s["titulo"]: s["lineas"] for s in vista["textos_cv"]}
    assert textos["Resumen profesional"] == [antes["resumen"]["texto"]]
    assert "Competencias técnicas" not in textos
    assert vista["competencias_sugeridas"] == ["Puntualidad", "Seguir procedimientos de seguridad"]
    assert vista["titular_base"] is None


def test_cp215_cambiar_el_enfoque_descarta_las_ediciones_manuales_y_el_titular(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = listo(servicio)
    cv = cv_de(servicio, ident)
    servicio.decidir(
        ident, Decision(accion="editar", cv=cv.model_copy(update={"titular_editado": "Mío", "tecnologias": []}))
    )
    assert cv_de(servicio, ident).titular_editado == "Mío"
    servicio.decidir(ident, Decision(accion="enfoque", enfoque="desarrollo"))
    rearmado = cv_de(servicio, ident)
    assert rearmado.titular_editado is None and rearmado.tecnologias == ["python", "react", "sql"]


def test_cambiar_a_un_enfoque_que_no_existe_da_400_y_no_cambia_nada(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = listo(servicio)
    antes = servicio.ver(ident)["cv"]
    for decision in (Decision(accion="enfoque", enfoque="inventado"), Decision(accion="enfoque")):
        with pytest.raises(ErrorServicio) as error:
            servicio.decidir(ident, decision)
        assert error.value.codigo_http == 400
    assert servicio.ver(ident)["cv"] == antes


def test_cambiar_el_enfoque_en_un_perfil_sin_enfoques_da_400(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()], perfil=PERFIL)
    ident = listo(servicio)
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion="enfoque", enfoque="general"))
    assert error.value.codigo_http == 400


def test_cambiar_el_enfoque_de_una_oferta_aprobada_exige_reabrir(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = listo(servicio)
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion="enfoque", enfoque="operario"))
    assert error.value.codigo_http == 409


# --- Titular y competencias en `editar` --------------------------------------------------------------------


def test_cp213_el_titular_editado_se_mantiene_al_aprobar_y_exportar(abrir_servicio, tmp_path):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = listo(servicio)
    cv = cv_de(servicio, ident).model_copy(update={"titular_editado": "Mozo de almacén"})
    vista = servicio.decidir(ident, Decision(accion="editar", cv=cv))
    assert vista["textos_cv"][0]["lineas"][1] == "Mozo de almacén"
    vista = servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    assert vista["estado"] == "aprobada"
    docx = next(a for a in vista["exportados"] if a.endswith(".docx") and "CV" in a.upper())
    texto = "\n".join(p.text for p in Document(tmp_path / "salida" / docx).paragraphs)
    assert "Mozo de almacén" in texto and "Desarrolladora de software" not in texto


def test_cp214_sin_titular_no_hay_linea_en_la_vista_previa_ni_en_el_docx(abrir_servicio, tmp_path):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = listo(servicio)
    cv = cv_de(servicio, ident).model_copy(update={"sin_titular": True})
    vista = servicio.decidir(ident, Decision(accion="editar", cv=cv))
    assert "Desarrolladora de software" not in " ".join(vista["textos_cv"][0]["lineas"])
    vista = servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    docx = next(a for a in vista["exportados"] if a.endswith(".docx") and "CV" in a.upper())
    assert "Desarrolladora de software" not in "\n".join(
        p.text for p in Document(tmp_path / "salida" / docx).paragraphs
    )


def test_cp217_cp218_marcar_sugeridas_las_muestra_y_se_guardan_con_el_cv(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = listo(servicio)
    servicio.decidir(ident, Decision(accion="enfoque", enfoque="operario"))
    assert cv_de(servicio, ident).competencias_marcadas == []  # CP-217: sin marcar no salen
    assert not any(s["titulo"] == "Competencias" for s in servicio.ver(ident)["textos_cv"])  # nada relevante ni marcado
    cv = cv_de(servicio, ident).model_copy(
        update={"competencias_marcadas": ["Puntualidad", "Seguir procedimientos de seguridad"]}
    )
    vista = servicio.decidir(ident, Decision(accion="editar", cv=cv))
    competencias = next(s for s in vista["textos_cv"] if s["titulo"] == "Competencias")
    assert competencias["lineas"] == ["Puntualidad, Seguir procedimientos de seguridad"]
    assert vista["cv"]["competencias_marcadas"] == ["Puntualidad", "Seguir procedimientos de seguridad"]


def test_competencia_marcada_que_no_esta_entre_las_sugeridas_da_400(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = listo(servicio)
    servicio.decidir(ident, Decision(accion="enfoque", enfoque="operario"))
    antes = servicio.ver(ident)["cv"]
    for marcada in ("Liderazgo", "Trabajo en equipo"):  # la segunda ya está en el perfil: no es sugerida
        cv = cv_de(servicio, ident).model_copy(update={"competencias_marcadas": [marcada]})
        with pytest.raises(ErrorServicio) as error:
            servicio.decidir(ident, Decision(accion="editar", cv=cv))
        assert error.value.codigo_http == 400 and marcada in str(error.value)
    assert servicio.ver(ident)["cv"] == antes


def test_marcar_competencias_en_un_enfoque_sin_la_seccion_da_400(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = listo(servicio)  # desarrollo no tiene «competencias»
    cv = cv_de(servicio, ident).model_copy(update={"competencias_marcadas": ["Puntualidad"]})
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion="editar", cv=cv))
    assert error.value.codigo_http == 400


def test_rf87_las_competencias_no_pasan_de_cv_max_competencias(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = listo(servicio)
    servicio.decidir(ident, Decision(accion="enfoque", enfoque="operario"))
    base = cv_de(servicio, ident)
    perfil_con_muchas = [f"Sugerida {i}" for i in range(12)]
    servicio._ctx.perfil = servicio._ctx.perfil.model_copy(
        update={
            "enfoques": [
                e.model_copy(update={"competencias_sugeridas": perfil_con_muchas}) if e.id == "operario" else e
                for e in servicio._ctx.perfil.enfoques
            ]
        }
    )
    vista = servicio.decidir(
        ident, Decision(accion="editar", cv=base.model_copy(update={"competencias_marcadas": perfil_con_muchas}))
    )
    assert len(vista["cv"]["competencias"]) + len(vista["cv"]["competencias_marcadas"]) == 8


def test_editar_no_puede_cambiar_el_enfoque_guardado(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = listo(servicio)
    cv = cv_de(servicio, ident).model_copy(update={"enfoque": "operario", "enfoque_detectado": "operario"})
    vista = servicio.decidir(ident, Decision(accion="editar", cv=cv))
    assert vista["cv"]["enfoque"] == "desarrollo" and vista["cv"]["enfoque_detectado"] == "desarrollo"


# --- CP-220: el guardián no acepta una sugerida como respaldo ----------------------------------------------------


def test_cp220_una_sugerida_marcada_no_es_un_id_del_perfil_para_el_guardian():
    perfil = _perfil_enfoques()
    ctx = ContextoGuardian(
        perfil=perfil,
        requisitos=[req("Python")],
        vocabulario=cargar_vocabulario(),
        idioma="es",
        min_palabras=0,
        max_palabras=10_000,
        hoy=HOY,
    )
    for id_ in ("Puntualidad", "puntualidad"):
        errores, _ = comprobar([FraseLLM(texto="Soy una persona puntual.", ids=[id_])], ctx)
        assert [e.codigo for e in errores] == ["id_inexistente"]
    # Tampoco el id de un enfoque.
    errores, _ = comprobar([FraseLLM(texto="Trabajo en operario.", ids=["operario"])], ctx)
    assert [e.codigo for e in errores] == ["id_inexistente"]


def _perfil_enfoques():
    from evaluador.perfil import cargar_perfil

    return cargar_perfil(PERFIL_ENFOQUES)


# --- Prompts (RF-86) ---------------------------------------------------------------------------------------------


def test_el_prompt_de_la_carta_y_del_resumen_lleva_la_orientacion_del_enfoque(abrir_servicio):
    servicio, redactor = abrir_servicio([carta_ok(), resumen_ok()])
    listo(servicio)
    usuarios = [u for _, u, _ in redactor.peticiones]
    assert len(usuarios) == 2
    assert all("Candidatura orientada a: Desarrollo de software" in u for u in usuarios)


def test_sin_enfoques_el_prompt_no_cambia(abrir_servicio):
    servicio, redactor = abrir_servicio([carta_ok(), resumen_ok()], perfil=PERFIL)
    listo(servicio)
    assert not any("orientada" in u for _, u, _ in redactor.peticiones)


def test_pedir_cambios_tras_cambiar_el_enfoque_usa_el_nuevo_nombre(abrir_servicio):
    servicio, redactor = abrir_servicio([carta_ok(), resumen_ok(), carta_ok()])
    ident = listo(servicio)
    servicio.decidir(ident, Decision(accion="enfoque", enfoque="operario"))
    servicio.decidir(ident, Decision(accion="cambios", destino="carta", comentario="Más breve"))
    servicio.trabajar_cola()
    assert "Candidatura orientada a: Operario y logística" in redactor.peticiones[-1][1]


# --- «Regenerar» (RF-86) ----------------------------------------------------------------------------------------


def test_regenerar_mantiene_el_enfoque_elegido(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()] * 2)
    ident = listo(servicio)
    servicio.decidir(ident, Decision(accion="enfoque", enfoque="operario"))
    servicio.generar(rehacer=True)
    servicio.trabajar_cola()
    cv = cv_de(servicio, ident)
    assert (cv.enfoque, cv.enfoque_detectado) == ("operario", "desarrollo")


def test_regenerar_sin_haber_cambiado_el_enfoque_lo_vuelve_a_detectar(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()] * 2)
    ident = listo(servicio)
    servicio.generar(rehacer=True)
    servicio.trabajar_cola()
    assert cv_de(servicio, ident).enfoque == "desarrollo"
    assert servicio.ver(ident)["oferta"]["enfoque_elegido"] is None


# --- Avisos del perfil (RF-88) ------------------------------------------------------------------------------------


def test_cp221_la_api_de_sesion_trae_los_avisos_del_perfil(abrir_servicio, tmp_path):
    servicio, _ = abrir_servicio([])
    cliente = TestClient(crear_app(servicio, dist=tmp_path / "no_hay", trabajador=False))
    sesion = cliente.get("/api/sesion").json()
    assert [a["codigo"] for a in sesion["avisos_perfil"]] == ["titular_ignorado"]
    assert sesion["avisos"] == []
    cliente.close()


def test_api_sesion_sin_enfoques_avisos_del_perfil_vacios(abrir_servicio, tmp_path):
    servicio, _ = abrir_servicio([], perfil=PERFIL)
    cliente = TestClient(crear_app(servicio, dist=tmp_path / "no_hay", trabajador=False))
    assert cliente.get("/api/sesion").json()["avisos_perfil"] == []
    cliente.close()


def test_la_cli_generar_imprime_los_avisos_del_perfil(tmp_path, capsys):
    resultados = tmp_path / "ev.json"
    escribir_resultados(resultados, verdes=1)
    codigo = main(
        ["generar", "--resultados", str(resultados), "--perfil", str(PERFIL_ENFOQUES), "--salida", str(tmp_path / "s")],
        contexto=contexto(LLMFalso([carta_ok(), resumen_ok()])),
    )
    err = capsys.readouterr().err
    assert codigo == 0
    assert "Aviso del perfil [titular_ignorado]" in err


def test_la_cli_generar_sin_enfoques_no_imprime_avisos_del_perfil(tmp_path, capsys):
    resultados = tmp_path / "ev.json"
    escribir_resultados(resultados, verdes=1)
    main(
        ["generar", "--resultados", str(resultados), "--perfil", str(PERFIL), "--salida", str(tmp_path / "s")],
        contexto=contexto(LLMFalso([carta_ok(), resumen_ok()])),
    )
    assert "Aviso del perfil" not in capsys.readouterr().err


# --- Perfil de ejemplo (RF-89) -------------------------------------------------------------------------------------


def test_rf89_perfil_ejemplo_tiene_los_cinco_enfoques_y_etiquetas_sin_avisos():
    from evaluador.fase2.enfoques import avisos_enfoques, enfoques_de
    from evaluador.perfil import cargar_perfil

    raiz = Path(__file__).resolve().parents[3]
    perfil = cargar_perfil(raiz / "data" / "ejemplos" / "perfil_ejemplo.yaml")
    assert [e.id for e in enfoques_de(perfil)] == [
        "desarrollo",
        "operario",
        "atencion_cliente",
        "diseno_grafico",
        "general",
    ]
    assert all(p.etiquetas for p in perfil.experiencia)
    assert avisos_enfoques(perfil) == []


def test_rf89_oferta_de_almacen_con_el_perfil_de_ejemplo_sale_con_operario():
    from evaluador.config import Config
    from evaluador.fase2.cv import armar_cv, textos_cv
    from evaluador.perfil import cargar_perfil

    raiz = Path(__file__).resolve().parents[3]
    perfil = cargar_perfil(raiz / "data" / "ejemplos" / "perfil_ejemplo.yaml")
    base = oferta_fase2()
    of = base.model_copy(
        update={
            "puesto": "Mozo/a de almacén",
            "requisitos": [
                req("Experiencia en almacén", "hueco"),
                req("Manejo de carretilla", "hueco"),
                req("Picking", "hueco"),
            ],
        }
    )
    vocabulario = cargar_vocabulario()
    assert detectar_enfoque(of, perfil, vocabulario)[0] == "operario"
    cv = armar_cv(of, perfil, Config(), HOY, "es", None, vocabulario)
    assert cv.enfoque == "operario"
    assert cv.experiencia == ["exp-reposicion"]
    assert cv.otras == ["exp-almendral", "exp-ferrovinto"]
    titulos = [t for t, _ in textos_cv(cv, perfil, "es")]
    assert "Competencias técnicas" not in titulos and "Experiencia" in titulos
