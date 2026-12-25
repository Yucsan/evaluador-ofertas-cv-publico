"""Bloque 1 de la fase 2: cargar el JSON de `evaluar`, seleccionar y revisar las ofertas (RF-32 a RF-37).

La fase 2 no vuelve a extraer ni a comparar: parte de la `Ejecucion` que ya guardó `evaluar`.
Son funciones puras: no tocan Ollama ni la carpeta de salida.
"""

import hashlib
from collections.abc import Collection, Iterable
from pathlib import Path

from pydantic import ValidationError

from evaluador.fase2.modelos import OfertaFase2, Preparacion, Repetida
from evaluador.modelos import Aviso, Ejecucion, OfertaEvaluada, OfertaSeparada, Perfil, RequisitoComparado
from evaluador.perfil import describir_errores
from evaluador.semaforo import ordenar
from evaluador.texto import normalizar, normalizar_url

COLORES_SELECCIONADOS = ("verde", "ambar")


class ErrorEntrada(Exception):
    """La entrada de la fase 2 no se puede usar. El mensaje es para el usuario."""


def cargar_ejecucion(ruta: str | Path) -> Ejecucion:
    """Lee y valida el JSON de resultados de `evaluar` (RF-32). Lanza `ErrorEntrada`."""
    ruta = Path(ruta)
    try:
        contenido = ruta.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise ErrorEntrada(f"el archivo de resultados '{ruta}' no existe.") from None
    except UnicodeDecodeError as error:
        raise ErrorEntrada(
            f"el archivo '{ruta}' no es UTF-8 válido (byte no válido en la posición {error.start})."
        ) from None
    except OSError as error:
        motivo = error.strerror or type(error).__name__
        raise ErrorEntrada(f"el archivo '{ruta}' no se puede leer ({motivo}).") from None
    try:
        return Ejecucion.model_validate_json(contenido)
    except ValidationError as error:
        detalle = "; ".join(describir_errores(error)[:5])
        raise ErrorEntrada(f"'{ruta}' no es un resultado de `evaluar` válido (Ejecucion): {detalle}") from None


def identificador(oferta: OfertaSeparada) -> str:
    """Identificador estable de una oferta (RF-36): 12 caracteres hexadecimales de un SHA-256.

    Sale de la URL normalizada o, sin URL, de la empresa y el texto normalizados.
    """
    if oferta.url and oferta.url.strip():
        base = normalizar_url(oferta.url)
    else:
        base = normalizar(oferta.empresa) + "\n" + normalizar(oferta.texto)
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:12]


def _revisar_requisitos(
    requisitos: Iterable[RequisitoComparado], perfil: Perfil
) -> tuple[list[RequisitoComparado], list[Aviso]]:
    """Quita los `id` que ya no existen y pasa a `hueco` lo que se queda sin respaldo (RF-34)."""
    existentes = {elemento.id for _, _, elemento in perfil.elementos()}
    revisados: list[RequisitoComparado] = []
    avisos: list[Aviso] = []
    for requisito in requisitos:
        if requisito.estado == "hueco":
            revisados.append(requisito)
            continue
        validos = [id_ for id_ in requisito.ids if id_ in existentes]
        perdidos = [id_ for id_ in requisito.ids if id_ not in existentes]
        cita = requisito.requisito.cita
        if perdidos:
            avisos.append(
                Aviso(
                    codigo="id_inexistente",
                    mensaje=f"«{cita}»: el perfil actual ya no tiene {', '.join(f'`{i}`' for i in perdidos)}.",
                )
            )
        if validos:
            revisados.append(requisito.model_copy(update={"ids": validos}))
        else:
            avisos.append(
                Aviso(
                    codigo="sin_respaldo",
                    mensaje=f"«{cita}» ({requisito.estado}) se queda sin respaldo en el perfil actual y pasa a hueco.",
                )
            )
            revisados.append(requisito.model_copy(update={"estado": "hueco", "ids": []}))
    return revisados, avisos


def _validar_numeros(
    numeros: Collection[int], seleccionadas: list[OfertaEvaluada], todas: list[OfertaEvaluada]
) -> None:
    """Un número que no existe, o que es rojo o gris, es un error antes de procesar nada (RF-33)."""
    elegibles = {o.comparada.extraida.oferta.numero for o in seleccionadas}
    existentes = {o.comparada.extraida.oferta.numero for o in todas}
    errores = []
    for numero in sorted(set(numeros)):
        if numero not in existentes:
            errores.append(f"la oferta {numero} no existe en el JSON de resultados.")
        elif numero not in elegibles:
            errores.append(f"la oferta {numero} no es verde ni ámbar: no se procesa.")
    if errores:
        raise ErrorEntrada(" ".join(errores))


def preparar(
    ejecucion: Ejecucion,
    perfil: Perfil,
    nombre_perfil: str,
    numeros: Collection[int] | None = None,
    aprobadas: Collection[str] = (),
    origen: str = "",
) -> Preparacion:
    """Selecciona las ofertas verdes y ámbar y las deja listas para la fase 2 (RF-33 a RF-37).

    `numeros` limita la selección. `aprobadas` son los identificadores que ya tienen carta y CV
    aprobados; para `--rehacer` se pasa vacío. `origen` es el nombre del JSON de resultados.
    """
    avisos_generales: list[Aviso] = []
    if Path(nombre_perfil).name != ejecucion.perfil:
        avisos_generales.append(
            Aviso(
                codigo="perfil_distinto",
                mensaje=(
                    f"la comparación se hizo con el perfil '{ejecucion.perfil}' y ahora se usa "
                    f"'{Path(nombre_perfil).name}'."
                ),
            )
        )

    ordenadas = ordenar(ejecucion.ofertas)
    seleccionadas = [o for o in ordenadas if o.color in COLORES_SELECCIONADOS]
    if numeros is not None:
        _validar_numeros(numeros, seleccionadas, ejecucion.ofertas)
        pedidos = set(numeros)
        seleccionadas = [o for o in seleccionadas if o.comparada.extraida.oferta.numero in pedidos]

    ofertas: list[OfertaFase2] = []
    repetidas: list[Repetida] = []
    ya_aprobadas: list[str] = []
    vistas_por_id: dict[str, int] = {}
    vistas_por_texto: dict[tuple[str, str], int] = {}
    for evaluada in seleccionadas:
        extraida = evaluada.comparada.extraida
        base = extraida.oferta
        ident = identificador(base)
        clave_texto = (normalizar(base.empresa), normalizar(base.texto))
        original = vistas_por_id.get(ident, vistas_por_texto.get(clave_texto))
        if original is not None:
            repetidas.append(Repetida(numero=base.numero, de_numero=original))
            avisos_generales.append(
                Aviso(
                    codigo="oferta_repetida",
                    mensaje=f"la oferta {base.numero} ({base.empresa}) repite la oferta {original}: se salta.",
                )
            )
            continue
        vistas_por_id[ident] = base.numero
        vistas_por_texto[clave_texto] = base.numero
        if ident in aprobadas:
            ya_aprobadas.append(ident)
            continue

        requisitos, avisos_requisitos = _revisar_requisitos(evaluada.comparada.requisitos, perfil)
        avisos = [*base.avisos, *extraida.avisos]
        for requisito in evaluada.comparada.requisitos:
            avisos += requisito.avisos
        assert evaluada.color in COLORES_SELECCIONADOS and evaluada.puntuacion is not None
        ofertas.append(
            OfertaFase2(
                identificador=ident,
                numero=base.numero,
                empresa=base.empresa,
                url=base.url,
                puesto=extraida.puesto,
                texto=base.texto,
                color=evaluada.color,  # type: ignore[arg-type]
                puntuacion=evaluada.puntuacion,
                requisitos=requisitos,
                avisos=[*avisos, *avisos_requisitos],
                origen=origen,
                modo_comparacion=evaluada.comparada.modo,
            )
        )

    return Preparacion(
        ofertas=ofertas,
        repetidas=repetidas,
        ya_aprobadas=ya_aprobadas,
        total=len(ejecucion.ofertas),
        verdes=sum(1 for o in ejecucion.ofertas if o.color == "verde"),
        ambar=sum(1 for o in ejecucion.ofertas if o.color == "ambar"),
        avisos_generales=avisos_generales,
    )
