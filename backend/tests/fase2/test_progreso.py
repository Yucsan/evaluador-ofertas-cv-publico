"""Tests de la barra de progreso en el servidor (T38, D44): RF-82, CP-187 a CP-192.

Todo con `LLMFalso`, carpetas temporales y un PDF falso (salvo CP-192, que usa un `soffice` que no existe).
"""

import threading

import pytest
from evaluador.api import crear_app
from evaluador.fase2 import exportar as modulo_exportar
from evaluador.fase2.modelos import Decision, Progreso
from evaluador.fase2.servicio import abrir
from evaluador.llm import LLMFalso
from falsos import PERFIL, carta_ok, contexto, escribir_resultados, pdf_falso, resumen_ok
from fastapi.testclient import TestClient


@pytest.fixture
def abrir_servicio(tmp_path):
    abiertos = []

    def _abrir(respuestas, verdes=1, redactor=None):
        resultados = tmp_path / "evaluacion.json"
        escribir_resultados(resultados, verdes=verdes)
        redactor = redactor or LLMFalso(respuestas, nombre="redactor-falso")
        ctx = contexto(redactor)
        servicio = abrir(tmp_path / "salida", perfil=PERFIL, resultados=resultados, config=ctx.config, contexto=ctx)
        abiertos.append(servicio)
        return servicio

    yield _abrir
    for servicio in abiertos:
        servicio.cerrar()


def test_cp187_tanda_de_dos_ofertas_con_la_segunda_a_dos_pasos(abrir_servicio):
    vistas = []

    def redactor_que_mira(sistema, usuario, esquema):
        # Se mira justo al empezar el resumen de la 2.ª oferta: carta y comprobación hechas (2 de 5 pasos).
        if "resumen" in sistema.lower() and len(vistas) == 0 and servicio.estado_cola()["hechas"] == 1:
            vistas.append(servicio.estado_cola())
        return resumen_ok() if "resumen" in sistema.lower() else carta_ok()

    servicio = abrir_servicio(None, verdes=2, redactor=LLMFalso(redactor_que_mira, nombre="redactor-falso"))
    servicio.generar()
    servicio.trabajar_cola()
    assert vistas, "no se llegó a leer el progreso durante la 2.ª oferta"
    cola = vistas[0]
    assert (cola["hechas"], cola["total"]) == (1, 2)
    assert cola["progreso"]["porcentaje"] == 70
    assert cola["en_curso"]["paso_numero"] == 3
    assert cola["en_curso"]["porcentaje"] == 40


def test_cp188_la_repeticion_no_retrocede_y_dice_redaccion_2_de_3(abrir_servicio):
    vistas = []
    llamadas = {"n": 0}

    def redactor(sistema, usuario, esquema):
        llamadas["n"] += 1
        vistas.append(servicio.estado_cola())
        if "resumen" in sistema.lower():
            return resumen_ok()
        # La primera carta no es JSON válido: el redactor repite (redacción 2 de 3).
        return "esto no es JSON" if llamadas["n"] == 1 else carta_ok()

    servicio = abrir_servicio(None, redactor=LLMFalso(redactor, nombre="redactor-falso"))
    servicio.generar()
    servicio.trabajar_cola()
    porcentajes = [v["progreso"]["porcentaje"] for v in vistas if v["progreso"]]
    assert porcentajes == sorted(porcentajes), porcentajes
    segunda = vistas[1]["en_curso"]
    assert "redacción 2 de 3" in segunda["paso"]
    assert segunda["paso_numero"] == 1


def test_cp189_cola_vacia_sin_progreso(abrir_servicio, tmp_path):
    servicio = abrir_servicio([])
    cola = servicio.estado_cola()
    assert (cola["progreso"], cola["en_curso"], cola["total"]) == (None, None, 0)
    cliente = TestClient(crear_app(servicio, dist=tmp_path / "no_hay", trabajador=False))
    assert cliente.get("/api/cola").json()["progreso"] is None
    cliente.close()


def test_cp189_al_terminar_la_tanda_vuelve_a_empezar_de_cero(abrir_servicio):
    servicio = abrir_servicio([carta_ok(), resumen_ok(), carta_ok(), resumen_ok()])
    servicio.generar()
    servicio.trabajar_cola()
    cola = servicio.estado_cola()
    assert (cola["progreso"], cola["hechas"], cola["total"]) == (None, 0, 0)


def _aprobar(servicio, monkeypatch, soffice_falso=True):
    if soffice_falso:
        monkeypatch.setattr(modulo_exportar, "a_pdf", pdf_falso)
    servicio.generar()
    servicio.trabajar_cola()
    ident = servicio.listar()[0]["identificador"]
    return ident, lambda: servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))


def test_cp190_exportacion_sin_alternativa_son_4_pasos_y_a_los_2_hechos_50(abrir_servicio, monkeypatch):
    servicio = abrir_servicio([carta_ok(), resumen_ok()])
    ident, aprobar = _aprobar(servicio, monkeypatch)
    lecturas: list[dict] = []

    def pdf_que_mira(ruta_docx, soffice, timeout=120):
        lecturas.append(servicio.exportacion(ident))
        return pdf_falso(ruta_docx, soffice, timeout)

    monkeypatch.setattr(modulo_exportar, "a_pdf", pdf_que_mira)
    aprobar()
    # Primera conversión a PDF (la del CV): paso 2 de 4 en marcha. Segunda (la de la carta): paso 4 de 4.
    assert {p["pasos_total"] for p in lecturas} == {4}
    assert lecturas[0]["paso_numero"] == 2 and lecturas[0]["porcentaje"] == 25
    assert lecturas[1]["paso_numero"] == 4 and lecturas[1]["porcentaje"] == 75
    assert servicio.exportacion(ident) is None  # al terminar no queda nada en marcha


def test_cp190_dos_pasos_hechos_son_el_50_por_ciento(abrir_servicio):
    servicio = abrir_servicio([])
    servicio._registrar(servicio._avance_exportacion, "x", 3, 4, "Guardando la carta (.docx)")
    progreso = Progreso.model_validate(servicio.exportacion("x"))
    assert (progreso.pasos_total, progreso.porcentaje) == (4, 50)


def test_cp191_exportacion_con_carta_alternativa_son_6_pasos(abrir_servicio, monkeypatch):
    # Una oferta cuyo texto no permite detectar el idioma genera también la carta alternativa (RF-41).
    servicio = abrir_servicio([carta_ok(), carta_ok(), resumen_ok()])
    servicio.generar()
    ctx = servicio._ctx
    totales = []
    original = ctx.progreso_exportacion
    ctx.progreso_exportacion = lambda ident, n, total, texto: (totales.append(total), original(ident, n, total, texto))
    monkeypatch.setattr(modulo_exportar, "a_pdf", pdf_falso)
    # Se fuerza la alternativa: el idioma de la oferta se marca como indeterminado en el estado.
    from evaluador.fase2 import grafo as modulo_grafo

    monkeypatch.setattr(modulo_grafo, "idioma_indeterminado", lambda estado: True)
    servicio.trabajar_cola()
    ident = servicio.listar()[0]["identificador"]
    assert servicio.ver(ident)["carta_alternativa"] is not None
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    assert set(totales) == {6} and len(totales) == 6


def test_cp192_sin_soffice_la_exportacion_termina_con_aviso_y_docx(abrir_servicio, monkeypatch):
    servicio = abrir_servicio([carta_ok(), resumen_ok()])
    ident, aprobar = _aprobar(servicio, monkeypatch, soffice_falso=False)
    vistos = []
    original = servicio._ctx.progreso_exportacion
    servicio._ctx.progreso_exportacion = lambda i, n, t, x: (vistos.append((n, t)), original(i, n, t, x))
    vista = aprobar()
    assert [n for n, _ in vistos] == [1, 2, 3, 4]
    assert any(a["codigo"] == "sin_pdf" for a in vista["avisos_exportacion"])
    assert vista["estado"] == "aprobada"
    assert all(nombre.endswith(".docx") for nombre in vista["exportados"]) and vista["exportados"]
    assert servicio.exportacion(ident) is None


def test_hecho_cuando_el_progreso_se_lee_mientras_aprobar_no_ha_terminado(abrir_servicio, monkeypatch, tmp_path):
    """Hecho cuando de T38: con una exportación simulada y lenta, otra petición lee el progreso y no retrocede."""
    servicio = abrir_servicio([carta_ok(), resumen_ok()])
    cliente = TestClient(crear_app(servicio, dist=tmp_path / "no_hay", trabajador=False))
    ident, aprobar = _aprobar(servicio, monkeypatch)
    en_pdf, seguir = threading.Event(), threading.Event()
    conversiones = []

    def pdf_lento(ruta_docx, soffice, timeout=120):
        conversiones.append(ruta_docx)
        en_pdf.set()
        assert seguir.wait(10)
        return pdf_falso(ruta_docx, soffice, timeout)

    monkeypatch.setattr(modulo_exportar, "a_pdf", pdf_lento)
    resultado = {}
    hilo = threading.Thread(target=lambda: resultado.update(vista=aprobar()))
    hilo.start()
    try:
        assert en_pdf.wait(10)
        lectura = cliente.get(f"/api/ofertas/{ident}/exportacion").json()
        assert hilo.is_alive(), "aprobar ya había terminado"
        assert lectura["paso_numero"] == 2 and lectura["pasos_total"] == 4
        porcentajes = [lectura["porcentaje"]]
        seguir.set()  # a partir de aquí la exportación sigue y el porcentaje solo puede subir
        hilo.join(10)
        assert resultado["vista"]["estado"] == "aprobada"
    finally:
        seguir.set()
        hilo.join(10)
        cliente.close()
    assert porcentajes[0] == 25
    assert servicio.exportacion(ident) is None


def test_el_porcentaje_de_la_exportacion_no_retrocede(abrir_servicio):
    servicio = abrir_servicio([])
    registro = servicio._avance_exportacion
    leidos = []
    for numero in (1, 3, 2, 4):  # un aviso fuera de orden no baja la barra
        servicio._registrar(registro, "x", numero, 4, "paso")
        leidos.append(servicio.exportacion("x")["porcentaje"])
    assert leidos == sorted(leidos) and leidos[-1] == 75
