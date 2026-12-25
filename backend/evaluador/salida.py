"""Salida de `evaluar`: tabla de terminal, JSON y Markdown (RF-28 a RF-30, diseño §4.8).

- Terminal: solo biblioteca estándar, columnas alineadas y colores como emoji.
- Archivos: `evaluacion_AAAAMMDD_HHMMSS.json` (`Ejecucion.model_dump_json`) y
  `evaluacion_AAAAMMDD_HHMMSS.md`, en la carpeta de `--salida`. No se sobrescriben.
- Veracidad (RF-30, D3): el informe solo presenta como cubierto lo que está en
  `cumple` o `parcial`, y siempre con el `id` y la evidencia del perfil.

Carpeta de salida: los resultados reales llevan empresas y citas de ofertas reales
y van al repo privado (RF-29). Dentro de este repositorio solo se admite la
carpeta `resultados/`, que está en `.gitignore` (para la demo con datos ficticios).
"""

import errno
import tempfile
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from evaluador.config import Config
from evaluador.modelos import Aviso, ConfigUsada, Ejecucion, OfertaEvaluada, Perfil, RequisitoComparado
from evaluador.semaforo import ORDEN_COLORES, huecos, motivos_eliminatorios, ordenar, parciales

EMOJI = {"verde": "🟢", "ambar": "🟡", "rojo": "🔴", "gris": "⚪"}
NOMBRE_COLOR = {"verde": "Verde", "ambar": "Ámbar", "rojo": "Rojo", "gris": "Gris"}
COLUMNAS = ("N.º", "Empresa", "Puesto", "Color", "Puntuación", "Huecos oblig.", "Avisos")
ANCHO_EMPRESA = 28
ANCHO_PUESTO = 32
SIN_VALOR = "—"
# Carpeta de este repositorio admitida como salida: está en `.gitignore` (RF-29).
CARPETA_IGNORADA = "resultados"


class ErrorSalida(Exception):
    """La carpeta o los archivos de salida no se pueden usar. El mensaje es para el usuario."""


# --- Carpeta de salida -------------------------------------------------------------


def buscar_raiz(desde: Path) -> Path | None:
    """Primera carpeta, subiendo desde `desde`, que contiene `pyproject.toml` (la raíz de este repositorio)."""
    for carpeta in (desde, *desde.parents):
        if (carpeta / "pyproject.toml").is_file():
            return carpeta
    return None  # pragma: no cover (instalación fuera del repositorio)


RAIZ_REPO = buscar_raiz(Path(__file__).resolve().parent)


def dentro_del_repo(ruta: Path, raiz: Path | None) -> bool:
    """Indica si `ruta` (exista o no) queda dentro de `raiz`."""
    return raiz is not None and ruta.resolve().is_relative_to(raiz.resolve())


def comprobar_carpeta(carpeta: Path, raiz: Path | None = None) -> str | None:
    """Comprueba que la carpeta de salida no está dentro de este repositorio (RF-29).

    Fuera del repositorio devuelve `None`. Dentro de `resultados/` (ignorada por git)
    devuelve un aviso para el usuario. En cualquier otro sitio del repositorio lanza
    `ErrorSalida`. `raiz` es la raíz del repositorio; por defecto, `RAIZ_REPO`.
    """
    raiz = RAIZ_REPO if raiz is None else raiz
    if not dentro_del_repo(carpeta, raiz):
        return None
    assert raiz is not None
    if dentro_del_repo(carpeta, raiz / CARPETA_IGNORADA):
        return (
            f"la carpeta de salida '{carpeta}' está dentro del repositorio, en '{CARPETA_IGNORADA}/' "
            "(ignorada por git). Úsala solo con datos ficticios: los resultados reales van al repo privado de datos."
        )
    raise ErrorSalida(
        f"la carpeta de salida '{carpeta}' está dentro del repositorio ({raiz}). Los resultados llevan empresas "
        f"y citas de las ofertas: guárdalos en el repo privado de datos (o en '{CARPETA_IGNORADA}/' para la demo)."
    )


def rutas_resultados(carpeta: Path, momento: datetime) -> tuple[Path, Path]:
    """Rutas del JSON y del Markdown, con la fecha y la hora en el nombre (RF-29)."""
    base = f"evaluacion_{momento:%Y%m%d_%H%M%S}"
    return carpeta / f"{base}.json", carpeta / f"{base}.md"


def preparar_carpeta(carpeta: Path, rutas: Iterable[Path]) -> None:
    """Crea la carpeta y comprueba, antes de procesar, que se puede escribir y que no se pisa nada.

    Lanza `ErrorSalida` con un mensaje claro.
    """
    for ruta in rutas:
        if ruta.exists():
            raise ErrorSalida(f"el archivo '{ruta}' ya existe y no se sobrescribe.")
    try:
        try:
            carpeta.mkdir(parents=True, exist_ok=True)
        except FileExistsError:
            # En la ruta hay un archivo donde debería ir una carpeta.
            raise NotADirectoryError(errno.ENOTDIR, "hay un archivo donde debería ir una carpeta") from None
        # Prueba de escritura real: en Windows, os.access no es fiable para carpetas.
        with tempfile.TemporaryFile(dir=carpeta):
            pass
    except OSError as error:
        motivo = error.strerror or error
        raise ErrorSalida(f"no se puede escribir en la carpeta de salida '{carpeta}' ({motivo}).") from None


def escribir_resultados(ejecucion: Ejecucion, perfil: Perfil, rutas: tuple[Path, Path]) -> None:
    """Escribe el JSON y el Markdown sin sobrescribir (modo "x"). Lanza `ErrorSalida`."""
    contenidos = (ejecucion.model_dump_json(indent=2) + "\n", formatear_markdown(ejecucion, perfil))
    for ruta, contenido in zip(rutas, contenidos, strict=True):
        try:
            with ruta.open("x", encoding="utf-8", newline="\n") as archivo:
                archivo.write(contenido)
        except FileExistsError:
            raise ErrorSalida(f"el archivo '{ruta}' ya existe y no se sobrescribe.") from None
        except OSError as error:
            motivo = error.strerror or error
            raise ErrorSalida(f"no se puede escribir el archivo '{ruta}' ({motivo}).") from None


def config_usada(config: Config) -> ConfigUsada:
    """Los umbrales y valores del semáforo que se guardan con cada ejecución (RF-29)."""
    return ConfigUsada(
        umbral_verde=config.umbral_verde,
        umbral_ambar=config.umbral_ambar,
        valor_parcial=config.valor_parcial,
        max_huecos_verde=config.max_huecos_verde,
        categorias_eliminatorias=list(config.categorias_eliminatorias),
    )


# --- Datos de cada oferta ------------------------------------------------------------


def avisos_de(evaluada: OfertaEvaluada) -> list[Aviso]:
    """Avisos de la oferta: los del bloque 1, los de la extracción y los de la comparación (D23)."""
    comparada = evaluada.comparada
    extraida = comparada.extraida
    avisos = [*extraida.oferta.avisos, *extraida.avisos]
    for requisito in comparada.requisitos:
        avisos += requisito.avisos
    return avisos


def huecos_obligatorios(evaluada: OfertaEvaluada) -> int:
    return sum(1 for r in huecos(evaluada) if r.requisito.tipo == "obligatorio")


def contar_colores(ofertas: Iterable[OfertaEvaluada]) -> dict[str, int]:
    """Número de ofertas de cada color, en el orden de la tabla (RF-28)."""
    cuenta = dict.fromkeys(ORDEN_COLORES, 0)
    for oferta in ofertas:
        cuenta[oferta.color] += 1
    return cuenta


def formatear_recuento(ofertas: Iterable[OfertaEvaluada]) -> str:
    """Una línea con el número de ofertas de cada color. Las grises no son fallos: no tienen datos."""
    cuenta = contar_colores(ofertas)
    partes = [f"{EMOJI[color]} {NOMBRE_COLOR[color]}: {n}" for color, n in cuenta.items()]
    return " · ".join(partes) + " (gris: no evaluada o sin requisitos)"


def _recortar(texto: str, ancho: int) -> str:
    texto = " ".join(texto.split())
    return texto if len(texto) <= ancho else texto[: ancho - 1] + "…"


def _texto_puntuacion(valor: int | None) -> str:
    return SIN_VALOR if valor is None else str(valor)


def _fila(evaluada: OfertaEvaluada, ancho_empresa: int | None, ancho_puesto: int | None) -> list[str]:
    """Celdas de una oferta en el orden de `COLUMNAS`."""
    extraida = evaluada.comparada.extraida
    empresa, puesto = extraida.oferta.empresa, extraida.puesto or SIN_VALOR
    if ancho_empresa:
        empresa, puesto = _recortar(empresa, ancho_empresa), _recortar(puesto, ancho_puesto or ANCHO_PUESTO)
    gris = evaluada.color == "gris"
    return [
        str(extraida.oferta.numero),
        empresa,
        puesto,
        f"{EMOJI[evaluada.color]} {NOMBRE_COLOR[evaluada.color]}",
        _texto_puntuacion(evaluada.puntuacion),
        SIN_VALOR if gris else str(huecos_obligatorios(evaluada)),
        str(len(avisos_de(evaluada))),
    ]


def formatear_tabla(ofertas: Iterable[OfertaEvaluada]) -> str:
    """Tabla de terminal (RF-28), ordenada por color, puntuación y puntuación de deseables."""
    filas = [list(COLUMNAS)] + [_fila(o, ANCHO_EMPRESA, ANCHO_PUESTO) for o in ordenar(ofertas)]
    anchos = [max(len(fila[i]) for fila in filas) for i in range(len(COLUMNAS))]
    # Los números se alinean a la derecha; los textos, a la izquierda.
    derecha = {0, 4, 5, 6}
    lineas = []
    for fila in filas:
        celdas = [c.rjust(a) if i in derecha else c.ljust(a) for i, (c, a) in enumerate(zip(fila, anchos, strict=True))]
        lineas.append("  ".join(celdas).rstrip())
    lineas.insert(1, "  ".join("-" * a for a in anchos))
    return "\n".join(lineas)


# --- Markdown --------------------------------------------------------------------------


def _celda(texto: str) -> str:
    """Texto apto para una celda de tabla Markdown."""
    return " ".join(texto.split()).replace("|", "\\|")


def _respaldo(requisito: RequisitoComparado, evidencias: dict[str, str]) -> str:
    """`id` y evidencia del perfil de cada elemento que respalda el requisito (RF-30)."""
    partes = []
    for id_ in requisito.ids:
        evidencia = evidencias.get(id_)
        partes.append(f"`{id_}`: {evidencia}" if evidencia else f"`{id_}`: (id no encontrado en el perfil)")
    return "; ".join(partes)


def _cita(requisito: RequisitoComparado, con_tipo: bool = False) -> str:
    r = requisito.requisito
    detalle = f"{r.tipo}, {r.categoria}" if con_tipo else r.categoria
    return f"«{r.cita}» ({detalle})"


def _seccion_oferta(evaluada: OfertaEvaluada, evidencias: dict[str, str]) -> list[str]:
    comparada = evaluada.comparada
    extraida = comparada.extraida
    oferta = extraida.oferta
    titulo = f"## [{oferta.numero}] {oferta.empresa}"
    if extraida.puesto:
        titulo += f" — {extraida.puesto}"
    lineas = [titulo, ""]

    color = f"{EMOJI[evaluada.color]} {NOMBRE_COLOR[evaluada.color]}"
    if evaluada.color == "gris":
        lineas.append(f"**{color}** · sin evaluar: {comparada.motivo or extraida.motivo or 'sin datos'}")
    else:
        resumen = f"**{color}** · puntuación {evaluada.puntuacion}"
        resumen += f" · deseables {_texto_puntuacion(evaluada.puntuacion_deseables)}"
        if evaluada.eliminatorios:
            resumen += " · rojo por eliminatorio"
        lineas.append(resumen)
    if oferta.url:
        lineas += ["", f"URL: {oferta.url}"]

    def bloque(titulo: str, elementos: list[str]) -> None:
        if elementos:
            lineas.extend(["", f"### {titulo}", "", *(f"- {e}" for e in elementos)])

    lista_huecos = huecos(evaluada)
    cumple = [r for r in comparada.requisitos if r.estado == "cumple"]
    cumple = [r for r in cumple if r.requisito.tipo == "obligatorio"] + [
        r for r in cumple if r.requisito.tipo == "deseable"
    ]
    bloque("Eliminatorios", motivos_eliminatorios(evaluada))
    bloque("Huecos obligatorios", [_cita(r) for r in lista_huecos if r.requisito.tipo == "obligatorio"])
    bloque(
        "Parciales",
        [f"{_cita(r, True)}: {r.justificacion} — respaldo: {_respaldo(r, evidencias)}" for r in parciales(evaluada)],
    )
    bloque("Cumple", [f"{_cita(r, True)} — {_respaldo(r, evidencias)}" for r in cumple])
    bloque("Huecos deseables", [_cita(r) for r in lista_huecos if r.requisito.tipo == "deseable"])
    bloque("Avisos", [a.mensaje for a in avisos_de(evaluada)])
    return lineas


def formatear_markdown(ejecucion: Ejecucion, perfil: Perfil) -> str:
    """Informe legible (RF-29): cabecera con los datos de la ejecución, resumen y una sección por oferta.

    Las secciones van en el mismo orden que la tabla. `perfil` aporta la evidencia
    de cada `id` (RF-30).
    """
    c = ejecucion.config
    separacion = ejecucion.separacion
    parcial = f"{c.valor_parcial:g}".replace(".", ",")
    lineas = [
        "# Evaluación de ofertas",
        "",
        f"- Fecha: {ejecucion.fecha}",
        f"- Modelo: {ejecucion.modelo}",
        f"- Comparación: {ejecucion.modo_comparacion}",
        f"- Perfil: {ejecucion.perfil}",
        f"- Umbrales: verde ≥ {c.umbral_verde} (como máximo {c.max_huecos_verde} hueco(s) obligatorio(s)), "
        f"ámbar ≥ {c.umbral_ambar}; parcial = {parcial}; eliminatorias: {', '.join(c.categorias_eliminatorias)}",
        f"- Ofertas: {len(separacion.ofertas)} válidas, {len(separacion.descartadas)} descartadas",
        "",
        "## Resumen",
        "",
        "| " + " | ".join(COLUMNAS) + " |",
        "|" + "|".join("---" for _ in COLUMNAS) + "|",
    ]
    ordenadas = ordenar(ejecucion.ofertas)
    for evaluada in ordenadas:
        lineas.append("| " + " | ".join(_celda(c) for c in _fila(evaluada, None, None)) + " |")
    lineas += ["", formatear_recuento(ordenadas)]

    evidencias = {elemento.id: elemento.evidencia for _, _, elemento in perfil.elementos()}
    for evaluada in ordenadas:
        lineas += ["", *_seccion_oferta(evaluada, evidencias)]
    return "\n".join(lineas) + "\n"
