"""Tests de T17: entrada de la fase 2 (RF-32 a RF-37; CP-70 y CP-72 a CP-82)."""

from pathlib import Path

import pytest
from construir import ejecucion, ejecucion_cp70, evaluada, perfil_basico, req
from evaluador.fase2.entrada import ErrorEntrada, cargar_ejecucion, identificador, preparar
from evaluador.fase2.modelos import OfertaFase2, Preparacion
from evaluador.modelos import Aviso, OfertaSeparada, Perfil

DATOS = Path(__file__).parent / "datos"


def codigos(avisos: list[Aviso]) -> list[str]:
    return [a.codigo for a in avisos]


def test_cp70_verdes_antes_que_ambar_y_sin_rojas_ni_grises():
    ej = cargar_ejecucion(DATOS / "ejecucion_cp70.json")
    prep = preparar(ej, perfil_basico(), "perfil_a.yaml")
    assert isinstance(prep, Preparacion)
    assert all(isinstance(o, OfertaFase2) for o in prep.ofertas)
    # Verdes por puntuación descendente y después la ámbar.
    assert [o.numero for o in prep.ofertas] == [5, 3, 2]
    assert [o.color for o in prep.ofertas] == ["verde", "verde", "ambar"]
    assert (prep.total, prep.verdes, prep.ambar) == (5, 2, 1)


def test_cp70_la_oferta_lleva_los_datos_de_rf37():
    ej = cargar_ejecucion(DATOS / "ejecucion_cp70.json")
    prep = preparar(ej, perfil_basico(), "perfil_a.yaml", origen="ejecucion_cp70.json")
    o = prep.ofertas[0]
    assert (o.empresa, o.url) == ("Verde Alta SA", "https://verde-alta.example/5")
    assert (o.puesto, o.puntuacion) == ("Desarrollador", 95)
    assert "Verde Alta SA" in o.texto
    assert o.requisitos[0].requisito.cita == "Python"
    assert o.origen == "ejecucion_cp70.json"
    assert o.modo_comparacion == "codigo"
    assert len(o.identificador) == 12


def test_cp71_sin_verdes_ni_ambar_la_lista_queda_vacia():
    ej = ejecucion([evaluada(1, "Roja SL", "rojo", 10), evaluada(2, "Gris SL", "gris", None, requisitos=[])])
    prep = preparar(ej, perfil_basico(), "perfil_a.yaml")
    assert prep.ofertas == []
    assert (prep.total, prep.verdes, prep.ambar) == (2, 0, 0)


def test_cp72_archivo_inexistente(tmp_path):
    with pytest.raises(ErrorEntrada, match="no existe"):
        cargar_ejecucion(tmp_path / "no_existe.json")


def test_cp72_no_es_json(tmp_path):
    ruta = tmp_path / "roto.json"
    ruta.write_text("esto no es json", encoding="utf-8")
    with pytest.raises(ErrorEntrada, match="roto.json"):
        cargar_ejecucion(ruta)


def test_cp72_no_es_utf8(tmp_path):
    ruta = tmp_path / "latin.json"
    ruta.write_bytes('{"fecha": "á"}'.encode("latin-1"))
    with pytest.raises(ErrorEntrada, match="UTF-8"):
        cargar_ejecucion(ruta)


def test_cp72_json_que_no_valida_contra_ejecucion():
    with pytest.raises(ErrorEntrada, match="Ejecucion|resultados de"):
        cargar_ejecucion(DATOS / "no_valida.json")


def test_cp73_perfil_distinto_avisa_y_continua():
    ej = ejecucion([evaluada(1, "Verde SA", "verde", 90)], perfil="perfil_a.yaml")
    prep = preparar(ej, perfil_basico(), "perfil_b.yaml")
    assert "perfil_distinto" in codigos(prep.avisos_generales)
    assert len(prep.ofertas) == 1


def test_cp73_mismo_perfil_no_avisa_aunque_haya_ruta():
    ej = ejecucion([evaluada(1, "Verde SA", "verde", 90)], perfil="perfil_a.yaml")
    prep = preparar(ej, perfil_basico(), str(Path("carpeta") / "perfil_a.yaml"))
    assert "perfil_distinto" not in codigos(prep.avisos_generales)


def test_cp74_id_inexistente_se_quita_con_aviso():
    oferta = evaluada(1, "Verde SA", "verde", 90, requisitos=[req("Python", "cumple", ["python", "kotlin"])])
    prep = preparar(ejecucion([oferta]), perfil_basico(), "perfil_a.yaml")
    r = prep.ofertas[0].requisitos[0]
    assert (r.estado, r.ids) == ("cumple", ["python"])
    assert codigos(prep.ofertas[0].avisos) == ["id_inexistente"]
    assert "kotlin" in prep.ofertas[0].avisos[0].mensaje


def test_cp75_sin_ningun_id_pasa_a_hueco_con_aviso():
    oferta = evaluada(1, "Verde SA", "verde", 90, requisitos=[req("Rust", "cumple", ["rust"]), req("Python")])
    prep = preparar(ejecucion([oferta]), perfil_basico(), "perfil_a.yaml")
    r = prep.ofertas[0].requisitos[0]
    assert (r.estado, r.ids) == ("hueco", [])
    assert prep.ofertas[0].requisitos[1].estado == "cumple"
    assert codigos(prep.ofertas[0].avisos) == ["id_inexistente", "sin_respaldo"]


def test_cp75_parcial_sin_id_tambien_pasa_a_hueco():
    oferta = evaluada(1, "Verde SA", "verde", 90, requisitos=[req("Rust", "parcial", ["rust"])])
    prep = preparar(ejecucion([oferta]), perfil_basico(), "perfil_a.yaml")
    assert prep.ofertas[0].requisitos[0].estado == "hueco"


def test_cp76_el_color_no_se_recalcula():
    oferta = evaluada(1, "Verde SA", "verde", 90, requisitos=[req("Rust", "cumple", ["rust"])])
    prep = preparar(ejecucion([oferta]), perfil_basico(), "perfil_a.yaml")
    assert (prep.ofertas[0].color, prep.ofertas[0].puntuacion) == ("verde", 90)
    assert "sin_respaldo" in codigos(prep.ofertas[0].avisos)


def test_avisos_previos_de_la_oferta_viajan_con_ella():
    oferta = evaluada(1, "Verde SA", "verde", 90, avisos=[Aviso(codigo="oferta_larga", mensaje="Oferta larga.")])
    prep = preparar(ejecucion([oferta]), perfil_basico(), "perfil_a.yaml")
    assert codigos(prep.ofertas[0].avisos) == ["oferta_larga"]


def test_perfil_sin_cambios_no_genera_avisos():
    prep = preparar(ejecucion_cp70(), perfil_basico(), "perfil_a.yaml")
    assert all(o.avisos == [] for o in prep.ofertas)
    assert prep.avisos_generales == []


def test_cp77_numeros_procesa_solo_esa():
    prep = preparar(ejecucion_cp70(), perfil_basico(), "perfil_a.yaml", numeros=[2])
    assert [o.numero for o in prep.ofertas] == [2]


@pytest.mark.parametrize("numero", [1, 4, 99])
def test_cp78_numero_rojo_gris_o_inexistente_es_error(numero):
    with pytest.raises(ErrorEntrada, match=str(numero)):
        preparar(ejecucion_cp70(), perfil_basico(), "perfil_a.yaml", numeros=[2, numero])


def test_cp79_misma_url_normalizada_se_procesa_la_primera():
    ofertas = [
        evaluada(1, "Verde SA", "verde", 90, url="https://Ejemplo.example/oferta/?utm_source=x"),
        evaluada(2, "Otra SA", "verde", 80, url="https://ejemplo.example/oferta"),
    ]
    prep = preparar(ejecucion(ofertas), perfil_basico(), "perfil_a.yaml")
    assert [o.numero for o in prep.ofertas] == [1]
    assert [(r.numero, r.de_numero) for r in prep.repetidas] == [(2, 1)]
    assert "oferta_repetida" in codigos(prep.avisos_generales)
    assert "1" in prep.avisos_generales[-1].mensaje


def test_cp80_sin_url_misma_empresa_y_texto():
    ofertas = [
        evaluada(1, "Verde SA", "verde", 90, texto="Se busca  Python."),
        evaluada(2, "verde sa", "ambar", 60, texto="se busca python."),
    ]
    prep = preparar(ejecucion(ofertas), perfil_basico(), "perfil_a.yaml")
    assert [o.numero for o in prep.ofertas] == [1]
    assert [(r.numero, r.de_numero) for r in prep.repetidas] == [(2, 1)]


def test_cp81_misma_oferta_en_dos_json_mismo_identificador():
    a = evaluada(1, "Verde SA", "verde", 90, url="https://verde.example/a?trk=1")
    b = evaluada(7, "Verde SA", "ambar", 50, url="https://verde.example/a")
    pa = preparar(ejecucion([a]), perfil_basico(), "perfil_a.yaml")
    pb = preparar(ejecucion([b]), perfil_basico(), "perfil_a.yaml")
    assert pa.ofertas[0].identificador == pb.ofertas[0].identificador


def test_cp81_identificador_sin_url_usa_empresa_y_texto():
    a = OfertaSeparada(numero=1, empresa="Café SA", url=None, texto="Texto  de   la oferta")
    b = OfertaSeparada(numero=9, empresa="cafe sa", url=None, texto="texto de la oferta")
    c = OfertaSeparada(numero=9, empresa="cafe sa", url=None, texto="otro texto")
    assert identificador(a) == identificador(b)
    assert identificador(a) != identificador(c)
    assert all(ch in "0123456789abcdef" for ch in identificador(a))


def test_cp82_ya_aprobada_se_salta():
    ej = ejecucion_cp70()
    ident = preparar(ej, perfil_basico(), "perfil_a.yaml").ofertas[0].identificador
    prep = preparar(ej, perfil_basico(), "perfil_a.yaml", aprobadas={ident})
    assert [o.numero for o in prep.ofertas] == [3, 2]
    assert prep.ya_aprobadas == [ident]


def test_cp82_sin_aprobadas_se_generan_todas_rehacer():
    # `--rehacer` equivale a pasar un conjunto vacío de aprobadas.
    prep = preparar(ejecucion_cp70(), perfil_basico(), "perfil_a.yaml", aprobadas=set())
    assert len(prep.ofertas) == 3
    assert prep.ya_aprobadas == []


def test_perfil_vacio_deja_todos_los_requisitos_en_hueco():
    prep = preparar(ejecucion_cp70(), Perfil(), "perfil_a.yaml")
    assert all(r.estado == "hueco" for o in prep.ofertas for r in o.requisitos)
