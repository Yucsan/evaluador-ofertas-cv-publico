"""Tests de T06: configuración (`evaluador.config`, diseño §5).

Cubre la parte de configuración de CP-59 (umbral del verde cambiado por TOML),
los valores por defecto, los errores de un TOML incorrecto y la precedencia
argumento > variable de entorno > TOML > valor por defecto (RF-10).
Los TOML de `datos/config/` son ficticios.
"""

from pathlib import Path

import pytest
from evaluador.config import (
    OLLAMA_URL_POR_DEFECTO,
    Config,
    ErrorConfig,
    cargar_config,
    resolver_modelo,
    resolver_url,
)
from evaluador.separacion import separar

DATOS = Path(__file__).parent / "datos" / "config"


# --- Valores por defecto y TOML -------------------------------------------------


def test_config_valores_por_defecto():
    config = cargar_config()
    assert config == Config()
    assert config.modelo == "qwen3.5:9b"
    assert config.comparacion == "codigo"
    assert config.num_ctx == 8192
    assert config.num_predict == 3000
    assert config.max_caracteres_oferta == 16000
    assert config.max_intentos == 2
    assert config.umbral_verde == 80
    assert config.umbral_ambar == 50
    assert config.valor_parcial == 0.5
    assert config.max_huecos_verde == 1
    assert config.categorias_eliminatorias == ["idioma", "formacion"]
    assert config.minimo_caracteres_oferta == 300


def test_cp59_toml_cambia_umbral_verde():
    config = cargar_config(DATOS / "cp59_umbral_verde_70.toml")
    assert config.umbral_verde == 70
    # El TOML solo sobrescribe lo que indica: el resto sigue con su valor por defecto.
    assert config.model_dump(exclude={"umbral_verde"}) == Config().model_dump(exclude={"umbral_verde"})


def test_config_toml_con_todas_las_claves():
    config = cargar_config(DATOS / "completa.toml")
    assert config.modelo == "modelo-ficticio:3b"
    assert config.comparacion == "llm"
    assert config.num_ctx == 4096
    assert config.num_predict == 1500
    assert config.max_caracteres_oferta == 12000
    assert config.max_intentos == 3
    assert config.umbral_verde == 75
    assert config.umbral_ambar == 40
    assert config.valor_parcial == 0.25
    assert config.max_huecos_verde == 0
    assert config.categorias_eliminatorias == ["idioma"]
    assert config.minimo_caracteres_oferta == 200


def test_config_clave_desconocida_es_error():
    with pytest.raises(ErrorConfig) as error:
        cargar_config(DATOS / "clave_desconocida.toml")
    mensaje = str(error.value)
    assert "umbral_verdee" in mensaje
    assert "clave desconocida" in mensaje


def test_config_tipo_incorrecto_es_error():
    with pytest.raises(ErrorConfig) as error:
        cargar_config(DATOS / "tipo_incorrecto.toml")
    assert "umbral_verde" in str(error.value)


def test_config_toml_mal_formado_es_error():
    with pytest.raises(ErrorConfig) as error:
        cargar_config(DATOS / "toml_roto.toml")
    assert "toml_roto.toml" in str(error.value)


def test_config_archivo_inexistente_es_error(tmp_path):
    with pytest.raises(ErrorConfig) as error:
        cargar_config(tmp_path / "no_existe.toml")
    assert "no existe" in str(error.value)


@pytest.mark.parametrize(
    "contenido",
    [
        "umbral_verde = 120",  # fuera de 0-100
        "umbral_verde = 40\numbral_ambar = 60",  # ámbar por encima del verde
        "valor_parcial = 1.5",  # fuera de 0-1
        "num_ctx = 0",  # tiene que ser positivo
        "max_intentos = true",  # un booleano no es un entero
        'comparacion = "mixta"',  # solo codigo o llm
        'categorias_eliminatorias = ["idiomas"]',  # categoría que no existe
    ],
)
def test_config_valores_no_validos_son_error(tmp_path, contenido):
    ruta = tmp_path / "config.toml"
    ruta.write_text(contenido, encoding="utf-8")
    with pytest.raises(ErrorConfig):
        cargar_config(ruta)


def test_config_minimo_caracteres_se_pasa_a_separar():
    config = Config(minimo_caracteres_oferta=10)
    texto = "=== EMPRESA: Ficticia Uno ===\nOferta corta de Ficticia Uno.\n"
    separacion = separar(texto, minimo_caracteres=config.minimo_caracteres_oferta)
    assert separacion.ofertas[0].avisos == []
    # Con el valor por defecto (300), la misma oferta se avisa como cortada.
    por_defecto = separar(texto, minimo_caracteres=Config().minimo_caracteres_oferta)
    assert [a.codigo for a in por_defecto.ofertas[0].avisos] == ["cortada"]


# --- Precedencia del modelo y de la URL (RF-10, diseño §5) ----------------------


def test_modelo_argumento_gana_a_entorno_y_toml():
    config = Config(modelo="modelo-toml:1b")
    entorno = {"OLLAMA_MODEL": "modelo-entorno:2b"}
    assert resolver_modelo("modelo-arg:3b", config, entorno) == "modelo-arg:3b"


def test_modelo_entorno_gana_a_toml():
    config = Config(modelo="modelo-toml:1b")
    assert resolver_modelo(None, config, {"OLLAMA_MODEL": "modelo-entorno:2b"}) == "modelo-entorno:2b"


def test_modelo_toml_gana_a_defecto():
    config = Config(modelo="modelo-toml:1b")
    assert resolver_modelo(None, config, {}) == "modelo-toml:1b"


def test_modelo_por_defecto():
    assert resolver_modelo(None, Config(), {}) == "qwen3.5:9b"


def test_modelo_entorno_vacio_se_ignora():
    assert resolver_modelo(None, Config(), {"OLLAMA_MODEL": "  "}) == "qwen3.5:9b"


def test_url_argumento_gana_a_entorno():
    entorno = {"OLLAMA_URL": "http://entorno.example:11434"}
    assert resolver_url("http://arg.example:11434", entorno) == "http://arg.example:11434"


def test_url_entorno_gana_a_defecto():
    assert resolver_url(None, {"OLLAMA_URL": "http://entorno.example:11434"}) == "http://entorno.example:11434"


def test_url_por_defecto():
    assert resolver_url(None, {}) == OLLAMA_URL_POR_DEFECTO == "http://localhost:11434"


def test_idioma_forzado_por_defecto_es_none_y_acepta_es_o_en_desde_el_toml(tmp_path):
    assert Config().idioma_forzado is None
    for valor in ("es", "en"):
        ruta = tmp_path / f"{valor}.toml"
        ruta.write_text(f'idioma_forzado = "{valor}"\n', encoding="utf-8")
        assert cargar_config(ruta).idioma_forzado == valor
    ruta = tmp_path / "mal.toml"
    ruta.write_text('idioma_forzado = "fr"\n', encoding="utf-8")
    with pytest.raises(ErrorConfig):
        cargar_config(ruta)
