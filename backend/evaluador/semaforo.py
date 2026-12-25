"""Bloque 4: semáforo de cada oferta (RF-25 a RF-27, diseño §4.7).

El color lo calcula el código con reglas fijas, nunca el LLM (D15):
- Puntuación: sobre los obligatorios, `cumple` = 1, `parcial` = `valor_parcial`,
  `hueco` = 0; suma / número × 100, redondeada a entero. Sin obligatorios, se usan
  los deseables. La puntuación de deseables se calcula aparte y solo desempata.
- Eliminatorio: requisito obligatorio de una categoría de `categorias_eliminatorias`
  en `hueco`. Pone la oferta en rojo sea cual sea la puntuación.
- Gris: oferta no evaluada o sin requisitos. No es un error.

Los umbrales y valores salen de `Config`.
"""

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal

from evaluador.config import Config
from evaluador.modelos import ColorSemaforo, OfertaComparada, OfertaEvaluada, RequisitoComparado

# Orden de la tabla (RF-28): verde, ámbar, rojo y gris.
ORDEN_COLORES: dict[ColorSemaforo, int] = {"verde": 0, "ambar": 1, "rojo": 2, "gris": 3}


def puntuar(requisitos: Iterable[RequisitoComparado], valor_parcial: float) -> int | None:
    """Puntuación de 0 a 100 de unos requisitos, o `None` si no hay ninguno (RF-25).

    Se calcula con `Decimal` y `ROUND_HALF_UP` para que los valores medios suban
    (37,5 → 38); `round()` de Python los llevaría al par (diseño §4.7).
    """
    valores = {"cumple": Decimal(1), "parcial": Decimal(str(valor_parcial)), "hueco": Decimal(0)}
    lista = [valores[r.estado] for r in requisitos]
    if not lista:
        return None
    puntuacion = sum(lista, Decimal(0)) * 100 / len(lista)
    return int(puntuacion.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def evaluar(comparada: OfertaComparada, config: Config) -> OfertaEvaluada:
    """Calcula la puntuación, el color y los eliminatorios de una oferta (RF-25, RF-26)."""
    if comparada.estado == "no_evaluada" or not comparada.requisitos:
        return OfertaEvaluada(comparada=comparada, color="gris")

    obligatorios = [r for r in comparada.requisitos if r.requisito.tipo == "obligatorio"]
    deseables = [r for r in comparada.requisitos if r.requisito.tipo == "deseable"]
    puntuacion_deseables = puntuar(deseables, config.valor_parcial)
    # Sin obligatorios, la puntuación se calcula igual con los deseables (RF-25).
    puntuacion = puntuar(obligatorios, config.valor_parcial) if obligatorios else puntuacion_deseables
    assert puntuacion is not None  # hay al menos un requisito

    eliminatorios = [
        i
        for i, r in enumerate(comparada.requisitos)
        if r.requisito.tipo == "obligatorio"
        and r.estado == "hueco"
        and r.requisito.categoria in config.categorias_eliminatorias
    ]
    huecos_obligatorios = sum(1 for r in obligatorios if r.estado == "hueco")

    color: ColorSemaforo
    if eliminatorios or puntuacion < config.umbral_ambar:
        color = "rojo"
    elif puntuacion >= config.umbral_verde and huecos_obligatorios <= config.max_huecos_verde:
        color = "verde"
    else:
        color = "ambar"

    return OfertaEvaluada(
        comparada=comparada,
        color=color,
        puntuacion=puntuacion,
        puntuacion_deseables=puntuacion_deseables,
        eliminatorios=eliminatorios,
    )


def ordenar(ofertas: Iterable[OfertaEvaluada]) -> list[OfertaEvaluada]:
    """Ordena por color (verde, ámbar, rojo, gris), puntuación y puntuación de deseables, de mayor a menor.

    Sin puntuación (`None`) va detrás. Los empates completos mantienen el orden de entrada.
    """

    def clave(oferta: OfertaEvaluada) -> tuple[int, int, int]:
        puntuacion = -1 if oferta.puntuacion is None else oferta.puntuacion
        deseables = -1 if oferta.puntuacion_deseables is None else oferta.puntuacion_deseables
        return (ORDEN_COLORES[oferta.color], -puntuacion, -deseables)

    return sorted(ofertas, key=clave)


def motivos_eliminatorios(evaluada: OfertaEvaluada) -> list[str]:
    """Texto de cada eliminatorio, para señalarlo como motivo del rojo (RF-26, CP-64)."""
    requisitos = evaluada.comparada.requisitos
    return [
        f"eliminatorio: {requisitos[i].requisito.categoria} obligatorio en hueco: «{requisitos[i].requisito.cita}»"
        for i in evaluada.eliminatorios
    ]


def _por_tipo(requisitos: list[RequisitoComparado]) -> list[RequisitoComparado]:
    """Primero los obligatorios y después los deseables, conservando el orden de la oferta."""
    return [r for r in requisitos if r.requisito.tipo == "obligatorio"] + [
        r for r in requisitos if r.requisito.tipo == "deseable"
    ]


def huecos(evaluada: OfertaEvaluada) -> list[RequisitoComparado]:
    """Huecos de la oferta: primero los obligatorios y después los deseables, con su cita literal (RF-27)."""
    return _por_tipo([r for r in evaluada.comparada.requisitos if r.estado == "hueco"])


def parciales(evaluada: OfertaEvaluada) -> list[RequisitoComparado]:
    """Requisitos en `parcial`, con su justificación íntegra (RF-27), en el mismo orden que los huecos."""
    return _por_tipo([r for r in evaluada.comparada.requisitos if r.estado == "parcial"])
