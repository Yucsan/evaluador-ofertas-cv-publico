"""Métricas de la extracción frente a las anotaciones del usuario (RF-17, diseño §6).

    python backend/scripts/evaluar_extraccion.py ANOTACIONES.yaml --salida CARPETA
        [--modelo NOMBRE] [--ollama-url URL] [--config CONFIG.toml] [--forzar]

El archivo de ofertas es el que indica `archivo_ofertas` dentro de las anotaciones.
Antes de llamar al modelo se validan las anotaciones y se comprueba Ollama. Solo se
extraen las ofertas anotadas (con puesto o con algún requisito); las demás se
cuentan como "sin anotar".

CARPETA no puede estar dentro de este repositorio: el JSON lleva empresas y citas
de ofertas reales y va al repo privado de datos. Antes de extraer (tarda minutos) se
comprueba que se puede escribir en CARPETA y que los archivos de salida no existen.

Escribe en CARPETA dos archivos con la fecha, el modelo y la versión del prompt en
el nombre: `metricas_AAAAMMDD_HHMMSS_<modelo>_<prompt>.json` (detalle por oferta,
para el repo privado) y `.md` (solo cifras). No sobrescribe nada salvo con --forzar.

Precedencia (D22): modelo `--modelo` > `OLLAMA_MODEL` > TOML > defecto;
URL `--ollama-url` > `OLLAMA_URL` > `http://localhost:11434`.

Código de salida: 0 si todo va bien; 1 si hay errores; 2 si los argumentos no son válidos.
"""

import argparse
import errno
import re
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from evaluador.cli import configurar_salida
from evaluador.config import Config, ErrorConfig, cargar_config, resolver_modelo, resolver_url
from evaluador.evaluacion import (
    ErrorAnotaciones,
    Reloj,
    cargar_anotaciones,
    evaluar_extraccion,
    formatear_markdown,
)
from evaluador.llm import LLM, ErrorOllama, OllamaLLM
from evaluador.modelos import InformeMetricas, MetricasOferta, OfertaSeparada
from evaluador.prompts import VERSION_EXTRACCION
from evaluador.salida import buscar_raiz, dentro_del_repo

SALIDA_OK = 0
SALIDA_ERROR = 1

CreadorLLM = Callable[[str, str, Config], LLM]


RAIZ_REPO = buscar_raiz(Path(__file__).resolve().parent)


def crear_llm_ollama(modelo: str, url: str, config: Config) -> LLM:
    """Crea el cliente de Ollama y comprueba que responde y que el modelo está descargado (RF-10)."""
    llm = OllamaLLM(modelo, url, num_ctx=config.num_ctx, num_predict=config.num_predict)
    llm.comprobar()
    return llm


def nombre_base(modelo: str, momento: datetime) -> str:
    """`metricas_AAAAMMDD_HHMMSS_<modelo>_<prompt>`, con el modelo apto para un nombre de archivo."""
    seguro = re.sub(r"[^A-Za-z0-9._-]+", "-", modelo).strip("-") or "modelo"
    return f"metricas_{momento:%Y%m%d_%H%M%S}_{seguro}_{VERSION_EXTRACCION}"


def rutas_salida(carpeta: Path, base: str) -> list[Path]:
    return [carpeta / f"{base}.json", carpeta / f"{base}.md"]


def preparar_salida(carpeta: Path, base: str, forzar: bool) -> None:
    """Crea la carpeta y comprueba, antes de extraer, que se puede escribir y que no se pisa nada.

    Lanza `FileExistsError` (sin `forzar`, si algún archivo existe) u `OSError`.
    """
    if not forzar:
        existentes = [ruta for ruta in rutas_salida(carpeta, base) if ruta.exists()]
        if existentes:
            raise FileExistsError(existentes[0])
    try:
        carpeta.mkdir(parents=True, exist_ok=True)
    except FileExistsError:
        # En la ruta (o en una carpeta de la ruta) hay un archivo: no es un "ya existe" del resultado.
        raise NotADirectoryError(errno.ENOTDIR, "hay un archivo donde debería ir una carpeta", str(carpeta)) from None
    # Prueba de escritura real: en Windows, os.access no es fiable para carpetas.
    with tempfile.TemporaryFile(dir=carpeta):
        pass


def mostrar_progreso(posicion: int, total: int, oferta: OfertaSeparada, metricas: MetricasOferta | None) -> None:
    """Una línea por oferta en la consola: la extracción real tarda más de un minuto por oferta."""
    if metricas is None:
        print(f"[{posicion}/{total}] {oferta.empresa}… ", end="", flush=True)
        return
    if metricas.estado == "no_evaluada":
        print(f"no evaluada ({metricas.motivo}), {metricas.segundos:.1f} s", flush=True)
    else:
        print(f"extraída ({metricas.extraidos} requisitos), {metricas.segundos:.1f} s", flush=True)


def escribir_salidas(informe: InformeMetricas, carpeta: Path, base: str, forzar: bool) -> list[Path]:
    """Escribe el JSON y el Markdown (la carpeta ya está preparada). Lanza `FileExistsError` u `OSError`."""
    rutas = rutas_salida(carpeta, base)
    contenidos = [informe.model_dump_json(indent=2) + "\n", formatear_markdown(informe)]
    for ruta, contenido in zip(rutas, contenidos, strict=True):
        # Modo "x": falla también si el archivo aparece entre la comprobación y la escritura.
        with ruta.open("w" if forzar else "x", encoding="utf-8", newline="\n") as archivo:
            archivo.write(contenido)
    return rutas


def _intentar_escritura(accion: Callable[[Path, str, bool], object], carpeta: Path, base: str, forzar: bool) -> int:
    """Ejecuta `accion(carpeta, base, forzar)` y traduce los errores de archivo a un mensaje y un código de salida."""
    try:
        accion(carpeta, base, forzar)
    except FileExistsError as error:
        existente = error.filename or error.args[0]
        print(
            f"Error: el archivo '{existente}' ya existe y no se sobrescribe. Usa --forzar para reemplazarlo.",
            file=sys.stderr,
        )
        return SALIDA_ERROR
    except OSError as error:
        motivo = error.strerror or error
        print(f"Error: no se puede escribir en la carpeta de salida '{carpeta}' ({motivo}).", file=sys.stderr)
        return SALIDA_ERROR
    return SALIDA_OK


def crear_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="evaluar_extraccion.py",
        description="Calcula las métricas de la extracción frente a las anotaciones (RF-17).",
    )
    parser.add_argument("anotaciones", type=Path, metavar="ANOTACIONES.yaml", help="archivo de anotaciones")
    parser.add_argument("--salida", type=Path, required=True, metavar="CARPETA", help="carpeta de resultados")
    parser.add_argument("--modelo", help="modelo de Ollama (por defecto, OLLAMA_MODEL, el TOML o qwen3.5:9b)")
    parser.add_argument("--ollama-url", metavar="URL", help="URL de Ollama (por defecto, OLLAMA_URL o localhost)")
    parser.add_argument("--config", type=Path, metavar="CONFIG.toml", help="configuración opcional")
    parser.add_argument("--forzar", action="store_true", help="sobrescribe los resultados si ya existen")
    return parser


def main(
    argv: list[str] | None = None,
    crear_llm: CreadorLLM = crear_llm_ollama,
    reloj: Reloj = time.perf_counter,
    ahora: Callable[[], datetime] = datetime.now,
) -> int:
    """Punto de entrada. `crear_llm`, `reloj` y `ahora` se sustituyen en los tests."""
    args = crear_parser().parse_args(argv)

    try:
        config = cargar_config(args.config)
    except ErrorConfig as error:
        print(f"Error: {error}", file=sys.stderr)
        return SALIDA_ERROR

    try:
        anotaciones, separacion = cargar_anotaciones(args.anotaciones)
    except ErrorAnotaciones as error:
        n = len(error.errores)
        cantidad = "1 error" if n == 1 else f"{n} errores"
        print(f"Error: el archivo de anotaciones '{args.anotaciones}' tiene {cantidad}:", file=sys.stderr)
        for mensaje in error.errores:
            print(f"  - {mensaje}", file=sys.stderr)
        return SALIDA_ERROR

    if dentro_del_repo(args.salida, RAIZ_REPO):
        print(
            f"Error: la carpeta de salida '{args.salida}' está dentro del repositorio ({RAIZ_REPO}). "
            "El JSON lleva empresas y citas de ofertas reales: guárdalo en el repo privado de datos.",
            file=sys.stderr,
        )
        return SALIDA_ERROR

    modelo = resolver_modelo(args.modelo, config)
    url = resolver_url(args.ollama_url)
    try:
        llm = crear_llm(modelo, url, config)
    except ErrorOllama as error:
        print(f"Error: {error}", file=sys.stderr)
        return SALIDA_ERROR

    momento = ahora().replace(microsecond=0)
    base = nombre_base(llm.nombre, momento)
    # Antes de extraer: si falla al final, se perderían muchos minutos de extracción.
    if (codigo := _intentar_escritura(preparar_salida, args.salida, base, args.forzar)) != SALIDA_OK:
        return codigo

    print(f"Modelo: {llm.nombre} · prompt: {VERSION_EXTRACCION}")
    informe = evaluar_extraccion(
        anotaciones, separacion, llm, config, reloj=reloj, progreso=mostrar_progreso, ahora=momento
    )
    t = informe.totales
    print(f"Ofertas evaluadas: {t.ofertas_evaluadas} ({t.ofertas_sin_anotar} sin anotar, excluidas).")

    rutas: list[Path] = []
    codigo = _intentar_escritura(lambda *a: rutas.extend(escribir_salidas(informe, *a)), args.salida, base, args.forzar)
    if codigo != SALIDA_OK:
        return codigo

    print()
    print(formatear_markdown(informe), end="")
    print()
    for ruta in rutas:
        print(f"Escrito: {ruta}")
    return SALIDA_OK


if __name__ == "__main__":
    configurar_salida()
    sys.exit(main())
