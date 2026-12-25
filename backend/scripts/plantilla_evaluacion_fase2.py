"""Plantilla vacía del juicio de Claude para la fase 2 (RF-75; diseño_fase2 §3, bloque 6).

    python backend/scripts/plantilla_evaluacion_fase2.py --resultados CARPETA_FASE2 --conjunto NOMBRE
        --salida evaluacion_fase2_NOMBRE.yaml [--forzar]

Lista las ofertas generadas en CARPETA_FASE2 y escribe una entrada vacía por cada una, con las puntuaciones a
`null` (el archivo no valida hasta que Claude las rellena). Si la salida ya existe no se toca salvo con
--forzar, para no perder juicios hechos. La salida no puede estar dentro de este repositorio (lleva empresas).

Código de salida: 0 si todo va bien; 1 si hay errores; 2 si los argumentos no son válidos.
"""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from evaluador.cli import configurar_salida
from evaluador.fase2.evaluacion import ResultadoOferta, cargar_resultados, plantilla_juicios
from evaluador.salida import buscar_raiz, dentro_del_repo

SALIDA_OK = 0
SALIDA_ERROR = 1

RAIZ_REPO = buscar_raiz(Path(__file__).resolve().parent)


def crear_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plantilla_evaluacion_fase2.py", description="Genera la plantilla vacía del juicio de Claude (RF-75)."
    )
    parser.add_argument("--resultados", type=Path, required=True, metavar="CARPETA_FASE2", help="carpeta de `generar`")
    parser.add_argument("--conjunto", required=True, help="nombre del conjunto (desarrollo o prueba)")
    parser.add_argument("--salida", type=Path, required=True, metavar="JUICIOS.yaml", help="archivo que se crea")
    parser.add_argument("--forzar", action="store_true", help="sobrescribe la salida si ya existe")
    return parser


def main(
    argv: list[str] | None = None,
    cargar: Callable[[Path], list[ResultadoOferta]] = cargar_resultados,
) -> int:
    args = crear_parser().parse_args(argv)
    if dentro_del_repo(args.salida, RAIZ_REPO):
        print(
            f"Error: '{args.salida}' está dentro del repositorio ({RAIZ_REPO}). Guarda el juicio en el repo privado.",
            file=sys.stderr,
        )
        return SALIDA_ERROR
    try:
        resultados = cargar(args.resultados)
    except (OSError, ValueError) as error:
        print(f"Error: no se pueden leer los resultados de '{args.resultados}': {error}", file=sys.stderr)
        return SALIDA_ERROR
    if not resultados:
        print(f"Error: no hay ofertas generadas en '{args.resultados}'.", file=sys.stderr)
        return SALIDA_ERROR

    texto = plantilla_juicios(args.conjunto, [(r.oferta.identificador, r.oferta.empresa) for r in resultados])
    try:
        # Modo "x": falla si el archivo existe, también si aparece entre la comprobación y la escritura.
        with args.salida.open("w" if args.forzar else "x", encoding="utf-8", newline="\n") as archivo:
            archivo.write(texto)
    except FileExistsError:
        print(
            f"Error: el archivo '{args.salida}' ya existe y no se sobrescribe, para no perder los juicios. "
            "Usa --forzar si de verdad quieres reemplazarlo.",
            file=sys.stderr,
        )
        return SALIDA_ERROR
    except OSError as error:
        print(f"Error: no se puede escribir '{args.salida}' ({error.strerror or error}).", file=sys.stderr)
        return SALIDA_ERROR
    print(f"Plantilla creada: {args.salida} ({len(resultados)} ofertas).")
    return SALIDA_OK


if __name__ == "__main__":
    configurar_salida()
    sys.exit(main())
