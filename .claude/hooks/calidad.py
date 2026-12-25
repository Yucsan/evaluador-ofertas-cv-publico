"""Stop y SubagentStop: `pytest` y `ruff check` de todo el proyecto.

Si algo falla, bloquea el final del turno (código 2) y le pasa el error a Claude.
Si el turno ya se bloqueó una vez (`stop_hook_active`), deja terminar para no
entrar en bucle. Antes de T01 (sin pyproject.toml) no hace nada.
Si existe web/package.json, también ejecuta `tsc --noEmit` y `vitest run` en web/.
Los tests marcados `ollama` no se ejecutan aquí: son lentos y necesitan Ollama.
"""

import os
import shutil

from _comun import RAIZ, bloquear, ejecutar, leer_entrada, python_proyecto, tiene_modulo

SIN_TESTS = 5  # código de pytest cuando no encuentra ningún test
LINEAS_MAX = 40  # solo las últimas líneas de la salida, para no gastar contexto


def cola(salida: str) -> str:
    lineas = salida.splitlines()
    if len(lineas) <= LINEAS_MAX:
        return salida
    return f"(… {len(lineas) - LINEAS_MAX} líneas omitidas)\n" + "\n".join(lineas[-LINEAS_MAX:])


def npx() -> str | None:
    """Ruta de npx; en Windows, Node puede no estar en el PATH del hook."""
    nodo = r"C:\Program Files\nodejs"
    ruta = os.environ.get("PATH", "")
    if os.path.isdir(nodo):
        ruta = ruta + os.pathsep + nodo
    return shutil.which("npx", path=ruta)


def comprobar_web(errores: list[str]) -> None:
    """Si existe web/package.json: `tsc --noEmit` y `vitest run` en web/ (RF-72)."""
    web = RAIZ / "web"
    if not (web / "package.json").exists():
        return
    comando = npx()
    if comando is None:
        errores.append("Hook de calidad: hay web/package.json pero no se encuentra npx (instala Node).")
        return
    if not (web / "node_modules").exists():
        errores.append("Hook de calidad: falta web/node_modules; ejecuta `npm install` en web/.")
        return
    for nombre, args in (("tsc --noEmit", ["tsc", "--noEmit"]), ("vitest run", ["vitest", "run"])):
        codigo, salida = ejecutar([comando, *args], timeout=240, cwd=web)
        if codigo != 0:
            errores.append(f"{nombre} (web/) falla:\n{cola(salida)}")


def main() -> None:
    entrada = leer_entrada()
    if entrada.get("stop_hook_active"):
        return
    if not (RAIZ / "pyproject.toml").exists():
        return

    python = python_proyecto()
    faltan = [m for m in ("pytest", "ruff") if not tiene_modulo(python, m)]
    if faltan:
        bloquear(
            f"Hook de calidad: falta {', '.join(faltan)} en {python}. "
            'Crea .venv e instala las dependencias: pip install -e ".[dev]"'
        )

    errores = []
    codigo, salida = ejecutar([python, "-m", "pytest", "-q", "-m", "not ollama", "-p", "no:cacheprovider"])
    if codigo not in (0, SIN_TESTS):
        errores.append(f"pytest falla:\n{cola(salida)}")

    codigo, salida = ejecutar([python, "-m", "ruff", "check", "--output-format", "concise", "."], timeout=60)
    if codigo != 0:
        errores.append(f"ruff check falla:\n{cola(salida)}")

    comprobar_web(errores)

    if errores:
        bloquear("Hook de calidad: corrige esto antes de terminar.\n\n" + "\n\n".join(errores))


if __name__ == "__main__":
    main()
