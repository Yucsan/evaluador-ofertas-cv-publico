"""Graba las respuestas reales del evaluador con los datos ficticios, para la demo web (specs/demo.md).

Necesita Ollama con `qwen3.5:9b` y LibreOffice. Escribe `web/demo/datos.json` y `web/demo/publico/archivos/`.

    python backend/scripts/grabar_demo.py
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

from evaluador.fase2.modelos import Decision
from evaluador.fase2.servicio import abrir
from evaluador.separacion import separar

RAIZ = Path(__file__).resolve().parents[2]
EJEMPLOS = RAIZ / "data" / "ejemplos"
DEMO = RAIZ / "web" / "demo"


def grabar(carpeta: Path) -> None:
    perfil = shutil.copy(EJEMPLOS / "perfil_ejemplo.yaml", carpeta / "perfil_ejemplo.yaml")
    texto = (EJEMPLOS / "ofertas_demo.txt").read_text(encoding="utf-8")
    archivos = DEMO / "publico" / "archivos"
    shutil.rmtree(archivos, ignore_errors=True)
    archivos.mkdir(parents=True)

    with abrir(carpeta / "salida", perfil) as servicio:
        print("Evaluando…", flush=True)
        servicio.evaluar(texto)
        servicio.esperar_evaluacion(3600)
        estado = servicio.estado_cola()["evaluacion"]
        if estado["estado"] != "terminada":
            sys.exit(f"La evaluación ha fallado: {estado['error']}")

        sin_generar = {o["identificador"]: servicio.ver(o["identificador"]) for o in servicio.listar()}
        datos = {
            "sesion": {
                "resultados": "evaluacion_demo.json",
                "perfil": "perfil_ejemplo.yaml",
                "falta": [],
                "avisos": [],
                "avisos_perfil": servicio.avisos_perfil(),
            },
            "ofertas": servicio.listar(),
            "separar": {"texto": texto, "respuesta": servicio.separar_ofertas(texto)},
            "proyectos": servicio.proyectos(),
        }

        print("Redactando cartas…", flush=True)
        servicio.generar()
        servicio.trabajar_cola(progreso=lambda ident: print("  hecha", ident, flush=True))
        en_revision = {f["identificador"]: servicio.ver(f["identificador"]) for f in servicio.listar() if f["estado"]}

        aprobadas = {}
        for ident, vista in en_revision.items():
            carta = vista["carta"] or {}
            print("  carta", ident, vista["oferta"]["empresa"], carta.get("estado"), flush=True)
            if vista["estado"] != "en_revision" or carta.get("estado") == "fallida" or carta.get("texto") is None:
                continue  # una carta que el guardián rechaza se queda así: la demo también lo enseña
            aprobadas[ident] = servicio.decidir(ident, Decision(accion="aprobar", confirmar=True))
            for nombre in aprobadas[ident]["exportados"]:
                shutil.copy(servicio.salida / nombre, archivos / nombre)
            print("  aprobada", ident, flush=True)

        datos["vistas"] = {"sin_generar": sin_generar, "en_revision": en_revision, "aprobada": aprobadas}

    assert len(separar(texto).ofertas) == len(datos["ofertas"])
    contenido = json.dumps(datos, ensure_ascii=False, indent=1) + "\n"
    if str(Path.home().name) in contenido:
        sys.exit("Los datos grabados contienen una ruta local: no se guardan.")
    (DEMO / "datos.json").write_text(contenido, encoding="utf-8", newline="\n")
    print(f"Grabado: {len(datos['ofertas'])} ofertas, {len(en_revision)} generadas, {len(aprobadas)} aprobadas.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporal:
        grabar(Path(temporal))
