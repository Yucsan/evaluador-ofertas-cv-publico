"""Tests del subcomando `generar` (T26). Cubre RF-38, RF-39 y RF-64 (CP-71, CP-83).

Todo con `LLMFalso`; nunca se contacta con Ollama.
"""

from evaluador.cli import main
from evaluador.llm import ErrorOllama, LLMFalso
from evaluador.salida import RAIZ_REPO
from falsos import PERFIL, carta_ok, contexto, escribir_resultados, resumen_ok


class LLMCaido(LLMFalso):
    """Redactor cuyo `comprobar()` falla, como un Ollama apagado."""

    def comprobar(self) -> None:
        raise ErrorOllama("Ollama no responde en http://localhost:11434.")


def generar_cli(argumentos, ctx):
    return main(["generar", *argumentos], contexto=ctx)


def argumentos(tmp_path, resultados, salida=None):
    return [
        "--resultados",
        str(resultados),
        "--perfil",
        str(PERFIL),
        "--salida",
        str(salida or tmp_path / "salida"),
    ]


def test_cp71_sin_verdes_ni_ambar(tmp_path, capsys):
    resultados = tmp_path / "ev.json"
    escribir_resultados(resultados, verdes=0, ambar=0, extra_rojas=True)
    redactor = LLMFalso([])
    codigo = generar_cli(argumentos(tmp_path, resultados), contexto(redactor))
    salida = capsys.readouterr()
    assert codigo == 0
    assert "no hay ofertas verdes ni ámbar" in salida.out.lower()


def test_cp83_salida_dentro_del_repo(tmp_path, capsys):
    resultados = tmp_path / "ev.json"
    escribir_resultados(resultados)
    destino = RAIZ_REPO / "backend" / "salida_prohibida_test"
    redactor = LLMCaido([])  # si se contactara con Ollama, el error sería otro
    codigo = generar_cli(argumentos(tmp_path, resultados, destino), contexto(redactor))
    err = capsys.readouterr().err
    assert codigo != 0
    assert "repositorio" in err
    assert "Ollama no responde" not in err
    assert not destino.exists()


def test_cp83_ollama_caido_error_claro(tmp_path, capsys):
    resultados = tmp_path / "ev.json"
    escribir_resultados(resultados)
    codigo = generar_cli(argumentos(tmp_path, resultados), contexto(LLMCaido([])))
    err = capsys.readouterr().err
    assert codigo != 0
    assert "Ollama no responde" in err
    assert "Traceback" not in err


def test_rf39_resumen_progreso_y_estados(tmp_path, capsys):
    resultados = tmp_path / "ev.json"
    escribir_resultados(resultados, verdes=1, ambar=1, extra_rojas=True)
    redactor = LLMFalso([carta_ok(), resumen_ok()] * 2)
    codigo = generar_cli(argumentos(tmp_path, resultados), contexto(redactor))
    salida = capsys.readouterr().out
    assert codigo == 0
    assert "Ofertas en el JSON: 4" in salida
    assert "verdes: 1" in salida and "ámbar: 1" in salida
    assert "A procesar: 2" in salida
    assert "[1/2] Alfa Datos SL 1" in salida
    assert "[2/2] Ambar Ficticia 2" in salida
    assert "en_revision" in salida


def test_rf64_numero_inexistente_es_error(tmp_path, capsys):
    resultados = tmp_path / "ev.json"
    escribir_resultados(resultados, verdes=1)
    codigo = generar_cli([*argumentos(tmp_path, resultados), "--numeros", "9"], contexto(LLMFalso([])))
    err = capsys.readouterr().err
    assert codigo != 0
    assert "9" in err


def test_rf64_faltan_argumentos(tmp_path, capsys):
    codigo = main(["generar", "--perfil", str(PERFIL)], contexto=contexto(LLMFalso([])))
    assert codigo != 0
    assert "--resultados" in capsys.readouterr().err
