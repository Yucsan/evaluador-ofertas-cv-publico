"""Utilidades compartidas por los hooks de Claude Code (specs/pipeline.md, sección 3)."""

import json
import os
import subprocess
import sys
from pathlib import Path

# Los mensajes llevan tildes: forzamos UTF-8 también en la consola de Windows.
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

RAIZ = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
MAX_LINEAS = 60


def leer_entrada() -> dict:
    """Lee el JSON que Claude Code pasa al hook por la entrada estándar."""
    try:
        return json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return {}


def python_proyecto() -> str:
    """Python de .venv si existe (Windows o Linux); si no, el que ejecuta el hook."""
    for candidato in (RAIZ / ".venv" / "Scripts" / "python.exe", RAIZ / ".venv" / "bin" / "python"):
        if candidato.exists():
            return str(candidato)
    return sys.executable


def tiene_modulo(python: str, modulo: str) -> bool:
    resultado = subprocess.run(
        [python, "-c", f"import {modulo}"], cwd=RAIZ, capture_output=True
    )
    return resultado.returncode == 0


def ejecutar(args: list[str], timeout: int = 280, cwd: Path | None = None) -> tuple[int, str]:
    """Ejecuta un comando (por defecto en la raíz del proyecto) y devuelve (código, últimas líneas de la salida)."""
    resultado = subprocess.run(
        args, cwd=cwd or RAIZ, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout
    )
    lineas = (resultado.stdout + resultado.stderr).strip().splitlines()
    return resultado.returncode, "\n".join(lineas[-MAX_LINEAS:])


def bloquear(mensaje: str) -> None:
    """Código 2: Claude Code bloquea la acción y le pasa el mensaje a Claude."""
    print(mensaje, file=sys.stderr)
    sys.exit(2)
