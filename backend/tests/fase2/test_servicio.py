"""Tests del servicio de la fase 2: cola, decisiones, historial, reanudación y bloqueo (T25).

Cubre RF-36, RF-58, RF-59, RF-60, RF-61, RF-62, RF-63 y RF-65 (CP-82, CP-121 a CP-129, CP-131, CP-133, CP-134).
Todo con `LLMFalso`, carpetas temporales y, salvo un test marcado, un PDF falso.
"""

import shutil
import threading
import time
from pathlib import Path

import pytest
from docx import Document
from evaluador import prompts
from evaluador.config import Config
from evaluador.fase2 import exportar as modulo_exportar
from evaluador.fase2.modelos import CVArmado, Decision
from evaluador.fase2.servicio import ErrorServicio, abrir
from evaluador.llm import ErrorOllama, LLMFalso
from falsos import (
    PERFIL,
    CierreAbrupto,
    carta_con_go,
    carta_ok,
    contexto,
    escribir_resultados,
    pdf_falso,
    resumen_ok,
)
from pypdf import PdfReader

TEXTO_CON_GO = "Tengo 5 años de experiencia con Go y lo uso cada día en mi trabajo."

SOFFICE = Config().soffice
hay_soffice = shutil.which(SOFFICE) is not None or Path(SOFFICE).exists()


@pytest.fixture(autouse=True)
def _pdf_falso(monkeypatch):
    monkeypatch.setattr(modulo_exportar, "a_pdf", pdf_falso)


@pytest.fixture
def abrir_servicio(tmp_path):
    """Abre un servicio sobre `tmp_path/salida` y lo cierra al terminar el test."""
    abiertos = []

    def _abrir(respuestas, verdes=1, ambar=0, rojas=False, guardian=None, config=None, salida=None, redactor=None):
        resultados = tmp_path / "evaluacion.json"
        if not resultados.exists():
            escribir_resultados(resultados, verdes=verdes, ambar=ambar, extra_rojas=rojas)
        redactor = redactor or LLMFalso(respuestas, nombre="redactor-falso")
        ctx = contexto(redactor, guardian, config)
        servicio = abrir(
            salida or tmp_path / "salida", perfil=PERFIL, resultados=resultados, config=ctx.config, contexto=ctx
        )
        abiertos.append(servicio)
        return servicio, redactor

    yield _abrir
    for servicio in abiertos:
        servicio.cerrar()


def generar_y_trabajar(servicio, **kwargs):
    servicio.generar(**kwargs)
    return servicio.trabajar_cola()


def primera(servicio) -> str:
    return servicio.listar()[0]["identificador"]


def estado(servicio, ident) -> str:
    return next(f["estado"] for f in servicio.listar() if f["identificador"] == ident)


def textos_docx(ruta) -> str:
    return "\n".join(p.text for p in Document(ruta).paragraphs)


# --- Estados y cola (RF-58, RF-63) ---------------------------------------------------------------------


def test_generar_encola_y_la_cola_deja_la_oferta_en_revision(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    resultado = servicio.generar()
    ident = primera(servicio)
    assert resultado.encoladas == [ident]
    assert estado(servicio, ident) == "en_cola"
    assert servicio.estado_cola()["pendientes"][0]["identificador"] == ident

    assert servicio.trabajar_cola() == [ident]
    assert estado(servicio, ident) == "en_revision"
    cola = servicio.estado_cola()
    assert (cola["generando"], cola["pendientes"], cola["progreso"]) == (None, [], None)
    vista = servicio.ver(ident)
    assert vista["carta"]["estado"] == "lista" and vista["resumen"]["estado"] == "lista"
    assert vista["cv"]["tecnologias"][0] == "python"


def test_una_oferta_pasa_por_generando_mientras_se_redacta(abrir_servicio):
    estados_vistos = []

    def calculo(sistema, usuario, esquema):
        estados_vistos.append(servicio_.estado_cola()["generando"])
        estados_vistos.append(estado(servicio_, primera(servicio_)))
        return carta_ok() if sistema == prompts.PROMPT_CARTA else resumen_ok()

    servicio_, _ = abrir_servicio(None, redactor=LLMFalso(calculo))
    generar_y_trabajar(servicio_)
    assert estados_vistos[1] == "generando"
    assert estados_vistos[0] == primera(servicio_)


def test_las_ofertas_se_generan_de_una_en_una_en_el_orden_de_rf33(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()] * 3, verdes=2, ambar=1)
    servicio.generar()
    orden = [f["numero"] for f in servicio.listar()]
    procesadas = []
    servicio.trabajar_cola(progreso=lambda ident: procesadas.append(ident))
    por_ident = {f["identificador"]: f["numero"] for f in servicio.listar()}
    # Primero las verdes por puntuación (1 y 2), después la ámbar (3).
    assert [por_ident[i] for i in procesadas] == [1, 2, 3]
    assert orden == [1, 2, 3]


def test_un_fallo_inesperado_deja_la_oferta_en_error_y_las_demas_siguen(abrir_servicio):
    servicio, _ = abrir_servicio([RuntimeError("fallo inesperado"), carta_ok(), resumen_ok()], verdes=2)
    generar_y_trabajar(servicio)
    filas = {f["numero"]: f for f in servicio.listar()}
    assert filas[1]["estado"] == "error"
    assert "fallo inesperado" in filas[1]["motivo"]
    assert filas[2]["estado"] == "en_revision"


def test_ollama_caido_no_es_error_la_oferta_llega_a_revision(abrir_servicio):
    caido = ErrorOllama("Ollama no responde.")
    servicio, _ = abrir_servicio([caido, caido])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    assert estado(servicio, ident) == "en_revision"
    assert servicio.ver(ident)["carta"]["estado"] == "fallida"


def test_listar_incluye_rojas_y_grises_sin_estado_de_la_fase_2(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()], verdes=1, rojas=True)
    filas = servicio.listar()
    assert [f["color"] for f in filas] == ["verde", "rojo", "gris"]
    assert [f["estado"] for f in filas] == [None, None, None]
    # RF-67: solo cuentan los huecos obligatorios (la roja tiene uno obligatorio y otro deseable).
    assert [f["huecos_obligatorios"] for f in filas] == [0, 1, 0]
    generar_y_trabajar(servicio)
    assert [f["estado"] for f in servicio.listar()] == ["en_revision", None, None]


def test_ver_una_oferta_roja_solo_trae_la_fase_1_y_una_desconocida_es_404(abrir_servicio):
    servicio, _ = abrir_servicio([], verdes=1, rojas=True)
    roja = servicio.listar()[1]["identificador"]
    vista = servicio.ver(roja)
    assert vista["estado"] is None and vista["carta"] is None and vista["oferta"]["color"] == "rojo"
    with pytest.raises(ErrorServicio) as error:
        servicio.ver("000000000000")
    assert error.value.codigo_http == 404


# --- CP-82: lo aprobado no se repite (RF-36) -----------------------------------------------------------------


def test_cp82_oferta_ya_aprobada_se_salta_y_con_rehacer_se_genera_de_nuevo(abrir_servicio):
    servicio, redactor = abrir_servicio([carta_ok(), resumen_ok(), carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    llamadas = redactor.llamadas

    resultado = servicio.generar()
    assert resultado.preparacion.ya_aprobadas == [ident]
    assert resultado.encoladas == []
    assert servicio.trabajar_cola() == []
    assert redactor.llamadas == llamadas and estado(servicio, ident) == "aprobada"

    resultado = servicio.generar(rehacer=True)
    assert resultado.encoladas == [ident]
    servicio.trabajar_cola()
    assert redactor.llamadas == llamadas + 2
    assert estado(servicio, ident) == "en_revision"
    assert len(servicio.ver(ident)["carta"]["versiones"]) == 1  # historial nuevo, no acumulado


def test_una_oferta_en_revision_se_retoma_sin_volver_a_generarla(abrir_servicio):
    servicio, redactor = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    llamadas = redactor.llamadas
    resultado = servicio.generar()
    ident = primera(servicio)
    assert resultado.encoladas == [] and resultado.retomadas == [ident]
    servicio.trabajar_cola()
    assert redactor.llamadas == llamadas


def test_una_oferta_descartada_no_se_regenera_salvo_con_rehacer(abrir_servicio):
    servicio, redactor = abrir_servicio([carta_ok(), resumen_ok(), carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    servicio.decidir(ident, Decision(accion="descartar"))
    resultado = servicio.generar()
    assert resultado.omitidas == [ident] and resultado.encoladas == []
    assert servicio.generar(rehacer=True).encoladas == [ident]


def test_una_oferta_en_error_se_vuelve_a_generar_con_generar(abrir_servicio):
    servicio, _ = abrir_servicio([RuntimeError("fallo"), carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    assert estado(servicio, ident) == "error"
    assert servicio.generar().encoladas == [ident]
    servicio.trabajar_cola()
    assert estado(servicio, ident) == "en_revision"


def test_numeros_que_no_son_verdes_ni_ambar_son_un_error_del_servicio(abrir_servicio):
    servicio, _ = abrir_servicio([], verdes=1, rojas=True)
    with pytest.raises(ErrorServicio) as error:
        servicio.generar(numeros=[2])
    assert error.value.codigo_http == 400 and "no es verde ni ámbar" in str(error.value)


# --- Aprobar (CP-121 a CP-123) ----------------------------------------------------------------------


def test_cp121_aprobar_exporta_cuatro_archivos_y_pasa_a_aprobada(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    assert estado(servicio, ident) == "aprobada"
    archivos = servicio.ver(ident)["exportados"]
    assert len(archivos) == 4
    assert {Path(a).suffix for a in archivos} == {".docx", ".pdf"}
    for nombre in archivos:
        assert servicio.ruta_exportado(nombre).exists()
    lista = servicio.exportados()
    assert [e["identificador"] for e in lista] == [ident]
    assert sorted(lista[0]["archivos"]) == sorted(archivos)


@pytest.mark.libreoffice
@pytest.mark.skipif(not hay_soffice, reason="LibreOffice (soffice) no está disponible")
def test_cp121_aprobar_con_libreoffice_real_genera_los_pdf(abrir_servicio, monkeypatch):
    monkeypatch.undo()  # sin el PDF falso
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()], config=Config())
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    archivos = servicio.ver(ident)["exportados"]
    pdfs = [a for a in archivos if a.endswith(".pdf")]
    assert len(archivos) == 4 and len(pdfs) == 2
    for pdf in pdfs:
        assert len(PdfReader(str(servicio.ruta_exportado(pdf))).pages) >= 1


def test_cp122_aprobar_con_la_carta_fallida_se_rechaza_y_sigue_en_revision(abrir_servicio):
    servicio, _ = abrir_servicio(["mal", "mal", "mal", resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    assert error.value.codigo_http == 409 and "fallida" in str(error.value)
    assert estado(servicio, ident) == "en_revision"
    assert servicio.ver(ident)["exportados"] == []


def test_cp123_aprobar_requiere_revision_necesita_confirmacion(abrir_servicio):
    servicio, _ = abrir_servicio([carta_con_go()] * 3 + [resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    assert servicio.ver(ident)["carta"]["estado"] == "requiere_revision"
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion="aprobar"))
    assert error.value.codigo_http == 409 and estado(servicio, ident) == "en_revision"
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    assert estado(servicio, ident) == "aprobada"


# --- Editar (CP-124, RF-60) ------------------------------------------------------------------------------


def test_cp124_edicion_con_go_se_guarda_con_avisos(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    vista = servicio.decidir(ident, Decision(accion="editar", destino="carta", texto=TEXTO_CON_GO))
    ultima = vista["carta"]["versiones"][-1]
    assert ultima["origen"] == "usuario" and ultima["contenido"] == TEXTO_CON_GO
    assert {"sin_respaldo", "numero"} <= {a["codigo"] for a in ultima["avisos"]}
    assert vista["carta"]["texto"] == TEXTO_CON_GO
    assert vista["estado"] == "en_revision"


def test_editar_el_cv_con_ids_ajenos_al_perfil_da_422_y_no_cambia_nada(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    cv = CVArmado.model_validate(servicio.ver(ident)["cv"])
    malo = cv.model_copy(update={"tecnologias": [*cv.tecnologias, "rust"]})
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion="editar", cv=malo))
    assert error.value.codigo_http == 422 and "rust" in str(error.value)
    assert servicio.ver(ident)["cv"]["tecnologias"] == cv.tecnologias


def test_editar_el_cv_quita_un_elemento_y_la_vista_previa_lo_refleja(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    cv = CVArmado.model_validate(servicio.ver(ident)["cv"])
    assert any("SQL" in linea for s in servicio.ver(ident)["textos_cv"] for linea in s["lineas"])
    vista = servicio.decidir(
        ident, Decision(accion="editar", cv=cv.model_copy(update={"tecnologias": ["python", "java"]}))
    )
    assert vista["cv"]["tecnologias"] == ["python", "java"]
    assert not any("SQL" in linea for s in vista["textos_cv"] for linea in s["lineas"])


def test_ver_trae_los_elementos_del_perfil_con_id_y_etiqueta_y_nada_mas(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    elementos = servicio.ver(primera(servicio))["elementos_perfil"]
    claves = {"experiencia", "otras", "proyectos", "tecnologias", "formacion", "certificaciones", "idiomas"}
    assert set(elementos) == claves
    assert {"id": "python", "etiqueta": "Python"} in elementos["tecnologias"]
    assert all(set(e) == {"id", "etiqueta"} for lista in elementos.values() for e in lista)


def test_ver_sin_generar_no_trae_elementos_del_perfil_con_datos(abrir_servicio):
    servicio, _ = abrir_servicio([])
    assert servicio.ver(primera(servicio))["elementos_perfil"] == {}


def test_textos_cv_lleva_la_clave_de_seccion_y_los_ids_de_sus_elementos(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    vista = servicio.ver(primera(servicio))
    assert vista["textos_cv"][0]["clave"] is None  # cabecera de contacto
    por_clave = {s["clave"]: s for s in vista["textos_cv"] if s["clave"]}
    # Las tecnologías van agrupadas por área (D44): una línea por área, y los ids en el orden de las líneas.
    assert sorted(por_clave["tecnologias"]["ids"]) == sorted(vista["cv"]["tecnologias"])
    assert all(" | " not in linea for linea in por_clave["tecnologias"]["lineas"])
    assert all(s["ids"] == vista["cv"][c] for c, s in por_clave.items() if c != "tecnologias")
    # Los nombres de las tecnologías van por id, en el mismo orden (un nombre con coma no rompe el emparejamiento).
    tec = por_clave["tecnologias"]
    assert len(tec["nombres"]) == len(tec["ids"])
    assert ", ".join(tec["nombres"]) == ", ".join(linea.split(": ", 1)[1] for linea in tec["lineas"])


def test_cp144_editar_el_cv_deja_una_entrada_persistente_en_el_historial(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    vista = servicio.ver(ident)
    assert vista["historial_cv"] == []
    cv = CVArmado.model_validate(vista["cv"])
    libres = [e["id"] for e in vista["elementos_perfil"]["tecnologias"] if e["id"] not in cv.tecnologias]
    nuevas = [t for t in cv.tecnologias if t != "sql"] + libres[:1]
    vista = servicio.decidir(ident, Decision(accion="editar", cv=cv.model_copy(update={"tecnologias": nuevas})))
    assert len(vista["historial_cv"]) == 1
    entrada = vista["historial_cv"][0]
    assert entrada["tipo"] == "cv" and entrada["fecha"]
    assert "SQL" in entrada["resumen"] and "SQL" in " ".join(entrada["quitados"])
    assert len(entrada["anadidos"]) == len(libres[:1])
    # Persistente: se vuelve a leer del almacén y sigue ahí; editar solo texto no añade entradas.
    servicio.decidir(ident, Decision(accion="editar", destino="carta", texto="Texto propio de la carta."))
    assert servicio.ver(ident)["historial_cv"] == [entrada]


def test_editar_el_cv_sin_cambios_no_deja_entrada_en_el_historial(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    cv = CVArmado.model_validate(servicio.ver(ident)["cv"])
    assert servicio.decidir(ident, Decision(accion="editar", cv=cv))["historial_cv"] == []


# --- Pedir cambios, historial y cola (CP-125, CP-126, CP-133, CP-134) -----------------------------------------


def test_cp125_pedir_cambios_pasa_por_la_cola_y_el_redactor_recibe_el_comentario(abrir_servicio):
    servicio, redactor = abrir_servicio([carta_ok(), resumen_ok(), carta_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    servicio.decidir(ident, Decision(accion="cambios", destino="carta", comentario="Más corta"))
    assert estado(servicio, ident) == "en_cola"  # espera su turno en la cola
    assert servicio.estado_cola()["pendientes"][0]["identificador"] == ident
    servicio.trabajar_cola()
    assert "Comentario del usuario: Más corta" in redactor.peticiones[-1][1]
    assert estado(servicio, ident) == "en_revision"
    versiones = servicio.ver(ident)["carta"]["versiones"]
    assert [v["origen"] for v in versiones] == ["redactor", "redactor"]


def test_cp126_pedir_cambios_con_tres_redacciones_fallidas_quita_frases_y_vuelve_a_revision(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()] + [carta_con_go()] * 3)
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    servicio.decidir(ident, Decision(accion="cambios", destino="carta", comentario="Menciona Go"))
    servicio.trabajar_cola()
    vista = servicio.ver(ident)
    assert vista["estado"] == "en_revision"
    assert vista["carta"]["estado"] == "requiere_revision"
    assert len(vista["carta"]["versiones"][-1]["quitadas"]) == 1


def test_cp133_una_peticion_de_cambios_se_atiende_antes_que_las_ofertas_pendientes(tmp_path, abrir_servicio):
    respuestas = [carta_ok(), resumen_ok()] + [carta_ok()] + [carta_ok(), resumen_ok()] * 3
    servicio, _ = abrir_servicio(respuestas, verdes=4)
    servicio.generar(numeros=[1])
    servicio.trabajar_cola()
    por_numero = {f["numero"]: f["identificador"] for f in servicio.listar()}

    servicio.generar(numeros=[2, 3, 4])
    assert len(servicio.estado_cola()["pendientes"]) == 3
    servicio.decidir(por_numero[1], Decision(accion="cambios", destino="carta", comentario="Más corta"))
    procesadas = []
    servicio.trabajar_cola(progreso=procesadas.append)
    assert procesadas == [por_numero[1], por_numero[2], por_numero[3], por_numero[4]]


def test_cp134_historial_tras_una_edicion_y_una_peticion_de_cambios(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok(), carta_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    servicio.decidir(ident, Decision(accion="editar", destino="carta", texto="Texto propio de la carta."))
    servicio.decidir(ident, Decision(accion="cambios", destino="carta", comentario="Mejora el tono"))
    servicio.trabajar_cola()
    versiones = servicio.ver(ident)["carta"]["versiones"]
    assert [v["origen"] for v in versiones] == ["redactor", "usuario", "redactor"]
    assert [v["numero"] for v in versiones] == [1, 2, 3]
    assert versiones[2]["comentario"] == "Mejora el tono"
    assert all(v["fecha"] for v in versiones)


# --- Descartar y reabrir (CP-127, CP-128) -----------------------------------------------------------------


def test_cp127_descartar_y_despues_reabrir(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    servicio.decidir(ident, Decision(accion="descartar"))
    assert estado(servicio, ident) == "descartada"
    assert servicio.ver(ident)["exportados"] == []
    servicio.decidir(ident, Decision(accion="reabrir"))
    assert estado(servicio, ident) == "en_revision"


def test_cp128_reabrir_una_aprobada_y_aprobar_de_nuevo_sobrescribe_los_archivos(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    archivos = servicio.ver(ident)["exportados"]
    carta_docx = next(servicio.ruta_exportado(a) for a in archivos if a.startswith("carta") and a.endswith(".docx"))
    assert "Texto nuevo y propio." not in textos_docx(carta_docx)

    servicio.decidir(ident, Decision(accion="reabrir"))
    assert estado(servicio, ident) == "en_revision"
    servicio.decidir(ident, Decision(accion="editar", destino="carta", texto="Texto nuevo y propio."))
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    assert estado(servicio, ident) == "aprobada"
    assert servicio.ver(ident)["exportados"] == archivos  # mismos nombres: se sobrescriben
    assert "Texto nuevo y propio." in textos_docx(carta_docx)


@pytest.mark.parametrize("accion", ["aprobar", "editar", "cambios", "descartar"])
def test_en_aprobada_solo_se_acepta_reabrir(abrir_servicio, accion):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion=accion, destino="carta", texto="x", comentario="x"))
    assert error.value.codigo_http == 409 and "reabrir" in str(error.value)


def test_decidir_sobre_una_oferta_desconocida_es_404(abrir_servicio):
    servicio, _ = abrir_servicio([])
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir("000000000000", Decision(accion="descartar"))
    assert error.value.codigo_http == 404


def test_decidir_sobre_una_oferta_en_cola_o_generando_es_409(abrir_servicio):
    capturado = []

    def calculo(sistema, usuario, esquema):
        try:
            servicio_.decidir(primera(servicio_), Decision(accion="descartar"))
        except ErrorServicio as error:
            capturado.append(error.codigo_http)
        return carta_ok() if sistema == prompts.PROMPT_CARTA else resumen_ok()

    servicio_, _ = abrir_servicio(None, redactor=LLMFalso(calculo))
    servicio_.generar()
    with pytest.raises(ErrorServicio) as en_cola:
        servicio_.decidir(primera(servicio_), Decision(accion="descartar"))
    assert en_cola.value.codigo_http == 409
    servicio_.trabajar_cola()
    assert capturado and set(capturado) == {409}  # también durante la generación


# --- Persistencia y reanudación (CP-129, CP-130, RF-62) -----------------------------------------------------


def test_cp129_se_cierra_y_se_vuelve_a_abrir_con_la_oferta_en_revision(tmp_path, abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok(), carta_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    servicio.decidir(ident, Decision(accion="editar", destino="carta", texto="Texto propio de la carta."))
    antes = servicio.ver(ident)
    servicio.cerrar()

    nuevo, redactor = abrir_servicio([])
    assert estado(nuevo, ident) == "en_revision"
    despues = nuevo.ver(ident)
    assert despues["carta"] == antes["carta"]  # carta e historial intactos
    assert despues["cv"] == antes["cv"]
    assert redactor.llamadas == 0


def test_cp130_una_oferta_interrumpida_mientras_se_generaba_se_retoma_al_volver_a_abrir(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), CierreAbrupto("se cierra el programa")])
    servicio.generar()
    with pytest.raises(CierreAbrupto):
        servicio.trabajar_cola()
    ident = primera(servicio)
    assert estado(servicio, ident) == "generando"
    servicio.cerrar()

    nuevo, redactor = abrir_servicio([resumen_ok()])
    assert nuevo.estado_cola()["pendientes"][0]["identificador"] == ident
    assert nuevo.trabajar_cola() == [ident]
    assert redactor.llamadas == 1  # solo el resumen: la carta ya estaba redactada
    assert estado(nuevo, ident) == "en_revision"
    assert nuevo.ver(ident)["carta"]["redacciones"] == 1


def test_una_peticion_de_cambios_pendiente_sobrevive_a_un_cierre(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    servicio.decidir(ident, Decision(accion="cambios", destino="carta", comentario="Más corta"))
    servicio.cerrar()

    nuevo, redactor = abrir_servicio([carta_ok()])
    assert estado(nuevo, ident) == "en_cola"
    nuevo.trabajar_cola()
    assert "Más corta" in redactor.peticiones[0][1]
    assert estado(nuevo, ident) == "en_revision"


# --- Bloqueo (CP-131) --------------------------------------------------------------------------------


def test_cp131_segundo_proceso_sobre_la_misma_carpeta_de_salida_da_error(tmp_path, abrir_servicio):
    abrir_servicio([])
    with pytest.raises(ErrorServicio) as error:
        abrir(
            tmp_path / "salida",
            perfil=PERFIL,
            resultados=tmp_path / "evaluacion.json",
            contexto=contexto(LLMFalso([])),
        )
    assert error.value.codigo_http == 409 and "ya está trabajando" in str(error.value)


def test_cerrar_libera_el_bloqueo(tmp_path, abrir_servicio):
    servicio, _ = abrir_servicio([])
    servicio.cerrar()
    otro = abrir(
        tmp_path / "salida", perfil=PERFIL, resultados=tmp_path / "evaluacion.json", contexto=contexto(LLMFalso([]))
    )
    otro.cerrar()


# --- Sesión (diseño §4.8, §4.10) -----------------------------------------------------------------------


def test_abrir_sin_rutas_retoma_la_ultima_sesion(tmp_path, abrir_servicio):
    servicio, _ = abrir_servicio([])
    servicio.cerrar()
    retomado = abrir(tmp_path / "salida", contexto=contexto(LLMFalso([])))
    try:
        assert len(retomado.listar()) == 1
        sesion = retomado.sesion()
        assert sesion["perfil"] == str(PERFIL) and sesion["resultados"].endswith("evaluacion.json")
        assert sesion["falta"] == []
    finally:
        retomado.cerrar()


def test_abrir_con_un_perfil_que_no_existe_da_error_y_no_deja_el_bloqueo(tmp_path):
    escribir_resultados(tmp_path / "evaluacion.json")
    with pytest.raises(ErrorServicio) as error:
        abrir(tmp_path / "salida", perfil=tmp_path / "no_existe.yaml", resultados=tmp_path / "evaluacion.json")
    assert error.value.codigo_http == 400 and "no existe" in str(error.value)
    otro = abrir(
        tmp_path / "salida", perfil=PERFIL, resultados=tmp_path / "evaluacion.json", contexto=contexto(LLMFalso([]))
    )
    otro.cerrar()


def test_abrir_con_un_json_que_no_es_de_evaluar_da_error(tmp_path):
    (tmp_path / "mal.json").write_text("{no es json", encoding="utf-8")
    with pytest.raises(ErrorServicio) as error:
        abrir(tmp_path / "salida", perfil=PERFIL, resultados=tmp_path / "mal.json")
    assert error.value.codigo_http == 400


def test_abrir_sin_resultados_ni_perfil_indica_lo_que_falta(tmp_path):
    servicio = abrir(tmp_path / "salida", contexto=contexto(LLMFalso([])))
    try:
        sesion = servicio.sesion()
        assert sesion["falta"] == ["resultados", "perfil"]
        assert servicio.listar() == []
        with pytest.raises(ErrorServicio) as error:
            servicio.generar()
        assert error.value.codigo_http == 409
    finally:
        servicio.cerrar()


def test_elegir_la_sesion_carga_los_resultados_y_la_guarda(tmp_path):
    servicio = abrir(tmp_path / "salida", contexto=contexto(LLMFalso([])))
    try:
        escribir_resultados(tmp_path / "evaluacion.json", verdes=2)
        servicio.elegir_sesion(resultados=tmp_path / "evaluacion.json", perfil=PERFIL)
        assert len(servicio.listar()) == 2
        assert servicio.sesion()["falta"] == []
    finally:
        servicio.cerrar()
    assert (tmp_path / "salida" / "sesion.json").exists()


# --- Descargas y datos para la web ----------------------------------------------------------------------------


@pytest.mark.parametrize("nombre", ["../secreto.docx", "a/b.docx", "a\\b.docx", "..", "C:/Windows/x.docx", ""])
def test_ruta_exportado_rechaza_nombres_peligrosos(abrir_servicio, nombre):
    servicio, _ = abrir_servicio([])
    with pytest.raises(ErrorServicio) as error:
        servicio.ruta_exportado(nombre)
    assert error.value.codigo_http == 400


def test_ruta_exportado_solo_entrega_archivos_exportados(tmp_path, abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    with pytest.raises(ErrorServicio) as error:
        servicio.ruta_exportado("estado_fase2.sqlite")  # existe, pero no es un documento exportado
    assert error.value.codigo_http == 404
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    nombre = servicio.ver(ident)["exportados"][0]
    assert servicio.ruta_exportado(nombre).parent == (tmp_path / "salida")


def test_ver_trae_la_evidencia_de_los_ids_citados_y_los_textos(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    vista = servicio.ver(primera(servicio))
    assert vista["evidencia"]["python"] == {"nombre": "Python", "evidencia": "Proyectos ficticios con Python"}
    assert vista["carta"]["texto"].rstrip().endswith("Marta Ejemplo Quiroga")
    assert vista["resumen"]["texto"].startswith("Desarrolladora con Python")
    assert vista["textos_cv"][0]["lineas"][0] == "Marta Ejemplo Quiroga"


def test_ver_junta_los_avisos_de_la_version_vigente_de_cada_documento(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    generar_y_trabajar(servicio)
    ident = primera(servicio)
    avisos = servicio.ver(ident)["avisos"]
    assert set(avisos) == {"oferta", "carta", "carta_alternativa", "resumen", "cv"}
    assert all(isinstance(lista, list) for lista in avisos.values())
    servicio.decidir(ident, Decision(accion="editar", destino="carta", texto=TEXTO_CON_GO))
    avisos = servicio.ver(ident)["avisos"]
    assert {"sin_respaldo", "numero"} <= {a["codigo"] for a in avisos["carta"]}  # los de la edición vigente


def test_el_trabajador_espera_sin_fallar_si_aun_no_hay_sesion(tmp_path):
    servicio = abrir(tmp_path / "salida", contexto=contexto(LLMFalso([carta_ok(), resumen_ok()])))
    servicio.iniciar_trabajador()
    try:
        escribir_resultados(tmp_path / "evaluacion.json")
        servicio.elegir_sesion(resultados=tmp_path / "evaluacion.json", perfil=PERFIL)
        servicio.generar()
        ident = primera(servicio)
        limite = time.monotonic() + 20
        while estado(servicio, ident) != "en_revision" and time.monotonic() < limite:
            time.sleep(0.05)
        assert estado(servicio, ident) == "en_revision"
        assert servicio.error_trabajador is None
    finally:
        servicio.cerrar()


# --- Trabajador en segundo plano (la web) -----------------------------------------------------------------------


def test_el_trabajador_en_segundo_plano_procesa_la_cola(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    servicio.iniciar_trabajador()
    try:
        servicio.generar()
        ident = primera(servicio)
        limite = time.monotonic() + 20
        while estado(servicio, ident) != "en_revision" and time.monotonic() < limite:
            time.sleep(0.05)
        assert estado(servicio, ident) == "en_revision"
    finally:
        servicio.detener_trabajador()
    assert not any(h.name == "trabajador-fase2" for h in threading.enumerate())
