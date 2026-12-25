"""Tests de «Mis proyectos» (T46; RF-111 a RF-115, CP-269 a CP-274). Todo ficticio."""

import pytest
import yaml
from evaluador.api import crear_app
from evaluador.fase2 import exportar as modulo_exportar
from evaluador.fase2 import proyectos
from evaluador.fase2.servicio import abrir
from evaluador.llm import LLMFalso
from evaluador.perfil import cargar_perfil
from falsos import PERFIL, carta_ok, contexto, escribir_resultados, pdf_falso, resumen_ok
from fastapi.testclient import TestClient

PROYECTOS = """
# Comentario antes de la sección
proyectos:
  # comentario del primero
  - id: proy-uno
    nombre: Uno  # comentario en línea
    alias: [primero]
    evidencia: Repositorio ficticio uno
    descripcion: >
      Descripción en bloque
      del primer proyecto.
    tecnologias: [python]
    anio: 2024
    mes: 3
    en: {"nombre": "One"}
    cv:
      es:
        - Punto uno.
        - Punto dos.
      # comentario dentro de cv
      en: One point.

  # comentario del segundo
  - id: proy-dos
    nombre: Dos
    evidencia: Repositorio ficticio dos
    descripcion: Segundo proyecto.
    tecnologias: [sql]
    anio: 2023
# comentario final
"""

NUEVO = {
    "nombre": "Huerto: el \"tercero\"",
    "nombre_en": "Orchard",
    "anio": 2025,
    "mes": 11,
    "url": "https://github.example/huerto",
    "descripcion": "Proyecto ficticio número tres.",
    "cv_es": ["Primer punto: ñandú.", "Segundo punto # no es comentario."],
    "cv_en": ["First point."],
    "carta_es": "Párrafo de la carta.",
    "carta_en": "",
    "tecnologias": ["python", "sql"],
    "destacado": True,
}


@pytest.fixture(autouse=True)
def _pdf_falso(monkeypatch):
    monkeypatch.setattr(modulo_exportar, "a_pdf", pdf_falso)


@pytest.fixture
def montar(tmp_path):
    cerrar = []

    def _montar(nl="\n", respuestas=()):
        perfil = tmp_path / "perfil.yaml"
        texto = PERFIL.read_text(encoding="utf-8") + PROYECTOS
        perfil.write_bytes(texto.replace("\n", nl).encode("utf-8"))
        resultados = escribir_resultados(tmp_path / "evaluacion.json")
        ctx = contexto(LLMFalso(list(respuestas)))
        servicio = abrir(
            tmp_path / "salida", perfil=perfil, resultados=resultados, config=ctx.config, contexto=ctx
        )
        cliente = TestClient(crear_app(servicio, dist=tmp_path / "no_hay", trabajador=False))
        cerrar.append((cliente, servicio))
        return cliente, servicio, perfil

    yield _montar
    for cliente, servicio in cerrar:
        cliente.close()
        servicio.cerrar()


def formulario(cliente, ident, **cambios):
    """El formulario de un proyecto tal como lo devuelve la API, con cambios."""
    proyecto = next(p for p in cliente.get("/api/proyectos").json()["proyectos"] if p["id"] == ident)
    return {k: v for k, v in proyecto.items() if k != "id"} | cambios


@pytest.mark.parametrize("nl", ["\n", "\r\n"])
def test_cp269_anadir_proyecto_sin_tocar_el_resto(montar, nl):
    cliente, servicio, perfil = montar(nl)
    antes = perfil.read_bytes()
    respuesta = cliente.post("/api/proyectos", json=NUEVO)
    assert respuesta.status_code == 200, respuesta.text
    nuevo = respuesta.json()["proyectos"][-1]
    assert nuevo == NUEVO | {"id": nuevo["id"]}
    despues = perfil.read_bytes()
    corte = antes.index(b"# comentario final")
    assert despues.startswith(antes[:corte]) and despues.endswith(antes[corte:])
    assert (b"\r\n" in despues) == (nl == "\r\n")
    assert despues.count(b"\n") == despues.count(nl.encode())
    guardado = cargar_perfil(perfil).proyectos[-1]
    assert guardado.evidencia.startswith("Declarada por el usuario en la web")
    # RF-115: la sesión usa el perfil nuevo.
    assert servicio.perfil.proyectos[-1].nombre == NUEVO["nombre"]


def test_cp269_anadir_el_primer_proyecto_de_un_perfil_sin_seccion(montar):
    cliente, _, perfil = montar()
    perfil.write_text(PERFIL.read_text(encoding="utf-8"), encoding="utf-8")
    cliente.post("/api/proyectos/recargar")
    assert cliente.post("/api/proyectos", json=NUEVO).status_code == 200
    assert [p.nombre for p in cargar_perfil(perfil).proyectos] == [NUEVO["nombre"]]


@pytest.mark.parametrize("nl", ["\n", "\r\n"])
def test_cp270_editar_solo_cambia_ese_campo_y_deja_copia(montar, nl):
    cliente, _, perfil = montar(nl)
    antes = perfil.read_bytes()
    # Guardar sin cambios no toca nada.
    assert cliente.put("/api/proyectos/proy-uno", json=formulario(cliente, "proy-uno")).status_code == 200
    assert perfil.read_bytes() == antes

    cuerpo = formulario(cliente, "proy-uno", nombre="Uno nuevo", mes=None, cv_es=["Otro punto."])
    respuesta = cliente.put("/api/proyectos/proy-uno", json=cuerpo)
    assert respuesta.status_code == 200, respuesta.text
    texto = perfil.read_bytes().decode("utf-8")
    original = antes.decode("utf-8")
    assert "nombre: Uno nuevo  # comentario en línea" in texto
    assert "# comentario dentro de cv" in texto and "alias: [primero]" in texto
    assert "mes: 3" not in texto
    assert original[original.index("    descripcion: >") : original.index("    anio: 2024")] in texto
    marca = "  # comentario del segundo"
    assert texto[texto.index(marca) :] == original[original.index(marca) :]
    assert texto[: texto.index("  - id: proy-uno")] == original[: original.index("  - id: proy-uno")]
    assert perfil.with_name("perfil.anterior.yaml").read_bytes() == antes
    proyecto = cargar_perfil(perfil).proyectos[0]
    assert proyecto.mes is None and proyecto.cv.es == "Otro punto." and proyecto.cv.en == "One point."


@pytest.mark.parametrize("ident", ["proy-uno", "proy-dos"])
def test_cp270_borrar_solo_quita_ese_bloque(montar, ident):
    cliente, servicio, perfil = montar("\r\n")
    antes = perfil.read_bytes()
    respuesta = cliente.delete(f"/api/proyectos/{ident}")
    assert respuesta.status_code == 200, respuesta.text
    otro = {"proy-uno": "proy-dos", "proy-dos": "proy-uno"}[ident]
    assert [p.id for p in servicio.perfil.proyectos] == [otro]
    texto = perfil.read_text(encoding="utf-8")
    for comentario in ("antes de la sección", "del primero", "del segundo", "final"):
        assert comentario in texto
    assert perfil.with_name("perfil.anterior.yaml").read_bytes() == antes
    # Borrar el último que queda deja `proyectos: []`.
    assert cliente.delete(f"/api/proyectos/{otro}").status_code == 200
    assert yaml.safe_load(perfil.read_text(encoding="utf-8"))["proyectos"] == []
    assert cliente.post("/api/proyectos", json=NUEVO).status_code == 200
    assert len(cargar_perfil(perfil).proyectos) == 1


@pytest.mark.parametrize(
    "cambios, campo",
    [({"nombre": "  "}, "nombre"), ({"mes": 13}, "mes"), ({"tecnologias": ["cobol"]}, "tecnologias")],
)
def test_cp271_datos_invalidos_no_escriben(montar, cambios, campo):
    cliente, _, perfil = montar()
    antes = perfil.read_bytes()
    respuesta = cliente.post("/api/proyectos", json=NUEVO | cambios)
    assert respuesta.status_code == 422 and campo in respuesta.json()["detalle"]
    assert perfil.read_bytes() == antes
    assert sorted(p.name for p in perfil.parent.glob("*.yaml*")) == ["perfil.yaml"]


def test_cp272_cambio_en_disco_pide_recargar(montar):
    cliente, _, perfil = montar()
    perfil.write_bytes(perfil.read_bytes() + b"# tocado a mano\n")
    antes = perfil.read_bytes()
    respuesta = cliente.post("/api/proyectos", json=NUEVO)
    assert respuesta.status_code == 409 and "recarga" in respuesta.json()["detalle"].lower()
    assert perfil.read_bytes() == antes
    assert cliente.post("/api/proyectos/recargar").status_code == 200
    assert cliente.post("/api/proyectos", json=NUEVO).status_code == 200


def test_cp273_no_se_borra_un_proyecto_de_un_documento_pendiente(montar):
    cliente, servicio, perfil = montar(respuestas=[carta_ok(), resumen_ok()])
    servicio.generar()
    servicio.trabajar_cola()
    ident = cliente.get("/api/ofertas").json()[0]["identificador"]
    citados = cliente.get(f"/api/ofertas/{ident}").json()["cv"]["proyectos"]
    assert citados
    antes = perfil.read_bytes()
    respuesta = cliente.delete(f"/api/proyectos/{citados[0]}")
    assert respuesta.status_code == 409 and "pendiente" in respuesta.json()["detalle"]
    assert perfil.read_bytes() == antes
    # Resuelto el documento ya se puede borrar, y la oferta se sigue viendo y editando.
    decidir = f"/api/ofertas/{ident}/decision"
    antiguo = cliente.get(f"/api/ofertas/{ident}").json()["cv"]
    assert cliente.post(decidir, json={"accion": "descartar"}).status_code == 200
    assert cliente.delete(f"/api/proyectos/{citados[0]}").status_code == 200
    detalle = cliente.get(f"/api/ofertas/{ident}").json()
    quedan = [i for i in citados if i != citados[0]]
    seccion = next((s for s in detalle["textos_cv"] if s["clave"] == "proyectos"), {"ids": [], "lineas": []})
    assert detalle["cv"]["proyectos"] == quedan == seccion["ids"]
    assert citados[0] not in str(detalle["textos_cv"])
    assert cliente.post(decidir, json={"accion": "reabrir"}).status_code == 200
    # Vale tanto el CV que devuelve `ver` como uno anterior al borrado.
    for cv in (antiguo, detalle["cv"]):
        respuesta = cliente.post(decidir, json={"accion": "editar", "cv": cv})
        assert respuesta.status_code == 200, respuesta.text
        assert respuesta.json()["cv"]["proyectos"] == quedan
    # Un id que nunca estuvo se sigue rechazando.
    malo = detalle["cv"] | {"proyectos": ["inventado"]}
    assert cliente.post(decidir, json={"accion": "editar", "cv": malo}).status_code == 422


@pytest.mark.parametrize("vacio", ["mes:", "mes: null", 'url: ""', "url:", "cv: {es: null}", "carta:"])
def test_cp270_guardar_sin_cambios_conserva_las_claves_vacias(montar, vacio):
    cliente, _, perfil = montar()
    linea = "    anio: 2023\n"
    texto = perfil.read_text(encoding="utf-8").replace(linea, f"{linea}    {vacio}  # pendiente\n")
    perfil.write_text(texto, encoding="utf-8")
    cliente.post("/api/proyectos/recargar")
    antes = perfil.read_bytes()
    assert cliente.put("/api/proyectos/proy-dos", json=formulario(cliente, "proy-dos")).status_code == 200
    assert perfil.read_bytes() == antes


def test_cp270_textos_de_varias_lineas_no_se_parten(montar):
    cliente, _, perfil = montar()
    bloque = "        - |\n          Punto\n          uno.\n"
    texto = perfil.read_text(encoding="utf-8").replace("        - Punto uno.\n", bloque)
    perfil.write_text(texto, encoding="utf-8")
    cliente.post("/api/proyectos/recargar")
    antes = perfil.read_bytes()
    cuerpo = formulario(cliente, "proy-uno")
    assert cuerpo["cv_es"] == ["Punto uno.", "Punto dos."]
    assert cliente.put("/api/proyectos/proy-uno", json=cuerpo).status_code == 200
    assert perfil.read_bytes() == antes


@pytest.mark.parametrize("funcion", ["replace", "mkstemp"])
def test_cp271_fallo_de_disco_da_un_mensaje_claro(montar, monkeypatch, funcion):
    cliente, _, perfil = montar()
    antes = perfil.read_bytes()

    def fallar(*_, **__):
        raise PermissionError(13, "Acceso denegado")

    modulo = proyectos.os if funcion == "replace" else proyectos.tempfile
    monkeypatch.setattr(modulo, funcion, fallar)
    respuesta = cliente.post("/api/proyectos", json=NUEVO)
    monkeypatch.undo()
    assert respuesta.status_code == 409 and "No se pudo escribir" in respuesta.json()["detalle"]
    assert perfil.read_bytes() == antes


def test_cp274_tecnologia_nueva_con_evidencia_y_marcada(montar):
    cliente, _, perfil = montar()
    cuerpo = formulario(cliente, "proy-dos") | {
        "tecnologias_nuevas": [{"nombre": "Rust Ficticio", "nivel": "basico", "area": "programacion"}]
    }
    respuesta = cliente.put("/api/proyectos/proy-dos", json=cuerpo)
    assert respuesta.status_code == 200, respuesta.text
    datos = cargar_perfil(perfil)
    nueva = datos.tecnologias[-1]
    assert (nueva.id, nueva.nivel, nueva.area) == ("rust-ficticio", "basico", "programacion")
    assert nueva.evidencia.startswith("Declarada por el usuario en la web (")
    assert datos.proyectos[1].tecnologias == ["sql", "rust-ficticio"]
    assert {"id": "rust-ficticio", "nombre": "Rust Ficticio"} in respuesta.json()["tecnologias"]
    # Repetir el nombre de una que ya está se rechaza.
    antes = perfil.read_bytes()
    respuesta = cliente.put("/api/proyectos/proy-dos", json=cuerpo)
    assert respuesta.status_code == 422 and "Rust Ficticio" in respuesta.json()["detalle"]
    assert perfil.read_bytes() == antes
