"""Tests de los ajustes tras la demo (T35, D42): carta en los dos idiomas, confirmar al aprobar, tiempos y Ollama.

Cubre RF-41, RF-59, RF-70 y RF-74 (CP-154 a CP-165; los de detección están en `test_idioma.py` y los de la
web, junto a sus componentes). Todo con `LLMFalso`, carpetas temporales y un PDF falso.
"""

import json

import pytest
from evaluador.cli import main
from evaluador.fase2 import exportar as modulo_exportar
from evaluador.fase2.evaluacion import calcular_informe, cargar_resultados, formatear_markdown_fase2
from evaluador.fase2.modelos import Decision
from evaluador.fase2.servicio import ErrorServicio, abrir
from evaluador.llm import ErrorOllama, LLMFalso
from falsos import (
    PERFIL,
    carta_ok,
    contexto,
    escribir_resultados,
    frase,
    json_carta,
    pdf_falso,
    relleno,
    resumen_ok,
)
from test_evaluacion_fase2 import AHORA, juicios_de


@pytest.fixture(autouse=True)
def _pdf_falso(monkeypatch):
    monkeypatch.setattr(modulo_exportar, "a_pdf", pdf_falso)


def carta_en() -> str:
    """Carta en inglés de unas 180 palabras, con la empresa y el puesto de la oferta."""
    base = "I use Python in my work with the team and the company for our projects"
    return json_carta(
        [
            [
                frase("This is the company I want to join as Desarrollador backend."),
                frase(relleno(base, 50), "python"),
            ],
            [frase(relleno(base + " every day", 60), "python")],
            [frase(relleno(base + " every week", 50), "python")],
        ]
    )


def indeterminadas(ruta, texto="Oferta 1234 XYZ"):
    """JSON de resultados cuya oferta no tiene señales de idioma."""
    escribir_resultados(ruta)
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    for o in datos["ofertas"]:
        o["comparada"]["extraida"]["oferta"]["texto"] = texto
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    return ruta


@pytest.fixture
def abrir_servicio(tmp_path):
    abiertos = []

    def _abrir(respuestas, indeterminada=False, guardian=None, redactor=None, texto=None):
        resultados = tmp_path / "evaluacion.json"
        if texto is not None:
            indeterminadas(resultados, texto)
        elif indeterminada:
            indeterminadas(resultados)
        else:
            escribir_resultados(resultados)
        redactor = redactor or LLMFalso(respuestas, nombre="redactor-falso")
        ctx = contexto(redactor, guardian)
        servicio = abrir(tmp_path / "salida", perfil=PERFIL, resultados=resultados, config=ctx.config, contexto=ctx)
        abiertos.append(servicio)
        return servicio, redactor

    yield _abrir
    for servicio in abiertos:
        servicio.cerrar()


def generado(servicio) -> str:
    servicio.generar()
    servicio.trabajar_cola()
    return servicio.listar()[0]["identificador"]


# --- CP-154 a CP-157: idioma y carta alternativa ----------------------------------------------------------


def test_cp154_oferta_en_espanol_una_sola_carta_sin_aviso_de_idioma(abrir_servicio):
    texto = "Buscamos una persona con experiencia en Python para trabajar en nuestro equipo de datos."
    servicio, redactor = abrir_servicio([carta_ok(), resumen_ok()], texto=texto)
    ident = generado(servicio)
    vista = servicio.ver(ident)
    assert vista["carta"]["idioma"] == "es" and vista["carta_alternativa"] is None
    assert not [a for a in vista["oferta"]["avisos"] if a["codigo"].startswith("idioma")]
    assert redactor.llamadas == 2


def test_cp155_idioma_indeterminado_redacta_carta_es_y_alternativa_en(abrir_servicio):
    servicio, redactor = abrir_servicio([carta_ok(), carta_en(), resumen_ok()], indeterminada=True)
    ident = generado(servicio)
    vista = servicio.ver(ident)
    assert vista["estado"] == "en_revision"
    assert vista["carta"]["idioma"] == "es" and vista["carta"]["estado"] == "lista"
    assert vista["carta_alternativa"]["idioma"] == "en" and vista["carta_alternativa"]["tipo"] == "carta_alternativa"
    assert vista["carta_alternativa"]["estado"] == "lista" and vista["carta_alternativa"]["texto"]
    assert "idioma_indeterminado" in [a["codigo"] for a in vista["oferta"]["avisos"]]
    assert redactor.llamadas == 3
    assert "English" in redactor.peticiones[1][1] and "español" in redactor.peticiones[0][1]
    assert vista["tiempos"]["carta"] > 0  # suma de las dos cartas


def test_cp156_texto_largo_en_otro_idioma_una_sola_carta_en_ingles(abrir_servicio):
    frances = (
        "Nous recherchons un développeur pour rejoindre notre équipe à Lyon. Vous travaillerez avec les "
        "équipes de la direction et vous participerez à la conception des services de la société. Le poste est "
        "ouvert à tous les profils, avec une expérience de deux ans dans le domaine, et nous offrons un contrat "
        "à durée indéterminée dans une ambiance conviviale."
    )
    servicio, redactor = abrir_servicio([carta_en(), resumen_ok()], texto=frances)
    vista = servicio.ver(generado(servicio))
    assert vista["carta"]["idioma"] == "en" and vista["carta_alternativa"] is None
    codigos = [a["codigo"] for a in vista["oferta"]["avisos"]]
    assert "idioma_no_soportado" in codigos and "idioma_indeterminado" not in codigos
    assert redactor.llamadas == 2


def test_cp158_guardian_de_cada_carta_con_su_idioma(abrir_servicio):
    # La alternativa llega en español: G8 `idioma_distinto` avisa solo en ella (se pidió «en»).
    servicio, _ = abrir_servicio([carta_ok(), carta_ok(), resumen_ok()], indeterminada=True)
    vista = servicio.ver(generado(servicio))
    assert "idioma_distinto" in [a["codigo"] for a in vista["avisos"]["carta_alternativa"]]
    assert "idioma_distinto" not in [a["codigo"] for a in vista["avisos"]["carta"]]


def test_cp158_la_principal_en_ingles_avisa_en_la_principal(abrir_servicio):
    servicio, _ = abrir_servicio([carta_en(), carta_en(), resumen_ok()], indeterminada=True)
    vista = servicio.ver(generado(servicio))
    assert "idioma_distinto" in [a["codigo"] for a in vista["avisos"]["carta"]]
    assert "idioma_distinto" not in [a["codigo"] for a in vista["avisos"]["carta_alternativa"]]


def test_cp158_editar_y_pedir_cambios_de_la_alternativa(abrir_servicio):
    servicio, redactor = abrir_servicio([carta_ok(), carta_en(), resumen_ok(), carta_en()], indeterminada=True)
    ident = generado(servicio)
    vista = servicio.decidir(
        ident, Decision(accion="editar", destino="carta_alternativa", texto="Dear team, I would like to join you.")
    )
    alternativa = vista["carta_alternativa"]
    assert alternativa["versiones"][-1]["origen"] == "usuario" and alternativa["texto"].startswith("Dear team")
    assert [v["origen"] for v in vista["carta"]["versiones"]] == ["redactor"]  # la principal no se toca

    servicio.decidir(ident, Decision(accion="cambios", destino="carta_alternativa", comentario="más corta"))
    servicio.trabajar_cola()
    vista = servicio.ver(ident)
    assert vista["estado"] == "en_revision"
    assert len(vista["carta_alternativa"]["versiones"]) == 3
    assert vista["carta_alternativa"]["versiones"][-1]["comentario"] == "más corta"
    assert len(vista["carta"]["versiones"]) == 1
    assert redactor.llamadas == 4


def test_cp158_sin_alternativa_no_se_puede_editar_ni_pedir_cambios_de_ella(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = generado(servicio)
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion="editar", destino="carta_alternativa", texto="x"))
    assert error.value.codigo_http == 422
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion="descartar", destino="carta_alternativa"))
    assert error.value.codigo_http == 422


# --- CP-159: aprobar y descartar con dos cartas ------------------------------------------------------------


def archivos(servicio, ident) -> list[str]:
    return sorted(servicio.ver(ident)["exportados"])


def test_cp159_aprobar_con_las_dos_cartas_exporta_las_dos(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), carta_en(), resumen_ok()], indeterminada=True)
    ident = generado(servicio)
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    nombres = archivos(servicio, ident)
    assert len(nombres) == 6
    assert sum(n.startswith("carta_alternativa_") for n in nombres) == 2
    assert sum(n.startswith("carta_alfa") for n in nombres) == 2 and sum(n.startswith("cv_") for n in nombres) == 2
    for n in nombres:
        assert (servicio.salida / n).exists()


def test_cp159_descartada_la_alternativa_solo_sale_la_principal(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), carta_en(), resumen_ok()], indeterminada=True)
    ident = generado(servicio)
    vista = servicio.decidir(ident, Decision(accion="descartar", destino="carta_alternativa"))
    assert vista["estado"] == "en_revision" and vista["carta_alternativa"]["descartada"] is True
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    nombres = archivos(servicio, ident)
    assert len(nombres) == 4 and not any(n.startswith("carta_alternativa_") for n in nombres)


def test_cp159_descartada_la_principal_solo_sale_la_alternativa(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), carta_en(), resumen_ok()], indeterminada=True)
    ident = generado(servicio)
    servicio.decidir(ident, Decision(accion="descartar", destino="carta"))
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    nombres = archivos(servicio, ident)
    assert len(nombres) == 4
    assert sum(n.startswith("carta_alternativa_") for n in nombres) == 2
    assert not any(n.startswith("carta_alfa") for n in nombres)
    assert sum(n.startswith("cv_") for n in nombres) == 2  # el CV sale una vez


def test_cp159_no_se_pueden_descartar_las_dos_y_se_puede_recuperar_una(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), carta_en(), resumen_ok()], indeterminada=True)
    ident = generado(servicio)
    servicio.decidir(ident, Decision(accion="descartar", destino="carta"))
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion="descartar", destino="carta_alternativa"))
    assert error.value.codigo_http == 409 and "oferta" in error.value.mensaje
    vista = servicio.decidir(ident, Decision(accion="reabrir", destino="carta"))
    assert vista["carta"]["descartada"] is False and vista["estado"] == "en_revision"
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    assert len(archivos(servicio, ident)) == 6


def test_cp159_aprobar_con_la_alternativa_fallida_exige_descartarla(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), ErrorOllama("sin respuesta"), resumen_ok()], indeterminada=True)
    ident = generado(servicio)
    vista = servicio.ver(ident)
    assert vista["carta"]["estado"] == "lista" and vista["carta_alternativa"]["estado"] == "fallida"
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    assert error.value.codigo_http == 409 and "fallida" in error.value.mensaje
    servicio.decidir(ident, Decision(accion="descartar", destino="carta_alternativa"))
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    assert len(archivos(servicio, ident)) == 4


# --- CP-160 y CP-161: confirmar al aprobar si la versión vigente tiene avisos ---------------------------------------


def texto_limpio() -> str:
    """Texto editado que nombra la empresa y el puesto, sin tecnologías ni cifras: el guardián no avisa."""
    return "Alfa Datos SL me interesa para el puesto de Desarrollador backend. " + " ".join(["bien"] * 170)


def test_cp161_editar_sin_avisos_y_aprobar_directamente(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = generado(servicio)
    vista = servicio.decidir(ident, Decision(accion="editar", destino="carta", texto=texto_limpio()))
    assert vista["avisos"]["carta"] == []
    assert vista["avisos"]["resumen"] == [] and vista["requiere_confirmar"] is False
    vista = servicio.decidir(ident, Decision(accion="aprobar"))
    assert vista["estado"] == "aprobada"


def test_cp160_editar_con_avisos_y_aprobar_sin_confirmar_da_409(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = generado(servicio)
    vista = servicio.decidir(
        ident, Decision(accion="editar", destino="carta", texto="Tengo 5 años de experiencia con Go y lo uso.")
    )
    assert vista["avisos"]["carta"] and vista["requiere_confirmar"] is True
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion="aprobar"))
    assert error.value.codigo_http == 409 and "confirm" in error.value.mensaje
    assert servicio.ver(ident)["estado"] == "en_revision" and servicio.ver(ident)["exportados"] == []
    assert servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))["estado"] == "aprobada"


def test_cp160_avisos_del_resumen_o_de_la_alternativa_tambien_exigen_confirmar(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), carta_en(), resumen_ok()], indeterminada=True)
    ident = generado(servicio)
    servicio.decidir(ident, Decision(accion="editar", destino="carta", texto=texto_limpio()))
    servicio.decidir(
        ident, Decision(accion="editar", destino="carta_alternativa", texto="I know Go and I use it every day.")
    )
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion="aprobar"))
    assert error.value.codigo_http == 409 and "carta alternativa" in error.value.mensaje
    # Descartando la alternativa con avisos, ya no hacen falta.
    servicio.decidir(ident, Decision(accion="descartar", destino="carta_alternativa"))
    assert servicio.decidir(ident, Decision(accion="aprobar"))["estado"] == "aprobada"


def test_cp160_resumen_editado_con_avisos_exige_confirmar(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = generado(servicio)
    servicio.decidir(ident, Decision(accion="editar", destino="carta", texto=texto_limpio()))
    servicio.decidir(ident, Decision(accion="editar", destino="resumen", texto="Experta en Rust y Kubernetes."))
    assert servicio.ver(ident)["avisos"]["resumen"]
    with pytest.raises(ErrorServicio) as error:
        servicio.decidir(ident, Decision(accion="aprobar"))
    assert error.value.codigo_http == 409 and "resumen" in error.value.mensaje


# --- CP-163: tiempos --------------------------------------------------------------------------------------


def test_cp163_aprobar_guarda_los_segundos_de_exportacion_y_ver_los_muestra(abrir_servicio):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = generado(servicio)
    antes = servicio.ver(ident)["tiempos"]
    assert set(antes) == {"carta", "resumen", "exportacion", "total"}
    assert antes["exportacion"] is None and antes["total"] == pytest.approx(antes["carta"] + antes["resumen"])

    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    despues = servicio.ver(ident)["tiempos"]
    assert isinstance(despues["exportacion"], float) and despues["exportacion"] >= 0
    assert despues["total"] == pytest.approx(despues["carta"] + despues["resumen"] + despues["exportacion"])
    assert servicio._valores(ident)["segundos_exportacion"] == despues["exportacion"]


def test_cp163_el_nodo_exportar_mide_con_perf_counter(abrir_servicio, monkeypatch):
    from types import SimpleNamespace

    from evaluador.fase2 import grafo

    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = generado(servicio)
    reloj = iter([100.0, 102.5])  # inicio y fin de la exportación
    monkeypatch.setattr(grafo, "time", SimpleNamespace(perf_counter=lambda: next(reloj)))
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    assert servicio._valores(ident)["segundos_exportacion"] == pytest.approx(2.5)


def test_cp163_cli_generar_muestra_los_tiempos_por_oferta(tmp_path, capsys):
    resultados = tmp_path / "ev.json"
    escribir_resultados(resultados)
    ctx = contexto(LLMFalso([carta_ok(), resumen_ok()]))
    codigo = main(
        ["generar", "--resultados", str(resultados), "--perfil", str(PERFIL), "--salida", str(tmp_path / "salida")],
        contexto=ctx,
    )
    salida = capsys.readouterr().out
    assert codigo == 0
    linea = next(linea for linea in salida.splitlines() if linea.startswith("[1/1]"))
    for parte in ("carta", "resumen", "exportación", "total"):
        assert parte in linea
    assert " s" in linea


def test_cp163_el_informe_de_evaluar_fase2_lleva_los_tiempos_por_oferta(abrir_servicio, tmp_path):
    servicio, _ = abrir_servicio([carta_ok(), resumen_ok()])
    ident = generado(servicio)
    servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
    salida = servicio.salida
    servicio.cerrar()

    resultados = cargar_resultados(salida)
    assert resultados[0].segundos_exportacion is not None
    informe = calcular_informe(resultados, juicios_de(), ahora=AHORA)
    d = informe.detalle[0]
    assert d.segundos_exportacion == resultados[0].segundos_exportacion
    assert d.segundos_total == pytest.approx(d.segundos_carta + d.segundos_resumen + d.segundos_exportacion)
    assert informe.metricas.segundos_exportacion == d.segundos_exportacion
    assert '"segundos_total"' in informe.model_dump_json()
    md = formatear_markdown_fase2(informe)
    assert "Tiempos por oferta" in md and "| Oferta | Carta | Resumen | Exportación | Total |" in md


# --- CP-164 y CP-165: Ollama antes de encolar -----------------------------------------------------------------


class LLMCaido(LLMFalso):
    def comprobar(self) -> None:
        raise ErrorOllama("Ollama no responde en http://localhost:11434.")


def test_cp164_servicio_generar_con_ollama_apagado_da_503_y_no_encola(abrir_servicio):
    servicio, _ = abrir_servicio([], redactor=LLMCaido([]))
    with pytest.raises(ErrorServicio) as error:
        servicio.generar()
    assert error.value.codigo_http == 503
    assert "Ollama no responde: arráncalo y vuelve a pulsar Generar" in error.value.mensaje
    assert servicio.almacen.pendientes() == [] and servicio.almacen.listar() == []


def test_cp164_api_generar_con_ollama_apagado_503_y_cola_vacia(tmp_path):
    from evaluador.api import crear_app
    from fastapi.testclient import TestClient

    resultados = tmp_path / "evaluacion.json"
    escribir_resultados(resultados)
    ctx = contexto(LLMCaido([]))
    servicio = abrir(tmp_path / "salida", perfil=PERFIL, resultados=resultados, config=ctx.config, contexto=ctx)
    try:
        cliente = TestClient(crear_app(servicio, dist=tmp_path / "no_hay_dist", trabajador=False))
        respuesta = cliente.post("/api/generar", json={})
        assert respuesta.status_code == 503
        assert "Ollama no responde: arráncalo y vuelve a pulsar Generar" in respuesta.json()["detalle"]
        assert cliente.get("/api/cola").json()["generando"] is None
        assert cliente.get("/api/cola").json()["pendientes"] == []
        assert cliente.get("/api/ofertas").json()[0]["estado"] is None
    finally:
        servicio.cerrar()


def test_cp165_cli_generar_con_ollama_apagado_falla_antes_de_encolar(tmp_path, capsys):
    resultados = tmp_path / "ev.json"
    escribir_resultados(resultados)
    salida = tmp_path / "salida"
    codigo = main(
        ["generar", "--resultados", str(resultados), "--perfil", str(PERFIL), "--salida", str(salida)],
        contexto=contexto(LLMCaido([])),
    )
    err = capsys.readouterr().err
    assert codigo != 0
    assert "Ollama no responde: arráncalo y vuelve a pulsar Generar" in err and "Traceback" not in err
    ctx = contexto(LLMFalso([]))
    servicio = abrir(salida, perfil=PERFIL, resultados=resultados, config=ctx.config, contexto=ctx)
    try:
        assert servicio.almacen.pendientes() == [] and servicio.almacen.listar() == []
    finally:
        servicio.cerrar()
