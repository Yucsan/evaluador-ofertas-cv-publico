"""Tests de T16: perfil ampliado, configuración y temperatura (RF-40, RF-50; CP-111 y CP-112)."""

import json
from pathlib import Path

import httpx
import pytest
from evaluador.comparacion import candidatos
from evaluador.config import Config, ErrorConfig, cargar_config
from evaluador.llm import OllamaLLM
from evaluador.modelos import Contacto, Perfil, Proyecto
from evaluador.perfil import ErrorPerfil, cargar_perfil

DATOS = Path(__file__).parent / "datos"
RAIZ = Path(__file__).resolve().parents[3]
PERFIL_EJEMPLO = RAIZ / "data" / "ejemplos" / "perfil_ejemplo.yaml"


def test_cp111_perfil_sin_proyectos_no_es_error():
    perfil = Perfil.model_validate(
        {"tecnologias": [{"id": "python", "nombre": "Python", "evidencia": "x", "nivel": "basico"}]}
    )
    assert perfil.proyectos == []
    assert perfil.contacto is None


def test_cp111_perfil_con_contacto_y_proyectos():
    perfil = cargar_perfil(DATOS / "perfil_proyectos.yaml")
    assert isinstance(perfil.contacto, Contacto)
    assert perfil.contacto.nombre == "Marta Ejemplo Quiroga"
    assert perfil.contacto.telefono is None
    assert isinstance(perfil.proyectos[0], Proyecto)
    assert perfil.proyectos[0].tecnologias == ["python"]
    assert perfil.proyectos[0].url is None


def test_cp112_tecnologia_de_proyecto_inexistente():
    with pytest.raises(ErrorPerfil) as info:
        cargar_perfil(DATOS / "perfil_proyecto_rust.yaml")
    assert any("proyectos[0].tecnologias[1]" in e and "rust" in e for e in info.value.errores)


def test_cp112_tecnologia_de_proyecto_que_no_es_tecnologia(tmp_path):
    ruta = tmp_path / "p.yaml"
    ruta.write_text(
        "competencias:\n  - {id: equipo, nombre: Equipo, evidencia: x}\n"
        "proyectos:\n  - {id: p, nombre: P, evidencia: x, descripcion: d, tecnologias: [equipo], anio: 2024}\n",
        encoding="utf-8",
    )
    with pytest.raises(ErrorPerfil) as info:
        cargar_perfil(ruta)
    assert "proyectos[0].tecnologias[0]" in info.value.errores[0]


def test_contacto_exige_nombre():
    with pytest.raises(ValueError):
        Contacto.model_validate({"email": "a@b.invalid"})


def test_ids_de_proyectos_cuentan_en_la_unicidad():
    with pytest.raises(ValueError, match="id repetido"):
        Perfil.model_validate(
            {
                "tecnologias": [{"id": "python", "nombre": "Python", "evidencia": "x", "nivel": "basico"}],
                "proyectos": [{"id": "python", "nombre": "P", "evidencia": "x", "descripcion": "d", "anio": 2024}],
            }
        )


def test_proyecto_cuenta_como_candidato():
    perfil = cargar_perfil(DATOS / "perfil_proyectos.yaml")
    assert candidatos("Experiencia con panel-pruebas", perfil) == ["proy-uno"]
    assert candidatos("Panel de pruebas", perfil) == ["proy-uno"]


def test_perfil_ejemplo_tiene_contacto_y_dos_proyectos():
    perfil = cargar_perfil(PERFIL_EJEMPLO)
    assert perfil.contacto is not None
    assert len(perfil.proyectos) == 2


def test_config_claves_de_la_fase2_por_defecto():
    c = Config()
    assert c.temperatura_redaccion == 0.4
    assert c.max_redacciones == 3
    assert (c.carta_min_palabras, c.carta_max_palabras) == (150, 350)
    assert (c.resumen_min_palabras, c.resumen_max_palabras) == (30, 70)
    assert (c.cv_max_tareas, c.cv_max_tecnologias, c.cv_max_proyectos) == (4, 30, 4)
    assert c.cv_max_certificaciones == 6
    assert c.cv_max_competencias == 8  # D46: vuelve a ser válida
    assert (c.cv_max_paginas, c.cv_anios_compacto, c.puerto) == (2, 10, 8000)
    assert c.soffice


def test_config_toml_con_cv_max_competencias_se_aplica(tmp_path):
    ruta = tmp_path / "c.toml"
    ruta.write_text("cv_max_competencias = 3\n", encoding="utf-8")
    assert cargar_config(ruta).cv_max_competencias == 3


def test_config_fase2_desde_toml_y_errores(tmp_path):
    ruta = tmp_path / "c.toml"
    ruta.write_text("puerto = 9000\ncv_max_tareas = 3\n", encoding="utf-8")
    c = cargar_config(ruta)
    assert (c.puerto, c.cv_max_tareas) == (9000, 3)
    ruta.write_text('puerto = "9000"\n', encoding="utf-8")
    with pytest.raises(ErrorConfig):
        cargar_config(ruta)
    ruta.write_text("carta_min_palabras = 400\n", encoding="utf-8")
    with pytest.raises(ErrorConfig):
        cargar_config(ruta)


def _temperatura_enviada(**extra) -> float:
    visto = {}

    def manejador(peticion: httpx.Request) -> httpx.Response:
        visto.update(json.loads(peticion.content))
        return httpx.Response(200, json={"message": {"content": "{}"}})

    llm = OllamaLLM("m", "http://ollama.invalid", 4096, 100, transporte=httpx.MockTransport(manejador), **extra)
    llm.completar("s", "u", {})
    return visto["options"]["temperature"]


def test_temperatura_por_instancia():
    assert _temperatura_enviada() == 0
    assert _temperatura_enviada(temperatura=0.4) == 0.4


# --- T36 (D43): mes opcional en los proyectos ---


def _perfil_con_proyecto(**extra):
    proyecto = {"id": "p", "nombre": "P", "evidencia": "x", "descripcion": "d", "anio": 2026, **extra}
    return Perfil.model_validate({"proyectos": [proyecto]})


def test_cp166_proyecto_con_anio_y_mes():
    proyecto = _perfil_con_proyecto(mes=11).proyectos[0]
    assert (proyecto.anio, proyecto.mes) == (2026, 11)
    assert proyecto.fecha() == "11/2026"


def test_cp170_proyecto_sin_mes_sigue_valiendo():
    proyecto = _perfil_con_proyecto().proyectos[0]
    assert proyecto.mes is None
    assert proyecto.fecha() == "2026"


@pytest.mark.parametrize("mes", [13, 0, 4.5])
def test_cp167_mes_invalido_es_error_con_el_campo(tmp_path, mes):
    ruta = tmp_path / "p.yaml"
    ruta.write_text(
        f"proyectos:\n  - {{id: p, nombre: P, evidencia: x, descripcion: d, anio: 2026, mes: {mes}}}\n",
        encoding="utf-8",
    )
    with pytest.raises(ErrorPerfil) as info:
        cargar_perfil(ruta)
    assert "proyectos[0].mes" in info.value.errores[0]
