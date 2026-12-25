"""Tests de «Nuevas ofertas», el nombre de la empresa y el arranque sencillo (T44).

Cubre RF-98, RF-99, RF-116 y RF-117: CP-245 a CP-248 y CP-275. LLM falso y datos ficticios.
"""

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
from evaluador import api, cli, prompts
from evaluador.api import crear_app
from evaluador.fase2 import exportar as modulo_exportar
from evaluador.fase2.servicio import abrir
from evaluador.llm import ErrorOllama, LLMFalso
from falsos import PERFIL, carta_ok, contexto, escribir_resultados, pdf_falso, resumen_ok
from fastapi.testclient import TestClient

RAIZ = Path(__file__).resolve().parents[3]

OFERTA_A = "Nubia Ficticia busca una persona desarrolladora con Python para su equipo de datos."
OFERTA_B = "Buscamos apoyo en Python para un proyecto interno de la oficina."
OFERTA_C = "Cobalto Inventado SL necesita Python y muchas ganas de aprender."
TRES = f"{OFERTA_A}\n-----\n{OFERTA_B}\n-----\n{OFERTA_C}\n"


@pytest.fixture(autouse=True)
def _pdf_falso(monkeypatch):
    monkeypatch.setattr(modulo_exportar, "a_pdf", pdf_falso)


def respuestas_evaluacion(sistema, usuario, esquema):
    """Contesta a la pregunta de empresa y a la extracción."""
    if sistema == prompts.PROMPT_EMPRESA:
        return json.dumps({"empresa": "Nubia Ficticia" if "Nubia" in usuario else ""})
    requisito = {"cita": "Python", "tipo": "obligatorio", "categoria": "tecnologia"}
    return json.dumps({"puesto": "", "requisitos": [requisito]})


@pytest.fixture
def montar(tmp_path):
    cerrar = []

    def _montar(llm=None, perfil=PERFIL, resultados=None, redactor=None):
        llm = llm or LLMFalso(respuestas_evaluacion, nombre="extractor-falso")
        ctx = contexto(redactor or LLMFalso([], nombre="redactor-falso"))
        servicio = abrir(
            tmp_path / "salida",
            perfil=perfil,
            resultados=resultados,
            config=ctx.config,
            contexto=ctx,
            llm_evaluacion=llm,
        )
        cliente = TestClient(crear_app(servicio, dist=tmp_path / "no_hay_dist"))
        cerrar.append((cliente, servicio))
        return cliente, servicio

    yield _montar
    for cliente, servicio in cerrar:
        cliente.close()
        servicio.cerrar()


def evaluar(cliente, servicio, texto=TRES):
    respuesta = cliente.post("/api/evaluar", json={"texto": texto})
    assert respuesta.status_code == 200, respuesta.json()
    servicio.esperar_evaluacion()
    return cliente.get("/api/cola").json()["evaluacion"]


# --- CP-245 --------------------------------------------------------------------------------------------


def test_cp245_separar_tres_ofertas_sin_llamar_al_llm(montar):
    llm = LLMFalso([])
    cliente, _ = montar(llm=llm)
    cuerpo = cliente.post("/api/separar", json={"texto": TRES}).json()
    assert [o["numero"] for o in cuerpo["ofertas"]] == [1, 2, 3]
    assert cuerpo["ofertas"][0]["primera_linea"] == OFERTA_A
    assert cuerpo["ofertas"][0]["caracteres"] == len(OFERTA_A)
    assert any("cortada" in aviso for aviso in cuerpo["ofertas"][0]["avisos"])
    assert llm.llamadas == 0


# --- CP-246 --------------------------------------------------------------------------------------------


def test_cp246_evaluar_guarda_json_y_md_y_abre_la_sesion(montar, tmp_path):
    cliente, servicio = montar()
    assert cliente.get("/api/sesion").json()["falta"] == ["resultados"]
    final = evaluar(cliente, servicio)
    assert final["estado"] == "terminada" and final["porcentaje"] == 100 and final["error"] is None
    salida = tmp_path / "salida"
    [ruta_json] = salida.glob("evaluacion_*.json")
    assert ruta_json.with_suffix(".md").is_file()
    sesion = cliente.get("/api/sesion").json()
    assert sesion["falta"] == [] and sesion["resultados"] == str(ruta_json)
    empresas = {o["numero"]: o["empresa"] for o in cliente.get("/api/ofertas").json()}
    assert empresas == {1: "Nubia Ficticia", 2: "Desconocida", 3: "Desconocida"}


def test_cp246_el_progreso_avanza_oferta_a_oferta(montar):
    seguir, llego = threading.Event(), threading.Event()

    def calculo(sistema, usuario, esquema):
        if sistema != prompts.PROMPT_EMPRESA and OFERTA_B in usuario:
            llego.set()
            assert seguir.wait(10)
        return respuestas_evaluacion(sistema, usuario, esquema)

    cliente, servicio = montar(llm=LLMFalso(calculo))
    cliente.post("/api/evaluar", json={"texto": TRES})
    assert llego.wait(10)
    a_medias = cliente.get("/api/cola").json()["evaluacion"]
    seguir.set()
    servicio.esperar_evaluacion()
    assert a_medias["estado"] == "en_marcha"
    assert (a_medias["paso_numero"], a_medias["pasos_total"], a_medias["porcentaje"]) == (2, 3, 33)


def test_cp246_cerrar_y_volver_a_abrir_recupera_la_evaluacion(montar, tmp_path):
    cliente, servicio = montar()
    evaluar(cliente, servicio)
    guardada = cliente.get("/api/sesion").json()["resultados"]
    servicio.cerrar()
    cliente2, _ = montar()
    assert cliente2.get("/api/sesion").json()["resultados"] == guardada
    assert len(cliente2.get("/api/ofertas").json()) == 3


# --- CP-247 --------------------------------------------------------------------------------------------


def _rechazo(cliente, servicio, tmp_path, codigo, fragmento, texto=TRES):
    respuesta = cliente.post("/api/evaluar", json={"texto": texto})
    assert respuesta.status_code == codigo and fragmento in respuesta.json()["detalle"]
    servicio.esperar_evaluacion()
    assert not list((tmp_path / "salida").glob("evaluacion_*"))
    assert cliente.get("/api/cola").json().get("evaluacion") is None


def test_cp247_sin_perfil(montar, tmp_path):
    cliente, servicio = montar(perfil=None)
    _rechazo(cliente, servicio, tmp_path, 409, "perfil")


def test_cp247_con_texto_vacio(montar, tmp_path):
    cliente, servicio = montar()
    _rechazo(cliente, servicio, tmp_path, 400, "Pega", texto="  \n ")


def test_cp247_con_ollama_caido(montar, tmp_path):
    class Caido(LLMFalso):
        def comprobar(self):
            raise ErrorOllama("Ollama no responde (falso).")

    llm = Caido([])
    cliente, servicio = montar(llm=llm)
    _rechazo(cliente, servicio, tmp_path, 503, "Ollama")
    assert llm.llamadas == 0


def test_cp247_con_otra_generacion_en_marcha(montar, tmp_path):
    resultados = escribir_resultados(tmp_path / "evaluacion.json")
    cliente, servicio = montar(resultados=resultados)
    servicio.generar()  # queda en cola: no hay trabajador en este test
    _rechazo(cliente, servicio, tmp_path, 409, "en marcha")


def test_cp247_con_otra_evaluacion_en_marcha_ni_evalua_ni_genera(montar):
    seguir = threading.Event()

    def calculo(sistema, usuario, esquema):
        assert seguir.wait(10)
        return respuestas_evaluacion(sistema, usuario, esquema)

    cliente, servicio = montar(llm=LLMFalso(calculo))
    assert cliente.post("/api/evaluar", json={"texto": TRES}).status_code == 200
    otra = cliente.post("/api/evaluar", json={"texto": TRES})
    generar = cliente.post("/api/generar", json={})
    seguir.set()
    servicio.esperar_evaluacion()
    assert otra.status_code == 409 and "en marcha" in otra.json()["detalle"]
    assert generar.status_code == 409 and "evaluación en marcha" in generar.json()["detalle"]


# --- CP-248 --------------------------------------------------------------------------------------------


def test_cp248_la_carta_usa_el_nombre_corregido_y_se_conserva_al_reabrir(montar, tmp_path):
    resultados = escribir_resultados(tmp_path / "evaluacion.json")
    redactor = LLMFalso([carta_ok(), resumen_ok()], nombre="redactor-falso")
    cliente, servicio = montar(resultados=resultados, redactor=redactor)
    ident = cliente.get("/api/ofertas").json()[0]["identificador"]
    respuesta = cliente.post(f"/api/ofertas/{ident}/empresa", json={"empresa": "  Casa   Ficticia SL "})
    assert respuesta.status_code == 200, respuesta.json()
    assert respuesta.json()["oferta"]["empresa"] == "Casa Ficticia SL"
    fila = cliente.get("/api/ofertas").json()[0]
    assert (fila["identificador"], fila["empresa"]) == (ident, "Casa Ficticia SL")
    servicio.generar()
    servicio.trabajar_cola()
    assert cliente.get(f"/api/ofertas/{ident}").json()["oferta"]["empresa"] == "Casa Ficticia SL"
    assert "Casa Ficticia SL" in redactor.peticiones[0][1]
    servicio.cerrar()
    cliente2, _ = montar(resultados=resultados)
    assert cliente2.get("/api/ofertas").json()[0]["empresa"] == "Casa Ficticia SL"


def test_cp248_no_se_cambia_con_la_carta_ya_generada_ni_en_blanco(montar, tmp_path):
    resultados = escribir_resultados(tmp_path / "evaluacion.json")
    cliente, servicio = montar(resultados=resultados)
    ident = cliente.get("/api/ofertas").json()[0]["identificador"]
    ruta = f"/api/ofertas/{ident}/empresa"
    assert cliente.post(ruta, json={"empresa": "   "}).status_code == 400
    assert cliente.post("/api/ofertas/no_existe/empresa", json={"empresa": "Otra"}).status_code == 404
    servicio.generar()
    assert cliente.post(ruta, json={"empresa": "Otra"}).status_code == 409


# --- CP-275 --------------------------------------------------------------------------------------------


def test_cp275_web_sin_resultados_arranca_y_las_pantallas_responden(tmp_path, monkeypatch):
    vistos = {}

    def servir_falso(app, **kw):
        with TestClient(app) as cliente:
            vistos["sesion"] = cliente.get("/api/sesion").json()
            for ruta in ("ofertas", "cola", "exportados", "proyectos"):
                vistos[ruta] = cliente.get(f"/api/{ruta}").status_code

    monkeypatch.setattr(api.uvicorn, "run", servir_falso)
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: vistos.setdefault("navegador", url))
    codigo = cli.main(
        ["web", "--salida", str(tmp_path / "salida"), "--perfil", str(PERFIL), "--sin-navegador"],
        contexto=contexto(LLMFalso([])),
    )
    assert codigo == 0
    assert vistos["sesion"]["falta"] == ["resultados"]
    assert [vistos[r] for r in ("ofertas", "cola", "exportados", "proyectos")] == [200] * 4
    assert "navegador" not in vistos


def test_cp275_sin_sesion_guardada_abre_la_evaluacion_mas_reciente(montar, tmp_path):
    salida = tmp_path / "salida"
    salida.mkdir()
    escribir_resultados(salida / "evaluacion_20260101_100000.json", verdes=1)
    nueva = escribir_resultados(salida / "evaluacion_20260201_100000.json", verdes=2)
    (salida / "evaluacion_20260301_100000.json").write_text("{roto", encoding="utf-8")
    cliente, _ = montar()
    assert cliente.get("/api/sesion").json()["resultados"] == str(nueva)


# --- RF-117: abrir.bat ---------------------------------------------------------------------------------


def _abrir_bat(carpeta: Path, local: str | None) -> subprocess.CompletedProcess:
    carpeta.mkdir()
    shutil.copy(RAIZ / "abrir.bat", carpeta / "abrir.bat")
    if local is not None:
        (carpeta / "abrir.local.txt").write_text(local, encoding="utf-8")
    entorno = {k: v for k, v in os.environ.items() if k.upper() not in ("PERFIL", "SALIDA", "CONFIG", "PUERTO")}
    return subprocess.run(
        ["cmd", "/c", str(carpeta / "abrir.bat")],
        capture_output=True,
        stdin=subprocess.DEVNULL,
        env=entorno,
        timeout=60,
    )


@pytest.mark.skipif(os.name != "nt", reason="abrir.bat es de Windows")
@pytest.mark.parametrize(
    ("local", "esperado"),
    [
        (None, "Falta el fichero abrir.local.txt"),
        ("SALIDA=C:\\datos ficticios\n", "Falta PERFIL="),
        ("PERFIL=C:\\no existe\\perfil.yaml\n", "Falta SALIDA="),
        ("PERFIL=C:\\no existe\\perfil.yaml\nSALIDA=C:\\no existe\n", "No existe el perfil"),
        ('PERFIL="{perfil}"\nSALIDA=C:\\datos ficticios\\\n', "Falta el entorno .venv"),
    ],
)
def test_abrir_bat_explica_lo_que_falta(tmp_path, local, esperado):
    perfil = tmp_path / "mis datos" / "perfil.yaml"
    perfil.parent.mkdir()
    perfil.write_text("x: 1\n", encoding="utf-8")
    resultado = _abrir_bat(tmp_path / "carpeta con espacios", local and local.replace("{perfil}", str(perfil)))
    assert resultado.returncode == 1
    assert esperado in resultado.stdout.decode("utf-8", errors="replace")


def test_abrir_local_no_se_sube_al_repositorio():
    assert "abrir.local.txt" in (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()
