"""Bloques 2 a 4 sobre ofertas ya separadas, compartidos por `evaluar` y por la web (diseño §5, RF-99)."""

from collections.abc import Callable
from datetime import date, datetime

from evaluador.comparacion import comparar
from evaluador.config import Config
from evaluador.extraccion import extraer, identificar_empresa
from evaluador.llm import LLM
from evaluador.modelos import Ejecucion, OfertaEvaluada, OfertaExtraida, OfertaSeparada, Perfil, Separacion
from evaluador.salida import config_usada
from evaluador.semaforo import evaluar


def evaluar_ofertas(
    separacion: Separacion,
    perfil: Perfil,
    config: Config,
    llm: LLM,
    hoy: date | None,
    al_empezar: Callable[[int, int, OfertaSeparada], None],
    al_terminar: Callable[[OfertaExtraida, OfertaEvaluada], None] | None = None,
) -> list[OfertaEvaluada]:
    """Evalúa las ofertas de una en una. Actualiza en `separacion` la empresa de las que no tenían cabecera."""
    evaluadas: list[OfertaEvaluada] = []
    total = len(separacion.ofertas)
    for posicion, oferta in enumerate(separacion.ofertas, start=1):
        # RF-98: sin cabecera, antes se pregunta la empresa; el resumen y el JSON usan la respuesta.
        oferta = separacion.ofertas[posicion - 1] = identificar_empresa(oferta, llm, config)
        al_empezar(posicion, total, oferta)
        extraida = extraer(oferta, llm, config)
        evaluada = evaluar(comparar(extraida, perfil, config, llm, hoy), config)
        if al_terminar is not None:
            al_terminar(extraida, evaluada)
        evaluadas.append(evaluada)
    return evaluadas


def crear_ejecucion(
    momento: datetime,
    llm: LLM,
    config: Config,
    nombre_perfil: str,
    separacion: Separacion,
    evaluadas: list[OfertaEvaluada],
) -> Ejecucion:
    """El contenido del JSON de resultados (RF-29). `config.comparacion` es el modo usado."""
    return Ejecucion(
        fecha=momento.isoformat(),
        modelo=llm.nombre,
        modo_comparacion=config.comparacion,
        perfil=nombre_perfil,
        config=config_usada(config),
        separacion=separacion,
        ofertas=evaluadas,
    )
