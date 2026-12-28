"""Prueba por issue (specs/demo.md): el texto es de un desconocido."""

import importlib.util
from datetime import date
from pathlib import Path

from evaluador.config import Config
from evaluador.llm import LLMFalso

RUTA = Path(__file__).resolve().parents[1] / "scripts" / "probar_issue.py"
especificacion = importlib.util.spec_from_file_location("probar_issue", RUTA)
probar_issue = importlib.util.module_from_spec(especificacion)
especificacion.loader.exec_module(probar_issue)


def test_saca_el_campo_del_formulario():
    cuerpo = "### Texto de la oferta\r\n\r\nSe busca programadora.\r\n"
    assert probar_issue.texto_de_la_issue(cuerpo) == "Se busca programadora."
    assert probar_issue.texto_de_la_issue("### Texto de la oferta\n\n_No response_") == ""


def test_texto_ajeno_sin_menciones_enlaces_ni_html():
    limpio = probar_issue.limpiar("Hola @alguien <img src=x> [pincha](https://malo.example) www.malo.example")
    for peligro in ("@alguien", "<img", "[pincha]", "https://", "www."):
        assert peligro not in limpio


def test_fuera_de_longitud_no_llama_al_modelo():
    llm = LLMFalso([])
    respuesta = probar_issue.responder("x" * 20_000, llm, Config(), None, date(2026, 12, 25))
    assert respuesta.startswith("No he evaluado nada")
    assert llm.llamadas == 0
