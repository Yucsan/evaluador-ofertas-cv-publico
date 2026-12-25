"""Tests de T09: perfil (`evaluador.perfil` y modelos del perfil, diseño §3 y §4.5).

Cubre RF-18 y RF-19 (CP-35 a CP-38). Los perfiles de `datos/perfil/` y
`data/ejemplos/perfil_ejemplo.yaml` son ficticios: personas y empresas inventadas.
"""

from datetime import date
from pathlib import Path

import pytest
from evaluador.modelos import Experiencia, Perfil
from evaluador.perfil import ErrorPerfil, cargar_perfil

DATOS = Path(__file__).parent / "datos" / "perfil"
RAIZ = Path(__file__).resolve().parents[2]
PERFIL_EJEMPLO = RAIZ / "data" / "ejemplos" / "perfil_ejemplo.yaml"


def _errores(nombre: str) -> list[str]:
    """Carga un perfil que tiene que fallar y devuelve sus mensajes de error."""
    with pytest.raises(ErrorPerfil) as info:
        cargar_perfil(DATOS / nombre)
    return info.value.errores


# --- CP-35 a CP-38 ----------------------------------------------------------------


def test_cp35_perfil_valido():
    perfil = cargar_perfil(DATOS / "valido.yaml")
    assert isinstance(perfil, Perfil)
    assert [t.id for t in perfil.tecnologias] == ["python", "sql"]
    assert perfil.tecnologias[0].alias == ["python3", "Py"]
    assert perfil.tecnologias[0].anios == 2
    assert perfil.tecnologias[1].anios is None
    assert perfil.experiencia[1].hasta is None
    assert perfil.formacion[0].anio == 2022
    assert [i.nivel for i in perfil.idiomas] == ["B1", "nativo"]
    assert perfil.certificaciones[0].emisor == "Academia Ficticia"
    assert perfil.competencias[0].id == "carne-b"
    assert perfil.competencias[0].alias == []


def test_cp36_sin_evidencia_no_valido():
    errores = _errores("sin_evidencia.yaml")
    assert errores == ["`tecnologias[2].evidencia`: falta la evidencia"]


def test_cp36_evidencia_vacia_no_valida():
    errores = _errores("evidencia_vacia.yaml")
    assert len(errores) == 1
    assert errores[0].startswith("`competencias[0].evidencia`:")
    assert "vacía" in errores[0]


def test_cp37_id_duplicado_no_valido():
    errores = _errores("id_duplicado.yaml")
    assert len(errores) == 1
    assert "python" in errores[0]
    assert "tecnologias[0]" in errores[0]
    assert "certificaciones[0]" in errores[0]


def test_cp38_idioma_b3_no_valido():
    errores = _errores("idioma_b3.yaml")
    assert len(errores) == 1
    assert errores[0].startswith("`idiomas[0].nivel`:")
    assert "'B3'" in errores[0]
    assert "C2" in errores[0] and "nativo" in errores[0]


# --- RF-18: archivo, YAML y mensajes ---------------------------------------------


def test_rf18_perfil_ejemplo_carga():
    perfil = cargar_perfil(PERFIL_EJEMPLO)
    secciones = [
        perfil.tecnologias,
        perfil.experiencia,
        perfil.formacion,
        perfil.idiomas,
        perfil.certificaciones,
        perfil.competencias,
    ]
    assert all(secciones), "el perfil de ejemplo tiene que tener elementos en las seis secciones"


def test_rf18_archivo_no_existe():
    errores = _errores("no_existe.yaml")
    assert len(errores) == 1
    assert "no existe" in errores[0]


def test_rf18_yaml_roto():
    errores = _errores("yaml_roto.yaml")
    assert len(errores) == 1
    assert "no es YAML válido" in errores[0]
    assert "línea" in errores[0]


def test_rf18_raiz_no_es_mapa():
    errores = _errores("lista_raiz.yaml")
    assert len(errores) == 1
    assert "mapa" in errores[0]


def test_rf18_archivo_vacio(tmp_path):
    ruta = tmp_path / "vacio.yaml"
    ruta.write_text("# solo un comentario\n", encoding="utf-8")
    with pytest.raises(ErrorPerfil) as info:
        cargar_perfil(ruta)
    assert "vacío" in info.value.errores[0]


def test_rf18_varios_errores_con_su_campo():
    errores = _errores("errores_varios.yaml")
    assert len(errores) == 3
    texto = "\n".join(errores)
    assert "`tecnologias[0].id`:" in texto
    assert "`experiencia[0].desde`:" in texto and "AAAA-MM" in texto
    assert "`aficiones`:" in texto and "sección desconocida" in texto


def test_rf18_mensaje_de_la_excepcion_incluye_la_ruta():
    with pytest.raises(ErrorPerfil) as info:
        cargar_perfil(DATOS / "idioma_b3.yaml")
    assert "idioma_b3.yaml" in str(info.value)
    assert "`idiomas[0].nivel`" in str(info.value)


# --- RF-19: estructura -----------------------------------------------------------


def test_rf19_perfil_vacio_de_secciones_es_valido():
    perfil = Perfil.model_validate({})
    assert perfil.tecnologias == [] and perfil.competencias == []


def test_rf19_anios_de_experiencia_por_fechas():
    base = {"id": "exp", "nombre": "Desarrollo", "evidencia": "Contrato ficticio", "puesto": "P", "empresa": "E"}
    cerrada = Experiencia.model_validate({**base, "desde": "2023-01", "hasta": "2023-12"})
    assert cerrada.anios() == 1
    actual = Experiencia.model_validate({**base, "desde": "2024-01", "hasta": None})
    assert actual.anios(hoy=date(2025, 6, 15)) == 1.5


def test_rf19_hasta_cadena_vacia_es_puesto_actual():
    """RF-19: `hasta` vacío significa puesto actual, también si se escribe `hasta: ""`."""
    base = {"id": "exp", "nombre": "Desarrollo", "evidencia": "Contrato ficticio", "puesto": "P", "empresa": "E"}
    actual = Experiencia.model_validate({**base, "desde": "2024-01", "hasta": "  "})
    assert actual.hasta is None
    assert actual.anios(hoy=date(2025, 6, 15)) == 1.5


def test_rf18_cargar_perfil_acepta_cadena():
    perfil = cargar_perfil(str(DATOS / "valido.yaml"))
    assert isinstance(perfil, Perfil)
