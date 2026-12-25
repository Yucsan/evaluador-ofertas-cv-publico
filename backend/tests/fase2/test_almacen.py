"""Tests del almacén SQLite, la cola, el bloqueo y `sesion.json` (T25, RF-62, RF-63; diseño §4.8)."""

import json
import subprocess
import sys

import pytest
from evaluador.fase2.almacen import (
    NOMBRE_BLOQUEO,
    NOMBRE_SESION,
    NOMBRE_SQLITE,
    Almacen,
    Bloqueo,
    ErrorBloqueo,
    FilaOferta,
    guardar_sesion,
    leer_sesion,
)


def fila(ident: str, estado: str = "en_cola", numero: int = 1) -> FilaOferta:
    return FilaOferta(
        identificador=ident,
        numero=numero,
        empresa="Empresa Ficticia",
        puesto="Desarrollador",
        color="verde",
        puntuacion=90,
        estado=estado,
    )


@pytest.fixture
def almacen(tmp_path):
    a = Almacen(tmp_path)
    yield a
    a.cerrar()


# --- Índice de ofertas ---------------------------------------------------------------------------


def test_el_almacen_usa_estado_fase2_sqlite_en_la_carpeta_de_salida(tmp_path, almacen):
    assert NOMBRE_SQLITE == "estado_fase2.sqlite"
    assert (tmp_path / NOMBRE_SQLITE).exists()


def test_indice_guarda_y_recupera_una_oferta(almacen):
    almacen.guardar_oferta(fila("aaa"))
    recuperada = almacen.obtener("aaa")
    assert recuperada.estado == "en_cola"
    assert recuperada.empresa == "Empresa Ficticia"
    assert recuperada.actualizado  # el almacén pone la fecha
    assert almacen.obtener("no-existe") is None


def test_indice_actualiza_el_estado_y_el_motivo(almacen):
    almacen.guardar_oferta(fila("aaa"))
    almacen.actualizar_estado("aaa", "error", "el perfil no carga")
    f = almacen.obtener("aaa")
    assert (f.estado, f.motivo) == ("error", "el perfil no carga")
    almacen.actualizar_estado("aaa", "en_revision")
    assert almacen.obtener("aaa").motivo is None


def test_guardar_dos_veces_la_misma_oferta_la_sustituye(almacen):
    almacen.guardar_oferta(fila("aaa", "en_cola"))
    almacen.guardar_oferta(fila("aaa", "generando"))
    assert [f.estado for f in almacen.listar()] == ["generando"]


def test_aprobadas_devuelve_solo_las_aprobadas(almacen):
    almacen.guardar_oferta(fila("aaa", "aprobada", 1))
    almacen.guardar_oferta(fila("bbb", "en_revision", 2))
    almacen.guardar_oferta(fila("ccc", "descartada", 3))
    assert almacen.aprobadas() == {"aaa"}


def test_el_indice_sobrevive_a_cerrar_y_abrir(tmp_path):
    a = Almacen(tmp_path)
    a.guardar_oferta(fila("aaa", "en_revision"))
    a.cerrar()
    b = Almacen(tmp_path)
    try:
        assert b.obtener("aaa").estado == "en_revision"
    finally:
        b.cerrar()


# --- Cola (RF-63, CP-133) ------------------------------------------------------------------------


def test_cola_atiende_por_orden_de_llegada(almacen):
    for ident in ("aaa", "bbb", "ccc"):
        almacen.encolar(ident, "generar", '{"x": 1}')
    orden = []
    while (item := almacen.siguiente()) is not None:
        orden.append(item.identificador)
        almacen.quitar(item.identificador)
    assert orden == ["aaa", "bbb", "ccc"]


def test_cp133_una_peticion_de_cambios_se_atiende_antes_que_las_ofertas_pendientes(almacen):
    for ident in ("aaa", "bbb", "ccc"):
        almacen.encolar(ident, "generar", "{}")
    almacen.encolar("zzz", "cambios", '{"accion": "cambios"}')
    primero = almacen.siguiente()
    assert (primero.identificador, primero.tipo, primero.prioridad) == ("zzz", "cambios", 0)
    assert primero.datos == '{"accion": "cambios"}'
    almacen.quitar("zzz")
    assert almacen.siguiente().identificador == "aaa"


def test_siguiente_no_saca_el_elemento_de_la_cola(almacen):
    almacen.encolar("aaa", "generar", "{}")
    assert almacen.siguiente().identificador == "aaa"
    assert almacen.siguiente().identificador == "aaa"  # sigue hasta que se quita (RF-62: un cierre no la pierde)
    almacen.quitar("aaa")
    assert almacen.siguiente() is None


def test_la_misma_oferta_no_se_encola_dos_veces(almacen):
    almacen.encolar("aaa", "generar", "{}")
    almacen.encolar("aaa", "generar", "{}")
    assert [i.identificador for i in almacen.pendientes()] == ["aaa"]


def test_la_cola_sobrevive_a_cerrar_y_abrir(tmp_path):
    a = Almacen(tmp_path)
    a.encolar("aaa", "generar", "{}")
    a.cerrar()
    b = Almacen(tmp_path)
    try:
        assert b.siguiente().identificador == "aaa"
    finally:
        b.cerrar()


# --- Bloqueo (RF-62, CP-131) ---------------------------------------------------------------------


def test_cp131_segundo_proceso_sobre_la_misma_carpeta_da_error_de_bloqueo(tmp_path):
    primero = Bloqueo(tmp_path)
    assert primero.adquirir() is None
    try:
        with pytest.raises(ErrorBloqueo, match="ya está trabajando"):
            Bloqueo(tmp_path).adquirir()
    finally:
        primero.liberar()


def test_el_bloqueo_guarda_el_pid_y_se_libera(tmp_path):
    import os

    b = Bloqueo(tmp_path)
    b.adquirir()
    assert (tmp_path / NOMBRE_BLOQUEO).read_text().strip() == str(os.getpid())
    b.liberar()
    assert not (tmp_path / NOMBRE_BLOQUEO).exists()
    c = Bloqueo(tmp_path)
    assert c.adquirir() is None  # se puede volver a adquirir
    c.liberar()


def _pid_muerto() -> int:
    proceso = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True)
    return int(proceso.stdout.strip())


def test_cp131_bloqueo_de_un_proceso_que_ya_no_existe_se_sustituye_con_aviso(tmp_path):
    (tmp_path / NOMBRE_BLOQUEO).write_text(str(_pid_muerto()))
    b = Bloqueo(tmp_path)
    aviso = b.adquirir()
    try:
        assert aviso is not None and aviso.codigo == "bloqueo_obsoleto"
    finally:
        b.liberar()


def test_un_archivo_de_bloqueo_ilegible_se_trata_como_obsoleto(tmp_path):
    (tmp_path / NOMBRE_BLOQUEO).write_text("esto no es un pid")
    b = Bloqueo(tmp_path)
    assert b.adquirir() is not None
    b.liberar()


# --- sesion.json ----------------------------------------------------------------------------------


def test_sesion_se_guarda_y_se_lee(tmp_path):
    guardar_sesion(tmp_path, "C:/resultados/eval.json", "C:/perfil/perfil.yaml")
    assert NOMBRE_SESION == "sesion.json"
    assert leer_sesion(tmp_path) == {"resultados": "C:/resultados/eval.json", "perfil": "C:/perfil/perfil.yaml"}
    assert json.loads((tmp_path / NOMBRE_SESION).read_text(encoding="utf-8"))["perfil"] == "C:/perfil/perfil.yaml"


def test_sesion_sin_archivo_o_estropeada_es_vacia(tmp_path):
    assert leer_sesion(tmp_path) == {"resultados": None, "perfil": None}
    (tmp_path / NOMBRE_SESION).write_text("{no es json", encoding="utf-8")
    assert leer_sesion(tmp_path) == {"resultados": None, "perfil": None}


def test_sesion_guardar_solo_una_ruta_conserva_la_otra(tmp_path):
    guardar_sesion(tmp_path, "a.json", "p.yaml")
    guardar_sesion(tmp_path, "b.json", None)
    assert leer_sesion(tmp_path) == {"resultados": "b.json", "perfil": "p.yaml"}
