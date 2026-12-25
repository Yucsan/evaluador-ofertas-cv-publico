"""Bloque 2: extracción de requisitos con el LLM (RF-11 a RF-15; diseño §4.4).

`extraer()` procesa una oferta. Los guardrails de D3 se aplican en código:
1. La respuesta se valida con `RespuestaExtraccion` (formato, valores permitidos,
   sin campos extra, como máximo 40 requisitos). Si falla, se reintenta.
2. Cada cita, y el puesto si no va vacío, tiene que aparecer en el texto de la
   oferta (`aparece`). Si no, se descarta ese requisito (o se vacía el puesto), con aviso.
3. Se quitan las citas duplicadas (normalizadas).
"""

from pydantic import ValidationError

from evaluador.config import Config
from evaluador.llm import LLM, ErrorOllama
from evaluador.modelos import (
    Aviso,
    OfertaExtraida,
    OfertaSeparada,
    RequisitoLLM,
    RespuestaEmpresa,
    RespuestaExtraccion,
)
from evaluador.prompts import PROMPT_EMPRESA, PROMPT_EXTRACCION
from evaluador.texto import aparece, contiene_palabras, normalizar

MOTIVO_RESPUESTA_NO_VALIDA = "respuesta no válida"
MOTIVO_DEMASIADO_LARGA = "oferta demasiado larga para el modelo"

# El esquema no cambia entre ofertas: se calcula una vez.
ESQUEMA_EXTRACCION = RespuestaExtraccion.model_json_schema()
ESQUEMA_EMPRESA = RespuestaEmpresa.model_json_schema()


def mensaje_usuario(oferta: OfertaSeparada) -> str:
    """Mensaje de usuario con el texto de la oferta, delimitado para que no se mezcle con las instrucciones."""
    return f"Texto de la oferta:\n<<<\n{oferta.texto}\n>>>"


def identificar_empresa(oferta: OfertaSeparada, llm: LLM, config: Config) -> OfertaSeparada:
    """Pregunta al LLM la empresa de una oferta separada sin cabecera (RF-98).

    Solo se acepta si aparece literalmente, como palabras completas, en el texto.
    Con cualquier fallo se devuelve la oferta sin cambios, con «Desconocida», y
    no se reintenta. Una oferta demasiado larga no se envía al LLM (RF-14).
    """
    if not oferta.sin_cabecera or len(oferta.texto) > config.max_caracteres_oferta:
        return oferta
    try:
        contestacion = llm.completar(PROMPT_EMPRESA, mensaje_usuario(oferta), ESQUEMA_EMPRESA)
        empresa = " ".join(RespuestaEmpresa.model_validate_json(contestacion).empresa.split())
    except (ErrorOllama, ValidationError):
        return oferta
    if not contiene_palabras(normalizar(oferta.texto), normalizar(empresa)):
        return oferta
    return oferta.model_copy(update={"empresa": empresa})


def _filtrar_requisitos(requisitos: list[RequisitoLLM], texto: str) -> tuple[list[RequisitoLLM], list[Aviso]]:
    """Descarta las citas que no aparecen en el texto (con aviso) y las duplicadas (RF-12, RF-13).

    Entre duplicados se queda el primero, salvo que uno posterior sea obligatorio y el
    conservado deseable: entonces se queda el obligatorio, en la misma posición (D23).
    """
    conservados: list[RequisitoLLM] = []
    avisos: list[Aviso] = []
    vistas: dict[str, int] = {}
    for requisito in requisitos:
        if not aparece(requisito.cita, texto):
            avisos.append(
                Aviso(
                    codigo="cita_no_encontrada",
                    mensaje=f"cita descartada porque no aparece en el texto de la oferta: «{requisito.cita}»",
                )
            )
            continue
        clave = normalizar(requisito.cita)
        if clave in vistas:
            posicion = vistas[clave]
            if requisito.tipo == "obligatorio" and conservados[posicion].tipo == "deseable":
                conservados[posicion] = requisito
            continue
        vistas[clave] = len(conservados)
        conservados.append(requisito)
    return conservados, avisos


def extraer(oferta: OfertaSeparada, llm: LLM, config: Config) -> OfertaExtraida:
    """Extrae el puesto y los requisitos de una oferta (RF-11 a RF-15).

    Nunca lanza por un fallo del LLM: la oferta queda `no_evaluada` con el motivo,
    para que las demás ofertas se sigan procesando (RF-13).
    """
    # 1. Ofertas demasiado largas: no se recortan ni se envían al LLM (RF-14).
    if len(oferta.texto) > config.max_caracteres_oferta:
        motivo = f"{MOTIVO_DEMASIADO_LARGA} ({len(oferta.texto)} caracteres; máximo {config.max_caracteres_oferta})"
        return OfertaExtraida(
            oferta=oferta,
            estado="no_evaluada",
            motivo=motivo,
            avisos=[Aviso(codigo="demasiado_larga", mensaje=motivo)],
            modelo=llm.nombre,
            intentos=0,
        )

    # 2. Llamada al LLM con reintentos (RF-13). Un error de Ollama (fallo o tiempo
    # agotado) no se reintenta: la oferta queda no evaluada.
    usuario = mensaje_usuario(oferta)
    respuesta: RespuestaExtraccion | None = None
    intentos = 0
    while respuesta is None and intentos < config.max_intentos:
        intentos += 1
        try:
            texto = llm.completar(PROMPT_EXTRACCION, usuario, ESQUEMA_EXTRACCION)
        except ErrorOllama as error:
            return OfertaExtraida(
                oferta=oferta,
                estado="no_evaluada",
                motivo=f"error del LLM: {error}",
                modelo=llm.nombre,
                intentos=intentos,
            )
        try:
            respuesta = RespuestaExtraccion.model_validate_json(texto)
        except ValidationError:
            # JSON roto o que no cumple el modelo: cuenta como respuesta no válida.
            continue
    if respuesta is None:
        return OfertaExtraida(
            oferta=oferta,
            estado="no_evaluada",
            motivo=MOTIVO_RESPUESTA_NO_VALIDA,
            modelo=llm.nombre,
            intentos=intentos,
        )

    # 3. Guardrail de cita literal y duplicados (RF-12).
    requisitos, avisos = _filtrar_requisitos(respuesta.requisitos, oferta.texto)

    puesto = respuesta.puesto
    if not puesto.strip():
        puesto = ""
    elif not aparece(puesto, oferta.texto):
        avisos.append(
            Aviso(
                codigo="puesto_no_encontrado",
                mensaje=f"puesto descartado porque no aparece en el texto de la oferta: «{puesto}»",
            )
        )
        puesto = ""

    if not requisitos:
        avisos.append(Aviso(codigo="sin_requisitos", mensaje="sin requisitos detectados"))

    return OfertaExtraida(
        oferta=oferta,
        estado="extraida",
        puesto=puesto,
        requisitos=requisitos,
        avisos=avisos,
        modelo=llm.nombre,
        intentos=intentos,
    )
