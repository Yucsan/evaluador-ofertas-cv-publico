"""Tests de T04 y T12: comandos `separar` y `evaluar` (`evaluador.cli`).

T04: RF-01 y RF-07. T12: RF-18, RF-28 a RF-31 (CP-33, CP-36, CP-39, CP-60 a CP-62).
T14: `--comparacion llm` con el LLM falso.

Un test por CP y tests del resumen de RF-07. Los archivos de
`datos/cli/` son ficticios: empresas inventadas y dominios de ejemplo.
"""

import json
import os
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

import httpx
import pytest
from evaluador.cli import main
from evaluador.config import Config, resolver_modelo, resolver_url
from evaluador.llm import ErrorOllama, LLMFalso, OllamaLLM
from evaluador.modelos import Ejecucion
from evaluador.prompts import PROMPT_COMPARACION, PROMPT_EMPRESA

DATOS = Path(__file__).parent / "datos" / "cli"
RAIZ = Path(__file__).resolve().parents[2]
EJEMPLO = RAIZ / "data" / "ejemplos" / "ofertas_ejemplo.txt"


def test_cp10_archivo_sin_cabecera(capsys):
    # Desde RF-97 (D49), un archivo sin cabeceras ni guiones es una sola oferta (CP-240).
    codigo = main(["separar", str(DATOS / "cp10_sin_cabecera.txt")])
    salida = capsys.readouterr()
    assert codigo == 0, salida.err
    assert "Ofertas válidas: 1" in salida.out
    assert "Desconocida" in salida.out


def test_rf97_solo_lineas_de_guiones_sin_ofertas(capsys):
    codigo = main(["separar", str(DATOS / "solo_guiones.txt")])
    salida = capsys.readouterr()
    assert codigo != 0
    assert "Ofertas válidas: 0" in salida.out
    assert "ninguna oferta válida" in salida.err


def test_cp15_archivo_vacio(tmp_path, capsys):
    vacio = tmp_path / "vacio.txt"
    vacio.write_bytes(b"")
    codigo = main(["separar", str(vacio)])
    salida = capsys.readouterr()
    assert codigo != 0
    assert "está vacío" in salida.err
    assert str(vacio) in salida.err


def test_cp15_archivo_solo_bom_y_espacios(tmp_path, capsys):
    vacio = tmp_path / "vacio_bom.txt"
    vacio.write_bytes("﻿  \r\n\r\n".encode())
    codigo = main(["separar", str(vacio)])
    assert codigo != 0
    assert "está vacío" in capsys.readouterr().err


def test_cp15_archivo_inexistente(tmp_path, capsys):
    inexistente = tmp_path / "no_existe.txt"
    codigo = main(["separar", str(inexistente)])
    salida = capsys.readouterr()
    assert codigo != 0
    assert "no existe" in salida.err
    assert str(inexistente) in salida.err
    assert "Traceback" not in salida.err


def test_cp15_archivo_no_utf8(tmp_path, capsys):
    # RF-01: un archivo en Latin-1 con tildes no es UTF-8 válido.
    latin1 = tmp_path / "latin1.txt"
    latin1.write_bytes("=== EMPRESA: Acmé ===\nOferta con tildes: técnico.\n".encode("latin-1"))
    codigo = main(["separar", str(latin1)])
    salida = capsys.readouterr()
    assert codigo != 0
    assert "UTF-8" in salida.err


def test_cp15_ruta_ilegible(tmp_path, capsys):
    # Una carpeta en lugar de un archivo no se puede leer como texto.
    codigo = main(["separar", str(tmp_path)])
    salida = capsys.readouterr()
    assert codigo != 0
    assert "es una carpeta, no un archivo" in salida.err
    assert "Permission" not in salida.err  # el mensaje va entero en español


def test_rf07_resumen(capsys):
    codigo = main(["separar", str(DATOS / "dos_ofertas.txt")])
    salida = capsys.readouterr()
    assert codigo == 0
    assert salida.err == ""
    assert "Ofertas válidas: 2" in salida.out
    assert "Descartadas: 0" in salida.out
    lineas = salida.out.splitlines()
    linea_1 = next(linea for linea in lineas if "Acme" in linea and "[1]" in linea)
    linea_2 = next(linea for linea in lineas if "Brumaria" in linea and "[2]" in linea)
    assert "con URL" in linea_1
    assert "sin URL" in linea_2
    assert "Posiblemente cortada" in salida.out


def test_rf07_resumen_descartadas_y_avisos_generales(tmp_path, capsys):
    texto = (
        "Línea suelta antes de la primera cabecera.\n"
        "=== EMPRESA: ===\n"
        "Texto de una cabecera sin empresa.\n"
        "=== EMPRESA: Brumaria ===\n"
        "Brumaria busca técnico de soporte.\n"
    )
    archivo = tmp_path / "ofertas.txt"
    archivo.write_text(texto, encoding="utf-8")
    codigo = main(["separar", str(archivo)])
    salida = capsys.readouterr().out
    assert codigo == 0
    assert "Ofertas válidas: 1" in salida
    assert "Descartadas: 1" in salida
    assert "cabecera sin nombre de empresa" in salida
    assert "Se ha ignorado 1 línea con texto" in salida


def test_sin_subcomando_falla(capsys):
    with pytest.raises(SystemExit) as error:
        main([])
    assert error.value.code != 0


def test_ejemplo_por_subproceso():
    # Ejecuta `python -m evaluador separar` como lo hará el usuario, con la salida por tubería.
    entorno = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    resultado = subprocess.run(
        [sys.executable, "-m", "evaluador", "separar", str(EJEMPLO)],
        capture_output=True,
        env=entorno,
        timeout=60,
    )
    salida = resultado.stdout.decode("utf-8")
    assert resultado.returncode == 0, resultado.stderr.decode("utf-8", errors="replace")
    assert "Ofertas válidas:" in salida
    assert "Posiblemente cortada" in salida
    assert "URL duplicada" in salida


def test_error_por_subproceso(tmp_path):
    resultado = subprocess.run(
        [sys.executable, "-m", "evaluador", "separar", str(tmp_path / "no_existe.txt")],
        capture_output=True,
        timeout=60,
    )
    assert resultado.returncode != 0
    assert "no existe" in resultado.stderr.decode("utf-8")


# --- T12: comando `evaluar` (RF-18, RF-28 a RF-31; CP-33, CP-36, CP-39, CP-60 a CP-62) ---

PERFIL_EJEMPLO = RAIZ / "data" / "ejemplos" / "perfil_ejemplo.yaml"
DATOS_PERFIL = Path(__file__).parent / "datos" / "perfil"
RESPUESTAS_EJEMPLO = Path(__file__).parent / "datos" / "salida" / "respuestas_ejemplo.json"
AHORA = datetime(2026, 12, 13, 10, 30, 0)
HOY = date(2026, 12, 13)
BASE = "evaluacion_20261213_103000"


def respuestas_por_empresa(sistema: str, usuario: str, esquema: dict) -> str:
    """Respuesta preparada según la empresa ficticia que aparece en el texto (basta su primera palabra)."""
    respuestas = json.loads(RESPUESTAS_EJEMPLO.read_text(encoding="utf-8"))
    for empresa, respuesta in respuestas.items():
        if empresa.split()[0] in usuario:
            return json.dumps(respuesta, ensure_ascii=False)
    raise AssertionError("oferta inesperada en la prueba")


def fabrica(creados: list, respuestas=respuestas_por_empresa):
    """Sustituye a Ollama: registra el modelo y la URL pedidos y devuelve un LLMFalso."""

    def crear(modelo: str, url: str, config: Config) -> LLMFalso:
        llm = LLMFalso(respuestas, nombre=modelo)
        creados.append((modelo, url, llm))
        return llm

    return crear


def evaluar_cli(argumentos: list[str], creados: list | None = None, respuestas=respuestas_por_empresa) -> int:
    creados = [] if creados is None else creados
    return main(["evaluar", *argumentos], crear_llm=fabrica(creados, respuestas), ahora=lambda: AHORA, hoy=HOY)


@pytest.fixture
def sin_entorno_ollama(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_URL", raising=False)


def test_cp39_sin_perfil(tmp_path, capsys):
    creados: list = []
    codigo = evaluar_cli([str(EJEMPLO), "--salida", str(tmp_path)], creados)
    salida = capsys.readouterr()
    assert codigo != 0
    assert "--perfil" in salida.err
    assert "Traceback" not in salida.err
    assert creados == []
    assert list(tmp_path.iterdir()) == []


def test_rf29_sin_salida(capsys):
    creados: list = []
    codigo = evaluar_cli([str(EJEMPLO), "--perfil", str(PERFIL_EJEMPLO)], creados)
    assert codigo != 0
    assert "--salida" in capsys.readouterr().err
    assert creados == []


def test_cp36_perfil_sin_evidencia(tmp_path, capsys):
    creados: list = []
    codigo = evaluar_cli(
        [str(EJEMPLO), "--perfil", str(DATOS_PERFIL / "sin_evidencia.yaml"), "--salida", str(tmp_path)], creados
    )
    salida = capsys.readouterr()
    assert codigo != 0
    assert "tecnologias[2].evidencia" in salida.err
    assert creados == []  # no se procesa ninguna oferta ni se llama al LLM
    assert "[1/" not in salida.out
    assert list(tmp_path.iterdir()) == []


def test_cp36_perfil_inexistente(tmp_path, capsys):
    creados: list = []
    inexistente = tmp_path / "no_existe.yaml"
    codigo = evaluar_cli([str(EJEMPLO), "--perfil", str(inexistente), "--salida", str(tmp_path / "s")], creados)
    salida = capsys.readouterr()
    assert codigo != 0
    assert "no existe" in salida.err
    assert creados == []


def test_cp33_ollama_no_responde(tmp_path, capsys, sin_entorno_ollama):
    # Servidor simulado que rechaza la conexión: `comprobar()` falla antes de procesar nada.
    def manejador(peticion: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("conexión rechazada", request=peticion)

    llamadas: list = []

    def crear(modelo: str, url: str, config: Config):
        llm = OllamaLLM(modelo, url, config.num_ctx, config.num_predict, transporte=httpx.MockTransport(manejador))
        llm.comprobar()
        llamadas.append(llm)
        return llm

    salida_dir = tmp_path / "resultados"
    codigo = main(
        ["evaluar", str(EJEMPLO), "--perfil", str(PERFIL_EJEMPLO), "--salida", str(salida_dir)],
        crear_llm=crear,
        ahora=lambda: AHORA,
    )
    salida = capsys.readouterr()
    assert codigo != 0
    assert "Ollama no responde" in salida.err
    assert "Traceback" not in salida.err
    assert llamadas == []
    assert "[1/" not in salida.out  # no se procesa nada
    assert not salida_dir.exists()


def respuestas_comparacion_hueco(sistema: str, usuario: str, esquema: dict) -> str:
    """Extracción con las respuestas de ejemplo; comparación con `hueco` en todos los requisitos numerados."""
    if sistema != PROMPT_COMPARACION:
        return respuestas_por_empresa(sistema, usuario, esquema)
    indices = [int(n) for n in re.findall(r"^\[(\d+)\]", usuario, flags=re.MULTILINE)]
    resultados = [{"indice": i, "estado": "hueco", "ids": [], "justificacion": "sin respaldo"} for i in indices]
    return json.dumps({"resultados": resultados})


def test_comparacion_llm_con_llm_falso(tmp_path, capsys, sin_entorno_ollama):
    # T14: --comparacion llm hace una llamada más por cada oferta con requisitos.
    creados: list = []
    salida_dir = tmp_path / "a"
    argumentos = [str(EJEMPLO), "--perfil", str(PERFIL_EJEMPLO), "--salida", str(salida_dir), "--comparacion", "llm"]
    codigo = evaluar_cli(argumentos, creados, respuestas=respuestas_comparacion_hueco)
    salida = capsys.readouterr()
    assert codigo == 0, salida.err
    assert "comparación: llm" in salida.out
    assert creados[0][2].llamadas == 4 + 3  # 4 extracciones; Quelvia no tiene requisitos que comparar
    ejecucion = Ejecucion.model_validate_json((salida_dir / f"{BASE}.json").read_text(encoding="utf-8"))
    assert ejecucion.modo_comparacion == "llm"
    comparadas = [o.comparada for o in ejecucion.ofertas if o.comparada.estado == "comparada"]
    assert len(comparadas) == 3
    assert all(c.modo == "llm" for c in comparadas)
    assert {r.estado for c in comparadas for r in c.requisitos} == {"hueco"}

    # También con `comparacion = "llm"` en el TOML.
    toml = tmp_path / "config.toml"
    toml.write_text('comparacion = "llm"\n', encoding="utf-8")
    salida_dir = tmp_path / "b"
    codigo = evaluar_cli(
        [str(EJEMPLO), "--perfil", str(PERFIL_EJEMPLO), "--salida", str(salida_dir), "--config", str(toml)],
        respuestas=respuestas_comparacion_hueco,
    )
    assert codigo == 0
    ejecucion = Ejecucion.model_validate_json((salida_dir / f"{BASE}.json").read_text(encoding="utf-8"))
    assert ejecucion.modo_comparacion == "llm"


def test_comparacion_llm_no_valida_deja_la_oferta_gris(tmp_path, capsys):
    def respuestas(sistema: str, usuario: str, esquema: dict) -> str:
        if sistema == PROMPT_COMPARACION:
            return "{json roto"
        return respuestas_por_empresa(sistema, usuario, esquema)

    argumentos = [str(EJEMPLO), "--perfil", str(PERFIL_EJEMPLO), "--salida", str(tmp_path), "--comparacion", "llm"]
    codigo = evaluar_cli(argumentos, respuestas=respuestas)
    salida = capsys.readouterr()
    assert codigo != 0  # todas grises
    assert "comparación no evaluada (respuesta no válida en la comparación)" in salida.out


def test_cp60_ejecucion_completa_crea_json_y_markdown(tmp_path, capsys, sin_entorno_ollama):
    # 🏁 Hito D: punta a punta con los datos de ejemplo y el LLM falso.
    salida_dir = tmp_path / "resultados"
    creados: list = []
    codigo = evaluar_cli(
        [str(EJEMPLO), "--perfil", str(PERFIL_EJEMPLO), "--salida", str(salida_dir), "--modelo", "modelo-falso:1b"],
        creados,
    )
    salida = capsys.readouterr()
    assert codigo == 0, salida.err
    assert sorted(p.name for p in salida_dir.iterdir()) == [f"{BASE}.json", f"{BASE}.md"]
    assert [(m, u) for m, u, _ in creados] == [("modelo-falso:1b", "http://localhost:11434")]
    assert creados[0][2].llamadas == 4  # 4 ofertas válidas; la duplicada se descarta

    # Progreso, resumen de la separación, tabla y recuento (RF-28).
    out = salida.out
    assert "[1/4] Lumivex Analítica… extraída (5 requisitos)" in out
    assert "[3/4] Quelvia Logística… extraída (0 requisitos)" in out
    assert "Ofertas válidas: 4" in out and "Descartadas: 1" in out
    tabla = out[out.index("Empresa") :]
    orden = [tabla.index(e) for e in ("Tecnorrío", "Brumaria", "Lumivex", "Quelvia")]
    assert orden == sorted(orden)
    assert "Verde: 1" in out and "Ámbar: 0" in out and "Rojo: 2" in out and "Gris: 1" in out
    assert f"{BASE}.json" in out and f"{BASE}.md" in out

    md = (salida_dir / f"{BASE}.md").read_text(encoding="utf-8")
    assert "pide B2; el perfil tiene B1 (ingles)" in md
    assert "Grado en Estadística, Matemáticas, Informática o similar" in md


def test_cp61_json_se_vuelve_a_cargar(tmp_path, sin_entorno_ollama):
    codigo = evaluar_cli([str(EJEMPLO), "--perfil", str(PERFIL_EJEMPLO), "--salida", str(tmp_path)])
    assert codigo == 0
    ejecucion = Ejecucion.model_validate_json((tmp_path / f"{BASE}.json").read_text(encoding="utf-8"))
    assert ejecucion.perfil == "perfil_ejemplo.yaml"  # solo el nombre, sin la ruta (RF-29)
    assert ejecucion.modelo == "qwen3.5:9b"
    assert ejecucion.modo_comparacion == "codigo"
    assert ejecucion.config.umbral_verde == 80
    assert len(ejecucion.separacion.descartadas) == 1
    colores = {o.comparada.extraida.oferta.empresa: o.color for o in ejecucion.ofertas}
    assert colores == {
        "Lumivex Analítica": "rojo",
        "Brumaria Software": "rojo",
        "Quelvia Logística": "gris",
        "Tecnorrío Sistemas": "verde",
    }


def test_cp62_todas_grises(tmp_path, capsys):
    codigo = evaluar_cli(
        [str(DATOS / "dos_ofertas.txt"), "--perfil", str(PERFIL_EJEMPLO), "--salida", str(tmp_path)],
        respuestas=lambda s, u, e: "{json roto",
    )
    salida = capsys.readouterr()
    assert codigo != 0
    assert "ninguna oferta" in salida.err
    assert "no evaluada (respuesta no válida)" in salida.out
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"{BASE}.json", f"{BASE}.md"]


def test_rf31_sin_ofertas_validas_no_llama_al_llm(tmp_path, capsys):
    creados: list = []
    codigo = evaluar_cli(
        [str(DATOS / "solo_guiones.txt"), "--perfil", str(PERFIL_EJEMPLO), "--salida", str(tmp_path)], creados
    )
    assert codigo != 0
    assert "ninguna oferta válida" in capsys.readouterr().err
    assert creados == []


def test_rf29_no_sobrescribe_resultados(tmp_path, capsys):
    (tmp_path / f"{BASE}.json").write_text("{}", encoding="utf-8")
    creados: list = []
    codigo = evaluar_cli([str(EJEMPLO), "--perfil", str(PERFIL_EJEMPLO), "--salida", str(tmp_path)], creados)
    assert codigo != 0
    assert "ya existe" in capsys.readouterr().err
    assert creados == [] or creados[0][2].llamadas == 0


def test_rf29_salida_dentro_del_repo_se_rechaza(capsys):
    dentro = RAIZ / "salida_que_no_debe_existir"
    creados: list = []
    codigo = evaluar_cli([str(EJEMPLO), "--perfil", str(PERFIL_EJEMPLO), "--salida", str(dentro)], creados)
    assert codigo != 0
    assert "dentro del repositorio" in capsys.readouterr().err
    assert creados == []
    assert not dentro.exists()


def test_precedencia_modelo_y_url(tmp_path, monkeypatch):
    # D22: --modelo > OLLAMA_MODEL > TOML > defecto; --ollama-url > OLLAMA_URL > defecto.
    toml = tmp_path / "config.toml"
    toml.write_text('modelo = "del-toml"\n', encoding="utf-8")
    monkeypatch.setenv("OLLAMA_MODEL", "del-entorno")
    monkeypatch.setenv("OLLAMA_URL", "http://entorno:1")
    creados: list = []
    base = [str(EJEMPLO), "--perfil", str(PERFIL_EJEMPLO), "--config", str(toml)]
    assert evaluar_cli([*base, "--salida", str(tmp_path / "a")], creados) == 0
    monkeypatch.delenv("OLLAMA_MODEL")
    assert evaluar_cli([*base, "--salida", str(tmp_path / "b"), "--ollama-url", "http://arg:2"], creados) == 0
    assert [(m, u) for m, u, _ in creados] == [("del-entorno", "http://entorno:1"), ("del-toml", "http://arg:2")]


def test_evaluar_ejemplo_por_subproceso_sin_perfil():
    resultado = subprocess.run(
        [sys.executable, "-m", "evaluador", "evaluar", str(EJEMPLO), "--salida", "x"],
        capture_output=True,
        timeout=60,
    )
    assert resultado.returncode != 0
    assert "--perfil" in resultado.stderr.decode("utf-8")


@pytest.mark.ollama
def test_ollama_real_evaluar_punta_a_punta(tmp_path, capsys):
    # Hito D con Ollama real: tarda varios minutos (una llamada por oferta).
    config = Config()
    llm = OllamaLLM(resolver_modelo(None, config), resolver_url(None), config.num_ctx, config.num_predict)
    try:
        llm.comprobar()
    except ErrorOllama as error:
        pytest.skip(f"Ollama no disponible: {error}")
    codigo = main(["evaluar", str(EJEMPLO), "--perfil", str(PERFIL_EJEMPLO), "--salida", str(tmp_path)])
    salida = capsys.readouterr()
    assert codigo in (0, 1), salida.err
    archivos = sorted(tmp_path.iterdir())
    assert [p.suffix for p in archivos] == [".json", ".md"]
    Ejecucion.model_validate_json(archivos[0].read_text(encoding="utf-8"))


def test_minimo_caracteres_del_toml_en_evaluar(tmp_path, capsys, sin_entorno_ollama):
    # `minimo_caracteres_oferta` del TOML se aplica a la separación de `evaluar` (RF-06, diseño §5).
    cuerpo = "Puesto de soporte técnico en la empresa ficticia Pizarral Redes. Se pide experiencia con Linux. "
    texto = (cuerpo * 5)[:400]
    ofertas = tmp_path / "ofertas.txt"
    ofertas.write_text(f"=== EMPRESA: Pizarral Redes ===\n{texto}\n", encoding="utf-8")
    respuesta = json.dumps(
        {
            "puesto": "soporte técnico",
            "requisitos": [{"cita": "experiencia con Linux", "tipo": "obligatorio", "categoria": "tecnologia"}],
        },
        ensure_ascii=False,
    )

    def respuestas(sistema: str, usuario: str, esquema: dict) -> str:
        return respuesta

    argumentos = [str(ofertas), "--perfil", str(PERFIL_EJEMPLO)]

    # Con el valor por defecto (300), 400 caracteres no dan aviso.
    codigo = evaluar_cli([*argumentos, "--salida", str(tmp_path / "a")], respuestas=respuestas)
    salida = capsys.readouterr()
    assert codigo == 0, salida.err
    assert "Posiblemente cortada" not in salida.out

    # Con `minimo_caracteres_oferta = 500`, sí.
    toml = tmp_path / "config.toml"
    toml.write_text("minimo_caracteres_oferta = 500\n", encoding="utf-8")
    codigo = evaluar_cli([*argumentos, "--salida", str(tmp_path / "b"), "--config", str(toml)], respuestas=respuestas)
    salida = capsys.readouterr()
    assert codigo == 0, salida.err
    assert "Posiblemente cortada: tiene 400 caracteres (mínimo 500)." in salida.out
    ejecucion = Ejecucion.model_validate_json((tmp_path / "b" / f"{BASE}.json").read_text(encoding="utf-8"))
    assert any("mínimo 500" in aviso.mensaje for aviso in ejecucion.separacion.ofertas[0].avisos)


def test_cp243_evaluar_sin_cabecera_pregunta_la_empresa(tmp_path, capsys, sin_entorno_ollama):
    # RF-98: la empresa aceptada llega a la separación y a la oferta evaluada del JSON.
    ofertas = tmp_path / "ofertas.txt"
    ofertas.write_text("Puesto en Nubaria Datos.\n-----\nPuesto sin nombre de empresa.\n", encoding="utf-8")

    def respuestas(sistema: str, usuario: str, esquema: dict) -> str:
        if sistema == PROMPT_EMPRESA:
            return json.dumps({"empresa": "Nubaria Datos"})
        return json.dumps({"puesto": "Puesto", "requisitos": []})

    creados: list = []
    salida_dir = tmp_path / "resultados"
    argumentos = [str(ofertas), "--perfil", str(PERFIL_EJEMPLO), "--salida", str(salida_dir)]
    evaluar_cli(argumentos, creados, respuestas=respuestas)
    salida = capsys.readouterr()
    assert creados[0][2].llamadas == 4  # por cada oferta: la empresa y la extracción
    assert "[1/2] Nubaria Datos" in salida.out
    assert "[2/2] Desconocida" in salida.out
    ejecucion = Ejecucion.model_validate_json((salida_dir / f"{BASE}.json").read_text(encoding="utf-8"))
    esperadas = ["Nubaria Datos", "Desconocida"]
    assert [o.empresa for o in ejecucion.separacion.ofertas] == esperadas
    assert [o.comparada.extraida.oferta.empresa for o in ejecucion.ofertas] == esperadas
