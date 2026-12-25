"""Informe de la fase 2: métricas automáticas y juicio de Claude (RF-74, RF-76, RF-77, RF-78; diseño_fase2 §3).

    python backend/scripts/evaluar_fase2.py JUICIOS.yaml --resultados CARPETA_FASE2 --salida CARPETA
        [--acuerdo N/M] [--forzar]

JUICIOS.yaml es el `evaluacion_fase2_<conjunto>.yaml` que escribe Claude (RF-75); de él sale el nombre del
conjunto (desarrollo o prueba, D36). CARPETA_FASE2 es la carpeta de salida de `generar`. `--acuerdo 4/5`
apunta en el informe cuántas de las cartas revisadas por el usuario coinciden con el juicio (RF-78).

CARPETA no puede estar dentro de este repositorio: el JSON lleva empresas y frases reales y va al repo privado
de datos. Antes de calcular se comprueba que se puede escribir en CARPETA y que los archivos no existen.

Escribe `informe_fase2_<conjunto>_<AAAAMMDD_HHMMSS>.json` (detalle, para el repo privado) y `.md` (solo cifras).
No sobrescribe nada salvo con --forzar.

Código de salida: 0 si todo va bien; 1 si hay errores; 2 si los argumentos no son válidos.
"""

import argparse
import errno
import re
import sys
import tempfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from evaluador.cli import configurar_salida
from evaluador.fase2.evaluacion import (
    ErrorJuicios,
    InformeFase2,
    ResultadoOferta,
    calcular_informe,
    cargar_juicios,
    cargar_resultados,
    formatear_markdown_fase2,
)
from evaluador.salida import buscar_raiz, dentro_del_repo

SALIDA_OK = 0
SALIDA_ERROR = 1

RAIZ_REPO = buscar_raiz(Path(__file__).resolve().parent)

CargarResultados = Callable[[Path], list[ResultadoOferta]]


def nombre_base(conjunto: str, momento: datetime) -> str:
    seguro = re.sub(r"[^A-Za-z0-9._-]+", "-", conjunto).strip("-") or "conjunto"
    return f"informe_fase2_{seguro}_{momento:%Y%m%d_%H%M%S}"


def rutas_salida(carpeta: Path, base: str) -> list[Path]:
    return [carpeta / f"{base}.json", carpeta / f"{base}.md"]


def preparar_salida(carpeta: Path, base: str, forzar: bool) -> None:
    """Crea la carpeta y comprueba que se puede escribir y que no se pisa nada (`FileExistsError`, `OSError`)."""
    if not forzar:
        existentes = [ruta for ruta in rutas_salida(carpeta, base) if ruta.exists()]
        if existentes:
            raise FileExistsError(existentes[0])
    try:
        carpeta.mkdir(parents=True, exist_ok=True)
    except FileExistsError:
        raise NotADirectoryError(errno.ENOTDIR, "hay un archivo donde debería ir una carpeta", str(carpeta)) from None
    with tempfile.TemporaryFile(dir=carpeta):
        pass


def escribir_salidas(informe: InformeFase2, carpeta: Path, base: str, forzar: bool) -> list[Path]:
    rutas = rutas_salida(carpeta, base)
    contenidos = [informe.model_dump_json(indent=2) + "\n", formatear_markdown_fase2(informe)]
    for ruta, contenido in zip(rutas, contenidos, strict=True):
        with ruta.open("w" if forzar else "x", encoding="utf-8", newline="\n") as archivo:
            archivo.write(contenido)
    return rutas


def _intentar(accion: Callable[[], object], carpeta: Path) -> int:
    try:
        accion()
    except FileExistsError as error:
        existente = error.filename or error.args[0]
        print(
            f"Error: el archivo '{existente}' ya existe y no se sobrescribe. Usa --forzar para reemplazarlo.",
            file=sys.stderr,
        )
        return SALIDA_ERROR
    except OSError as error:
        print(
            f"Error: no se puede escribir en la carpeta de salida '{carpeta}' ({error.strerror or error}).",
            file=sys.stderr,
        )
        return SALIDA_ERROR
    return SALIDA_OK


def _acuerdo(texto: str) -> tuple[int, int]:
    """`N/M` con 0 ≤ N ≤ M y M ≥ 1."""
    coincide = re.fullmatch(r"(\d+)/(\d+)", texto.strip())
    if coincide is None or not (0 <= int(coincide[1]) <= int(coincide[2])) or int(coincide[2]) < 1:
        raise argparse.ArgumentTypeError("tiene que ser N/M, con N entre 0 y M (por ejemplo, 4/5)")
    return int(coincide[1]), int(coincide[2])


def crear_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="evaluar_fase2.py", description="Informe de la fase 2: métricas automáticas y juicio de Claude."
    )
    parser.add_argument("juicios", type=Path, metavar="JUICIOS.yaml", help="juicio de Claude (RF-75)")
    parser.add_argument("--resultados", type=Path, required=True, metavar="CARPETA_FASE2", help="carpeta de `generar`")
    parser.add_argument("--salida", type=Path, required=True, metavar="CARPETA", help="carpeta del informe")
    parser.add_argument("--acuerdo", type=_acuerdo, metavar="N/M", help="acuerdo del usuario con el juicio (RF-78)")
    parser.add_argument("--forzar", action="store_true", help="sobrescribe el informe si ya existe")
    return parser


def main(
    argv: list[str] | None = None,
    cargar: CargarResultados = cargar_resultados,
    ahora: Callable[[], datetime] = datetime.now,
) -> int:
    """Punto de entrada. `cargar` y `ahora` se sustituyen en los tests."""
    args = crear_parser().parse_args(argv)

    try:
        juicios = cargar_juicios(args.juicios)
    except ErrorJuicios as error:
        n = len(error.errores)
        print(
            f"Error: el archivo de juicios '{args.juicios}' tiene {'1 error' if n == 1 else f'{n} errores'}:",
            file=sys.stderr,
        )
        for mensaje in error.errores:
            print(f"  - {mensaje}", file=sys.stderr)
        return SALIDA_ERROR

    if dentro_del_repo(args.salida, RAIZ_REPO):
        print(
            f"Error: la carpeta de salida '{args.salida}' está dentro del repositorio ({RAIZ_REPO}). "
            "El JSON lleva empresas y frases reales: guárdalo en el repo privado de datos.",
            file=sys.stderr,
        )
        return SALIDA_ERROR

    momento = ahora().replace(microsecond=0)
    base = nombre_base(juicios.conjunto, momento)
    if (codigo := _intentar(lambda: preparar_salida(args.salida, base, args.forzar), args.salida)) != SALIDA_OK:
        return codigo

    try:
        resultados = cargar(args.resultados)
    except (OSError, ValueError) as error:
        print(f"Error: no se pueden leer los resultados de '{args.resultados}': {error}", file=sys.stderr)
        return SALIDA_ERROR

    informe = calcular_informe(resultados, juicios, ahora=momento, acuerdo=args.acuerdo)
    rutas: list[Path] = []
    if (
        codigo := _intentar(
            lambda: rutas.extend(escribir_salidas(informe, args.salida, base, args.forzar)), args.salida
        )
    ) != SALIDA_OK:
        return codigo

    print(formatear_markdown_fase2(informe), end="")
    print()
    for ruta in rutas:
        print(f"Escrito: {ruta}")
    return SALIDA_OK


if __name__ == "__main__":
    configurar_salida()
    sys.exit(main())
