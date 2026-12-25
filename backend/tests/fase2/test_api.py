"""Tests de la API y del comando `web` (T27).

Cubre RF-66 (parte del servidor), RF-69 (descarga segura) y RF-70 (CP-135, CP-143, CP-145).
Todo con `TestClient`, `LLMFalso`, carpetas temporales y un PDF falso: nunca Ollama real.
"""

import threading
import time
from pathlib import Path

import pytest
from evaluador import api, cli, prompts
from evaluador.api import crear_app
from evaluador.fase2 import exportar as modulo_exportar
from evaluador.fase2.servicio import abrir
from evaluador.llm import LLMFalso
from falsos import PERFIL, carta_ok, contexto, escribir_resultados, pdf_falso, resumen_ok
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _pdf_falso(monkeypatch):
    monkeypatch.setattr(modulo_exportar, "a_pdf", pdf_falso)


@pytest.fixture
def montar(tmp_path):
    """Crea servicio + app sobre `tmp_path`; devuelve `(cliente, servicio)`. Cierra todo al terminar."""
    cerrar = []

    def _montar(respuestas, verdes=1, rojas=False, redactor=None, con_perfil=True, dist=None):
        resultados = tmp_path / "evaluacion.json"
        escribir_resultados(resultados, verdes=verdes, extra_rojas=rojas)
        redactor = redactor or LLMFalso(respuestas, nombre="redactor-falso")
        ctx = contexto(redactor)
        servicio = abrir(
            tmp_path / "salida",
            perfil=PERFIL if con_perfil else None,
            resultados=resultados if con_perfil else None,
            config=ctx.config,
            contexto=ctx,
        )
        app = crear_app(servicio, dist=dist or tmp_path / "no_hay_dist")
        cliente = TestClient(app)
        cerrar.append((cliente, servicio))
        return cliente, servicio

    yield _montar
    for cliente, servicio in cerrar:
        cliente.close()
        servicio.cerrar()


def generar_listo(cliente, servicio):
    """Genera con el trabajador manual (sin hilo) y devuelve el identificador de la primera oferta."""
    servicio.generar()
    servicio.trabajar_cola()
    return cliente.get("/api/ofertas").json()[0]["identificador"]


# --- CP-135: solo 127.0.0.1 ---------------------------------------------------------------------------


def test_cp135_web_escucha_solo_en_127_0_0_1(tmp_path, monkeypatch):
    llamadas = []
    monkeypatch.setattr(api.uvicorn, "run", lambda app, **kw: llamadas.append(kw))
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: llamadas.append({"url": url}))
    resultados = escribir_resultados(tmp_path / "evaluacion.json")
    ctx = contexto(LLMFalso([]))
    codigo = cli.main(
        ["web", "--salida", str(tmp_path / "salida"), "--perfil", str(PERFIL), "--resultados", str(resultados)],
        contexto=ctx,
    )
    assert codigo == 0
    ejecucion = next(c for c in llamadas if "host" in c)
    assert ejecucion["host"] == "127.0.0.1" and ejecucion["port"] == 8000
    assert {"url": "http://127.0.0.1:8000"} in llamadas


def test_cp135_el_host_no_es_configurable_y_el_puerto_si(tmp_path, monkeypatch):
    with pytest.raises(SystemExit):
        cli.crear_parser().parse_args(["web", "--salida", "x", "--host", "0.0.0.0"])
    llamadas = []
    monkeypatch.setattr(api.uvicorn, "run", lambda app, **kw: llamadas.append(kw))
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: None)
    cli.main(["web", "--salida", str(tmp_path / "salida"), "--puerto", "8123"], contexto=contexto(LLMFalso([])))
    assert llamadas[0]["host"] == "127.0.0.1" and llamadas[0]["port"] == 8123


def test_cp135_web_sin_salida_da_error_claro(capsys):
    assert cli.main(["web"]) == 1
    assert "--salida" in capsys.readouterr().err


# --- Sesión, listas y detalle (RF-70) ------------------------------------------------------------------


def test_sesion_sin_elegir_dice_que_falta_y_se_puede_elegir(montar, tmp_path):
    cliente, _ = montar([], con_perfil=False)
    cuerpo = cliente.get("/api/sesion").json()
    assert sorted(cuerpo["falta"]) == ["perfil", "resultados"]
    respuesta = cliente.post(
        "/api/sesion", json={"resultados": str(tmp_path / "evaluacion.json"), "perfil": str(PERFIL)}
    )
    assert respuesta.status_code == 200 and respuesta.json()["falta"] == []
    assert len(cliente.get("/api/ofertas").json()) == 1


def test_sesion_con_ruta_inexistente_da_400_en_espanol(montar, tmp_path):
    cliente, _ = montar([])
    respuesta = cliente.post("/api/sesion", json={"resultados": str(tmp_path / "no_existe.json")})
    assert respuesta.status_code == 400 and respuesta.json()["detalle"]


def test_ofertas_incluye_rojas_y_grises_y_detalle_de_fase_1(montar):
    cliente, _ = montar([], rojas=True)
    filas = cliente.get("/api/ofertas").json()
    assert [f["color"] for f in filas] == ["verde", "rojo", "gris"]
    roja = cliente.get(f"/api/ofertas/{filas[1]['identificador']}").json()
    assert roja["oferta"]["color"] == "rojo" and roja["carta"] is None


def test_oferta_desconocida_da_404(montar):
    cliente, _ = montar([])
    respuesta = cliente.get("/api/ofertas/no_existe")
    assert respuesta.status_code == 404 and "detalle" in respuesta.json()


def test_generar_cola_detalle_y_decision_flujo_completo(montar):
    cliente, servicio = montar([carta_ok(), resumen_ok()])
    respuesta = cliente.post("/api/generar", json={})
    assert respuesta.status_code == 200
    assert respuesta.json()["encoladas"] and respuesta.json()["resumen"]["verdes"] == 1
    cola = cliente.get("/api/cola").json()
    assert len(cola["pendientes"]) == 1
    servicio.trabajar_cola()
    assert cliente.get("/api/cola").json() == {
        "generando": None,
        "pendientes": [],
        "hechas": 0,
        "total": 0,
        "progreso": None,
        "en_curso": None,
    }
    ident = cliente.get("/api/ofertas").json()[0]["identificador"]
    detalle = cliente.get(f"/api/ofertas/{ident}").json()
    assert detalle["estado"] == "en_revision" and detalle["carta"]["estado"] == "lista"
    assert "python" in detalle["evidencia"]

    aprobada = cliente.post(f"/api/ofertas/{ident}/decision", json={"accion": "aprobar", "confirmar": True})
    assert aprobada.status_code == 200 and aprobada.json()["estado"] == "aprobada"
    exportados = cliente.get("/api/exportados").json()
    assert len(exportados) == 1 and len(exportados[0]["archivos"]) == 4
    descarga = cliente.get(f"/api/archivos/{exportados[0]['archivos'][0]}")
    assert descarga.status_code == 200 and descarga.content


def test_generar_sin_perfil_da_409(montar):
    cliente, _ = montar([], con_perfil=False)
    respuesta = cliente.post("/api/generar", json={})
    assert respuesta.status_code == 409 and "Falta" in respuesta.json()["detalle"]


def test_generar_con_numeros_y_cuerpo_mal_formado(montar):
    cliente, _ = montar([carta_ok(), resumen_ok()])
    assert cliente.post("/api/generar", json={"numeros": [99]}).status_code in (200, 400, 404, 409)
    mal = cliente.post("/api/generar", json={"numeros": "uno"})
    assert mal.status_code == 422 and "detalle" in mal.json()


# --- CP-143: errores del servicio como HTTP --------------------------------------------------------------


def test_cp143_aprobar_una_carta_fallida_da_409_con_mensaje_en_espanol(montar):
    cliente, servicio = montar(["mal", "mal", "mal", resumen_ok()])
    ident = generar_listo(cliente, servicio)
    respuesta = cliente.post(f"/api/ofertas/{ident}/decision", json={"accion": "aprobar", "confirmar": True})
    assert respuesta.status_code == 409
    assert "fallida" in respuesta.json()["detalle"]
    assert cliente.get(f"/api/ofertas/{ident}").json()["estado"] == "en_revision"


def test_decision_mal_formada_da_422_con_detalle(montar):
    cliente, servicio = montar([carta_ok(), resumen_ok()])
    ident = generar_listo(cliente, servicio)
    for cuerpo in ({"accion": "inventada"}, {"accion": "aprobar", "extra": 1}, {}):
        respuesta = cliente.post(f"/api/ofertas/{ident}/decision", json=cuerpo)
        assert respuesta.status_code == 422 and isinstance(respuesta.json()["detalle"], str)


def test_decision_sobre_oferta_inexistente_da_404(montar):
    cliente, _ = montar([carta_ok(), resumen_ok()])
    respuesta = cliente.post("/api/ofertas/no_existe/decision", json={"accion": "aprobar"})
    assert respuesta.status_code == 404


# --- CP-145: descarga segura -----------------------------------------------------------------------------


@pytest.mark.parametrize("nombre", ["..%2Fperfil.yaml", "%2E%2E%5Cperfil.yaml", "C%3Aperfil.yaml", "a%2Fb.docx", ".."])
def test_cp145_descarga_con_nombre_peligroso_da_400(montar, tmp_path, nombre):
    cliente, _ = montar([])
    (tmp_path / "perfil.yaml").write_text("secreto: 1", encoding="utf-8")
    respuesta = cliente.get(f"/api/archivos/{nombre}")
    assert respuesta.status_code in (400, 404)
    assert "secreto" not in respuesta.text


def test_cp145_nombre_con_puntos_dobles_da_400_y_desconocido_404(montar):
    cliente, _ = montar([])
    assert cliente.get("/api/archivos/..%2Fperfil.yaml").status_code in (400, 404)
    assert cliente.get("/api/archivos/a..b.docx").status_code == 400
    assert cliente.get("/api/archivos/desconocido.docx").status_code == 404


def test_cp145_no_se_sirve_un_archivo_de_la_carpeta_que_no_es_exportado(montar):
    cliente, _ = montar([carta_ok(), resumen_ok()])
    assert cliente.get("/api/archivos/sesion.json").status_code == 404
    assert cliente.get("/api/archivos/estado_fase2.sqlite").status_code == 404


# --- Estáticos y trabajador ------------------------------------------------------------------------------


def test_sin_web_compilada_la_raiz_explica_como_compilarla(montar):
    cliente, _ = montar([])
    respuesta = cliente.get("/")
    assert respuesta.status_code == 200
    assert "npm run build" in respuesta.text and "text/html" in respuesta.headers["content-type"]
    assert cliente.get("/api/sesion").status_code == 200


def test_con_web_compilada_se_sirve_index(montar, tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html><body>web ficticia</body></html>", encoding="utf-8")
    cliente, _ = montar([], dist=dist)
    assert "web ficticia" in cliente.get("/").text
    assert cliente.get("/api/sesion").status_code == 200


def test_el_trabajador_atiende_la_cola_y_se_detiene_al_cerrar(montar):
    cliente, servicio = montar([carta_ok(), resumen_ok()])
    with cliente:  # arranca y cierra el lifespan: hilo del trabajador
        cliente.post("/api/generar", json={})
        for _ in range(100):
            cola = cliente.get("/api/cola").json()
            estado = cliente.get("/api/ofertas").json()[0]["estado"]
            if estado == "en_revision" and not cola["pendientes"] and cola["generando"] is None:
                break
            time.sleep(0.05)
        assert estado == "en_revision"
    assert servicio._hilo is None


def test_cambiar_de_sesion_mientras_el_trabajador_procesa_no_rompe_sqlite(montar, tmp_path):
    """Vigilancia de concurrencia: la web vuelve a elegir sesión y lista mientras el hilo redacta."""
    redactando = threading.Event()

    def calculo(sistema, usuario, esquema):
        redactando.set()
        time.sleep(0.4)
        return carta_ok() if sistema == prompts.PROMPT_CARTA else resumen_ok()

    cliente, servicio = montar(None, redactor=LLMFalso(calculo))
    errores = []
    with cliente:
        cliente.post("/api/generar", json={})
        assert redactando.wait(10)
        for _ in range(15):
            r1 = cliente.post(
                "/api/sesion", json={"resultados": str(tmp_path / "evaluacion.json"), "perfil": str(PERFIL)}
            )
            r2 = cliente.get("/api/ofertas")
            r3 = cliente.get("/api/cola")
            errores += [r.status_code for r in (r1, r2, r3) if r.status_code >= 500]
        for _ in range(200):
            if cliente.get("/api/ofertas").json()[0]["estado"] == "en_revision":
                break
            time.sleep(0.05)
    assert errores == []
    assert servicio.error_trabajador is None


# --- RF-118: eliminar exportados ----------------------------------------------------------------------


def aprobar_una(montar):
    cliente, servicio = montar([carta_ok(), resumen_ok()])
    ident = generar_listo(cliente, servicio)
    cliente.post(f"/api/ofertas/{ident}/decision", json={"accion": "aprobar", "confirmar": True})
    return cliente, servicio, ident


def test_cp276_eliminar_borra_los_archivos_y_devuelve_a_revision(montar):
    cliente, servicio, ident = aprobar_una(montar)
    rutas = [servicio.salida / n for n in cliente.get("/api/exportados").json()[0]["archivos"]]
    respuesta = cliente.delete(f"/api/exportados/{ident}")
    assert respuesta.status_code == 200 and respuesta.json() == []
    assert rutas and not any(r.exists() for r in rutas)
    assert cliente.get(f"/api/ofertas/{ident}").json()["estado"] == "en_revision"
    otra = cliente.post(f"/api/ofertas/{ident}/decision", json={"accion": "aprobar", "confirmar": True})
    assert otra.json()["estado"] == "aprobada" and all(r.exists() for r in rutas)


def test_cp277_eliminar_lo_no_aprobado_o_desconocido(montar):
    cliente, servicio = montar([carta_ok(), resumen_ok()])
    ident = generar_listo(cliente, servicio)
    assert cliente.delete(f"/api/exportados/{ident}").status_code == 409
    assert cliente.delete("/api/exportados/no_existe").status_code == 404


def test_cp278_un_archivo_que_no_se_puede_borrar_deja_la_oferta_aprobada(montar, monkeypatch):
    cliente, _, ident = aprobar_una(montar)

    def falla(self, missing_ok=False):
        raise PermissionError("abierto")

    with monkeypatch.context() as parche:
        parche.setattr(Path, "unlink", falla)
        respuesta = cliente.delete(f"/api/exportados/{ident}")
    assert respuesta.status_code == 409 and "ciérralo" in respuesta.json()["detalle"]
    assert len(cliente.get("/api/exportados").json()) == 1
