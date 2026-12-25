"""PostToolUse (Edit|Write): `ruff check` del archivo .py recién editado.

Si hay errores, se los devuelve a Claude (código 2) para que los corrija enseguida.
La edición ya está hecha: este hook no la deshace. Si ruff aún no está instalado
(antes de T01), no hace nada.
"""

from pathlib import Path

from _comun import RAIZ, bloquear, ejecutar, leer_entrada, python_proyecto, tiene_modulo


def main() -> None:
    entrada = leer_entrada()
    ruta = (entrada.get("tool_input") or {}).get("file_path") or ""
    if not ruta.endswith(".py"):
        return
    archivo = Path(ruta).resolve()
    if not archivo.exists() or not archivo.is_relative_to(RAIZ.resolve()):
        return

    python = python_proyecto()
    if not tiene_modulo(python, "ruff"):
        return

    codigo, salida = ejecutar([python, "-m", "ruff", "check", "--output-format", "concise", str(archivo)], timeout=60)
    if codigo != 0:
        bloquear(f"ruff encontró errores en {archivo.relative_to(RAIZ.resolve())}:\n{salida}")


if __name__ == "__main__":
    main()
