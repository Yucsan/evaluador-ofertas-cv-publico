"""Punto de entrada: python -m evaluador.

Delega en `cli.main` (diseño §2 y §5):
    python -m evaluador separar OFERTAS.txt
    python -m evaluador evaluar OFERTAS.txt --perfil PERFIL.yaml --salida CARPETA
"""

import sys

from evaluador.cli import configurar_salida, main

if __name__ == "__main__":
    configurar_salida()
    sys.exit(main())
