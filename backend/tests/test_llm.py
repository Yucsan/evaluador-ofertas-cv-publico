"""Tests de T06: cliente LLM (`evaluador.llm`, diseño §4.3).

El servidor de Ollama se simula con `httpx.MockTransport`: ningún test usa la
red salvo el marcado con `@pytest.mark.ollama`, que se salta si Ollama no está.
Cubre RF-10 y CP-33 (la parte del cliente: la excepción y su mensaje; el código
de salida de la CLI es de T12).
"""

import json
import os

import httpx
import pytest
from evaluador.config import Config, resolver_modelo, resolver_url
from evaluador.llm import LLM, ErrorOllama, LLMFalso, OllamaLLM

URL = "http://ollama.example:11434"
MODELO = "modelo-ficticio:9b"
ESQUEMA = {
    "type": "object",
    "properties": {"saludo": {"type": "string"}},
    "required": ["saludo"],
}


def servidor(manejador) -> httpx.MockTransport:
    """Envuelve un manejador de peticiones como transporte simulado."""
    return httpx.MockTransport(manejador)


def respuesta_tags(*nombres: str) -> dict:
    return {"models": [{"name": n, "model": n} for n in nombres]}


def crear(manejador, modelo: str = MODELO) -> OllamaLLM:
    return OllamaLLM(modelo=modelo, url=URL, num_ctx=4096, num_predict=1000, transporte=servidor(manejador))


# --- completar(): POST /api/chat --------------------------------------------------


def test_rf10_completar_envia_peticion_a_api_chat():
    peticiones: list[httpx.Request] = []

    def manejador(peticion: httpx.Request) -> httpx.Response:
        peticiones.append(peticion)
        return httpx.Response(200, json={"message": {"role": "assistant", "content": '{"saludo": "hola"}'}})

    llm = crear(manejador)
    resultado = llm.completar("Eres un asistente.", "Saluda.", ESQUEMA)

    assert resultado == '{"saludo": "hola"}'
    assert len(peticiones) == 1
    peticion = peticiones[0]
    assert peticion.method == "POST"
    assert str(peticion.url) == f"{URL}/api/chat"
    cuerpo = json.loads(peticion.content)
    assert cuerpo["model"] == MODELO
    assert cuerpo["format"] == ESQUEMA
    assert cuerpo["stream"] is False
    assert cuerpo["think"] is False
    assert cuerpo["options"] == {"temperature": 0, "num_ctx": 4096, "num_predict": 1000}
    assert cuerpo["messages"] == [
        {"role": "system", "content": "Eres un asistente."},
        {"role": "user", "content": "Saluda."},
    ]


def test_rf10_completar_tiempo_maximo_300_segundos():
    tiempos: list[dict] = []

    def manejador(peticion: httpx.Request) -> httpx.Response:
        tiempos.append(peticion.extensions["timeout"])
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "{}"}})

    crear(manejador).completar("s", "u", ESQUEMA)
    assert tiempos[0]["read"] == 300


def test_rf10_nombre_es_el_modelo():
    llm = crear(lambda p: httpx.Response(200))
    assert llm.nombre == MODELO
    assert isinstance(llm, LLM)


def test_rf10_completar_tiempo_agotado_lanza_error_ollama():
    def manejador(peticion: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("tiempo agotado", request=peticion)

    with pytest.raises(ErrorOllama) as error:
        crear(manejador).completar("s", "u", ESQUEMA)
    assert "tiempo" in str(error.value)


def test_rf10_completar_error_http_lanza_error_ollama():
    with pytest.raises(ErrorOllama) as error:
        crear(lambda p: httpx.Response(500, text="fallo interno")).completar("s", "u", ESQUEMA)
    assert "500" in str(error.value)


def test_rf10_completar_respuesta_sin_contenido_lanza_error_ollama():
    with pytest.raises(ErrorOllama):
        crear(lambda p: httpx.Response(200, json={"otra": "cosa"})).completar("s", "u", ESQUEMA)


# --- comprobar(): GET /api/tags ------------------------------------------------------


def test_rf10_comprobar_modelo_presente():
    peticiones: list[httpx.Request] = []

    def manejador(peticion: httpx.Request) -> httpx.Response:
        peticiones.append(peticion)
        return httpx.Response(200, json=respuesta_tags("otro-modelo:3b", MODELO))

    crear(manejador).comprobar()  # no lanza nada
    assert peticiones[0].method == "GET"
    assert str(peticiones[0].url) == f"{URL}/api/tags"


def test_rf10_comprobar_tiempo_maximo_10_segundos():
    # Saber que el servidor está caído no debe costar los 300 s de una llamada al modelo.
    tiempos: list[dict] = []

    def manejador(peticion: httpx.Request) -> httpx.Response:
        tiempos.append(peticion.extensions["timeout"])
        return httpx.Response(200, json=respuesta_tags(MODELO))

    crear(manejador).comprobar()
    assert tiempos[0]["read"] == 10


def test_rf10_comprobar_modelo_sin_etiqueta_equivale_a_latest():
    crear(lambda p: httpx.Response(200, json=respuesta_tags("ficticio:latest")), modelo="ficticio").comprobar()


def test_rf10_comprobar_modelo_ausente():
    llm = crear(lambda p: httpx.Response(200, json=respuesta_tags("otro-modelo:3b")))
    with pytest.raises(ErrorOllama) as error:
        llm.comprobar()
    mensaje = str(error.value)
    assert MODELO in mensaje
    assert f"ollama pull {MODELO}" in mensaje


def test_cp33_ollama_no_responde():
    def manejador(peticion: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("conexión rechazada", request=peticion)

    with pytest.raises(ErrorOllama) as error:
        crear(manejador).comprobar()
    mensaje = str(error.value)
    assert "Ollama no responde" in mensaje
    assert URL in mensaje
    assert "ollama serve" in mensaje


def test_cp33_ollama_tiempo_agotado_al_comprobar():
    def manejador(peticion: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("tiempo agotado", request=peticion)

    with pytest.raises(ErrorOllama) as error:
        crear(manejador).comprobar()
    assert "Ollama no responde" in str(error.value)


def test_cp33_ollama_responde_con_error_http():
    with pytest.raises(ErrorOllama) as error:
        crear(lambda p: httpx.Response(503, text="no disponible")).comprobar()
    assert "503" in str(error.value)


# --- LLMFalso -------------------------------------------------------------------------


def test_llm_falso_devuelve_respuestas_preparadas_y_cuenta_llamadas():
    falso = LLMFalso(['{"a": 1}', '{"a": 2}'])
    assert isinstance(falso, LLM)
    assert falso.completar("s", "u1", ESQUEMA) == '{"a": 1}'
    assert falso.completar("s", "u2", ESQUEMA) == '{"a": 2}'
    assert falso.llamadas == 2
    assert [u for _, u, _ in falso.peticiones] == ["u1", "u2"]


def test_llm_falso_lanza_excepciones_preparadas():
    falso = LLMFalso(["{}", ErrorOllama("tiempo agotado"), "{}"])
    falso.completar("s", "u", ESQUEMA)
    with pytest.raises(ErrorOllama):
        falso.completar("s", "u", ESQUEMA)
    assert falso.completar("s", "u", ESQUEMA) == "{}"
    assert falso.llamadas == 3


def test_llm_falso_respuesta_calculada():
    falso = LLMFalso(lambda sistema, usuario, esquema: usuario.upper())
    assert falso.completar("s", "hola", ESQUEMA) == "HOLA"
    assert falso.llamadas == 1


def test_llm_falso_sin_respuestas_restantes_es_error():
    falso = LLMFalso([])
    with pytest.raises(AssertionError):
        falso.completar("s", "u", ESQUEMA)


# --- Llamada real (opcional) ----------------------------------------------------------


@pytest.mark.ollama
def test_ollama_real_llamada_estructurada():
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
    respuesta = llm.completar("Responde solo con JSON.", 'Devuelve {"saludo": "hola"}.', ESQUEMA)
    assert isinstance(json.loads(respuesta)["saludo"], str)
