"""Tests del grafo de generación (T24, RF-45 a RF-47, RF-51, RF-57, RF-58, RF-62 y RF-65).

Usan `LLMFalso` (redactor y guardián), `MemorySaver` y, para la reanudación, `SqliteSaver` en una carpeta temporal.
"""

import json
import re
import sqlite3
from datetime import date

import pytest
from construir import perfil_basico, req
from evaluador import prompts
from evaluador.config import Config
from evaluador.fase2 import grafo as modulo_grafo
from evaluador.fase2.grafo import (
    ContextoGrafo,
    config_hilo,
    construir_grafo,
    crear_contexto,
    documento,
    estado_inicial,
)
from evaluador.fase2.modelos import OfertaFase2
from evaluador.fase2.vocabulario import cargar_vocabulario
from evaluador.llm import ErrorOllama, LLMFalso
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

HOY = date(2026, 12, 14)
CFG = config_hilo("abc123def456")


# --- Datos ficticios --------------------------------------------------------------------------


def oferta(requisitos=None, texto: str | None = None) -> OfertaFase2:
    return OfertaFase2(
        identificador="abc123def456",
        numero=1,
        empresa="Casa Ficticia SL",
        url=None,
        puesto="Desarrollador backend",
        texto=texto
        or (
            "Casa Ficticia SL busca un desarrollador backend con Python para su equipo de datos. Ofrecemos un puesto "
            "en el equipo de la empresa, con experiencia en el trabajo con los datos y para los clientes de la nube."
        ),
        color="verde",
        puntuacion=90,
        requisitos=requisitos if requisitos is not None else [req("Python")],
        origen="evaluacion.json",
        modo_comparacion="codigo",
    )


def relleno(base: str, palabras: int) -> str:
    """Una frase de exactamente `palabras` palabras que empieza por `base` (sin tecnologías ni cifras de más)."""
    partes = base.split()
    return " ".join(partes + ["bien"] * (palabras - len(partes))) + "."


def frase(texto: str, *ids: str) -> dict:
    return {"texto": texto, "ids": list(ids)}


def json_carta(parrafos: list[list[dict]]) -> str:
    return json.dumps({"saludo": "Estimados señores:", "parrafos": parrafos, "despedida": "Atentamente,"})


def carta_ok() -> str:
    """Carta correcta de unas 180 palabras."""
    return json_carta(
        [
            [
                frase("Casa Ficticia SL me interesa mucho para el puesto de Desarrollador backend."),
                frase(relleno("Aplico Python en mi trabajo diario", 50), "python"),
            ],
            [frase(relleno("Uso Python con el equipo de cada proyecto", 60), "python")],
            [frase(relleno("Programo en Python cada semana", 50), "python")],
        ]
    )


def carta_con_error_g5() -> str:
    """Como `carta_ok`, pero una frase dice «9 años» de Python y el perfil no da años (G5)."""
    return json_carta(
        [
            [
                frase("Casa Ficticia SL me interesa mucho para el puesto de Desarrollador backend."),
                frase(relleno("Llevo 9 años con Python", 50), "python"),
            ],
            [frase(relleno("Uso Python con el equipo de cada proyecto", 60), "python")],
            [frase(relleno("Programo en Python cada semana", 50), "python")],
        ]
    )


def carta_con_go(palabras_buenas: int) -> str:
    """Dos párrafos buenos (con `palabras_buenas` palabras entre los dos) y un tercero con «Go» (G4) de 60 palabras."""
    mitad = palabras_buenas // 2
    return json_carta(
        [
            [frase(relleno("Aplico Python en mi trabajo diario", mitad), "python")],
            [frase(relleno("Uso Python con el equipo de cada proyecto", palabras_buenas - mitad), "python")],
            [frase(relleno("Trabajé con Python y Go", 60), "python")],
        ]
    )


def resumen_ok() -> str:
    return json.dumps(
        {
            "frases": [
                frase(relleno("Desarrollador con Python", 20), "python"),
                frase(relleno("Trabajo con Python en equipo", 20), "python"),
            ]
        }
    )


def resumen_con_kubernetes() -> str:
    return json.dumps(
        {
            "frases": [
                frase(relleno("Uso Kubernetes a diario", 20), "python"),
                frase(relleno("Despliego con Kubernetes", 20), "python"),
            ]
        }
    )


def guardian_no() -> LLMFalso:
    """Guardián de LLM que contesta «no» a todas las frases que le preguntan (G7 y `exagera`)."""

    def calculo(sistema, usuario, esquema):
        numeros = [int(n) for n in re.findall(r"^Frase (\d+)", usuario, re.M)]
        return json.dumps({"veredictos": [{"frase": n, "si_no": "no", "motivo": ""} for n in numeros]})

    return LLMFalso(calculo, nombre="guardian-falso")


def contexto(redactor: LLMFalso, perfil=None, config: Config | None = None) -> ContextoGrafo:
    return ContextoGrafo(
        perfil=perfil or perfil_basico(),
        config=config or Config(),
        redactor=redactor,
        guardian=guardian_no(),
        vocabulario=cargar_vocabulario(),
        hoy=HOY,
    )


def generar(redactor: LLMFalso, oferta_: OfertaFase2 | None = None, config: Config | None = None):
    """Ejecuta el grafo con un `MemorySaver` hasta la pausa. Devuelve (grafo, estado guardado)."""
    grafo = construir_grafo(contexto(redactor, config=config), MemorySaver())
    grafo.invoke(estado_inicial(oferta_ or oferta()), CFG)
    return grafo, grafo.get_state(CFG)


# --- Pausa y reanudación (riesgo 4 del diseño) -----------------------------------------------


def test_pausa_revision_humana_con_interrupt_y_reanudacion():
    grafo, estado = generar(LLMFalso([carta_ok(), resumen_ok()]))
    assert estado.next == ("revision_humana",)
    assert estado.tasks[0].interrupts  # el grafo está pausado en un `interrupt`

    decision = {"accion": "descartar", "confirmar": False}
    grafo.invoke(Command(resume=decision), CFG)
    assert grafo.get_state(CFG).values["decision_pendiente"]["accion"] == "descartar"


# --- Bucle de redacción y guardián -------------------------------------------------------------


def test_cp120_oferta_nueva_correcta_llega_a_revision_con_carta_lista_y_cv():
    redactor = LLMFalso([carta_ok(), resumen_ok()], nombre="redactor-falso")
    _, estado = generar(redactor)
    valores = estado.values
    assert estado.next == ("revision_humana",)
    assert valores["estado"] == "en_revision"

    carta = documento(valores, "carta")
    assert carta.estado == "lista"
    assert carta.idioma == "es"
    assert carta.redacciones == 1
    assert len(carta.versiones) == 1
    assert carta.versiones[0].origen == "redactor"
    assert carta.versiones[0].errores == []
    assert carta.modelo == "redactor-falso"
    assert carta.prompt == prompts.VERSION_CARTA
    assert carta.segundos >= 0

    resumen = documento(valores, "resumen")
    assert resumen.estado == "lista"
    assert resumen.prompt == prompts.VERSION_RESUMEN

    assert valores["cv"]["experiencia"] == []  # el perfil ficticio no tiene experiencia
    assert valores["cv"]["tecnologias"][0] == "python"  # el CV está armado con los datos de la oferta
    assert valores["exportados"] == []


def test_cp98_primera_redaccion_con_g5_segunda_correcta_es_lista_con_dos_redacciones():
    redactor = LLMFalso([carta_con_error_g5(), carta_ok(), resumen_ok()])
    _, estado = generar(redactor)
    carta = documento(estado.values, "carta")
    assert carta.estado == "lista"
    assert carta.redacciones == 2
    assert len(carta.versiones) == 2
    assert [e.codigo for e in carta.versiones[0].errores] == ["numero"]
    assert carta.versiones[1].errores == []
    # La corrección recibe la carta anterior y el error con su número de frase (RF-45).
    usuario_correccion = redactor.peticiones[1][1]
    assert "(numero)" in usuario_correccion
    assert "Llevo 9 años con Python" in usuario_correccion


def test_cp99_tres_redacciones_con_g4_quita_la_frase_y_requiere_revision_con_aviso():
    redactor = LLMFalso([carta_con_go(160)] * 3 + [resumen_ok()])
    _, estado = generar(redactor)
    carta = documento(estado.values, "carta")
    assert carta.estado == "requiere_revision"
    assert carta.redacciones == 3
    final = carta.versiones[-1]
    assert final.origen == "redactor"
    assert len(final.quitadas) == 1
    assert "Go" in final.quitadas[0].texto
    assert "sin_respaldo" in final.quitadas[0].motivo
    assert [a.codigo for a in final.avisos].count("frase_quitada") == 1
    texto_aviso = next(a.mensaje for a in final.avisos if a.codigo == "frase_quitada")
    assert "Go" in texto_aviso and "sin_respaldo" in texto_aviso
    assert len(final.contenido.parrafos) == 2  # el tercer párrafo se quedó sin frases
    assert [e.codigo for e in carta.versiones[2].errores] == ["sin_respaldo"]  # la 3.ª redacción conserva su error


def test_cp100_tras_quitar_frases_quedan_100_palabras_y_la_carta_es_fallida():
    redactor = LLMFalso([carta_con_go(100)] * 3 + [resumen_ok()])
    _, estado = generar(redactor)
    carta = documento(estado.values, "carta")
    assert carta.estado == "fallida"
    assert carta.motivo and "150" in carta.motivo
    assert estado.values["estado"] == "en_revision"  # el grafo sigue hasta la revisión (RF-57)
    assert estado.next == ("revision_humana",)


def test_carta_con_longitud_no_arregla_quitar_frases_si_aun_cumple_el_minimo():
    """Con `carta_min_palabras` más bajo, las mismas 100 palabras que en CP-100 bastan: `requiere_revision`."""
    redactor = LLMFalso([carta_con_go(100)] * 3 + [resumen_ok()])
    _, estado = generar(redactor, config=Config(carta_min_palabras=90))
    assert documento(estado.values, "carta").estado == "requiere_revision"


def test_cp102_tres_respuestas_que_no_son_json_valido_dejan_la_carta_fallida():
    redactor = LLMFalso(["esto no es JSON", "tampoco <esto>", "ni siquiera esto", resumen_ok()])
    _, estado = generar(redactor)
    carta = documento(estado.values, "carta")
    assert carta.estado == "fallida"
    assert carta.redacciones == 3
    assert [v.errores[0].codigo for v in carta.versiones] == ["formato"] * 3
    assert estado.next == ("revision_humana",)
    # Tras el fallo de formato no se llama al guardián de LLM (no hay frases que comprobar).
    assert documento(estado.values, "resumen").estado == "lista"


def test_cp103_cp132_ollama_caido_deja_la_carta_fallida_y_la_oferta_en_revision():
    def caido(sistema, usuario, esquema):
        raise ErrorOllama("Ollama no responde en http://localhost:11434.")

    redactor = LLMFalso(caido)
    _, estado = generar(redactor)
    carta = documento(estado.values, "carta")
    assert carta.estado == "fallida"
    assert "Ollama no responde" in carta.motivo
    assert estado.values["estado"] == "en_revision"  # no es `error` (RF-58)
    assert estado.next == ("revision_humana",)
    assert redactor.llamadas == 2  # una por la carta (sin reintento, RF-45) y otra por el resumen


def test_cp113_resumen_que_falla_g3_tres_veces_deja_el_cv_sin_resumen():
    reqs = [req("Python"), req("Kubernetes", "hueco", tipo="deseable")]
    redactor = LLMFalso([carta_ok()] + [resumen_con_kubernetes()] * 3)
    _, estado = generar(redactor, oferta(requisitos=reqs))
    resumen = documento(estado.values, "resumen")
    assert resumen.estado == "fallida"
    assert resumen.redacciones == 3
    assert "sin_resumen" in [a["codigo"] for a in estado.values["cv"]["avisos"]]
    assert documento(estado.values, "carta").estado == "lista"  # el resumen nunca bloquea (RF-51)
    assert estado.next == ("revision_humana",)


def test_resumen_con_frases_con_error_conserva_las_buenas_y_requiere_revision():
    mixto = json.dumps(
        {
            "frases": [
                frase(relleno("Desarrollador con Python", 20), "python"),
                frase(relleno("Trabajo con Python y Go", 20), "python"),
            ]
        }
    )
    _, estado = generar(LLMFalso([carta_ok(), mixto, mixto, mixto]), config=Config(resumen_min_palabras=10))
    resumen = documento(estado.values, "resumen")
    assert resumen.estado == "requiere_revision"
    assert len(resumen.versiones[-1].quitadas) == 1
    assert len(resumen.versiones[-1].contenido.frases) == 1
    assert "sin_resumen" not in [a["codigo"] for a in estado.values["cv"]["avisos"]]


# --- Lo que pide el aviso de la revisión (idioma, límites, temperaturas) -----------------------


def test_el_idioma_se_pasa_siempre_a_armar_cv(monkeypatch):
    recibido = {}
    original = modulo_grafo.armar_cv

    def espia(oferta_, perfil, limites, hoy, idioma="es", *resto):
        recibido["idioma"] = idioma
        return original(oferta_, perfil, limites, hoy, idioma, *resto)

    monkeypatch.setattr(modulo_grafo, "armar_cv", espia)
    texto_en = (
        "We are looking for a backend developer with Python experience to join our team. You will work with the "
        "team and the data engineers on the platform that we build for our customers, and you will be part of "
        "the company from the first day."
    )
    _, estado = generar(LLMFalso([carta_ok(), resumen_ok()]), oferta(texto=texto_en))
    assert recibido["idioma"] == "en"
    assert documento(estado.values, "carta").idioma == "en"
    assert documento(estado.values, "resumen").idioma == "en"


def test_los_limites_de_palabras_de_config_llegan_al_redactor():
    redactor = LLMFalso([carta_ok(), resumen_ok()])
    config = Config(carta_min_palabras=100, carta_max_palabras=400, resumen_min_palabras=20, resumen_max_palabras=80)
    generar(redactor, config=config)
    assert "entre 100 y 400 palabras" in redactor.peticiones[0][1]
    assert "entre 20 y 80 palabras" in redactor.peticiones[1][1]


def test_el_idioma_detectado_llega_al_redactor_en_ingles():
    texto_en = (
        "We are looking for a backend developer with Python experience to join our team. You will work with the "
        "team and the data engineers on the platform that we build for our customers, and you will be part of "
        "the company from the first day."
    )
    redactor = LLMFalso([carta_ok(), resumen_ok()])
    generar(redactor, oferta(texto=texto_en))
    assert "English" in redactor.peticiones[0][1]
    assert "English" in redactor.peticiones[1][1]


def test_crear_contexto_usa_temperatura_de_redaccion_en_el_redactor_y_cero_en_el_guardian():
    ctx = crear_contexto(perfil_basico(), Config(), "modelo-falso", "http://localhost:11434")
    assert ctx.redactor.temperatura == 0.4
    assert ctx.guardian.temperatura == 0
    assert ctx.redactor is not ctx.guardian
    assert ctx.vocabulario  # carga el vocabulario de tecnologías


# --- Reanudación con SQLite (RF-62, CP-130) ------------------------------------------------------


def test_cp130_se_cierra_tras_guardian_carta_y_se_retoma_en_redactar_resumen(tmp_path):
    ruta = tmp_path / "estado_fase2.sqlite"

    con = sqlite3.connect(ruta, check_same_thread=False)
    grafo = construir_grafo(contexto(LLMFalso([carta_ok(), RuntimeError("se cerró el programa")])), SqliteSaver(con))
    with pytest.raises(RuntimeError):
        grafo.invoke(estado_inicial(oferta()), CFG)
    con.close()

    con = sqlite3.connect(ruta, check_same_thread=False)
    redactor = LLMFalso([resumen_ok()])
    grafo = construir_grafo(contexto(redactor), SqliteSaver(con))
    assert grafo.get_state(CFG).next == ("redactar_resumen",)
    assert documento(grafo.get_state(CFG).values, "carta").estado == "lista"

    grafo.invoke(None, CFG)
    estado = grafo.get_state(CFG)
    con.close()

    assert estado.next == ("revision_humana",)
    assert redactor.llamadas == 1  # solo el resumen: la carta no se vuelve a redactar
    assert redactor.peticiones[0][0] == prompts.PROMPT_RESUMEN
    assert len(documento(estado.values, "carta").versiones) == 1
    assert documento(estado.values, "resumen").estado == "lista"


def test_el_estado_con_frases_quitadas_sobrevive_al_checkpoint_sqlite(tmp_path):
    ruta = tmp_path / "estado_fase2.sqlite"
    con = sqlite3.connect(ruta, check_same_thread=False)
    grafo = construir_grafo(contexto(LLMFalso([carta_con_go(160)] * 3 + [resumen_ok()])), SqliteSaver(con))
    grafo.invoke(estado_inicial(oferta()), CFG)
    antes = documento(grafo.get_state(CFG).values, "carta")
    con.close()

    con = sqlite3.connect(ruta, check_same_thread=False)
    grafo = construir_grafo(contexto(LLMFalso([])), SqliteSaver(con))
    despues = documento(grafo.get_state(CFG).values, "carta")
    con.close()

    assert despues == antes
    assert despues.estado == "requiere_revision"
    assert len(despues.versiones[-1].contenido.parrafos) == 2


# --- G7 y `exagera` sobre el texto limpio (D3) --------------------------------------------------


def guardian_si() -> LLMFalso:
    """Guardián de LLM que contesta «si» a todo (G7 y `exagera`)."""

    def calculo(sistema, usuario, esquema):
        numeros = [int(n) for n in re.findall(r"^Frase (\d+)", usuario, re.M)]
        return json.dumps({"veredictos": [{"frase": n, "si_no": "si", "motivo": "motivo"} for n in numeros]})

    return LLMFalso(calculo, nombre="guardian-si")


AFIRMA = "Tengo amplia experiencia liderando equipos grandes en empresas."


def generar_con_guardian(redactor, guardian, config=None):
    ctx = contexto(redactor, config=config)
    ctx.guardian = guardian
    grafo = construir_grafo(ctx, MemorySaver())
    grafo.invoke(estado_inicial(oferta()), CFG)
    return grafo.get_state(CFG)


def test_g7_se_aplica_a_lo_que_queda_tras_quitar_frases_con_error_de_codigo():
    carta = json_carta(
        [
            [frase(relleno("Aplico Python en mi trabajo diario", 80), "python"), frase(AFIRMA)],
            [frase(relleno("Uso Python con el equipo de cada proyecto", 80), "python")],
            [frase(relleno("Trabajé con Python y Go", 30), "python")],
        ]
    )
    estado = generar_con_guardian(LLMFalso([carta] * 3 + [resumen_ok()]), guardian_si())
    doc = documento(estado.values, "carta")
    final = doc.versiones[-1]
    textos = [f.texto for p in final.contenido.parrafos for f in p]
    assert AFIRMA not in textos
    assert any("afirmacion_sin_id" in q.motivo for q in final.quitadas)
    assert any(a.codigo == "exagera" for a in final.avisos)  # el aviso llega a la versión vigente


def test_g7_se_aplica_si_el_unico_error_es_de_longitud():
    carta = json_carta(
        [
            [frase(relleno("Aplico Python en mi trabajo diario", 100), "python"), frase(AFIRMA)],
            [frase(relleno("Uso Python con el equipo de cada proyecto", 100), "python")],
            [frase(relleno("Programo en Python cada semana", 100), "python")],
            [frase(relleno("Programo en Python cada semana", 60), "python")],
        ]
    )
    estado = generar_con_guardian(LLMFalso([carta] * 3 + [resumen_ok()]), guardian_si())
    doc = documento(estado.values, "carta")
    assert [e.codigo for e in doc.versiones[2].errores] == ["longitud"]
    final = doc.versiones[-1]
    assert AFIRMA not in [f.texto for p in final.contenido.parrafos for f in p]
    assert any(a.codigo == "longitud" for a in final.avisos)


def test_cp103_cp132_ollama_caido_con_sqlite(tmp_path):
    def caido(sistema, usuario, esquema):
        raise ErrorOllama("Ollama no responde.")

    con = sqlite3.connect(tmp_path / "e.sqlite", check_same_thread=False)
    grafo = construir_grafo(contexto(LLMFalso(caido)), SqliteSaver(con))
    grafo.invoke(estado_inicial(oferta()), CFG)
    estado = grafo.get_state(CFG)
    con.close()
    assert documento(estado.values, "carta").estado == "fallida"
    assert estado.next == ("revision_humana",)


# --- Sin llamadas repetidas al guardián de LLM (diseño §4.4) -------------------------------------


def guardian_por_prompt(g7_frases_si: set[int] | None = None, exagera_si: set[int] | None = None) -> LLMFalso:
    """Guardián que dice «si» solo a las frases indicadas (por tipo de comprobación) y «no» al resto."""

    def calculo(sistema, usuario, esquema):
        numeros = [int(n) for n in re.findall(r"^Frase (\d+)", usuario, re.M)]
        si = (g7_frases_si if sistema == prompts.AFIRMACIONES_V1 else exagera_si) or set()
        return json.dumps(
            {"veredictos": [{"frase": n, "si_no": "si" if n in si else "no", "motivo": "m"} for n in numeros]}
        )

    return LLMFalso(calculo, nombre="guardian-contado")


def carta_con_afirma() -> str:
    """Correcta salvo una frase sin ids que afirma algo (frase 2 de 4)."""
    return json_carta(
        [
            [frase("Casa Ficticia SL me interesa mucho para el puesto de Desarrollador backend.")],
            [frase(AFIRMA)],
            [frase(relleno("Aplico Python en mi trabajo diario", 80), "python")],
            [frase(relleno("Uso Python con el equipo de cada proyecto", 90), "python")],
        ]
    )


def test_cuando_solo_falla_g7_las_tres_redacciones_no_repiten_llamadas_al_guardian():
    guardian = guardian_por_prompt(g7_frases_si={2}, exagera_si={4})
    estado = generar_con_guardian(LLMFalso([carta_con_afirma()] * 3 + [resumen_ok()]), guardian)
    # Por redacción: una G7 y una `exagera` (6); más el resumen (G7 no hace falta: todas llevan ids; 1 `exagera`).
    assert guardian.llamadas == 7
    final = documento(estado.values, "carta").versiones[-1]
    assert AFIRMA not in [f.texto for p in final.contenido.parrafos for f in p]
    # La frase 4 de la redacción es la 3 del texto limpio: el aviso se renumera.
    assert [a.mensaje.split(":")[0] for a in final.avisos if a.codigo == "exagera"] == ["Frase 3"]


def test_con_error_de_codigo_se_hace_una_g7_y_una_exagera_sobre_el_texto_final():
    carta = json_carta(
        [
            [frase(AFIRMA), frase(relleno("Aplico Python en mi trabajo diario", 80), "python")],
            [frase(relleno("Uso Python con el equipo de cada proyecto", 80), "python")],
            [frase(relleno("Trabajé con Python y Go", 30), "python")],
        ]
    )
    guardian = guardian_por_prompt(g7_frases_si={1})
    generar_con_guardian(LLMFalso([carta] * 3 + [resumen_ok()]), guardian)
    # Carta: las dos primeras redacciones fallan por código (sin llamadas); en `quitar`, una G7 y una `exagera`.
    # Resumen: una `exagera`.
    llamadas_carta = [p for p in guardian.peticiones if "Trabajé" not in p[1]]
    assert guardian.llamadas == 3
    assert [p[0] for p in guardian.peticiones[:2]] == [prompts.AFIRMACIONES_V1, prompts.EXAGERA_V1]
    assert llamadas_carta  # las peticiones no incluyen la frase quitada con «Go»


def test_ollama_caido_durante_quitar_deja_la_frase_sin_ids_con_aviso():
    carta = json_carta(
        [
            [frase(AFIRMA), frase(relleno("Aplico Python en mi trabajo diario", 80), "python")],
            [frase(relleno("Uso Python con el equipo de cada proyecto", 80), "python")],
            [frase(relleno("Trabajé con Python y Go", 30), "python")],
        ]
    )

    def caido(sistema, usuario, esquema):
        raise ErrorOllama("Ollama no responde.")

    estado = generar_con_guardian(LLMFalso([carta] * 3 + [resumen_ok()]), LLMFalso(caido))
    final = documento(estado.values, "carta").versiones[-1]
    assert AFIRMA in [f.texto for p in final.contenido.parrafos for f in p]
    assert "guardian_llm_no_disponible" in [a.codigo for a in final.avisos]


# --- Idioma forzado por configuración ---------------------------------------------------------

TEXTO_EN = (
    "We are looking for a backend developer with Python experience to join our team. You will work with the "
    "team and the data engineers on the platform that we build for our customers, and you will be part of "
    "the company from the first day."
)


def test_idioma_forzado_es_con_oferta_en_ingles_redacta_en_espanol_sin_alternativa():
    redactor = LLMFalso([carta_ok(), resumen_ok()])
    _, estado = generar(redactor, oferta(texto=TEXTO_EN), config=Config(idioma_forzado="es"))
    assert documento(estado.values, "carta").idioma == "es"
    assert documento(estado.values, "resumen").idioma == "es"
    assert not estado.values.get("carta_alternativa")
    assert "English" not in redactor.peticiones[0][1]


def test_idioma_forzado_con_oferta_indeterminada_no_genera_alternativa():
    redactor = LLMFalso([carta_ok(), resumen_ok()])
    _, estado = generar(redactor, oferta(texto="Oferta 1234 XYZ"), config=Config(idioma_forzado="en"))
    assert documento(estado.values, "carta").idioma == "en"
    assert not estado.values.get("carta_alternativa")
    assert "idioma_indeterminado" not in [a["codigo"] for a in estado.values["oferta"].get("avisos", [])]
