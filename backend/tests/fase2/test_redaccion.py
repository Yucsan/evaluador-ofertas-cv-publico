"""Tests de la redacción (T21, RF-40 a RF-43, RF-45, RF-46, RF-48 y RF-51). Usan `LLMFalso` y datos ficticios."""

import json
from pathlib import Path

import pytest
from construir import perfil_basico, req
from evaluador import prompts
from evaluador.config import Config, resolver_modelo, resolver_url
from evaluador.fase2.guardian import ContextoGuardian, comprobar_afirmaciones, comprobar_con_llm, comprobar_exagera
from evaluador.fase2.idioma import detectar_idioma
from evaluador.fase2.modelos import ErrorGuardian, FraseLLM, OfertaFase2, RespuestaCarta, RespuestaResumen
from evaluador.fase2.redaccion import (
    crear_llms,
    firma,
    mensaje_carta,
    mensaje_resumen,
    quitar_frases,
    redactar,
    texto_carta,
)
from evaluador.fase2.vocabulario import cargar_vocabulario
from evaluador.llm import ErrorOllama, LLMFalso, OllamaLLM
from evaluador.modelos import Perfil
from evaluador.perfil import cargar_perfil


def oferta(requisitos=None, texto: str | None = None) -> OfertaFase2:
    return OfertaFase2(
        identificador="abc123def456",
        numero=1,
        empresa="Casa Ficticia SL",
        url=None,
        puesto="Desarrollador backend",
        texto=texto or "Casa Ficticia SL busca un desarrollador backend con Python para su equipo de datos.",
        color="verde",
        puntuacion=90,
        requisitos=requisitos if requisitos is not None else [req("Python")],
        origen="evaluacion.json",
        modo_comparacion="codigo",
    )


def f(texto: str, *ids: str) -> FraseLLM:
    return FraseLLM(texto=texto, ids=list(ids))


def carta(*parrafos: list[FraseLLM]) -> RespuestaCarta:
    return RespuestaCarta(saludo="Estimados señores:", parrafos=list(parrafos), despedida="Atentamente,")


CARTA = carta(
    [f("Trabajo con Python a diario.", "python"), f("Conozco Java de las prácticas.", "java")],
    [f("Me interesa Casa Ficticia SL.")],
    [f("Quedo a su disposición.")],
)


# --- Mensaje de la carta ---------------------------------------------------------------


def test_cp84_idioma_espanol_llega_al_redactor():
    sistema, usuario = mensaje_carta(oferta(), perfil_basico(), "es", None, [], None)
    assert sistema == prompts.CARTA_V1
    assert "español" in usuario
    assert "usted" in usuario


def test_cp85_idioma_ingles_llega_al_redactor():
    _, usuario = mensaje_carta(oferta(), perfil_basico(), "en", None, [], None)
    assert "English" in usuario
    assert "usted" not in usuario


def test_mensaje_lleva_empresa_puesto_limites_y_texto_de_la_oferta():
    _, usuario = mensaje_carta(oferta(), perfil_basico(), "es", None, [], None, min_palabras=150, max_palabras=350)
    assert "Casa Ficticia SL" in usuario
    assert "Desarrollador backend" in usuario
    assert "equipo de datos" in usuario  # lo que se diga de la empresa sale del texto de la oferta
    assert "150" in usuario and "350" in usuario


def test_mensaje_perfil_compacto_con_id_nivel_anios_y_evidencia():
    _, usuario = mensaje_carta(oferta(), perfil_basico(), "es", None, [], None)
    assert "python" in usuario and "Python" in usuario
    assert "avanzado" in usuario
    assert "Proyectos ficticios" in usuario


def test_los_huecos_no_se_pasan_al_redactor():
    requisitos = [req("Python"), req("Kubernetes en producción", "hueco")]
    _, usuario = mensaje_carta(oferta(requisitos), perfil_basico(), "es", None, [], None)
    assert "Kubernetes" not in usuario


def test_requisitos_ordenados_obligatorio_cumple_parcial_deseable_cumple():
    requisitos = [
        req("REQ-DESEABLE-CUMPLE", "cumple", tipo="deseable"),
        req("REQ-PARCIAL", "parcial", ["java"]),
        req("REQ-OBLIGATORIO-CUMPLE", "cumple"),
    ]
    _, usuario = mensaje_carta(oferta(requisitos), perfil_basico(), "es", None, [], None)
    posiciones = [usuario.index(c) for c in ("REQ-OBLIGATORIO-CUMPLE", "REQ-PARCIAL", "REQ-DESEABLE-CUMPLE")]
    assert posiciones == sorted(posiciones)


def test_primera_redaccion_sin_correccion():
    _, usuario = mensaje_carta(oferta(), perfil_basico(), "es", None, [], None)
    assert "Errores del guardián" not in usuario
    assert "Carta anterior" not in usuario


def test_cp101_la_correccion_lleva_la_carta_anterior_y_los_errores_con_frase_y_motivo():
    errores = [
        ErrorGuardian(codigo="numero", frase=3, mensaje="dice 5 años de Java; el perfil dice 3"),
        ErrorGuardian(codigo="longitud", mensaje="tiene 120 palabras y el mínimo es 150"),
    ]
    _, usuario = mensaje_carta(oferta(), perfil_basico(), "es", CARTA, errores, None)
    assert "frase 3 (numero): dice 5 años de Java; el perfil dice 3" in usuario
    assert "longitud" in usuario and "120 palabras" in usuario
    assert "Trabajo con Python a diario." in usuario  # la carta anterior


def test_comentario_del_usuario_llega_al_redactor():
    _, usuario = mensaje_carta(oferta(), perfil_basico(), "es", CARTA, [], "Hazla más cercana")
    assert "Hazla más cercana" in usuario


# --- Mensaje del resumen ---------------------------------------------------------------


def test_mensaje_resumen_usa_su_prompt_idioma_y_limites():
    resumen = RespuestaResumen(frases=[f("Trabajo con Python.", "python"), f("Conozco Java.", "java")])
    requisitos = [req("Python"), req("Go", "hueco")]
    sistema, usuario = mensaje_resumen(
        oferta(requisitos), perfil_basico(), "en", resumen, [ErrorGuardian(codigo="nivel", frase=1, mensaje="m")], None
    )
    assert sistema == prompts.RESUMEN_V2
    assert "English" in usuario
    assert "30" in usuario and "70" in usuario
    assert "frase 1 (nivel): m" in usuario
    assert "Go" not in usuario.replace("Golpe", "")  # el hueco no se pasa


def test_versiones_de_los_prompts():
    assert prompts.VERSION_CARTA == "CARTA_V1" and prompts.PROMPT_CARTA == prompts.CARTA_V1
    assert prompts.VERSION_RESUMEN == "RESUMEN_V2" and prompts.PROMPT_RESUMEN == prompts.RESUMEN_V2


def test_cp_rf81_prompt_del_resumen_pide_el_estilo_del_cv_y_no_cambia_los_limites():
    assert "quién es el candidato" in prompts.RESUMEN_V2
    assert prompts.RESUMEN_V2 != prompts.RESUMEN_V1
    assert "Respeta los límites de longitud" in prompts.RESUMEN_V2


# --- Una redacción -----------------------------------------------------------------------


def test_redactar_devuelve_la_carta_validada_y_pasa_el_esquema():
    llm = LLMFalso([CARTA.model_dump_json()])
    resultado = redactar(llm, ("sis", "usu"), RespuestaCarta)
    assert resultado == CARTA
    assert llm.peticiones[0][:2] == ("sis", "usu")
    assert llm.peticiones[0][2] == RespuestaCarta.model_json_schema()


def test_redactar_respuesta_invalida_es_error_de_formato():
    resultado = redactar(LLMFalso(["esto no es JSON"]), ("s", "u"), RespuestaCarta)
    assert isinstance(resultado, ErrorGuardian) and resultado.codigo == "formato"


def test_redactar_resumen_con_estructura_incorrecta_es_error_de_formato():
    resultado = redactar(LLMFalso([json.dumps({"frases": []})]), ("s", "u"), RespuestaResumen)
    assert isinstance(resultado, ErrorGuardian) and resultado.codigo == "formato"


def test_redactar_no_atrapa_los_fallos_de_ollama():
    with pytest.raises(ErrorOllama):
        redactar(LLMFalso([ErrorOllama("sin respuesta")]), ("s", "u"), RespuestaCarta)


# --- Firma por código --------------------------------------------------------------------


def test_cp104_la_firma_lleva_el_nombre_de_contacto_y_la_pone_el_codigo():
    texto_firma, avisos = firma(perfil_basico())
    assert texto_firma == "Marta Ejemplo Quiroga"
    assert avisos == []
    assert "firma" not in RespuestaCarta.model_json_schema()["properties"]
    texto = texto_carta(CARTA, texto_firma)
    assert texto.startswith("Estimados señores:")
    assert texto.endswith("Atentamente,\n\nMarta Ejemplo Quiroga")
    assert "Trabajo con Python a diario. Conozco Java de las prácticas." in texto


def test_cp87_perfil_sin_contacto_no_firma_y_avisa():
    perfil = Perfil.model_validate(
        {"tecnologias": [{"id": "python", "nombre": "Python", "evidencia": "x", "nivel": "avanzado"}]}
    )
    texto_firma, avisos = firma(perfil)
    assert texto_firma is None
    assert [a.codigo for a in avisos] == ["sin_contacto"]
    assert texto_carta(CARTA, texto_firma).endswith("Atentamente,")


# --- quitar_frases (RF-46) -----------------------------------------------------------------


def test_quitar_frases_quita_las_frases_con_error_y_dice_por_que():
    errores = [ErrorGuardian(codigo="sin_respaldo", frase=2, mensaje="nombra Go")]
    limpia, quitadas = quitar_frases(CARTA, errores)
    textos = [fr.texto for p in limpia.parrafos for fr in p]
    assert "Conozco Java de las prácticas." not in textos
    assert "Trabajo con Python a diario." in textos
    assert len(quitadas) == 1
    assert quitadas[0].texto == "Conozco Java de las prácticas."
    assert "sin_respaldo" in quitadas[0].motivo and "nombra Go" in quitadas[0].motivo
    assert limpia.saludo == CARTA.saludo and limpia.despedida == CARTA.despedida


def test_quitar_frases_descarta_los_parrafos_que_se_quedan_vacios():
    errores = [ErrorGuardian(codigo="numero", frase=3, mensaje="m")]  # la única frase del párrafo 2
    limpia, quitadas = quitar_frases(CARTA, errores)
    assert len(limpia.parrafos) == 2
    assert all(limpia.parrafos)
    assert len(quitadas) == 1


def test_quitar_frases_varios_errores_en_la_misma_frase_es_una_sola_quitada():
    errores = [
        ErrorGuardian(codigo="numero", frase=1, mensaje="uno"),
        ErrorGuardian(codigo="nivel", frase=1, mensaje="dos"),
    ]
    _, quitadas = quitar_frases(CARTA, errores)
    assert len(quitadas) == 1
    assert "uno" in quitadas[0].motivo and "dos" in quitadas[0].motivo


def test_quitar_frases_los_errores_sin_frase_no_quitan_nada():
    errores = [ErrorGuardian(codigo="longitud", mensaje="demasiado corta")]
    limpia, quitadas = quitar_frases(CARTA, errores)
    assert limpia == CARTA
    assert quitadas == []


def test_quitar_frases_del_resumen():
    resumen = RespuestaResumen(frases=[f("Trabajo con Python.", "python"), f("Conozco Go.", "python")])
    limpia, quitadas = quitar_frases(resumen, [ErrorGuardian(codigo="sin_respaldo", frase=2, mensaje="Go")])
    assert [fr.texto for fr in limpia.frases] == ["Trabajo con Python."]
    assert quitadas[0].texto == "Conozco Go."


def test_quitar_todas_las_frases_del_resumen_deja_una_lista_vacia():
    resumen = RespuestaResumen(frases=[f("Una.", "python"), f("Dos.", "python")])
    errores = [ErrorGuardian(codigo="numero", frase=n, mensaje="m") for n in (1, 2)]
    limpia, quitadas = quitar_frases(resumen, errores)
    assert limpia.frases == []
    assert len(quitadas) == 2


# --- Temperaturas ------------------------------------------------------------------------


def test_redactor_y_guardian_son_instancias_distintas_con_su_temperatura():
    config = Config(temperatura_redaccion=0.4)
    redactor, guardian = crear_llms("modelo-x", "http://localhost:1", config)
    assert isinstance(redactor, OllamaLLM) and isinstance(guardian, OllamaLLM)
    assert redactor is not guardian
    assert redactor.temperatura == 0.4
    assert guardian.temperatura == 0
    assert redactor.nombre == guardian.nombre == "modelo-x"


def test_la_temperatura_del_redactor_sale_de_la_configuracion():
    redactor, _ = crear_llms("m", "http://localhost:1", Config(temperatura_redaccion=0.7))
    assert redactor.temperatura == 0.7


# --- Ollama real (no se ejecuta por defecto) ------------------------------------------------


@pytest.mark.ollama
def test_ollama_real_carta_con_el_perfil_de_ejemplo_pasa_por_el_guardian():
    """Redacta una carta real y la pasa por el guardián completo; también valida AFIRMACIONES_V1 y EXAGERA_V1."""
    raiz = Path(__file__).resolve().parents[3]
    config = Config()
    modelo = resolver_modelo(None, config)
    redactor, guardian = crear_llms(modelo, resolver_url(None), config)
    try:
        redactor.comprobar()
    except ErrorOllama as error:
        pytest.skip(f"Ollama no disponible: {error}")
    perfil = cargar_perfil(raiz / "data" / "ejemplos" / "perfil_ejemplo.yaml")
    ofer = oferta(
        [req("Python"), req("SQL", "cumple", ["sql"]), req("Kubernetes", "hueco")],
        texto=(
            "Casa Ficticia SL busca un desarrollador backend para su equipo de datos. Se pide experiencia con "
            "Python y SQL, y se valora conocer Kubernetes. Ofrecemos un equipo pequeño y trabajo en remoto."
        ),
    )
    idioma, _ = detectar_idioma(ofer.texto)
    mensaje = mensaje_carta(ofer, perfil, idioma, None, [], None)
    resultado = redactar(redactor, mensaje, RespuestaCarta)
    if isinstance(resultado, ErrorGuardian):
        pytest.skip(f"el modelo no produjo JSON válido: {resultado.mensaje}")
    frases = [fr for p in resultado.parrafos for fr in p]
    ctx = ContextoGuardian(
        perfil=perfil,
        requisitos=ofer.requisitos,
        vocabulario=cargar_vocabulario(),
        idioma=idioma,
        min_palabras=config.carta_min_palabras,
        max_palabras=config.carta_max_palabras,
        empresa=ofer.empresa,
        puesto=ofer.puesto,
    )
    errores, avisos = comprobar_con_llm(frases, ctx, guardian)
    # Un modelo pequeño suele quedarse corto (G8) y entonces el guardián no llega al LLM: se llaman también
    # G7 y `exagera` directamente para validar AFIRMACIONES_V1 y EXAGERA_V1.
    _, avisos_g7 = comprobar_afirmaciones(frases, guardian)
    avisos_exagera = comprobar_exagera(frases, perfil, guardian)
    assert not [a for a in [*avisos_g7, *avisos_exagera] if a.codigo == "guardian_llm_no_disponible"]
    # El guardián tiene que dar un veredicto utilizable: sin fallo de las llamadas de G7 ni de `exagera`.
    assert all(e.codigo != "formato" for e in errores)
    assert not [a for a in avisos if a.codigo == "guardian_llm_no_disponible"], avisos
