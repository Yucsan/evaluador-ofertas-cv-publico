"""Datos y ayudas ficticios para los tests de decisiones, almacén y servicio (T25).

Redactor y guardián son `LLMFalso`; el perfil es `datos/perfil_servicio.yaml`.
"""

import json
import re
from datetime import date
from pathlib import Path

from construir import ejecucion, evaluada, req
from evaluador.config import Config
from evaluador.fase2.grafo import ContextoGrafo
from evaluador.fase2.modelos import OfertaFase2
from evaluador.fase2.vocabulario import cargar_vocabulario
from evaluador.llm import LLMFalso
from evaluador.perfil import cargar_perfil
from pypdf import PdfWriter

HOY = date(2026, 12, 14)
PERFIL = Path(__file__).parent / "datos" / "perfil_servicio.yaml"
SIN_SOFFICE = "no-existe-soffice-xyz"


class CierreAbrupto(BaseException):
    """Simula que el programa se cierra a mitad de una generación (no la atrapa `except Exception`)."""


def relleno(base: str, palabras: int) -> str:
    """Una frase de exactamente `palabras` palabras que empieza por `base`."""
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


def carta_con_go() -> str:
    """Dos párrafos buenos y un tercero con «Go» (G4): falla las tres veces y se quitan frases."""
    return json_carta(
        [
            [frase(relleno("Aplico Python en mi trabajo diario", 80), "python")],
            [frase(relleno("Uso Python con el equipo de cada proyecto", 80), "python")],
            [frase(relleno("Trabajé con Python y Go", 60), "python")],
        ]
    )


def resumen_ok() -> str:
    return json.dumps(
        {
            "frases": [
                frase(relleno("Desarrolladora con Python", 20), "python"),
                frase(relleno("Trabajo con Python en equipo", 20), "python"),
            ]
        }
    )


def guardian_no() -> LLMFalso:
    """Guardián de LLM que contesta «no» a todas las frases (G7 y `exagera`)."""

    def calculo(sistema, usuario, esquema):
        numeros = [int(n) for n in re.findall(r"^Frase (\d+)", usuario, re.M)]
        return json.dumps({"veredictos": [{"frase": n, "si_no": "no", "motivo": ""} for n in numeros]})

    return LLMFalso(calculo, nombre="guardian-falso")


def texto_oferta(empresa: str) -> str:
    return (
        f"{empresa} busca un desarrollador backend con Python para su equipo de datos. Ofrecemos un puesto "
        "en el equipo de la empresa, con experiencia en el trabajo con los datos y para los clientes de la nube."
    )


EMPRESAS = ["Alfa Datos SL", "Beta Cloud SA", "Gamma Soft SL", "Delta Web SA"]


def escribir_resultados(ruta: Path, verdes: int = 1, ambar: int = 0, extra_rojas: bool = False) -> Path:
    """JSON de `evaluar` ficticio: `verdes` verdes (de 1 a n), `ambar` ámbar y, si se pide, una roja y una gris."""
    ofertas = []
    numero = 1
    for i in range(verdes):
        ofertas.append(_oferta(numero, EMPRESAS[i % len(EMPRESAS)] + f" {numero}", "verde", 95 - i))
        numero += 1
    for _ in range(ambar):
        ofertas.append(_oferta(numero, f"Ambar Ficticia {numero}", "ambar", 55))
        numero += 1
    if extra_rojas:
        ofertas.append(
            evaluada(
                numero,
                "Roja SL",
                "rojo",
                10,
                url=f"https://roja.example/{numero}",
                requisitos=[req("Go", "hueco"), req("Rust", "hueco", tipo="deseable")],
            )
        )
        numero += 1
        ofertas.append(evaluada(numero, "Gris SL", "gris", None, url=f"https://gris.example/{numero}", requisitos=[]))
    ruta.write_text(ejecucion(ofertas, perfil=PERFIL.name, modo="llm").model_dump_json(), encoding="utf-8")
    return ruta


def _oferta(numero: int, empresa: str, color: str, puntuacion: int):
    slug = re.sub(r"[^a-z0-9]+", "-", empresa.lower()).strip("-")
    return evaluada(
        numero,
        empresa,
        color,
        puntuacion,
        url=f"https://{slug}.example/{numero}",
        texto=texto_oferta(empresa),
        requisitos=[req("Python")],
        puesto="Desarrollador backend",
        modo="llm",
    )


def oferta_fase2(identificador: str = "abc123def456", empresa: str = "Casa Ficticia SL") -> OfertaFase2:
    return OfertaFase2(
        identificador=identificador,
        numero=1,
        empresa=empresa,
        url=None,
        puesto="Desarrollador backend",
        texto=texto_oferta(empresa),
        color="verde",
        puntuacion=90,
        requisitos=[req("Python")],
        origen="evaluacion.json",
        modo_comparacion="codigo",
    )


def contexto(redactor: LLMFalso, guardian: LLMFalso | None = None, config: Config | None = None) -> ContextoGrafo:
    return ContextoGrafo(
        perfil=cargar_perfil(PERFIL),
        config=config or Config(soffice=SIN_SOFFICE),
        redactor=redactor,
        guardian=guardian or guardian_no(),
        vocabulario=cargar_vocabulario(),
        hoy=HOY,
    )


def pdf_falso(ruta_docx, soffice, timeout=120):
    """Sustituye a `exportar.a_pdf`: escribe un PDF de una página junto al .docx."""
    destino = Path(ruta_docx).with_suffix(".pdf")
    escritor = PdfWriter()
    escritor.add_blank_page(width=595, height=842)
    with destino.open("wb") as f:
        escritor.write(f)
    return destino, None
