"""Redacción de la carta y del resumen (RF-40 a RF-43, RF-45, RF-46 y RF-51, diseño §4.5).

Funciones puras salvo `redactar`, que hace una llamada al LLM. El bucle de reintentos y el guardián los
lleva el grafo (T24). Los `hueco` no se pasan nunca al redactor: no puede mencionar lo que no ve.
"""

from datetime import date

from pydantic import BaseModel

from evaluador import prompts
from evaluador.config import Config
from evaluador.fase2.guardian import validar_formato
from evaluador.fase2.idioma import Idioma
from evaluador.fase2.modelos import ErrorGuardian, FraseLLM, FraseQuitada, OfertaFase2, RespuestaCarta, RespuestaResumen
from evaluador.llm import LLM, OllamaLLM
from evaluador.modelos import Aviso, Experiencia, Perfil, RequisitoComparado

Mensaje = tuple[str, str]  # (sistema, usuario)

_IDIOMAS = {
    "es": "español (trata a la empresa de usted)",
    "en": "English (write the whole text in English)",
}


def crear_llms(modelo: str, url: str, config: Config) -> tuple[OllamaLLM, OllamaLLM]:
    """Crea el redactor (temperatura de `temperatura_redaccion`) y el guardián (temperatura 0), instancias distintas."""
    redactor = OllamaLLM(
        modelo, url, num_ctx=config.num_ctx, num_predict=config.num_predict, temperatura=config.temperatura_redaccion
    )
    guardian = OllamaLLM(modelo, url, num_ctx=config.num_ctx, num_predict=config.num_predict, temperatura=0)
    return redactor, guardian


# --- Mensajes ------------------------------------------------------------------------------


def _linea_perfil(seccion: str, elemento, hoy: date) -> str:
    partes = [f"{elemento.id} | {elemento.nombre} | {seccion}"]
    nivel = getattr(elemento, "nivel", None)
    if nivel:
        partes.append(f"nivel {nivel}")
    anios = elemento.anios(hoy) if isinstance(elemento, Experiencia) else getattr(elemento, "anios", None)
    if anios is not None:
        partes.append(f"{anios:g} años")
    partes.append(elemento.evidencia)
    return "- " + " | ".join(partes)


def _ordenar_requisitos(requisitos: list[RequisitoComparado]) -> list[RequisitoComparado]:
    """RF-42: obligatorios `cumple`, después los `parcial` y por último los deseables `cumple`. Sin `hueco`."""

    def clave(r: RequisitoComparado) -> int:
        if r.estado == "parcial":
            return 1 if r.requisito.tipo == "obligatorio" else 2
        return 0 if r.requisito.tipo == "obligatorio" else 3

    return sorted((r for r in requisitos if r.estado != "hueco"), key=clave)  # sorted es estable


def _numerar(respuesta: RespuestaCarta | RespuestaResumen) -> list[FraseLLM]:
    if isinstance(respuesta, RespuestaCarta):
        return [fr for parrafo in respuesta.parrafos for fr in parrafo]
    return list(respuesta.frases)


def _mensaje(
    oferta: OfertaFase2,
    perfil: Perfil,
    idioma: Idioma,
    anterior: RespuestaCarta | RespuestaResumen | None,
    errores: list[ErrorGuardian],
    comentario: str | None,
    limites: tuple[int, int],
    que: str,
    hoy: date | None,
    enfoque_nombre: str | None = None,
) -> str:
    hoy = hoy or date.today()
    lineas = [
        f"Empresa: {oferta.empresa}",
        f"Puesto: {oferta.puesto}",
        *([f"Candidatura orientada a: {enfoque_nombre}"] if enfoque_nombre else []),  # RF-86, solo con enfoques
        f"Idioma: {_IDIOMAS[idioma]}",
        f"Longitud: entre {limites[0]} y {limites[1]} palabras (sin saludo ni despedida).",
        "",
        "Texto de la oferta:",
        oferta.texto,
        "",
        "Requisitos que el candidato cumple, por orden de importancia:",
    ]
    ordenados = _ordenar_requisitos(oferta.requisitos)
    for r in ordenados:
        ids = ", ".join(r.ids)
        lineas.append(f"- [{r.requisito.tipo}, {r.estado}] {r.requisito.cita} (ids: {ids})")
    if not ordenados:
        lineas.append("- (ninguno)")
    lineas += ["", "Perfil del candidato (id | nombre | sección | nivel | años | evidencia):"]
    lineas += [_linea_perfil(seccion, elemento, hoy) for seccion, _, elemento in perfil.elementos()]
    if anterior is not None:
        lineas += ["", f"{que} anterior (frases numeradas):"]
        lineas += [f"Frase {n} [ids: {', '.join(f.ids)}]: {f.texto}" for n, f in enumerate(_numerar(anterior), start=1)]
    if errores:
        lineas += ["", "Errores del guardián que hay que corregir:"]
        for e in errores:
            donde = f"frase {e.frase}" if e.frase else "texto completo"
            lineas.append(f"- {donde} ({e.codigo}): {e.mensaje}")
    if comentario:
        lineas += ["", f"Comentario del usuario: {comentario}"]
    return "\n".join(lineas)


def mensaje_carta(
    oferta: OfertaFase2,
    perfil: Perfil,
    idioma: Idioma,
    anterior: RespuestaCarta | None,
    errores: list[ErrorGuardian],
    comentario: str | None,
    min_palabras: int = 150,
    max_palabras: int = 350,
    hoy: date | None = None,
    enfoque_nombre: str | None = None,
) -> Mensaje:
    """Mensaje de la carta (sin los huecos). Con `anterior` y `errores` es una corrección (RF-45).

    `enfoque_nombre` añade la línea de orientación de RF-86 (solo si el perfil tiene enfoques).
    """
    usuario = _mensaje(
        oferta, perfil, idioma, anterior, errores, comentario, (min_palabras, max_palabras), "Carta", hoy,
        enfoque_nombre,
    )  # fmt: skip
    return prompts.PROMPT_CARTA, usuario


def mensaje_resumen(
    oferta: OfertaFase2,
    perfil: Perfil,
    idioma: Idioma,
    anterior: RespuestaResumen | None,
    errores: list[ErrorGuardian],
    comentario: str | None,
    min_palabras: int = 30,
    max_palabras: int = 70,
    hoy: date | None = None,
    enfoque_nombre: str | None = None,
) -> Mensaje:
    """Mensaje del resumen profesional del CV (RF-51), con las mismas reglas que la carta."""
    usuario = _mensaje(
        oferta, perfil, idioma, anterior, errores, comentario, (min_palabras, max_palabras), "Resumen", hoy,
        enfoque_nombre,
    )  # fmt: skip
    return prompts.PROMPT_RESUMEN, usuario


# --- Una redacción ------------------------------------------------------------------------


def redactar[T: BaseModel](llm: LLM, mensaje: Mensaje, modelo: type[T]) -> T | ErrorGuardian:
    """Una sola llamada al redactor. Una respuesta que no valida es un `ErrorGuardian` de formato (G1).

    Los fallos de Ollama (`ErrorOllama`) no se atrapan: el grafo deja la carta `fallida` (RF-45).
    """
    sistema, usuario = mensaje
    texto = llm.completar(sistema, usuario, modelo.model_json_schema())
    respuesta, error = validar_formato(texto, modelo)
    return error if error is not None else respuesta  # type: ignore[return-value]


# --- Firma y texto final --------------------------------------------------------------------


def firma(perfil: Perfil) -> tuple[str | None, list[Aviso]]:
    """La firma es el nombre de `contacto`, añadido por código (RF-40). Sin contacto: sin firma y aviso."""
    if perfil.contacto is None:
        return None, [Aviso(codigo="sin_contacto", mensaje="El perfil no tiene `contacto`: la carta sale sin firma.")]
    return perfil.contacto.nombre, []


def texto_carta(carta: RespuestaCarta, firma_: str | None) -> str:
    """Texto final de la carta: saludo, párrafos, despedida y, si hay, la firma."""
    parrafos = [" ".join(f.texto for f in parrafo) for parrafo in carta.parrafos]
    bloques = [carta.saludo, *parrafos, carta.despedida]
    if firma_:
        bloques.append(firma_)
    return "\n\n".join(bloques)


# --- Quitar frases (RF-46) --------------------------------------------------------------------


def quitar_frases[T: (RespuestaCarta, RespuestaResumen)](
    respuesta: T, errores: list[ErrorGuardian]
) -> tuple[T, list[FraseQuitada]]:
    """Quita las frases con errores bloqueantes y dice qué decían y por qué se quitaron (RF-46).

    Los errores sin frase (G8, formato) no quitan nada. Los párrafos que se quedan vacíos desaparecen.
    El resultado no se revalida: puede tener menos párrafos o frases que el esquema (3–4 y 2–3); el
    grafo decide después si la carta queda `fallida` o el CV sin resumen.
    """
    motivos: dict[int, list[str]] = {}
    for e in errores:
        if e.frase is not None:
            motivos.setdefault(e.frase, []).append(f"{e.codigo}: {e.mensaje}")
    quitadas: list[FraseQuitada] = []
    contador = 0

    def filtrar(frases: list[FraseLLM]) -> list[FraseLLM]:
        nonlocal contador
        quedan = []
        for frase in frases:
            contador += 1
            if contador in motivos:
                quitadas.append(FraseQuitada(texto=frase.texto, motivo="; ".join(motivos[contador])))
            else:
                quedan.append(frase)
        return quedan

    if isinstance(respuesta, RespuestaCarta):
        parrafos = [p for p in (filtrar(parrafo) for parrafo in respuesta.parrafos) if p]
        limpia = RespuestaCarta.model_construct(
            saludo=respuesta.saludo, parrafos=parrafos, despedida=respuesta.despedida
        )
    else:
        limpia = RespuestaResumen.model_construct(frases=filtrar(respuesta.frases))
    return limpia, quitadas  # type: ignore[return-value]
