"""Tests de la detección de idioma y del vocabulario de tecnologías (T18, RF-41)."""

import pytest
from evaluador.fase2.idioma import detectar_idioma
from evaluador.fase2.vocabulario import RUTA_VOCABULARIO, cargar_vocabulario
from evaluador.texto import normalizar

OFERTA_ES = (
    "Buscamos un ingeniero de datos para unirse a nuestro equipo en Madrid. Es una "
    "oferta con contrato indefinido y la persona seleccionada trabajará con el "
    "equipo de producto. Se valorará la experiencia en proyectos de datos y que "
    "tenga ganas de aprender. Ofrecemos un buen ambiente de trabajo, formación "
    "para todos los empleados y la posibilidad de teletrabajo por los días que "
    "se acuerden con el responsable."
)

OFERTA_EN = (
    "We are looking for a data engineer to join our team in London. This is a "
    "permanent position and the person we hire will work with the product team. "
    "Experience with data projects is a plus and you should be willing to learn. "
    "We offer a great working environment, training for all of our employees and "
    "the possibility to work from home on the days that you agree with the manager."
)


def test_cp84_oferta_en_espanol():
    idioma, avisos = detectar_idioma(OFERTA_ES)
    assert idioma == "es"
    assert avisos == []


def test_cp85_oferta_en_ingles():
    idioma, avisos = detectar_idioma(OFERTA_EN)
    assert idioma == "en"
    assert avisos == []


def test_cp86_mezcla_sin_mayoria_clara_es_indeterminado():
    # T35: la mezcla (antes `idioma_dudoso`) pasa a indeterminado.
    mezcla = (
        "Buscamos un ingeniero para el equipo y la empresa con una oferta de trabajo. "
        "We are looking for an engineer to join the team and the company with a job offer."
    )
    idioma, avisos = detectar_idioma(mezcla)
    assert idioma == "indeterminado"
    assert [a.codigo for a in avisos] == ["idioma_indeterminado"]


def test_cp154_oferta_corta_en_espanol_de_94_caracteres():
    texto = "Buscamos una persona con experiencia en Python para trabajar en nuestro equipo de datos."
    assert len(texto) <= 94 + 5
    idioma, avisos = detectar_idioma(texto)
    assert idioma == "es"
    assert avisos == []


def test_cp155_texto_sin_senales_es_indeterminado():
    idioma, avisos = detectar_idioma("Oferta 1234 XYZ")
    assert idioma == "indeterminado"
    assert [a.codigo for a in avisos] == ["idioma_indeterminado"]


def test_cp156_texto_largo_en_frances_es_ingles_no_soportado():
    frances = (
        "Nous recherchons un développeur pour rejoindre notre équipe à Lyon. Vous travaillerez avec les "
        "équipes de la direction et vous participerez à la conception des services de la société. Le poste est "
        "ouvert à tous les profils, avec une expérience de deux ans dans le domaine, et nous offrons un contrat "
        "à durée indéterminée dans une ambiance conviviale."
    )
    idioma, avisos = detectar_idioma(frances)
    assert idioma == "en"
    assert [a.codigo for a in avisos] == ["idioma_no_soportado"]


def test_cp157_diez_palabras_con_enie_tildes_o_signos_es_espanol():
    texto = "¿Quieres diseñar móviles? Únete: diseñadores gráficos, Málaga, Sevilla, Cádiz hoy"
    assert len(texto.split()) == 10
    idioma, avisos = detectar_idioma(texto)
    assert (idioma, avisos) == ("es", [])


def test_cp157_texto_corto_en_ingles_con_ing_es_ingles():
    idioma, avisos = detectar_idioma("We are hiring a senior engineer for our remote team, working with testing tools")
    assert (idioma, avisos) == ("en", [])


def test_cp86_mayuscula_y_tildes_no_cambian_el_resultado():
    idioma, avisos = detectar_idioma(OFERTA_ES.upper())
    assert idioma == "es"
    assert avisos == []


def test_cp84_otro_idioma_largo_se_trata_como_ingles_con_aviso():
    frances = (
        "Nous recherchons un ingénieur de données pour rejoindre notre équipe à Paris. Vous travaillerez avec "
        "les équipes de la direction technique et vous participerez à la conception des services de données de "
        "la société. Le poste est ouvert à tous les profils, avec une expérience de deux ans dans le domaine. "
        "Nous offrons un contrat à durée indéterminée et des avantages dans une ambiance conviviale."
    )
    idioma, avisos = detectar_idioma(frances)
    assert idioma == "en"
    assert [a.codigo for a in avisos] == ["idioma_no_soportado"]


def test_texto_vacio_es_indeterminado():
    idioma, avisos = detectar_idioma("")
    assert idioma == "indeterminado"
    assert [a.codigo for a in avisos] == ["idioma_indeterminado"]


def test_palabras_completas_no_subcadenas():
    # «the» dentro de «theme» o «de» dentro de «design» no cuentan.
    texto = "design theme thermal deadline " * 10
    idioma, avisos = detectar_idioma(texto)
    assert idioma == "en"
    assert [a.codigo for a in avisos] == ["idioma_no_soportado"]


def test_vocabulario_carga_unas_300_tecnologias():
    vocabulario = cargar_vocabulario()
    assert RUTA_VOCABULARIO.exists()
    assert 250 <= len(vocabulario) <= 450
    assert "python" in vocabulario
    assert "go" in vocabulario
    assert "c++" in vocabulario


def test_vocabulario_normalizado_y_sin_repetidos():
    vocabulario = cargar_vocabulario()
    assert all(t == normalizar(t) and t for t in vocabulario)
    assert len(vocabulario) == len(set(vocabulario))


def test_vocabulario_ignora_comentarios_y_lineas_vacias(tmp_path):
    archivo = tmp_path / "vocab.txt"
    archivo.write_text("# comentario\n\nPython\n  Go  \npython\nNode.js\n", encoding="utf-8")
    assert cargar_vocabulario(archivo) == ["python", "go", "node.js"]


def test_vocabulario_inexistente_da_error_claro(tmp_path):
    with pytest.raises(FileNotFoundError):
        cargar_vocabulario(tmp_path / "no_existe.txt")
