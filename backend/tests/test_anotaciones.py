"""Tests de T05: plantilla y validación de anotaciones (diseño §6, RF-17).

La validación vive en `evaluador.evaluacion` y la plantilla en
`backend/scripts/plantilla_anotaciones.py`. Los archivos de `datos/anotaciones/`
son ficticios: empresas inventadas y dominios de ejemplo.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from evaluador.evaluacion import ErrorAnotaciones, cargar_anotaciones, validar_anotaciones
from evaluador.separacion import separar

DATOS = Path(__file__).parent / "datos" / "anotaciones"
RAIZ = Path(__file__).resolve().parents[2]
SCRIPT = RAIZ / "backend" / "scripts" / "plantilla_anotaciones.py"


def _cargar_script():
    """Importa el script como módulo para llamar a su `main` sin subproceso."""
    spec = importlib.util.spec_from_file_location("plantilla_anotaciones", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _errores(nombre: str) -> list[str]:
    with pytest.raises(ErrorAnotaciones) as info:
        cargar_anotaciones(DATOS / nombre)
    return info.value.errores


def _separacion():
    return separar((DATOS / "ofertas.txt").read_text(encoding="utf-8-sig"))


# --- Validación ------------------------------------------------------------------


def test_anotaciones_validas():
    anotaciones, separacion = cargar_anotaciones(DATOS / "valida.yaml")
    assert anotaciones.archivo_ofertas == "ofertas.txt"
    assert [o.numero for o in anotaciones.ofertas] == [1, 2]
    assert anotaciones.ofertas[0].puesto == "Técnico/a de Soporte Informático"
    assert len(anotaciones.ofertas[0].requisitos) == 3
    assert anotaciones.ofertas[1].requisitos[1].categoria == "certificacion"
    assert [o.numero for o in separacion.ofertas] == [1, 2]


def test_anotaciones_cita_inexistente():
    errores = _errores("cita_inexistente.yaml")
    # Se recogen los dos errores, no solo el primero.
    assert len(errores) == 2
    assert "Oferta 1" in errores[0]
    assert '"Active Directori"' in errores[0]
    assert "no aparece" in errores[0]
    assert "Oferta 2" in errores[1]
    assert '"Nivel B1 de inglés"' in errores[1]


def test_anotaciones_puesto_inexistente():
    # D21: el puesto anotado, si no está vacío, tiene que aparecer en su oferta.
    # Oferta 1: puesto con una palabra que no está en el texto. Oferta 2: puesto vacío, no es error.
    errores = _errores("puesto_inexistente.yaml")
    assert len(errores) == 1
    assert "Oferta 1" in errores[0]
    assert '"Tecnico de Soporte Informatico Senior"' in errores[0]
    assert "puesto" in errores[0]
    assert "no aparece" in errores[0]


def test_anotaciones_numero_equivocado():
    errores = _errores("numero_equivocado.yaml")
    assert len(errores) == 3
    texto = "\n".join(errores)
    assert "Oferta 7" in texto and "no hay ninguna oferta válida con ese número" in texto
    assert "Oferta 3" in texto and "descartada" in texto and "oferta vacía" in texto
    assert "Oferta 1" in texto and "repetida" in texto


def test_anotaciones_empresa_no_coincide():
    errores = _errores("empresa_distinta.yaml")
    # "FERROLAN sistemas" en la oferta 1 se acepta (misma regla que normalizar).
    assert len(errores) == 1
    assert "Oferta 2" in errores[0]
    assert '"Ferrolán Sistemas"' in errores[0]
    assert '"Quintavera Logística"' in errores[0]


def test_anotaciones_tipo_categoria_y_campos_no_validos():
    errores = _errores("valores_no_validos.yaml")
    assert len(errores) == 4
    texto = "\n".join(errores)
    assert "Oferta 1" in texto
    assert "requisitos[0].tipo" in texto and "'obligatoria'" in texto and "obligatorio, deseable" in texto
    assert "requisitos[1].categoria" in texto and "'idiomas'" in texto
    assert "requisitos[2].nota" in texto and "campo no permitido" in texto
    # El error de formato de la oferta 1 no impide comprobar las citas de la oferta 2.
    assert "Oferta 2" in texto and '"no está en la oferta"' in texto


def test_anotaciones_estructura_general():
    separacion = _separacion()
    assert validar_anotaciones([1, 2], separacion) == [
        "El archivo tiene que ser un mapa con las claves archivo_ofertas y ofertas."
    ]
    errores = validar_anotaciones({"ofertas": [{"numero": "uno", "empresa": "Ferrolán Sistemas"}]}, separacion)
    texto = "\n".join(errores)
    assert "archivo_ofertas: falta el campo" in texto
    assert "ofertas[0].numero" in texto and "número entero" in texto
    assert "ofertas[0].puesto: falta el campo" in texto


def test_anotaciones_archivo_ofertas_no_existe(tmp_path):
    anotaciones = tmp_path / "anotaciones.yaml"
    anotaciones.write_text("archivo_ofertas: no_existe.txt\nofertas: []\n", encoding="utf-8")
    with pytest.raises(ErrorAnotaciones) as info:
        cargar_anotaciones(anotaciones)
    assert len(info.value.errores) == 1
    assert "no_existe.txt" in info.value.errores[0]
    assert "no existe" in info.value.errores[0]


def test_anotaciones_yaml_mal_formado(tmp_path):
    anotaciones = tmp_path / "anotaciones.yaml"
    anotaciones.write_text("archivo_ofertas: ofertas.txt\nofertas:\n  - numero: 1\n   empresa: [\n", encoding="utf-8")
    with pytest.raises(ErrorAnotaciones) as info:
        cargar_anotaciones(anotaciones)
    assert "YAML" in info.value.errores[0]
    assert "línea" in info.value.errores[0]


# --- Plantilla -------------------------------------------------------------------


def test_plantilla_contenido(tmp_path):
    shutil.copy(DATOS / "ofertas.txt", tmp_path / "ofertas.txt")
    salida = tmp_path / "anotaciones.yaml"
    codigo = _cargar_script().main([str(tmp_path / "ofertas.txt"), "--salida", str(salida)])
    assert codigo == 0
    texto = salida.read_text(encoding="utf-8")
    assert "Ferrolán Sistemas" in texto  # allow_unicode: sin escapes \xE1
    datos = yaml.safe_load(texto)
    assert list(datos) == ["archivo_ofertas", "ofertas"]
    assert datos["archivo_ofertas"] == "ofertas.txt"
    # La oferta 3 está descartada y no entra; no se sugiere ningún requisito.
    assert datos["ofertas"] == [
        {"numero": 1, "empresa": "Ferrolán Sistemas", "puesto": "", "requisitos": []},
        {"numero": 2, "empresa": "Quintavera Logística", "puesto": "", "requisitos": []},
    ]
    assert [list(o) for o in datos["ofertas"]] == [["numero", "empresa", "puesto", "requisitos"]] * 2
    # La plantilla recién generada es válida.
    anotaciones, _ = cargar_anotaciones(salida)
    assert len(anotaciones.ofertas) == 2


def test_plantilla_ruta_relativa_a_la_salida(tmp_path):
    (tmp_path / "ofertas").mkdir()
    (tmp_path / "anotaciones").mkdir()
    shutil.copy(DATOS / "ofertas.txt", tmp_path / "ofertas" / "lista.txt")
    salida = tmp_path / "anotaciones" / "anotaciones.yaml"
    assert _cargar_script().main([str(tmp_path / "ofertas" / "lista.txt"), "--salida", str(salida)]) == 0
    assert yaml.safe_load(salida.read_text(encoding="utf-8"))["archivo_ofertas"] == "../ofertas/lista.txt"
    cargar_anotaciones(salida)  # se resuelve respecto a la carpeta del YAML


def test_plantilla_no_sobrescribe(tmp_path, capsys):
    shutil.copy(DATOS / "ofertas.txt", tmp_path / "ofertas.txt")
    salida = tmp_path / "anotaciones.yaml"
    salida.write_text("trabajo del usuario\n", encoding="utf-8")
    script = _cargar_script()
    codigo = script.main([str(tmp_path / "ofertas.txt"), "--salida", str(salida)])
    assert codigo != 0
    assert salida.read_text(encoding="utf-8") == "trabajo del usuario\n"
    err = capsys.readouterr().err
    assert "ya existe" in err and "--forzar" in err
    # Con --forzar sí se sobrescribe.
    assert script.main([str(tmp_path / "ofertas.txt"), "--salida", str(salida), "--forzar"]) == 0
    assert "Ferrolán Sistemas" in salida.read_text(encoding="utf-8")


def test_plantilla_archivo_ofertas_inexistente(tmp_path, capsys):
    salida = tmp_path / "anotaciones.yaml"
    codigo = _cargar_script().main([str(tmp_path / "no_existe.txt"), "--salida", str(salida)])
    assert codigo != 0
    assert "no existe" in capsys.readouterr().err
    assert not salida.exists()


def test_validar_por_main(capsys):
    script = _cargar_script()
    assert script.main(["--validar", str(DATOS / "valida.yaml")]) == 0
    assert "correctas" in capsys.readouterr().out
    assert script.main(["--validar", str(DATOS / "cita_inexistente.yaml")]) != 0
    err = capsys.readouterr().err
    assert "2 errores" in err and "Active Directori" in err


def test_script_como_subproceso(tmp_path):
    shutil.copy(DATOS / "ofertas.txt", tmp_path / "ofertas.txt")
    salida = tmp_path / "anotaciones.yaml"
    entorno = {**os.environ, "PYTHONIOENCODING": "utf-8"}

    def ejecutar(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, encoding="utf-8", env=entorno
        )

    generar = ejecutar(str(tmp_path / "ofertas.txt"), "--salida", str(salida))
    assert generar.returncode == 0, generar.stderr
    assert "2 ofertas" in generar.stdout
    assert ejecutar("--validar", str(salida)).returncode == 0

    repetir = ejecutar(str(tmp_path / "ofertas.txt"), "--salida", str(salida))
    assert repetir.returncode != 0 and "ya existe" in repetir.stderr

    con_errores = ejecutar("--validar", str(DATOS / "numero_equivocado.yaml"))
    assert con_errores.returncode != 0
    assert "Oferta 7" in con_errores.stderr
    assert "Traceback" not in con_errores.stderr


def test_script_argumentos_incompatibles(tmp_path):
    # Hay que elegir un modo: generar (OFERTAS.txt --salida) o --validar.
    script = _cargar_script()
    with pytest.raises(SystemExit) as info:
        script.main([])
    assert info.value.code != 0
    with pytest.raises(SystemExit):
        script.main([str(DATOS / "ofertas.txt")])  # falta --salida
    with pytest.raises(SystemExit):
        script.main([str(DATOS / "ofertas.txt"), "--validar", str(DATOS / "valida.yaml")])
