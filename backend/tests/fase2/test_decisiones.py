"""Tests de las decisiones del grafo tras la revisión humana (T25, RF-57, RF-59, RF-60, RF-61; diseño §4.9).

Usan `LLMFalso`, `MemorySaver` y una carpeta temporal para lo exportado. El PDF se sustituye por uno falso.
"""

import pytest
from evaluador.fase2 import exportar as modulo_exportar
from evaluador.fase2.grafo import (
    comando_decision,
    config_hilo,
    construir_grafo,
    documento,
    errores_cv,
    estado_inicial,
    motivo_rechazo,
    texto_carta_vigente,
    texto_resumen_vigente,
)
from evaluador.fase2.modelos import CVArmado, Decision
from evaluador.llm import ErrorOllama, LLMFalso
from evaluador.perfil import cargar_perfil
from falsos import (
    PERFIL,
    carta_con_go,
    carta_ok,
    contexto,
    oferta_fase2,
    pdf_falso,
    resumen_ok,
)
from langgraph.checkpoint.memory import MemorySaver

CFG = config_hilo("abc123def456")


@pytest.fixture(autouse=True)
def _pdf_falso(monkeypatch):
    monkeypatch.setattr(modulo_exportar, "a_pdf", pdf_falso)


def arrancar(tmp_path, respuestas):
    """Genera una oferta hasta la revisión. Devuelve (grafo, redactor)."""
    redactor = LLMFalso(respuestas, nombre="redactor-falso")
    ctx = contexto(redactor)
    ctx.salida = tmp_path
    grafo = construir_grafo(ctx, MemorySaver())
    grafo.invoke(estado_inicial(oferta_fase2()), CFG)
    return grafo, redactor


def decidir(grafo, **datos):
    """Aplica una decisión y devuelve el estado guardado."""
    grafo.invoke(comando_decision(Decision(**datos), "token-prueba"), CFG)
    return grafo.get_state(CFG)


TEXTO_CON_GO = "Tengo 5 años de experiencia con Go y lo uso cada día en mi trabajo."


# --- El grafo no termina: vuelve siempre a la revisión (RF-57, §4.9) -----------------------------


def test_cp127_descartar_y_reabrir(tmp_path):
    grafo, _ = arrancar(tmp_path, [carta_ok(), resumen_ok()])
    estado = decidir(grafo, accion="descartar")
    assert estado.values["estado"] == "descartada"
    assert estado.next == ("revision_humana",)  # el grafo no termina: se puede reabrir
    assert estado.values["exportados"] == []
    assert list(tmp_path.iterdir()) == []  # descartar no exporta nada

    estado = decidir(grafo, accion="reabrir")
    assert estado.values["estado"] == "en_revision"
    assert estado.next == ("revision_humana",)


def test_varias_decisiones_seguidas_no_repiten_efectos_del_nodo_de_revision(tmp_path):
    grafo, redactor = arrancar(tmp_path, [carta_ok(), resumen_ok()])
    llamadas = redactor.llamadas
    for accion in ("descartar", "reabrir", "descartar", "reabrir"):
        estado = decidir(grafo, accion=accion)
    assert estado.values["estado"] == "en_revision"
    assert redactor.llamadas == llamadas
    assert len(documento(estado.values, "carta").versiones) == 1


# --- Aprobar (CP-121) -----------------------------------------------------------------------------


def test_cp121_aprobar_exporta_cuatro_archivos_y_pasa_a_aprobada(tmp_path):
    grafo, _ = arrancar(tmp_path, [carta_ok(), resumen_ok()])
    estado = decidir(grafo, accion="aprobar")
    valores = estado.values
    assert valores["estado"] == "aprobada"
    assert valores["fecha_aprobacion"]
    assert sorted(valores["exportados"]) == [
        "carta_casa_ficticia_sl_abc123def456.docx",
        "carta_casa_ficticia_sl_abc123def456.pdf",
        "cv_casa_ficticia_sl_abc123def456.docx",
        "cv_casa_ficticia_sl_abc123def456.pdf",
    ]
    for nombre in valores["exportados"]:
        assert (tmp_path / nombre).exists()
    assert estado.next == ("revision_humana",)


def test_aprobar_sin_pdf_guarda_el_docx_y_deja_el_aviso(tmp_path, monkeypatch):
    def sin_pdf(ruta_docx, soffice, timeout=120):
        from evaluador.modelos import Aviso

        return None, Aviso(codigo="sin_pdf", mensaje="No se generó el PDF (prueba).")

    monkeypatch.setattr(modulo_exportar, "a_pdf", sin_pdf)
    grafo, _ = arrancar(tmp_path, [carta_ok(), resumen_ok()])
    valores = decidir(grafo, accion="aprobar").values
    assert valores["estado"] == "aprobada"
    assert sorted(valores["exportados"]) == [
        "carta_casa_ficticia_sl_abc123def456.docx",
        "cv_casa_ficticia_sl_abc123def456.docx",
    ]
    assert [a["codigo"] for a in valores["avisos_exportacion"]] == ["sin_pdf", "sin_pdf"]


def test_el_cv_exportado_lleva_el_resumen_y_la_carta_su_firma(tmp_path):
    from docx import Document

    grafo, _ = arrancar(tmp_path, [carta_ok(), resumen_ok()])
    decidir(grafo, accion="aprobar")
    cv = "\n".join(p.text for p in Document(tmp_path / "cv_casa_ficticia_sl_abc123def456.docx").paragraphs)
    carta = "\n".join(p.text for p in Document(tmp_path / "carta_casa_ficticia_sl_abc123def456.docx").paragraphs)
    assert "Marta Ejemplo Quiroga" in cv
    assert "Desarrolladora con Python" in cv  # el resumen aprobado
    assert carta.rstrip().endswith("Marta Ejemplo Quiroga")  # la firma la pone el código


# --- Editar (CP-124, RF-60) -----------------------------------------------------------------------


def test_cp124_edicion_con_go_se_guarda_con_avisos_sin_bloquear(tmp_path):
    grafo, _ = arrancar(tmp_path, [carta_ok(), resumen_ok()])
    estado = decidir(grafo, accion="editar", destino="carta", texto=TEXTO_CON_GO)
    carta = documento(estado.values, "carta")
    ultima = carta.versiones[-1]
    assert ultima.origen == "usuario"
    assert ultima.contenido == TEXTO_CON_GO  # la edición se guarda tal cual
    codigos = {a.codigo for a in ultima.avisos}
    assert {"sin_respaldo", "numero"} <= codigos
    assert estado.values["estado"] == "en_revision"
    assert carta.estado == "lista"
    assert texto_carta_vigente(carta, cargar_perfil(PERFIL)) == TEXTO_CON_GO


def test_edicion_de_un_resumen_fallida_lo_deja_lista_y_entra_en_el_cv(tmp_path):
    grafo, _ = arrancar(tmp_path, [carta_ok(), "no es json", "tampoco", "ni esto"])
    estado = grafo.get_state(CFG)
    assert documento(estado.values, "resumen").estado == "fallida"
    assert "sin_resumen" in [a["codigo"] for a in estado.values["cv"]["avisos"]]

    estado = decidir(grafo, accion="editar", destino="resumen", texto="Desarrolladora con Python y Java.")
    assert documento(estado.values, "resumen").estado == "lista"
    assert texto_resumen_vigente(documento(estado.values, "resumen")) == "Desarrolladora con Python y Java."
    assert "sin_resumen" not in [a["codigo"] for a in estado.values["cv"]["avisos"]]


def test_editar_el_cv_cambia_los_elementos_elegidos(tmp_path):
    grafo, _ = arrancar(tmp_path, [carta_ok(), resumen_ok()])
    cv = CVArmado.model_validate(grafo.get_state(CFG).values["cv"])
    assert "sql" in cv.tecnologias
    editado = cv.model_copy(update={"tecnologias": [t for t in cv.tecnologias if t != "sql"]})
    estado = decidir(grafo, accion="editar", cv=editado)
    assert "sql" not in estado.values["cv"]["tecnologias"]
    assert estado.values["estado"] == "en_revision"


def test_editar_el_cv_conserva_los_avisos_del_armado(tmp_path):
    grafo, _ = arrancar(tmp_path, [carta_ok(), "mal", "mal", "mal"])
    cv = CVArmado.model_validate(grafo.get_state(CFG).values["cv"])
    assert cv.avisos  # sin_resumen
    estado = decidir(grafo, accion="editar", cv=cv.model_copy(update={"avisos": []}))
    assert [a["codigo"] for a in estado.values["cv"]["avisos"]] == [a.codigo for a in cv.avisos]


# --- Pedir cambios (CP-125, CP-126) ------------------------------------------------------------------


def test_cp125_pedir_cambios_pasa_el_comentario_y_la_version_anterior_al_redactor(tmp_path):
    grafo, redactor = arrancar(tmp_path, [carta_ok(), resumen_ok(), carta_ok()])
    estado = decidir(grafo, accion="cambios", destino="carta", comentario="Hazla más corta")
    peticion = redactor.peticiones[-1][1]
    assert "Comentario del usuario: Hazla más corta" in peticion
    assert "Frase 1 [ids:" in peticion and "Aplico Python en mi trabajo diario" in peticion  # versión anterior
    carta = documento(estado.values, "carta")
    assert [v.origen for v in carta.versiones] == ["redactor", "redactor"]
    assert carta.versiones[0].comentario is None
    assert carta.versiones[1].comentario == "Hazla más corta"
    assert estado.values["estado"] == "en_revision"
    assert estado.next == ("revision_humana",)
    assert redactor.llamadas == 3  # solo se rehizo la carta: el resumen no se toca


def test_pedir_cambios_vuelve_a_dar_tres_redacciones_aunque_la_ronda_anterior_fuera_la_tercera(tmp_path):
    grafo, redactor = arrancar(tmp_path, [carta_con_go()] * 3 + [resumen_ok()] + [carta_con_go()] * 3)
    antes = redactor.llamadas
    decidir(grafo, accion="cambios", destino="carta", comentario="Otra vez")
    assert redactor.llamadas - antes == 3  # la ronda se puso a 0


def test_cp126_pedir_cambios_con_tres_redacciones_fallidas_quita_las_frases(tmp_path):
    grafo, redactor = arrancar(tmp_path, [carta_ok(), resumen_ok()] + [carta_con_go()] * 3)
    estado = decidir(grafo, accion="cambios", destino="carta", comentario="Menciona Go")
    carta = documento(estado.values, "carta")
    assert carta.estado == "requiere_revision"
    final = carta.versiones[-1]
    assert len(final.quitadas) == 1 and "Go" in final.quitadas[0].texto
    assert carta.redacciones == 4  # 1 de la generación y 3 de la petición
    assert estado.values["estado"] == "en_revision"
    assert estado.next == ("revision_humana",)


def test_pedir_cambios_del_resumen_no_toca_la_carta(tmp_path):
    grafo, redactor = arrancar(tmp_path, [carta_ok(), resumen_ok(), resumen_ok()])
    estado = decidir(grafo, accion="cambios", destino="resumen", comentario="Más técnico")
    assert "Comentario del usuario: Más técnico" in redactor.peticiones[-1][1]
    assert len(documento(estado.values, "carta").versiones) == 1
    assert len(documento(estado.values, "resumen").versiones) == 2
    assert estado.values["estado"] == "en_revision"


def test_el_comentario_no_se_repite_en_la_siguiente_redaccion_normal(tmp_path):
    grafo, redactor = arrancar(tmp_path, [carta_ok(), resumen_ok(), carta_ok(), carta_ok()])
    decidir(grafo, accion="cambios", destino="carta", comentario="Primero")
    decidir(grafo, accion="cambios", destino="carta", comentario="Segundo")
    assert "Primero" not in redactor.peticiones[-1][1]
    assert "Segundo" in redactor.peticiones[-1][1]


def test_pedir_cambios_tras_una_edicion_manda_el_texto_del_usuario_como_version_anterior(tmp_path):
    grafo, redactor = arrancar(tmp_path, [carta_ok(), resumen_ok(), carta_ok()])
    decidir(grafo, accion="editar", destino="carta", texto="Mi propio texto de la carta.")
    estado = decidir(grafo, accion="cambios", destino="carta", comentario="Mejora el tono")
    assert "Mi propio texto de la carta." in redactor.peticiones[-1][1]
    assert [v.origen for v in documento(estado.values, "carta").versiones] == ["redactor", "usuario", "redactor"]


def test_ollama_caido_al_pedir_cambios_conserva_la_carta_y_deja_una_nota(tmp_path):
    caido = ErrorOllama("Ollama no responde.")
    grafo, _ = arrancar(tmp_path, [carta_ok(), resumen_ok(), caido])
    estado = decidir(grafo, accion="cambios", destino="carta", comentario="Más corta")
    carta = documento(estado.values, "carta")
    assert carta.estado == "lista"  # no se degrada una carta buena por un fallo de Ollama
    assert len(carta.versiones) == 1
    assert "Ollama no responde" in estado.values["nota"]
    assert estado.values["estado"] == "en_revision"


def test_tres_respuestas_sin_formato_al_pedir_cambios_conservan_el_estado_anterior(tmp_path):
    grafo, _ = arrancar(tmp_path, [carta_ok(), resumen_ok(), "mal", "mal", "mal"])
    estado = decidir(grafo, accion="cambios", destino="carta", comentario="Más corta")
    carta = documento(estado.values, "carta")
    assert carta.estado == "lista"
    assert estado.values["nota"]
    assert texto_carta_vigente(carta, cargar_perfil(PERFIL)).startswith("Estimados señores:")  # la última válida


# --- Validación de decisiones (CP-122, CP-123; diseño §4.9) ----------------------------------------------


def valores_de(tmp_path, respuestas):
    grafo, _ = arrancar(tmp_path, respuestas)
    return grafo.get_state(CFG).values


def test_cp122_aprobar_con_la_carta_fallida_se_rechaza(tmp_path):
    valores = valores_de(tmp_path, ["mal", "mal", "mal", resumen_ok()])
    assert documento(valores, "carta").estado == "fallida"
    codigo, mensaje = motivo_rechazo(valores, Decision(accion="aprobar", confirmar=True), cargar_perfil(PERFIL))
    assert codigo == 409 and "fallida" in mensaje


def test_cp123_aprobar_requiere_revision_sin_confirmar_se_rechaza_y_con_confirmar_se_acepta(tmp_path):
    valores = valores_de(tmp_path, [carta_con_go()] * 3 + [resumen_ok()])
    assert documento(valores, "carta").estado == "requiere_revision"
    perfil = cargar_perfil(PERFIL)
    codigo, mensaje = motivo_rechazo(valores, Decision(accion="aprobar"), perfil)
    assert codigo == 409 and "confirm" in mensaje
    assert motivo_rechazo(valores, Decision(accion="aprobar", confirmar=True), perfil) is None


def test_una_carta_lista_se_aprueba_sin_confirmar(tmp_path):
    valores = valores_de(tmp_path, [carta_ok(), resumen_ok()])
    assert motivo_rechazo(valores, Decision(accion="aprobar"), cargar_perfil(PERFIL)) is None


@pytest.mark.parametrize("accion", ["aprobar", "editar", "cambios", "descartar"])
def test_en_aprobada_o_descartada_solo_se_acepta_reabrir(tmp_path, accion):
    grafo, _ = arrancar(tmp_path, [carta_ok(), resumen_ok()])
    perfil = cargar_perfil(PERFIL)
    decision = Decision(accion=accion, destino="carta", texto="x", comentario="x")
    for cierre in ("aprobar", "descartar"):
        valores = decidir(grafo, accion=cierre).values
        codigo, mensaje = motivo_rechazo(valores, decision, perfil)
        assert codigo == 409 and "reabrir" in mensaje
        assert motivo_rechazo(valores, Decision(accion="reabrir"), perfil) is None
        decidir(grafo, accion="reabrir")


def test_reabrir_una_oferta_que_ya_esta_en_revision_se_rechaza(tmp_path):
    valores = valores_de(tmp_path, [carta_ok(), resumen_ok()])
    codigo, _ = motivo_rechazo(valores, Decision(accion="reabrir"), cargar_perfil(PERFIL))
    assert codigo == 409


@pytest.mark.parametrize(
    "decision",
    [
        Decision(accion="editar"),  # no dice qué editar
        Decision(accion="editar", texto="Algo"),  # texto sin destino
        Decision(accion="editar", destino="carta", texto="   "),  # texto vacío
        Decision(accion="cambios", destino="carta"),  # sin comentario
        Decision(accion="cambios", destino="carta", comentario="  "),
        Decision(accion="cambios", comentario="Más corta"),  # sin destino
    ],
)
def test_decisiones_mal_formadas_se_rechazan_con_422(tmp_path, decision):
    valores = valores_de(tmp_path, [carta_ok(), resumen_ok()])
    codigo, _ = motivo_rechazo(valores, decision, cargar_perfil(PERFIL))
    assert codigo == 422


def test_un_cv_con_ids_que_no_son_del_perfil_se_rechaza(tmp_path):
    perfil = cargar_perfil(PERFIL)
    valores = valores_de(tmp_path, [carta_ok(), resumen_ok()])
    cv = CVArmado.model_validate(valores["cv"])
    malos = [
        cv.model_copy(update={"tecnologias": [*cv.tecnologias, "inventada"]}),  # no existe
        cv.model_copy(update={"tecnologias": [*cv.tecnologias, "ingles"]}),  # existe, pero es un idioma
        cv.model_copy(update={"tareas": {"exp-alfa": [0, 99]}}),  # tarea que no existe
        cv.model_copy(update={"tareas": {"exp-inventada": [0]}}),
        cv.model_copy(update={"compactos": ["python"]}),
    ]
    for cv_malo in malos:
        assert errores_cv(cv_malo, perfil), cv_malo
        codigo, _ = motivo_rechazo(valores, Decision(accion="editar", cv=cv_malo), perfil)
        assert codigo == 422
    assert errores_cv(cv, perfil) == []


def test_una_decision_que_llega_al_grafo_sin_ser_valida_se_ignora_con_una_nota(tmp_path):
    grafo, _ = arrancar(tmp_path, [carta_ok(), resumen_ok()])
    decidir(grafo, accion="descartar")
    estado = decidir(grafo, accion="aprobar")  # el servicio la habría rechazado; el nodo también
    assert estado.values["estado"] == "descartada"
    assert estado.values["exportados"] == []
    assert estado.values["nota"]
    assert estado.next == ("revision_humana",)
