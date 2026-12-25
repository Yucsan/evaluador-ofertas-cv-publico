"""PreToolUse (Bash): rechaza `git commit` que atribuya autoría a Claude (D8).

Bloquea si el mensaje contiene `Co-Authored-By`, "Generated with", una dirección
de anthropic.com o la palabra "Claude". Se permiten las rutas `.claude/` y
"Claude Code" como nombre de herramienta, porque D8 permite que se vea su uso.
Si el mensaje viene de un archivo (`-F` / `--file`), también lo revisa.
"""

import re
import shlex
from pathlib import Path

from _comun import RAIZ, bloquear, leer_entrada

# `git ... commit` solo cuenta al inicio de un comando: principio de línea o tras ; & | (
# Así no salta con textos que solo mencionan `git commit`.
COMMIT = re.compile(r"(?:^|[;&|(])\s*git\b[^;&|\n]*?\bcommit\b", re.IGNORECASE | re.MULTILINE)
PROHIBIDO = [
    (re.compile(r"co-authored-by", re.IGNORECASE), "Co-Authored-By"),
    (re.compile(r"generated with", re.IGNORECASE), "Generated with"),
    (re.compile(r"anthropic\.com", re.IGNORECASE), "dirección de anthropic.com"),
    (re.compile(r"\bclaude\b", re.IGNORECASE), "la palabra «Claude»"),
]
PERMITIDO = re.compile(r"\.claude\b|claude code", re.IGNORECASE)


def texto_de_archivos(comando: str) -> str:
    """Contenido de los archivos pasados con -F/--file, si existen."""
    try:
        partes = shlex.split(comando, posix=True)
    except ValueError:
        return ""
    textos = []
    for i, parte in enumerate(partes):
        ruta = None
        if parte in ("-F", "--file") and i + 1 < len(partes):
            ruta = partes[i + 1]
        elif parte.startswith("--file="):
            ruta = parte.split("=", 1)[1]
        if ruta and ruta != "-":
            archivo = Path(ruta) if Path(ruta).is_absolute() else RAIZ / ruta
            if archivo.is_file():
                textos.append(archivo.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(textos)


def main() -> None:
    comando = (leer_entrada().get("tool_input") or {}).get("command") or ""
    coincidencia = COMMIT.search(comando)
    if not coincidencia:
        return

    mensaje = comando[coincidencia.end():] + "\n" + texto_de_archivos(comando)
    mensaje = PERMITIDO.sub("", mensaje)
    encontrados = [nombre for patron, nombre in PROHIBIDO if patron.search(mensaje)]
    if encontrados:
        bloquear(
            "Commit rechazado (D8: Claude no firma ni aparece como contribuidor). "
            f"El mensaje contiene: {', '.join(encontrados)}. Quítalo y vuelve a intentarlo."
        )


if __name__ == "__main__":
    main()
