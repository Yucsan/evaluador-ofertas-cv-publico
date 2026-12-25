"""Bloque 3: comparación de los requisitos con el perfil (RF-20 a RF-24, diseño §4.6).

Modo `codigo` (RF-21, paso 1): los candidatos de cada requisito son los elementos
del perfil cuyo nombre o alias aparece en la cita. Sin candidatos, `hueco`; con
candidatos, `cumple`, salvo que la regla de idiomas o la de años lo baje a `parcial`.
Nunca hay `cumple` ni `parcial` sin un `id` del perfil que lo respalde (D3).

Modo `llm` (RF-21, paso 2, y RF-22): una llamada por oferta con los requisitos
numerados desde 1, sus candidatos y el perfil resumido. La respuesta se valida con
`RespuestaComparacion` y se reintenta si no es válida (como la extracción, D23). Después
se aplican los guardrails de RF-22 y, como tope, las reglas fijas de idiomas y años:
el código solo baja estados, nunca los sube.
"""

import re
from datetime import date

from pydantic import ValidationError

from evaluador.config import Config
from evaluador.llm import LLM, ErrorOllama
from evaluador.modelos import (
    Aviso,
    Certificacion,
    ElementoBase,
    Experiencia,
    Formacion,
    Idioma,
    OfertaComparada,
    OfertaExtraida,
    Perfil,
    RequisitoComparado,
    RequisitoLLM,
    RespuestaComparacion,
    ResultadoLLM,
    Tecnologia,
)
from evaluador.prompts import PROMPT_COMPARACION
from evaluador.texto import contiene_palabras, normalizar

MOTIVO_SIN_REQUISITOS = "sin requisitos que comparar"
MOTIVO_RESPUESTA_NO_VALIDA = "respuesta no válida en la comparación"

# El esquema no cambia entre ofertas: se calcula una vez.
ESQUEMA_COMPARACION = RespuestaComparacion.model_json_schema()
# Separa los motivos de varias reglas en la justificación. No es «;» porque cada
# motivo ya lo usa por dentro («pide 3 años; el perfil tiene 2 (python)»).
SEPARADOR_MOTIVOS = " | "

# Escala MCER ordenada; `nativo` está por encima de C2 (RF-19).
ORDEN_NIVELES = {"a1": 1, "a2": 2, "b1": 3, "b2": 4, "c1": 5, "c2": 6, "nativo": 7}

# Nivel MCER suelto en la cita normalizada: «B2» sí, «B2B» no.
_NIVEL_MCER = re.compile(r"(?<![a-z0-9])([abc][12])(?![a-z0-9])")

# Números escritos con letras, del uno al diez (español e inglés), ya normalizados.
NUMEROS_EN_LETRAS = {
    "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
    "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}  # fmt: skip
_NUM = r"(?:\d+(?:[.,]\d+)?|" + "|".join(sorted(NUMEROS_EN_LETRAS, key=len, reverse=True)) + r")"

# Años en la cita normalizada (sin tildes, «años» queda «anos»). Formas: «N años»,
# «N+ años», «N o más años», «N or more years», «N-M años», «entre N y M años»,
# «N to M years», «N yrs». Se guarda la N: en un rango, la cifra más baja.
_ANIOS = re.compile(
    rf"(?<![\w.,])(?P<n>{_NUM})"
    rf"(?:\s*\+|\s*[-–]\s*{_NUM}|\s+(?:a|y|to|and)\s+{_NUM}|\s+(?:o|or)\s+(?:mas|more))?"
    r"\s*\+?\s*(?:anos?|years?|yrs?)(?!\w)"
)

# La edad no son años de experiencia: se descarta la coincidencia si va precedida
# de «mayor(es) de», «edad (entre/de)», «over» o «aged», o seguida de «old», «older»
# o «de edad» («18 years or older», «18 años de edad»).
_EDAD_ANTES = re.compile(r"(?<!\w)(?:mayor(?:es)? de|edad(?: entre| de)?|over|aged)\s*$")
_EDAD_DESPUES = re.compile(r"^\s*(?:(?:or )?old(?:er)?|de edad)(?!\w)")


def candidatos(cita: str, perfil: Perfil) -> list[str]:
    """Devuelve los `id` de los elementos cuyo nombre o algún alias aparece en la cita (RF-21, paso 1).

    Se ignoran mayúsculas, tildes y espacios (`normalizar`). Los nombres se buscan
    como palabras completas (`contiene_palabras`), para que «Go» no case con
    «Google» ni «Java» con «JavaScript». El orden es el del perfil.
    """
    cita_normalizada = normalizar(cita)
    return [
        elemento.id
        for _, _, elemento in perfil.elementos()
        if any(contiene_palabras(cita_normalizada, normalizar(n)) for n in (elemento.nombre, *elemento.alias))
    ]


def anios_de(elemento: ElementoBase, hoy: date | None = None) -> float | None:
    """Años del elemento: el campo `anios` de una tecnología o los calculados de una experiencia.

    Los demás elementos no tienen años (`None`), igual que una tecnología sin `anios`.
    """
    if isinstance(elemento, Tecnologia):
        return elemento.anios
    if isinstance(elemento, Experiencia):
        return elemento.anios(hoy)
    return None


def _numero(texto: str) -> float:
    """«3» -> 3.0, «1,5» -> 1.5, «tres» -> 3.0."""
    if texto in NUMEROS_EN_LETRAS:
        return float(NUMEROS_EN_LETRAS[texto])
    return float(texto.replace(",", "."))


def _formatear(valor: float) -> str:
    """2.0 -> «2», 1.5 -> «1,5»: como se escribe en español, con un decimal como mucho."""
    return f"{round(valor, 1):g}".replace(".", ",")


def _es_edad(texto: str, coincidencia: re.Match[str]) -> bool:
    """Indica si la coincidencia de años habla de la edad y no de la experiencia."""
    return bool(_EDAD_ANTES.search(texto[: coincidencia.start()]) or _EDAD_DESPUES.match(texto[coincidencia.end() :]))


def anios_pedidos(cita: str) -> float | None:
    """La N más baja de los años que pide la cita (ver `_ANIOS`), o `None`. La edad no cuenta."""
    texto = normalizar(cita)
    valores = [_numero(m.group("n")) for m in _ANIOS.finditer(texto) if not _es_edad(texto, m)]
    return min(valores) if valores else None


def nivel_pedido(cita: str) -> str | None:
    """El nivel MCER más bajo que aparece en la cita (por ejemplo «B2»), o `None`."""
    niveles = _NIVEL_MCER.findall(normalizar(cita))
    return min(niveles, key=ORDEN_NIVELES.__getitem__).upper() if niveles else None


def _regla_idioma(cita: str, elementos: list[ElementoBase]) -> str | None:
    """Justificación del `parcial` si la cita pide un nivel MCER superior al del perfil, o `None`.

    Solo cuentan los candidatos que son idiomas. Cada idioma es una habilidad distinta,
    así que se mira el de nivel más bajo: «Inglés y español B2» con inglés B1 es `parcial`.
    Textos como «fluido» o «nativo» sin nivel MCER no se interpretan.
    """
    pedido = nivel_pedido(cita)
    idiomas = [e for e in elementos if isinstance(e, Idioma)]
    if pedido is None or not idiomas:
        return None
    peor = min(idiomas, key=lambda e: ORDEN_NIVELES[e.nivel.lower()])
    if ORDEN_NIVELES[peor.nivel.lower()] >= ORDEN_NIVELES[pedido.lower()]:
        return None
    return f"pide {pedido}; el perfil tiene {peor.nivel} ({peor.id})"


def _regla_anios(cita: str, elementos: list[ElementoBase], hoy: date | None) -> str | None:
    """Justificación del `parcial` si la cita pide N años y ningún candidato con años los alcanza, o `None`.

    Los candidatos sin años conocidos no cuentan: si ninguno los tiene, no se baja a `parcial`.
    """
    pedido = anios_pedidos(cita)
    con_anios = [(e, a) for e in elementos if (a := anios_de(e, hoy)) is not None]
    if pedido is None or not con_anios:
        return None
    mejor, anios = max(con_anios, key=lambda par: par[1])
    if anios >= pedido:
        return None
    return f"pide {_formatear(pedido)} años; el perfil tiene {_formatear(anios)} ({mejor.id})"


def _nota_anios_desconocidos(cita: str, elementos: list[ElementoBase], hoy: date | None) -> str | None:
    """Si la cita pide años y ningún candidato los tiene, el requisito sigue en `cumple`
    pero la justificación lo dice, para que el usuario lo revise."""
    pedido = anios_pedidos(cita)
    if pedido is None or any(anios_de(e, hoy) is not None for e in elementos):
        return None
    return f"pide {_formatear(pedido)} años, años no indicados en el perfil"


def comparar_requisito(requisito: RequisitoLLM, perfil: Perfil, hoy: date | None = None) -> RequisitoComparado:
    """Compara un requisito con el perfil en modo `codigo` (RF-21, paso 1)."""
    ids = candidatos(requisito.cita, perfil)
    if not ids:
        return RequisitoComparado(
            requisito=requisito,
            estado="hueco",
            justificacion="ningún elemento del perfil aparece en la cita",
        )
    por_id = {elemento.id: elemento for _, _, elemento in perfil.elementos()}
    elementos = [por_id[i] for i in ids]
    motivos = [m for m in (_regla_idioma(requisito.cita, elementos), _regla_anios(requisito.cita, elementos, hoy)) if m]
    if motivos:
        justificacion = SEPARADOR_MOTIVOS.join(motivos)
        return RequisitoComparado(
            requisito=requisito, estado="parcial", ids=ids, justificacion=justificacion, candidatos=ids
        )
    justificacion = f"aparece en la cita: {', '.join(ids)}"
    nota = _nota_anios_desconocidos(requisito.cita, elementos, hoy)
    if nota:
        justificacion += SEPARADOR_MOTIVOS + nota
    return RequisitoComparado(
        requisito=requisito, estado="cumple", ids=ids, justificacion=justificacion, candidatos=ids
    )


# --- Modo `llm` (RF-21, paso 2, y RF-22) ----------------------------------------------


def _resumen_elemento(elemento: ElementoBase, hoy: date | None) -> str:
    """Una línea del perfil resumido: `id`, nombre, alias y los datos que sirven para decidir.

    Sin la evidencia, para ahorrar contexto (diseño §4.6). Las experiencias llevan sus
    años calculados, para que el LLM pueda respaldar requisitos de experiencia genérica.
    """
    partes = [elemento.nombre]
    if elemento.alias:
        partes.append(f"alias: {', '.join(elemento.alias)}")
    if isinstance(elemento, Tecnologia):
        partes.append(f"nivel {elemento.nivel}")
        if elemento.anios is not None:
            partes.append(f"{_formatear(elemento.anios)} años")
    elif isinstance(elemento, Experiencia):
        partes.append(f"puesto: {elemento.puesto} en {elemento.empresa}")
        partes.append(f"desde {elemento.desde} hasta {elemento.hasta or 'la actualidad'}")
        partes.append(f"{_formatear(elemento.anios(hoy))} años")
        if elemento.tareas:
            partes.append(f"tareas: {', '.join(elemento.tareas)}")
    elif isinstance(elemento, Formacion):
        partes.append(f"título: {elemento.titulo}")
        partes.append(f"año {elemento.anio}")
    elif isinstance(elemento, Idioma):
        partes.append(f"nivel {elemento.nivel}")
    elif isinstance(elemento, Certificacion):
        partes.append(f"emisor: {elemento.emisor}")
        partes.append(f"año {elemento.anio}")
    return f"- {elemento.id}: " + "; ".join(partes)


def mensaje_comparacion(
    requisitos: list[RequisitoLLM], candidatos_por_requisito: list[list[str]], perfil: Perfil, hoy: date | None
) -> str:
    """Mensaje de usuario del modo `llm`: requisitos numerados desde 1 con sus candidatos, y el perfil resumido."""
    lineas = ["Requisitos de la oferta:"]
    for numero, (requisito, ids) in enumerate(zip(requisitos, candidatos_por_requisito, strict=True), start=1):
        lineas.append(f"[{numero}] ({requisito.tipo}, {requisito.categoria}) «{requisito.cita}»")
        lineas.append(f"    candidatos: {', '.join(ids) if ids else 'ninguno'}")
    lineas += ["", "Perfil del candidato (id: datos):"]
    seccion_actual = None
    for seccion, _, elemento in perfil.elementos():
        if seccion != seccion_actual:
            lineas.append(f"{seccion}:")
            seccion_actual = seccion
        lineas.append(_resumen_elemento(elemento, hoy))
    return "\n".join(lineas)


def _ordenar_resultados(respuesta: RespuestaComparacion, n: int) -> list[ResultadoLLM] | None:
    """Los resultados en el orden de los requisitos, o `None` si no hay exactamente uno por requisito (RF-22.1)."""
    por_indice = {r.indice: r for r in respuesta.resultados}
    if len(respuesta.resultados) != n or set(por_indice) != set(range(1, n + 1)):
        return None
    return [por_indice[i] for i in range(1, n + 1)]


def aplicar_guardrails(
    requisito: RequisitoLLM,
    resultado: ResultadoLLM,
    candidatos_codigo: list[str],
    perfil: Perfil,
    hoy: date | None = None,
) -> RequisitoComparado:
    """Convierte la decisión del LLM en un `RequisitoComparado` aplicando RF-22 (2 y 3) y las reglas fijas.

    - Los `id` que no existen en el perfil se descartan, con aviso.
    - `cumple` o `parcial` sin ningún `id` válido pasa a `hueco`, con aviso (D3).
    - `hueco` del LLM con candidatos del código: sigue `hueco`, con aviso de revisión.
    - Las reglas de idiomas y años del modo código hacen de tope: bajan `cumple` a
      `parcial` con los `id` del LLM. Nunca se sube un estado.
    """
    por_id = {elemento.id: elemento for _, _, elemento in perfil.elementos()}
    avisos: list[Aviso] = []
    ids: list[str] = []
    inexistentes: list[str] = []
    for id_ in resultado.ids:
        destino = ids if id_ in por_id else inexistentes
        if id_ not in destino:
            destino.append(id_)
    estado = resultado.estado
    justificacion = resultado.justificacion

    if estado == "hueco":
        ids = []  # un hueco no lleva id (RF-20)
        if candidatos_codigo:
            avisos.append(
                Aviso(
                    codigo="revisar_hueco",
                    mensaje=f"el LLM marca como hueco «{requisito.cita}», pero el código encontró "
                    f"candidatos ({', '.join(candidatos_codigo)}); revísalo",
                )
            )
    elif not ids:
        detalle = f"con id inexistentes ({', '.join(inexistentes)})" if inexistentes else "sin ningún id"
        avisos.append(
            Aviso(
                codigo="sin_respaldo",
                mensaje=f"el LLM marcó «{requisito.cita}» como {estado} {detalle}; se deja como hueco",
            )
        )
        estado = "hueco"
        justificacion = f"sin respaldo en el perfil (el LLM decía {resultado.estado})"
    elif inexistentes:
        avisos.append(
            Aviso(
                codigo="id_inexistente",
                mensaje=f"se descartan id que no existen en el perfil para «{requisito.cita}»: "
                f"{', '.join(inexistentes)}",
            )
        )

    if estado == "cumple":
        elementos = [por_id[i] for i in ids]
        reglas = (_regla_idioma(requisito.cita, elementos), _regla_anios(requisito.cita, elementos, hoy))
        motivos = [m for m in reglas if m]
        if motivos:
            estado = "parcial"
            justificacion = SEPARADOR_MOTIVOS.join([justificacion, *motivos] if justificacion else motivos)

    return RequisitoComparado(
        requisito=requisito,
        estado=estado,
        ids=ids,
        justificacion=justificacion,
        candidatos=candidatos_codigo,
        avisos=avisos,
    )


def _comparar_llm(
    extraida: OfertaExtraida, perfil: Perfil, config: Config, llm: LLM, hoy: date | None
) -> OfertaComparada:
    """Paso 2 de RF-21: una llamada por oferta, con reintentos si la respuesta no es válida (RF-22.1).

    Un error de Ollama no se reintenta: la oferta queda `no_evaluada` (RF-23, D23).
    """
    requisitos = extraida.requisitos
    candidatos_por_requisito = [candidatos(r.cita, perfil) for r in requisitos]
    usuario = mensaje_comparacion(requisitos, candidatos_por_requisito, perfil, hoy)
    resultados: list[ResultadoLLM] | None = None
    intentos = 0
    while resultados is None and intentos < config.max_intentos:
        intentos += 1
        try:
            texto = llm.completar(PROMPT_COMPARACION, usuario, ESQUEMA_COMPARACION)
        except ErrorOllama as error:
            return OfertaComparada(
                extraida=extraida, estado="no_evaluada", motivo=f"error del LLM en la comparación: {error}", modo="llm"
            )
        try:
            respuesta = RespuestaComparacion.model_validate_json(texto)
        except ValidationError:
            continue
        resultados = _ordenar_resultados(respuesta, len(requisitos))
    if resultados is None:
        return OfertaComparada(extraida=extraida, estado="no_evaluada", motivo=MOTIVO_RESPUESTA_NO_VALIDA, modo="llm")
    comparados = [
        aplicar_guardrails(r, res, cand, perfil, hoy)
        for r, res, cand in zip(requisitos, resultados, candidatos_por_requisito, strict=True)
    ]
    return OfertaComparada(extraida=extraida, estado="comparada", requisitos=comparados, modo="llm")


def comparar(
    extraida: OfertaExtraida,
    perfil: Perfil,
    config: Config,
    llm: LLM | None = None,
    hoy: date | None = None,
) -> OfertaComparada:
    """Compara los requisitos de una oferta con el perfil (bloque 3, RF-20 a RF-24).

    El modo sale de `config.comparacion`. Las ofertas `no_evaluada` del bloque 2 y
    las que no tienen requisitos no se comparan ni llaman al LLM (RF-23). `hoy`
    permite fijar la fecha para calcular los años de los puestos actuales. En modo
    `llm` hace falta `llm`.
    """
    modo = config.comparacion
    if extraida.estado == "no_evaluada":
        return OfertaComparada(extraida=extraida, estado="no_evaluada", motivo=extraida.motivo, modo=modo)
    if not extraida.requisitos:
        return OfertaComparada(extraida=extraida, estado="no_evaluada", motivo=MOTIVO_SIN_REQUISITOS, modo=modo)
    if modo == "llm":
        if llm is None:
            raise ValueError("el modo de comparación `llm` necesita un LLM")
        return _comparar_llm(extraida, perfil, config, llm, hoy)
    requisitos = [comparar_requisito(r, perfil, hoy) for r in extraida.requisitos]
    return OfertaComparada(extraida=extraida, estado="comparada", requisitos=requisitos, modo=modo)
