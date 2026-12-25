"""Plantilla y validación de `anotaciones.yaml` (RF-17, diseño §6).

Dos modos, excluyentes:

    python backend/scripts/plantilla_anotaciones.py OFERTAS.txt --salida anotaciones.yaml [--forzar]
        Separa OFERTAS.txt con el bloque 1 y escribe la plantilla: por cada oferta
        válida, `numero`, `empresa`, `puesto: ''` y `requisitos: []`. No sugiere
        ningún requisito. Si la salida ya existe, no la toca salvo con --forzar,
        para no perder anotaciones hechas a mano.

    python backend/scripts/plantilla_anotaciones.py --validar anotaciones.yaml
        Comprueba un archivo de anotaciones y muestra todos los errores.

Código de salida: 0 si todo va bien; 1 si hay errores; 2 si los argumentos no son válidos.
"""

import argparse
import os
import sys
from pathlib import Path
from typing import get_args

import yaml
from evaluador.cli import ErrorArchivo, configurar_salida, leer_archivo_ofertas
from evaluador.evaluacion import ErrorAnotaciones, cargar_anotaciones
from evaluador.modelos import CategoriaRequisito, Separacion, TipoRequisito
from evaluador.separacion import separar

SALIDA_OK = 0
SALIDA_ERROR = 1

CABECERA = f"""\
# Anotaciones del conjunto de evaluación (RF-17, diseño §6).
# Por cada oferta, copia el puesto del texto y añade sus requisitos, con la cita copiada literalmente:
#   requisitos:
#     - cita: "texto copiado de la oferta"
#       tipo: obligatorio
#       categoria: tecnologia
# tipo: {" | ".join(get_args(TipoRequisito))}
# categoria: {" | ".join(get_args(CategoriaRequisito))}
# Para comprobarlo: python backend/scripts/plantilla_anotaciones.py --validar ESTE_ARCHIVO
"""


class _Dumper(yaml.SafeDumper):
    """Indenta los elementos de las listas (`  - numero: 1`), como en el ejemplo de diseño §6."""

    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        return super().increase_indent(flow, False)


def ruta_relativa(ofertas: Path, salida: Path) -> str:
    """Ruta del archivo de ofertas respecto a la carpeta de la salida, con `/`.

    Si no hay ruta relativa posible (en Windows, otra unidad), se usa la absoluta.
    """
    destino = ofertas.resolve()
    try:
        return Path(os.path.relpath(destino, salida.resolve().parent)).as_posix()
    except ValueError:
        return destino.as_posix()


def generar_plantilla(separacion: Separacion, archivo_ofertas: str) -> str:
    """Texto YAML de la plantilla: una entrada vacía por cada oferta válida, en orden."""
    datos = {
        "archivo_ofertas": archivo_ofertas,
        "ofertas": [
            {"numero": oferta.numero, "empresa": oferta.empresa, "puesto": "", "requisitos": []}
            for oferta in separacion.ofertas
        ],
    }
    cuerpo = yaml.dump(datos, Dumper=_Dumper, allow_unicode=True, sort_keys=False, default_flow_style=False)
    return CABECERA + cuerpo


def comando_plantilla(ofertas: Path, salida: Path, forzar: bool) -> int:
    try:
        separacion = separar(leer_archivo_ofertas(ofertas))
    except ErrorArchivo as error:
        print(f"Error: {error}", file=sys.stderr)
        return SALIDA_ERROR
    if not separacion.ofertas:
        print(f"Error: no hay ninguna oferta válida en '{ofertas}'.", file=sys.stderr)
        return SALIDA_ERROR

    texto = generar_plantilla(separacion, ruta_relativa(ofertas, salida))
    try:
        # Modo "x": falla si el archivo existe, también si aparece entre la comprobación y la escritura.
        with salida.open("w" if forzar else "x", encoding="utf-8", newline="\n") as archivo:
            archivo.write(texto)
    except FileExistsError:
        print(
            f"Error: el archivo '{salida}' ya existe y no se sobrescribe, para no perder las anotaciones. "
            "Usa --forzar si de verdad quieres reemplazarlo.",
            file=sys.stderr,
        )
        return SALIDA_ERROR
    except OSError as error:
        print(f"Error: no se puede escribir '{salida}' ({error.strerror or error}).", file=sys.stderr)
        return SALIDA_ERROR

    print(f"Plantilla creada: {salida} ({len(separacion.ofertas)} ofertas).")
    for descartada in separacion.descartadas:
        empresa = descartada.empresa or "(sin empresa)"
        print(f"    no incluida: oferta {descartada.numero} ({empresa}), descartada: {descartada.motivo}")
    return SALIDA_OK


def comando_validar(ruta: Path) -> int:
    try:
        anotaciones, _ = cargar_anotaciones(ruta)
    except ErrorAnotaciones as error:
        n = len(error.errores)
        cantidad = "1 error" if n == 1 else f"{n} errores"
        print(f"Error: el archivo de anotaciones '{ruta}' tiene {cantidad}:", file=sys.stderr)
        for mensaje in error.errores:
            print(f"  - {mensaje}", file=sys.stderr)
        return SALIDA_ERROR
    requisitos = sum(len(oferta.requisitos) for oferta in anotaciones.ofertas)
    print(f"Anotaciones correctas: {len(anotaciones.ofertas)} ofertas y {requisitos} requisitos.")
    return SALIDA_OK


def crear_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plantilla_anotaciones.py",
        description="Genera la plantilla vacía de anotaciones.yaml o valida un archivo de anotaciones.",
    )
    parser.add_argument("ofertas", type=Path, nargs="?", metavar="OFERTAS.txt", help="archivo de ofertas en UTF-8")
    parser.add_argument("--salida", type=Path, metavar="ANOTACIONES.yaml", help="archivo de plantilla que se crea")
    parser.add_argument("--forzar", action="store_true", help="sobrescribe la salida si ya existe")
    parser.add_argument("--validar", type=Path, metavar="ANOTACIONES.yaml", help="valida un archivo de anotaciones")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = crear_parser()
    args = parser.parse_args(argv)
    if args.validar is not None:
        if args.ofertas is not None or args.salida is not None or args.forzar:
            parser.error("--validar no se combina con OFERTAS.txt, --salida ni --forzar.")
        return comando_validar(args.validar)
    if args.ofertas is None or args.salida is None:
        parser.error("indica OFERTAS.txt y --salida para crear la plantilla, o --validar ANOTACIONES.yaml.")
    return comando_plantilla(args.ofertas, args.salida, args.forzar)


if __name__ == "__main__":
    configurar_salida()
    sys.exit(main())
