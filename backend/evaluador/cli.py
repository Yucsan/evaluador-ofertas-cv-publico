"""Línea de comandos del evaluador (diseño §2 y §5).

- `separar`: ejecuta el bloque 1 y muestra el resumen de RF-07.
- `evaluar`: ejecuta los cuatro bloques con progreso, muestra la tabla de RF-28 y
  guarda el JSON y el Markdown de RF-29 en `--salida`.
- `web` (fase 2): abre la web local en 127.0.0.1 para revisar y aprobar (RF-66).
- `generar` (fase 2): prepara las ofertas verdes y ámbar, muestra el resumen de RF-39 y las
  genera hasta dejarlas `en_revision` (RF-64).

Los mensajes de error van por stderr y terminan con un código de salida distinto
de 0 (RF-01, RF-07, RF-10, RF-18, RF-31). Antes de procesar ninguna oferta se
comprueban la configuración, el perfil, el archivo de ofertas, la carpeta de
salida y Ollama.
"""

import argparse
import contextlib
import sys
import webbrowser
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

from evaluador import __version__
from evaluador.api import HOST, crear_app, servir
from evaluador.comparacion import MOTIVO_SIN_REQUISITOS
from evaluador.config import Config, ErrorConfig, cargar_config, resolver_modelo, resolver_url
from evaluador.ejecucion import crear_ejecucion, evaluar_ofertas
from evaluador.fase2.grafo import ContextoGrafo
from evaluador.fase2.servicio import ErrorServicio, abrir
from evaluador.llm import LLM, ErrorOllama, OllamaLLM
from evaluador.modelos import OfertaEvaluada, OfertaExtraida, OfertaSeparada, Separacion
from evaluador.perfil import ErrorPerfil, cargar_perfil
from evaluador.salida import (
    ErrorSalida,
    comprobar_carpeta,
    escribir_resultados,
    formatear_recuento,
    formatear_tabla,
    preparar_carpeta,
    rutas_resultados,
)
from evaluador.separacion import separar

# Códigos de salida.
SALIDA_OK = 0
SALIDA_ERROR = 1


class ErrorArchivo(Exception):
    """El archivo de ofertas no se puede usar (RF-01). El mensaje es para el usuario."""


def leer_archivo_ofertas(ruta: Path) -> str:
    """Lee el archivo de ofertas como UTF-8, con BOM opcional (RF-01).

    Lanza `ErrorArchivo` con un mensaje claro si no existe, no se puede leer,
    no es UTF-8 válido o está vacío (CP-15).
    """
    try:
        datos = ruta.read_bytes()
    except FileNotFoundError:
        raise ErrorArchivo(f"el archivo '{ruta}' no existe.") from None
    except (IsADirectoryError, PermissionError) as error:
        # En Windows, leer una carpeta da PermissionError: se distingue con is_dir().
        if ruta.is_dir():
            raise ErrorArchivo(f"'{ruta}' es una carpeta, no un archivo.") from None
        raise ErrorArchivo(f"no tienes permiso para leer el archivo '{ruta}'.") from error
    except OSError as error:
        motivo = error.strerror or type(error).__name__
        raise ErrorArchivo(f"el archivo '{ruta}' no se puede leer ({motivo}).") from None
    try:
        texto = datos.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ErrorArchivo(
            f"el archivo '{ruta}' no es UTF-8 válido (byte no válido en la posición {error.start}). "
            "Guárdalo con codificación UTF-8."
        ) from None
    if not texto.strip():
        raise ErrorArchivo(f"el archivo '{ruta}' está vacío.")
    return texto


def formatear_resumen(separacion: Separacion) -> str:
    """Resumen de la separación (RF-07): totales, una línea por oferta y avisos generales."""
    lineas = [
        f"Ofertas válidas: {len(separacion.ofertas)}",
        f"Descartadas: {len(separacion.descartadas)}",
    ]
    if separacion.ofertas or separacion.descartadas:
        lineas.append("")
    # Válidas y descartadas juntas, por su número de orden en el archivo.
    filas: list[tuple[int, list[str]]] = []
    for oferta in separacion.ofertas:
        url = "con URL" if oferta.url else "sin URL"
        bloque = [f"[{oferta.numero}] {oferta.empresa} - {url}"]
        bloque += [f"    aviso: {aviso.mensaje}" for aviso in oferta.avisos]
        filas.append((oferta.numero, bloque))
    for descartada in separacion.descartadas:
        empresa = descartada.empresa or "(sin empresa)"
        filas.append((descartada.numero, [f"[{descartada.numero}] {empresa} - DESCARTADA: {descartada.motivo}"]))
    for _, bloque in sorted(filas, key=lambda fila: fila[0]):
        lineas += bloque

    if separacion.avisos_generales:
        lineas += ["", "Avisos generales:"]
        lineas += [f"    aviso: {aviso.mensaje}" for aviso in separacion.avisos_generales]
    return "\n".join(lineas)


def comando_separar(ruta: Path) -> int:
    """Ejecuta el bloque 1 sobre el archivo y muestra el resumen de RF-07."""
    try:
        texto = leer_archivo_ofertas(ruta)
    except ErrorArchivo as error:
        print(f"Error: {error}", file=sys.stderr)
        return SALIDA_ERROR

    separacion = separar(texto)
    print(formatear_resumen(separacion))
    sys.stdout.flush()  # el resumen sale antes que el error, también con la salida por tubería
    if not separacion.ofertas:
        print("Error: no queda ninguna oferta válida en el archivo.", file=sys.stderr)
        return SALIDA_ERROR
    return SALIDA_OK


CreadorLLM = Callable[[str, str, Config], LLM]


def crear_llm_ollama(modelo: str, url: str, config: Config) -> LLM:
    """Crea el cliente de Ollama y comprueba que responde y que el modelo está descargado (RF-10)."""
    llm = OllamaLLM(modelo, url, num_ctx=config.num_ctx, num_predict=config.num_predict)
    llm.comprobar()
    return llm


def _error(mensaje: str) -> int:
    print(f"Error: {mensaje}", file=sys.stderr)
    return SALIDA_ERROR


def mostrar_inicio(posicion: int, total: int, oferta: OfertaSeparada) -> None:
    """Primera mitad de la línea de progreso: la extracción real tarda más de un minuto por oferta."""
    print(f"[{posicion}/{total}] {oferta.empresa}… ", end="", flush=True)


def mostrar_resultado(extraida: OfertaExtraida, evaluada: OfertaEvaluada) -> None:
    """Segunda mitad de la línea de progreso, por ejemplo `extraída (12 requisitos)`.

    Si la comparación con LLM falla, se añade el motivo.
    """
    if extraida.estado == "no_evaluada":
        print(f"no evaluada ({extraida.motivo})", flush=True)
        return
    linea = f"extraída ({len(extraida.requisitos)} requisitos)"
    comparada = evaluada.comparada
    if comparada.estado == "no_evaluada" and comparada.motivo != MOTIVO_SIN_REQUISITOS:
        # Fallo del LLM en la comparación (modo `llm`, RF-23).
        linea += f", comparación no evaluada ({comparada.motivo})"
    print(linea, flush=True)


def comando_evaluar(
    args: argparse.Namespace,
    crear_llm: CreadorLLM,
    ahora: Callable[[], datetime],
    hoy: date | None,
) -> int:
    """Ejecuta los cuatro bloques (diseño §5). Devuelve el código de salida de RF-31."""
    # 1. Comprobaciones que no tardan nada, antes de tocar Ollama ni las ofertas.
    try:
        config = cargar_config(args.config)
    except ErrorConfig as error:
        return _error(str(error))
    if args.perfil is None:
        return _error("falta --perfil PERFIL.yaml: no hay perfil por defecto (RF-18).")
    if args.salida is None:
        return _error("falta --salida CARPETA: indica dónde guardar el JSON y el Markdown (RF-29).")
    modo = args.comparacion or config.comparacion
    config = config.model_copy(update={"comparacion": modo})

    try:
        perfil = cargar_perfil(args.perfil)
    except ErrorPerfil as error:
        return _error(str(error))

    try:
        texto = leer_archivo_ofertas(args.ofertas)
    except ErrorArchivo as error:
        return _error(str(error))
    # El mínimo de caracteres de RF-06 sale del TOML; `separar` (sin --config) usa siempre 300.
    separacion = separar(texto, config.minimo_caracteres_oferta)
    if not separacion.ofertas:
        print(formatear_resumen(separacion))
        sys.stdout.flush()
        return _error("no queda ninguna oferta válida en el archivo.")

    try:
        aviso_carpeta = comprobar_carpeta(args.salida)
    except ErrorSalida as error:
        return _error(str(error))

    # 2. Ollama responde y el modelo está descargado (RF-10, CP-33).
    try:
        llm = crear_llm(resolver_modelo(args.modelo, config), resolver_url(args.ollama_url), config)
    except ErrorOllama as error:
        return _error(str(error))

    # 3. Carpeta de salida lista antes de gastar minutos en el LLM.
    momento = ahora().replace(microsecond=0)
    rutas = rutas_resultados(args.salida, momento)
    try:
        preparar_carpeta(args.salida, rutas)
    except ErrorSalida as error:
        return _error(str(error))
    if aviso_carpeta:
        print(f"Aviso: {aviso_carpeta}", file=sys.stderr)

    # 4. Bloques 2 a 4, oferta a oferta, con progreso.
    print(f"Modelo: {llm.nombre} · comparación: {modo} · perfil: {Path(args.perfil).name}", flush=True)
    evaluadas = evaluar_ofertas(separacion, perfil, config, llm, hoy, mostrar_inicio, mostrar_resultado)
    ejecucion = crear_ejecucion(momento, llm, config, Path(args.perfil).name, separacion, evaluadas)

    # 5. Resumen en la terminal (RF-28) y archivos (RF-29).
    print()
    print(formatear_resumen(separacion))
    print()
    print(formatear_tabla(evaluadas))
    print()
    print(formatear_recuento(evaluadas))
    try:
        escribir_resultados(ejecucion, perfil, rutas)
    except ErrorSalida as error:
        sys.stdout.flush()
        return _error(str(error))
    print()
    for ruta in rutas:
        print(f"Escrito: {ruta}")
    sys.stdout.flush()

    # RF-31: 0 si al menos una oferta tiene color verde, ámbar o rojo.
    if all(e.color == "gris" for e in evaluadas):
        return _error("no se ha podido evaluar ninguna oferta (todas en gris).")
    return SALIDA_OK


def _numeros(texto: str | None) -> list[int] | None:
    """`--numeros 3,7` como lista de enteros. Lanza `ValueError` si no son números."""
    if texto is None:
        return None
    return [int(trozo) for trozo in texto.split(",") if trozo.strip()]


def formatear_resumen_generar(preparacion, resultado) -> str:
    """Resumen inicial de RF-39: totales, ofertas a procesar, saltadas y avisos."""
    lineas = [
        f"Ofertas en el JSON: {preparacion.total} (verdes: {preparacion.verdes}, ámbar: {preparacion.ambar})",
        f"A procesar: {len(resultado.encoladas) + len(resultado.retomadas)}",
        f"Repetidas (se saltan): {len(preparacion.repetidas)}",
        f"Ya aprobadas (se saltan): {len(preparacion.ya_aprobadas)}",
    ]
    if resultado.omitidas:
        lineas.append(f"Descartadas por el usuario (se saltan, usa --rehacer): {len(resultado.omitidas)}")
    lineas += [f"aviso: {aviso.mensaje}" for aviso in preparacion.avisos_generales]
    for oferta in preparacion.ofertas:
        lineas += [f"aviso [{oferta.numero}] {oferta.empresa}: {aviso.mensaje}" for aviso in oferta.avisos]
    return "\n".join(lineas)


def formatear_tiempos(tiempos: dict | None) -> str:
    """«carta 12,3 s, resumen 4,1 s, exportación –, total 16,4 s» (RF-74, T35). Sin exportar, la exportación es «–»."""
    if not tiempos:
        return ""

    def seg(valor: float | None) -> str:
        return "–" if valor is None else f"{valor:.1f} s"

    return (
        f"carta {seg(tiempos['carta'])}, resumen {seg(tiempos['resumen'])}, "
        f"exportación {seg(tiempos['exportacion'])}, total {seg(tiempos['total'])}"
    )


def _mostrar_avisos_perfil(servicio) -> None:
    """Imprime los avisos de los enfoques del perfil (RF-88) en la salida de errores."""
    for aviso in servicio.avisos_perfil():
        print(f"Aviso del perfil [{aviso['codigo']}]: {aviso['mensaje']}", file=sys.stderr)


def comando_generar(args: argparse.Namespace, contexto: ContextoGrafo | None) -> int:
    """Subcomando `generar` (RF-64): resumen, comprobación de Ollama, generación y estados finales."""
    # 1. Comprobaciones que no tardan nada, antes de contactar con Ollama (RF-38).
    for valor, opcion in ((args.resultados, "--resultados"), (args.perfil, "--perfil"), (args.salida, "--salida")):
        if valor is None:
            return _error(f"falta {opcion}.")
    try:
        config = cargar_config(args.config)
        numeros = _numeros(args.numeros)
    except ErrorConfig as error:
        return _error(str(error))
    except ValueError:
        return _error("--numeros debe ser una lista de números separados por comas, por ejemplo 3,7.")
    try:
        aviso_carpeta = comprobar_carpeta(args.salida)
    except ErrorSalida as error:
        return _error(str(error))
    if aviso_carpeta:
        print(f"Aviso: {aviso_carpeta}", file=sys.stderr)

    try:
        servicio = abrir(
            args.salida,
            args.perfil,
            args.resultados,
            config=config,
            modelo=args.modelo,
            url=args.ollama_url,
            contexto=contexto,
        )
    except ErrorServicio as error:
        return _error(error.mensaje)
    with servicio:
        _mostrar_avisos_perfil(servicio)
        # 2. Selección y resumen (RF-39). `generar` comprueba Ollama antes de encolar y falla si no responde.
        try:
            resultado = servicio.generar(numeros, args.rehacer)
        except ErrorServicio as error:
            return _error(error.mensaje)
        preparacion = resultado.preparacion
        print(formatear_resumen_generar(preparacion, resultado), flush=True)
        if preparacion.verdes + preparacion.ambar == 0:
            print("No hay ofertas verdes ni ámbar: no hay nada que generar.")
            return SALIDA_OK
        pendientes = servicio.almacen.pendientes()
        if not pendientes:
            print("No hay nada que generar.")
            return SALIDA_OK

        # 3. Ollama ya se comprobó en `servicio.generar`, antes de encolar nada (RF-70, CP-165).

        # 4. Generación, oferta a oferta, con progreso.
        total = len(pendientes)
        hechas = 0

        def progreso(ident: str) -> None:
            nonlocal hechas
            hechas += 1
            fila = next(f for f in servicio.listar() if f["identificador"] == ident)
            motivo = f" ({fila['motivo']})" if fila["motivo"] else ""
            print(
                f"[{hechas}/{total}] {fila['empresa']}… {fila['estado']}{motivo}"
                f" ({formatear_tiempos(servicio.ver(ident)['tiempos'])})",
                flush=True,
            )

        servicio.trabajar_cola(progreso=progreso)

        # 5. Estados finales.
        filas = [f for f in servicio.listar() if f["estado"] is not None]
        print()
        print("Estados:")
        for fila in filas:
            tiempos = servicio.ver(fila["identificador"])["tiempos"]
            detalle = f" ({formatear_tiempos(tiempos)})" if tiempos else ""
            print(f"  [{fila['numero']}] {fila['empresa']}: {fila['estado']}{detalle}")
        if any(f["estado"] == "error" for f in filas):
            return SALIDA_ERROR
        print("La revisión se hace en la web: evaluador web --salida <carpeta>.")
    return SALIDA_OK


def comando_web(args: argparse.Namespace, contexto: ContextoGrafo | None) -> int:
    """Subcomando `web` (RF-66): abre la carpeta, comprueba Ollama (sin bloquear) y sirve la web en 127.0.0.1."""
    if args.salida is None:
        return _error("falta --salida.")
    try:
        config = cargar_config(args.config)
    except ErrorConfig as error:
        return _error(str(error))
    try:
        aviso_carpeta = comprobar_carpeta(args.salida)
    except ErrorSalida as error:
        return _error(str(error))
    if aviso_carpeta:
        print(f"Aviso: {aviso_carpeta}", file=sys.stderr)
    try:
        servicio = abrir(
            args.salida,
            args.perfil,
            args.resultados,
            config=config,
            modelo=args.modelo,
            url=args.ollama_url,
            contexto=contexto,
        )
    except ErrorServicio as error:
        return _error(error.mensaje)
    with servicio:
        _mostrar_avisos_perfil(servicio)
        app = crear_app(servicio)
        try:
            servicio.comprobar_ollama()
        except ErrorOllama as error:
            aviso = f"Ollama no está disponible: se puede revisar y aprobar, pero no generar. {error}"
            app.state.avisos.append(aviso)
            print(f"Aviso: {aviso}", file=sys.stderr)
        puerto = args.puerto or config.puerto
        direccion = f"http://{HOST}:{puerto}"
        print(f"Web en {direccion} (Ctrl+C para cerrar)", flush=True)
        if not args.sin_navegador:  # `abrir.bat` lo abre él cuando la web ya responde (RF-117)
            with contextlib.suppress(Exception):  # abrir el navegador es solo comodidad
                webbrowser.open(direccion)
        try:
            servir(app, puerto)
        except KeyboardInterrupt:
            pass
        except OSError as error:
            return _error(f"no se puede escuchar en el puerto {puerto}: {error}")
    return SALIDA_OK


def crear_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="evaluador", description="Evaluador de ofertas de empleo contra el CV.")
    parser.add_argument("--version", action="version", version=f"evaluador {__version__}")
    subcomandos = parser.add_subparsers(dest="comando", required=True, metavar="COMANDO")

    p_separar = subcomandos.add_parser(
        "separar", help="separa el archivo de ofertas y muestra el resumen, sin usar el LLM"
    )
    p_separar.add_argument("ofertas", type=Path, metavar="OFERTAS.txt", help="archivo de ofertas en UTF-8")

    p_evaluar = subcomandos.add_parser("evaluar", help="evalúa las ofertas contra el perfil y guarda los resultados")
    p_evaluar.add_argument("ofertas", type=Path, metavar="OFERTAS.txt", help="archivo de ofertas en UTF-8")
    # --perfil y --salida son obligatorios, pero se comprueban a mano para dar el mensaje en español (CP-39).
    p_evaluar.add_argument("--perfil", type=Path, metavar="PERFIL.yaml", help="perfil (obligatorio)")
    p_evaluar.add_argument("--salida", type=Path, metavar="CARPETA", help="carpeta de resultados (obligatoria)")
    p_evaluar.add_argument("--modelo", help="modelo de Ollama (por defecto, OLLAMA_MODEL, el TOML o qwen3.5:9b)")
    p_evaluar.add_argument("--ollama-url", metavar="URL", help="URL de Ollama (por defecto, OLLAMA_URL o localhost)")
    p_evaluar.add_argument(
        "--comparacion", choices=["codigo", "llm"], help="modo de comparación (por defecto, el TOML o codigo)"
    )
    p_evaluar.add_argument("--config", type=Path, metavar="CONFIG.toml", help="configuración opcional")

    p_generar = subcomandos.add_parser("generar", help="genera carta y CV de las ofertas verdes y ámbar (fase 2)")
    # Se comprueban a mano para dar el mensaje en español.
    p_generar.add_argument("--resultados", type=Path, metavar="EVALUACION.json", help="JSON de `evaluar` (obligatorio)")
    p_generar.add_argument("--perfil", type=Path, metavar="PERFIL.yaml", help="perfil (obligatorio)")
    p_generar.add_argument("--salida", type=Path, metavar="CARPETA", help="carpeta de salida (obligatoria)")
    p_generar.add_argument("--numeros", metavar="3,7", help="procesa solo estas ofertas, por su número")
    p_generar.add_argument("--rehacer", action="store_true", help="vuelve a generar también las ya aprobadas")
    p_generar.add_argument("--modelo", help="modelo de Ollama (por defecto, OLLAMA_MODEL, el TOML o qwen3.5:9b)")
    p_generar.add_argument("--ollama-url", metavar="URL", help="URL de Ollama (por defecto, OLLAMA_URL o localhost)")
    p_generar.add_argument("--config", type=Path, metavar="CONFIG.toml", help="configuración opcional")

    p_web = subcomandos.add_parser("web", help="abre la web local para revisar y aprobar cartas y CV (fase 2)")
    p_web.add_argument("--salida", type=Path, metavar="CARPETA", help="carpeta de salida (obligatoria)")
    p_web.add_argument("--resultados", type=Path, metavar="EVALUACION.json", help="JSON de `evaluar` (opcional)")
    p_web.add_argument("--perfil", type=Path, metavar="PERFIL.yaml", help="perfil (opcional)")
    p_web.add_argument("--sin-navegador", action="store_true", help="no abre el navegador")
    p_web.add_argument("--puerto", type=int, help="puerto en 127.0.0.1 (por defecto, el TOML o 8000)")
    p_web.add_argument("--modelo", help="modelo de Ollama (por defecto, OLLAMA_MODEL, el TOML o qwen3.5:9b)")
    p_web.add_argument("--ollama-url", metavar="URL", help="URL de Ollama (por defecto, OLLAMA_URL o localhost)")
    p_web.add_argument("--config", type=Path, metavar="CONFIG.toml", help="configuración opcional")
    return parser


def configurar_salida() -> None:
    """Fuerza UTF-8 en stdout y stderr para que tildes y símbolos no fallen en Windows.

    En la consola de Windows Python escribe en Unicode igualmente; esto afecta
    sobre todo a la salida redirigida a un archivo o a una tubería.
    """
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")


def main(
    argv: list[str] | None = None,
    crear_llm: CreadorLLM = crear_llm_ollama,
    ahora: Callable[[], datetime] = datetime.now,
    hoy: date | None = None,
    contexto: ContextoGrafo | None = None,
) -> int:
    """Punto de entrada de la CLI. Devuelve el código de salida.

    `crear_llm`, `ahora`, `hoy` y `contexto` (LLM de `generar`) se sustituyen en los tests (LLM falso, fecha fija).
    """
    args = crear_parser().parse_args(argv)
    if args.comando == "separar":
        return comando_separar(args.ofertas)
    if args.comando == "evaluar":
        return comando_evaluar(args, crear_llm, ahora, hoy)
    if args.comando == "generar":
        return comando_generar(args, contexto)
    if args.comando == "web":
        return comando_web(args, contexto)
    return SALIDA_ERROR  # pragma: no cover (argparse ya exige un subcomando conocido)
