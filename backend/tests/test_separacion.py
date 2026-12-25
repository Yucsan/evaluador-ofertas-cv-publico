"""Tests de T03: separación de ofertas (`evaluador.separacion`), bloque 1.

Un test por CP (CP-01 a CP-09, CP-11 a CP-14 y CP-16 a CP-19). Los archivos de
`datos/separacion/` son ficticios: empresas inventadas y dominios de ejemplo.
"""

from pathlib import Path

import pytest
from evaluador.modelos import Aviso, OfertaSeparada, Separacion
from evaluador.separacion import separar
from pydantic import ValidationError

DATOS = Path(__file__).parent / "datos" / "separacion"


def cargar(nombre: str) -> Separacion:
    """Lee un archivo de datos como lo hará la CLI (UTF-8 con BOM opcional) y lo separa."""
    return separar((DATOS / nombre).read_bytes().decode("utf-8-sig"))


def codigos(avisos: list[Aviso]) -> list[str]:
    return [a.codigo for a in avisos]


def test_cp01_dos_ofertas_con_url():
    sep = cargar("cp01_dos_ofertas_con_url.txt")
    assert len(sep.ofertas) == 2
    assert sep.descartadas == []
    assert sep.avisos_generales == []
    primera, segunda = sep.ofertas
    assert (primera.numero, primera.empresa, primera.url) == (1, "Acme", "https://empleo.example.com/ofertas/101")
    assert (segunda.numero, segunda.empresa, segunda.url) == (
        2,
        "Brumaria",
        "https://trabajo.example.org/brumaria/202",
    )
    assert all(o.avisos == [] for o in sep.ofertas)
    # RF-04: la línea URL no forma parte del texto y se quitan las líneas vacías de los extremos.
    assert primera.texto.startswith("Acme Soluciones busca")
    assert primera.texto.endswith("dos días por semana.")
    assert "URL:" not in primera.texto


def test_cp02_sin_url():
    sep = cargar("cp02_sin_url.txt")
    assert len(sep.ofertas) == 1
    oferta = sep.ofertas[0]
    assert oferta.url is None
    assert oferta.avisos == []
    assert sep.descartadas == []


def test_cp03_cabecera_con_espacios_y_minusculas():
    sep = cargar("cp03_cabecera_espacios.txt")
    assert len(sep.ofertas) == 1
    assert sep.ofertas[0].empresa == "Acme"
    assert sep.ofertas[0].avisos == []


def test_cp04_cabecera_sin_texto_se_descarta():
    sep = cargar("cp04_cabecera_sin_texto.txt")
    assert len(sep.descartadas) == 1
    descartada = sep.descartadas[0]
    assert (descartada.numero, descartada.empresa) == (1, "Brumaria")
    assert "vac" in descartada.motivo
    assert len(sep.ofertas) == 1
    assert (sep.ofertas[0].numero, sep.ofertas[0].empresa) == (2, "Acme")


def test_cp05_umbral_cortada():
    sep = cargar("cp05_umbral_cortada.txt")
    assert len(sep.ofertas) == 2
    corta, justa = sep.ofertas
    assert len(corta.texto) == 299
    assert len(justa.texto) == 300
    assert codigos(corta.avisos) == ["cortada"]
    assert justa.avisos == []


def test_cp06_empresa_con_tilde_y_texto_en_mayusculas():
    sep = cargar("cp06_empresa_tildes.txt")
    assert len(sep.ofertas) == 1
    assert sep.ofertas[0].empresa == "Acmé"
    assert sep.ofertas[0].avisos == []


def test_cp07_empresa_no_encontrada():
    sep = cargar("cp07_empresa_no_encontrada.txt")
    assert len(sep.ofertas) == 1
    assert codigos(sep.ofertas[0].avisos) == ["empresa_no_encontrada"]


def test_cp08_url_duplicada_se_descarta_la_segunda():
    sep = cargar("cp08_url_duplicada.txt")
    assert len(sep.ofertas) == 1
    assert sep.ofertas[0].numero == 1
    assert sep.ofertas[0].avisos == []
    assert len(sep.descartadas) == 1
    descartada = sep.descartadas[0]
    assert (descartada.numero, descartada.empresa) == (2, "Acme")
    assert "duplicada" in descartada.motivo


def test_cp09_texto_antes_de_la_primera_cabecera():
    sep = cargar("cp09_texto_antes_cabecera.txt")
    assert codigos(sep.avisos_generales) == ["texto_antes_cabecera"]
    assert "2 líneas" in sep.avisos_generales[0].mensaje
    assert [o.empresa for o in sep.ofertas] == ["Acme", "Brumaria"]
    assert all(o.avisos == [] for o in sep.ofertas)
    assert not sep.ofertas[0].texto.startswith("Ofertas copiadas")


def test_cp11_bom_y_saltos_crlf():
    crudo = (DATOS / "cp11_bom_crlf.txt").read_bytes()
    # El archivo de datos tiene de verdad BOM y saltos \r\n.
    assert crudo.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" in crudo
    limpio = crudo.removeprefix(b"\xef\xbb\xbf").replace(b"\r\n", b"\n").decode("utf-8")

    esperado = separar(limpio)
    assert len(esperado.ofertas) == 2
    assert esperado.ofertas[0].url == "https://empleo.example.com/ofertas/101"
    # Leído como en el diseño (utf-8-sig quita el BOM; los \r\n llegan a separar).
    assert separar(crudo.decode("utf-8-sig")) == esperado
    # Aunque el BOM llegue a separar, el resultado es el mismo.
    assert separar(crudo.decode("utf-8")) == esperado
    assert all("\r" not in o.texto and "﻿" not in o.empresa for o in esperado.ofertas)


def test_cp12_url_sin_http():
    sep = cargar("cp12_url_no_valida.txt")
    assert len(sep.ofertas) == 1
    oferta = sep.ofertas[0]
    assert oferta.url is None
    assert codigos(oferta.avisos) == ["url_no_valida"]
    assert "www.acme.com" in oferta.avisos[0].mensaje
    assert "URL:" not in oferta.texto


def test_cp13_url_en_mitad_del_texto():
    sep = cargar("cp13_url_en_mitad.txt")
    assert len(sep.ofertas) == 1
    oferta = sep.ofertas[0]
    assert oferta.url is None
    assert oferta.avisos == []
    assert "URL: https://empleo.example.com/ofertas/101" in oferta.texto


def test_cp14_cabecera_con_empresa_vacia():
    sep = cargar("cp14_empresa_vacia.txt")
    assert len(sep.descartadas) == 1
    descartada = sep.descartadas[0]
    assert (descartada.numero, descartada.empresa) == (1, "")
    assert "empresa" in descartada.motivo
    assert [(o.numero, o.empresa) for o in sep.ofertas] == [(2, "Brumaria")]


def test_cp16_url_duplicada_con_parametros_de_seguimiento():
    sep = cargar("cp16_url_duplicada_seguimiento.txt")
    assert len(sep.ofertas) == 1
    # La oferta conserva la URL original, sin normalizar.
    assert sep.ofertas[0].url == "https://www.redprofesional.example/jobs/view/123/?refId=abc"
    assert [(d.numero, d.empresa) for d in sep.descartadas] == [(2, "Acme")]


def test_cp17_gh_jid_distintos_no_son_duplicadas():
    sep = cargar("cp17_gh_jid_distintos.txt")
    assert len(sep.ofertas) == 2
    assert sep.descartadas == []
    assert all(o.avisos == [] for o in sep.ofertas)


def test_cp18_misma_empresa_y_texto_sin_url():
    sep = cargar("cp18_posible_duplicada.txt")
    assert len(sep.ofertas) == 2
    assert sep.descartadas == []
    primera, segunda = sep.ofertas
    assert primera.avisos == []
    assert codigos(segunda.avisos) == ["posible_duplicada"]
    assert "posible duplicada de la oferta 1" in segunda.avisos[0].mensaje.lower()


def test_cp18_texto_identico_literal():
    # CP-18 tal como está escrito: misma empresa y mismo texto, sin URL.
    sep = cargar("cp18_texto_identico.txt")
    assert len(sep.ofertas) == 2
    assert sep.descartadas == []
    primera, segunda = sep.ofertas
    assert primera.texto == segunda.texto
    assert primera.avisos == []
    assert codigos(segunda.avisos) == ["posible_duplicada"]
    assert "posible duplicada de la oferta 1" in segunda.avisos[0].mensaje.lower()


def test_cp19_oferta_larga_sin_limite_maximo():
    sep = cargar("cp19_oferta_larga.txt")
    assert len(sep.ofertas) == 1
    assert len(sep.ofertas[0].texto) == 6000
    assert sep.ofertas[0].avisos == []


# --- modelos del bloque 1 (RF-08, D3) -----------------------------------------


def test_modelos_rechazan_campos_extra():
    with pytest.raises(ValidationError):
        OfertaSeparada(numero=1, empresa="Acme", url=None, texto="x", avisos=[], puesto="Analista")
    with pytest.raises(ValidationError):
        Aviso(codigo="cortada", mensaje="m", extra=1)


def test_cp68_etiqueta_url_en_minusculas():
    sep = cargar("cp68_url_minusculas.txt")
    assert len(sep.ofertas) == 1
    oferta = sep.ofertas[0]
    assert oferta.url == "https://empleo.example.com/ofertas/4321"
    assert "url:" not in oferta.texto.lower()
    assert oferta.avisos == []


def test_cp69_misma_oferta_con_espacios_y_saltos_distintos():
    sep = cargar("cp69_duplicada_con_espacios.txt")
    assert len(sep.ofertas) == 2
    assert sep.descartadas == []
    primera, segunda = sep.ofertas
    assert primera.texto != segunda.texto  # difieren solo en espacios y saltos de línea
    assert primera.avisos == []
    assert codigos(segunda.avisos) == ["posible_duplicada"]
    assert "posible duplicada de la oferta 1" in segunda.avisos[0].mensaje.lower()


# --- Ofertas separadas con guiones (RF-97, D49) ---------------------------------


def test_cp238_guiones_tres_ofertas_sin_cabecera():
    sep = cargar("cp238_guiones_tres_bloques.txt")
    assert [o.numero for o in sep.ofertas] == [1, 2, 3]
    assert [o.empresa for o in sep.ofertas] == ["Desconocida"] * 3
    assert all(o.sin_cabecera for o in sep.ofertas)
    assert sep.descartadas == []
    assert sep.avisos_generales == []
    # RF-03 y RF-06 se aplican a cada bloque; «Desconocida» no se busca en el texto.
    assert [o.url for o in sep.ofertas] == [None, "https://empleo.example.com/ofertas/302", None]
    assert sep.ofertas[1].texto.startswith("Analista de datos")
    assert all(codigos(o.avisos) == ["cortada"] for o in sep.ofertas)


def test_cp239_guiones_seguidos_o_al_final_sin_ofertas_vacias():
    sep = cargar("cp239_guiones_seguidos.txt")
    assert [(o.numero, o.texto) for o in sep.ofertas] == [
        (1, "Desarrollador Python en Nubaria Datos."),
        (2, "Analista de datos en Veltrana Labs."),
    ]
    assert sep.descartadas == []


def test_cp240_sin_cabeceras_ni_guiones_una_oferta():
    sep = cargar("cp240_sin_cabeceras_ni_guiones.txt")
    assert len(sep.ofertas) == 1
    assert sep.ofertas[0].empresa == "Desconocida"
    assert sep.ofertas[0].texto.endswith("APIs y SQL.")


def test_cp241_con_cabeceras_los_guiones_son_texto():
    sep = cargar("cp241_cabeceras_con_guiones.txt")
    assert [o.empresa for o in sep.ofertas] == ["Nubaria Datos", "Veltrana Labs"]
    assert "\n----------\n" in sep.ofertas[0].texto
    assert not any(o.sin_cabecera for o in sep.ofertas)
    # El formato de siempre produce el mismo JSON que antes (sin campos nuevos).
    assert set(sep.ofertas[0].model_dump()) == {"numero", "empresa", "url", "texto", "avisos"}


def test_cp242_cuatro_guiones_o_con_texto_no_separa():
    sep = cargar("cp242_no_separa.txt")
    assert len(sep.ofertas) == 1
    assert "\n----\n" in sep.ofertas[0].texto
    assert "----- texto" in sep.ofertas[0].texto
