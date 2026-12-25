"""Tests de T07: extracción de requisitos (`evaluador.extraccion`, diseño §4.4).

Cubre RF-11 a RF-16 y CP-20 a CP-32 y CP-34. Todos usan `LLMFalso` (RF-16)
salvo el marcado con `@pytest.mark.ollama`, que se salta si Ollama no está.
Las ofertas de `datos/extraccion/` son ficticias.
"""

import json
import os
from pathlib import Path

import pytest
from evaluador.config import Config, resolver_modelo, resolver_url
from evaluador.extraccion import extraer, identificar_empresa
from evaluador.llm import ErrorOllama, LLMFalso, OllamaLLM
from evaluador.modelos import OfertaExtraida, OfertaSeparada, RespuestaExtraccion
from evaluador.prompts import PROMPT_EMPRESA, PROMPT_EXTRACCION
from evaluador.texto import aparece

DATOS = Path(__file__).parent / "datos" / "extraccion"
CONFIG = Config()


def cargar_oferta(nombre: str, numero: int = 1, empresa: str = "Lácteos Imaginarios del Norte S.L.") -> OfertaSeparada:
    texto = (DATOS / nombre).read_text(encoding="utf-8").strip()
    return OfertaSeparada(numero=numero, empresa=empresa, url=None, texto=texto)


def oferta_es(numero: int = 1) -> OfertaSeparada:
    return cargar_oferta("oferta_es.txt", numero)


def respuesta(puesto: str, *requisitos: tuple[str, str, str], **extra) -> str:
    """Construye la respuesta JSON del LLM a partir de tuplas (cita, tipo, categoria)."""
    datos = {
        "puesto": puesto,
        "requisitos": [{"cita": c, "tipo": t, "categoria": k} for c, t, k in requisitos],
    }
    datos.update(extra)
    return json.dumps(datos, ensure_ascii=False)


TRES_REQUISITOS = (
    ("3+ años de experiencia con Python", "obligatorio", "experiencia"),
    ("Inglés nivel B2", "obligatorio", "idioma"),
    ("Conocimientos de Docker", "deseable", "tecnologia"),
)
VALIDA = respuesta("Desarrollador/a Backend Python", *TRES_REQUISITOS)
JSON_ROTO = '{"puesto": "Desarrollador/a Backend Python", "requisitos": [{"cita": '


def citas(resultado: OfertaExtraida) -> list[str]:
    return [r.cita for r in resultado.requisitos]


def codigos(resultado: OfertaExtraida) -> list[str]:
    return [a.codigo for a in resultado.avisos]


# --- Casos de prueba del bloque 2 ---------------------------------------------------


def test_cp20_respuesta_valida_tres_requisitos():
    llm = LLMFalso([VALIDA], nombre="modelo-falso")
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert resultado.estado == "extraida"
    assert resultado.motivo is None
    assert resultado.puesto == "Desarrollador/a Backend Python"
    assert citas(resultado) == [c for c, _, _ in TRES_REQUISITOS]
    assert [r.tipo for r in resultado.requisitos] == ["obligatorio", "obligatorio", "deseable"]
    assert resultado.avisos == []
    assert resultado.intentos == 1
    assert resultado.modelo == "modelo-falso"
    assert resultado.oferta == oferta_es()


def test_cp21_cita_con_mayusculas_tildes_y_espacios_distintos():
    llm = LLMFalso(
        [
            respuesta(
                "DESARROLLADOR/A  backend python",
                ("3+ AÑOS de experiencia  con python", "obligatorio", "experiencia"),
                ("experiencia con bases de datos SQL", "obligatorio", "tecnologia"),
                ("ingles nivel b2", "obligatorio", "idioma"),
            )
        ]
    )
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert resultado.estado == "extraida"
    assert len(resultado.requisitos) == 3
    assert resultado.puesto == "DESARROLLADOR/A  backend python"
    assert resultado.avisos == []


def test_cp22_una_de_tres_citas_no_aparece():
    inventada = "5 años de experiencia con Kubernetes"
    llm = LLMFalso(
        [
            respuesta(
                "Desarrollador/a Backend Python",
                TRES_REQUISITOS[0],
                (inventada, "obligatorio", "experiencia"),
                TRES_REQUISITOS[1],
            )
        ]
    )
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert resultado.estado == "extraida"
    assert citas(resultado) == [TRES_REQUISITOS[0][0], TRES_REQUISITOS[1][0]]
    assert codigos(resultado) == ["cita_no_encontrada"]
    assert inventada in resultado.avisos[0].mensaje


def test_cp23_json_roto_y_despues_valido():
    llm = LLMFalso([JSON_ROTO, VALIDA])
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert resultado.estado == "extraida"
    assert resultado.intentos == 2
    assert llm.llamadas == 2
    assert len(resultado.requisitos) == 3


def test_cp24_dos_intentos_con_json_roto():
    llm = LLMFalso([JSON_ROTO, "esto no es JSON"])
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert resultado.estado == "no_evaluada"
    assert resultado.motivo == "respuesta no válida"
    assert resultado.intentos == 2
    assert llm.llamadas == 2
    assert resultado.requisitos == []


def test_cp25_categoria_no_permitida_se_reintenta():
    mala = respuesta("Desarrollador/a Backend Python", ("Inglés nivel B2", "obligatorio", "idiomas"))
    llm = LLMFalso([mala, VALIDA])
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert llm.llamadas == 2
    assert resultado.estado == "extraida"
    assert resultado.intentos == 2


def test_cp26_campos_extra_se_reintenta():
    mala = respuesta("Desarrollador/a Backend Python", *TRES_REQUISITOS, salario="mucho")
    llm = LLMFalso([mala, VALIDA])
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert llm.llamadas == 2
    assert resultado.estado == "extraida"
    assert resultado.intentos == 2


def test_cp27_cuarenta_y_un_requisitos_se_reintenta():
    mala = respuesta("Desarrollador/a Backend Python", *[("Python", "obligatorio", "tecnologia")] * 41)
    llm = LLMFalso([mala, mala])
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert llm.llamadas == 2
    assert resultado.estado == "no_evaluada"
    assert resultado.motivo == "respuesta no válida"


def test_cp28_dos_requisitos_con_la_misma_cita():
    llm = LLMFalso(
        [
            respuesta(
                "Desarrollador/a Backend Python",
                ("Inglés nivel B2", "obligatorio", "idioma"),
                ("ingles  NIVEL b2", "deseable", "idioma"),
            )
        ]
    )
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert resultado.estado == "extraida"
    assert citas(resultado) == ["Inglés nivel B2"]
    assert resultado.requisitos[0].tipo == "obligatorio"


def test_cp28_duplicado_deseable_y_luego_obligatorio_se_queda_obligatorio():
    """D23: si la misma cita sale como deseable y como obligatoria, se conserva la obligatoria."""
    llm = LLMFalso(
        [
            respuesta(
                "Desarrollador/a Backend Python",
                ("ingles  NIVEL b2", "deseable", "idioma"),
                ("Python", "obligatorio", "tecnologia"),
                ("Inglés nivel B2", "obligatorio", "idioma"),
            )
        ]
    )
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert resultado.estado == "extraida"
    assert citas(resultado) == ["Inglés nivel B2", "Python"]
    assert [r.tipo for r in resultado.requisitos] == ["obligatorio", "obligatorio"]


def test_cp29_respuesta_valida_sin_requisitos():
    llm = LLMFalso([respuesta("Desarrollador/a Backend Python")])
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert resultado.estado == "extraida"
    assert resultado.requisitos == []
    assert codigos(resultado) == ["sin_requisitos"]
    assert "sin requisitos detectados" in resultado.avisos[0].mensaje


def test_cp30_puesto_que_no_aparece_en_el_texto():
    llm = LLMFalso([respuesta("Arquitecto de Software Senior", *TRES_REQUISITOS)])
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert resultado.estado == "extraida"
    assert resultado.puesto == ""
    assert codigos(resultado) == ["puesto_no_encontrado"]
    assert "Arquitecto de Software Senior" in resultado.avisos[0].mensaje
    assert len(resultado.requisitos) == 3


def test_cp31_oferta_que_supera_el_tamano_maximo():
    oferta = oferta_es()
    config = Config(max_caracteres_oferta=len(oferta.texto) - 1)
    llm = LLMFalso([VALIDA])
    resultado = extraer(oferta, llm, config)

    assert resultado.estado == "no_evaluada"
    assert resultado.motivo.startswith("oferta demasiado larga para el modelo")
    assert llm.llamadas == 0
    assert resultado.intentos == 0


def test_cp31_oferta_justo_en_el_tamano_maximo_se_procesa():
    oferta = oferta_es()
    config = Config(max_caracteres_oferta=len(oferta.texto))
    resultado = extraer(oferta, LLMFalso([VALIDA]), config)

    assert resultado.estado == "extraida"


def test_cp32_tiempo_agotado_en_la_segunda_de_tres_ofertas():
    llm = LLMFalso([VALIDA, ErrorOllama("tiempo agotado: el modelo no respondió en 300 s."), VALIDA])
    resultados = [extraer(oferta_es(n), llm, CONFIG) for n in (1, 2, 3)]

    assert [r.estado for r in resultados] == ["extraida", "no_evaluada", "extraida"]
    assert "tiempo agotado" in resultados[1].motivo
    assert resultados[1].intentos == 1
    assert len(resultados[0].requisitos) == 3
    assert len(resultados[2].requisitos) == 3
    assert llm.llamadas == 3


def test_rf13_error_de_ollama_en_el_reintento_cuenta_dos_intentos():
    llm = LLMFalso([JSON_ROTO, ErrorOllama("tiempo agotado")])
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert resultado.estado == "no_evaluada"
    assert resultado.intentos == 2


def test_cp34_oferta_en_ingles_conserva_las_citas():
    oferta = cargar_oferta("oferta_en.txt", empresa="Quokka Robotics Imaginary Ltd.")
    requisitos = (
        ("Strong experience with PyTorch", "obligatorio", "tecnologia"),
        ("Fluent English", "obligatorio", "idioma"),
        ("Bachelor's degree in Computer Science or related field", "obligatorio", "formacion"),
        ("AWS Certified Machine Learning", "deseable", "certificacion"),
    )
    llm = LLMFalso([respuesta("Machine Learning Engineer", *requisitos)])
    resultado = extraer(oferta, llm, CONFIG)

    assert resultado.estado == "extraida"
    assert resultado.puesto == "Machine Learning Engineer"
    assert citas(resultado) == [c for c, _, _ in requisitos]
    assert resultado.avisos == []


# --- Otros tests de RF-10 a RF-12 ------------------------------------------------------


def test_rf10_peticion_con_prompt_texto_y_esquema():
    oferta = oferta_es()
    llm = LLMFalso([VALIDA])
    extraer(oferta, llm, CONFIG)

    sistema, usuario, esquema = llm.peticiones[0]
    assert sistema == PROMPT_EXTRACCION
    assert oferta.texto in usuario
    assert esquema == RespuestaExtraccion.model_json_schema()


def test_rf11_prompt_pide_citas_literales_e_ignorar_ruido_de_la_web():
    prompt = PROMPT_EXTRACCION.lower()
    assert "literal" in prompt
    for ruido in ("people clicked apply", "show match details", "easy apply", "meet the hiring team"):
        assert ruido in prompt


def test_rf12_esquema_prohibe_campos_extra_y_limita_requisitos():
    esquema = RespuestaExtraccion.model_json_schema()
    assert esquema["additionalProperties"] is False
    assert esquema["properties"]["requisitos"]["maxItems"] == 40
    requisito = esquema["$defs"]["RequisitoLLM"]
    assert requisito["additionalProperties"] is False
    assert requisito["properties"]["cita"]["minLength"] == 2
    assert requisito["properties"]["cita"]["maxLength"] == 300


def test_rf12_cita_de_un_caracter_se_reintenta():
    mala = respuesta("Desarrollador/a Backend Python", ("C", "obligatorio", "tecnologia"))
    llm = LLMFalso([mala, VALIDA])
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert llm.llamadas == 2
    assert resultado.estado == "extraida"


def test_rf12_cita_de_solo_espacios_se_descarta_con_aviso():
    llm = LLMFalso([respuesta("Desarrollador/a Backend Python", ("   ", "obligatorio", "otro"), TRES_REQUISITOS[0])])
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert citas(resultado) == [TRES_REQUISITOS[0][0]]
    assert codigos(resultado) == ["cita_no_encontrada"]


def test_rf11_puesto_vacio_no_genera_aviso():
    llm = LLMFalso([respuesta("", *TRES_REQUISITOS)])
    resultado = extraer(oferta_es(), llm, CONFIG)

    assert resultado.puesto == ""
    assert resultado.avisos == []


def test_rf13_max_intentos_de_la_configuracion():
    llm = LLMFalso([JSON_ROTO, JSON_ROTO, VALIDA])
    resultado = extraer(oferta_es(), llm, Config(max_intentos=3))

    assert resultado.estado == "extraida"
    assert resultado.intentos == 3


# --- Llamada real (opcional) ----------------------------------------------------------


@pytest.mark.ollama
def test_ollama_real_extraccion_oferta_en_ingles():
    config = Config()
    llm = OllamaLLM(
        modelo=resolver_modelo(None, config, os.environ),
        url=resolver_url(None, os.environ),
        num_ctx=config.num_ctx,
        num_predict=config.num_predict,
    )
    try:
        llm.comprobar()
    except ErrorOllama as error:
        pytest.skip(f"Ollama no disponible: {error}")
    oferta = cargar_oferta("oferta_en.txt", empresa="Quokka Robotics Imaginary Ltd.")
    resultado = extraer(oferta, llm, config)

    assert resultado.estado == "extraida"
    assert resultado.requisitos
    # Guardrail de D3: toda cita conservada aparece en el texto.
    assert all(aparece(r.cita, oferta.texto) for r in resultado.requisitos)


# --- Empresa de una oferta sin cabecera (RF-98, D49) -----------------------------


def oferta_sin_cabecera(texto: str = "Desarrollador Python en Nubaria Datos, con contrato indefinido."):
    return OfertaSeparada(numero=1, empresa="Desconocida", url=None, texto=texto, sin_cabecera=True)


def test_cp243_empresa_del_llm_que_aparece_en_el_texto():
    llm = LLMFalso([json.dumps({"empresa": " nubaria datos "})])
    oferta = identificar_empresa(oferta_sin_cabecera(), llm, CONFIG)
    assert oferta.empresa == "nubaria datos"
    assert llm.llamadas == 1
    sistema, usuario, _ = llm.peticiones[0]
    assert sistema == PROMPT_EMPRESA
    assert "Nubaria Datos" in usuario


@pytest.mark.parametrize(
    "contestacion",
    [
        json.dumps({"empresa": "Veltrana Labs"}),  # no aparece en el texto
        json.dumps({"empresa": "Nuba"}),  # solo un trozo de palabra
        json.dumps({"empresa": ""}),
        json.dumps({"empresa": "Nubaria", "otro": 1}),
        "{json roto",
        ErrorOllama("tiempo agotado"),
    ],
)
def test_cp244_empresa_no_literal_o_fallo_queda_desconocida(contestacion):
    llm = LLMFalso([contestacion])
    oferta = identificar_empresa(oferta_sin_cabecera(), llm, CONFIG)
    assert oferta.empresa == "Desconocida"
    assert llm.llamadas == 1


def test_cp244_con_cabecera_o_demasiado_larga_no_se_pregunta():
    llm = LLMFalso([])
    con_cabecera = OfertaSeparada(numero=1, empresa="Desconocida", url=None, texto="Puesto en Nubaria.")
    assert identificar_empresa(con_cabecera, llm, CONFIG) == con_cabecera
    larga = oferta_sin_cabecera("x" * (CONFIG.max_caracteres_oferta + 1))
    assert identificar_empresa(larga, llm, CONFIG) == larga
    assert llm.llamadas == 0
