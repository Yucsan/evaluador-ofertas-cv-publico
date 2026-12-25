"""Guardián por código de la carta y del resumen (RF-44 y RF-60, diseño §4.4).

Son funciones puras: comprueban G2 a G6 y G8, y dan los avisos `sin_empresa`, `sin_puesto` e
`idioma_distinto`. G1 (formato) se valida con `validar_formato`. G7 y `exagera` usan el LLM
(`comprobar_con_llm`) y solo se hacen si pasan las comprobaciones de código.

Dos modos:
- `comprobar`: cada frase se comprueba contra sus `ids` (lo que escribe el redactor).
- `comprobar_edicion`: el texto del usuario no trae `ids`; se comprueba contra todo el perfil y
  todo lo que se encuentre son avisos (RF-60).
"""

import math
import re
from dataclasses import dataclass
from datetime import date

from pydantic import BaseModel, ValidationError

from evaluador import prompts
from evaluador.fase2.idioma import Idioma, detectar_idioma
from evaluador.fase2.modelos import ErrorGuardian, FraseLLM, RespuestaGuardianLLM, VeredictoFrase
from evaluador.fase2.vocabulario import terminos_en_texto
from evaluador.llm import LLM, ErrorOllama
from evaluador.modelos import Aviso, ElementoBase, Experiencia, Perfil, Proyecto, RequisitoComparado, Tecnologia
from evaluador.modelos import Idioma as IdiomaPerfil
from evaluador.texto import contiene_palabras, normalizar

# Palabras de nivel alto (G6), ya normalizadas.
PALABRAS_NIVEL_ALTO = (
    "experto", "experta", "expertos", "expertas", "avanzado", "avanzada", "avanzados", "avanzadas",
    "dominio", "domino", "expert", "advanced", "senior",
)  # fmt: skip
NIVELES_IDIOMA_ALTOS = frozenset({"C1", "C2", "nativo"})

# Números escritos del 1 al 10 (G5). Se dejan fuera «un», «una», «uno» y «one»: son también
# artículo o pronombre y darían falsos errores («one of», «un proyecto»).
_NUMEROS_ESCRITOS = {
    "dos": "2", "tres": "3", "cuatro": "4", "cinco": "5", "seis": "6", "siete": "7", "ocho": "8",
    "nueve": "9", "diez": "10", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
    "seven": "7", "eight": "8", "nine": "9", "ten": "10",
}  # fmt: skip
_PATRON_NUMERO = re.compile(r"(?<![^\W_])(?:\d+(?:[.,]\d+)?|" + "|".join(_NUMEROS_ESCRITOS) + r")(?![^\W_])")
_PATRON_ANIOS = re.compile(r"\s+(?:anos?|years?)(?![^\W_])")
_PALABRA = re.compile(r"\w+")


@dataclass(frozen=True)
class ContextoGuardian:
    """Lo que el guardián necesita saber además de las frases.

    `empresa` y `puesto` activan los avisos `sin_empresa` y `sin_puesto` (con `None` no se
    comprueban, por ejemplo en el resumen). `min_palabras` y `max_palabras` son los límites de G8.
    """

    perfil: Perfil
    requisitos: list[RequisitoComparado]
    vocabulario: list[str]
    idioma: Idioma
    min_palabras: int
    max_palabras: int
    empresa: str | None = None
    puesto: str | None = None
    hoy: date | None = None


# --- G1 y utilidades -----------------------------------------------------------------


def validar_formato[T: BaseModel](
    respuesta: str | bytes | dict, modelo: type[T]
) -> tuple[T | None, ErrorGuardian | None]:
    """G1: la respuesta del redactor valida contra el modelo Pydantic. Devuelve (objeto, None) o (None, error)."""
    try:
        if isinstance(respuesta, dict):
            return modelo.model_validate(respuesta), None
        return modelo.model_validate_json(respuesta), None
    except ValidationError as error:
        primero = error.errors()[0]
        lugar = ".".join(str(p) for p in primero["loc"]) or "respuesta"
        return None, ErrorGuardian(codigo="formato", mensaje=f"formato no válido en {lugar}: {primero['msg']}")


def dividir_en_frases(texto: str) -> list[str]:
    """Trocea un texto libre en frases por puntuación (`. ! ? ;`) y saltos de línea."""
    trozos = re.split(r"(?<=[.!?;])\s+|\n+", texto)
    return [t.strip() for t in trozos if t.strip()]


def _canonico(numero: str) -> str:
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", numero):  # «2.000» son dos mil, no dos
        numero = re.sub(r"[.,]", "", numero)
    valor = float(numero.replace(",", "."))
    return str(int(valor)) if valor.is_integer() else str(valor)


def _numeros(texto: str) -> set[str]:
    """Números (cifras y escritos del 1 al 10) de un texto, en forma canónica."""
    resultado = set()
    for m in _PATRON_NUMERO.finditer(normalizar(texto)):
        resultado.add(_canonico(_NUMEROS_ESCRITOS.get(m.group(), m.group())))
    return resultado


def _nombres(elemento: ElementoBase) -> list[str]:
    return [n for n in (normalizar(x) for x in [elemento.nombre, *elemento.alias]) if n]


def _textos_de_datos(elemento: ElementoBase) -> list[str]:
    """Textos del elemento donde puede aparecer un número que respalde la frase."""
    textos = [elemento.nombre, *elemento.alias, elemento.evidencia]
    for campo in ("descripcion", "puesto", "empresa", "titulo", "centro", "emisor"):
        valor = getattr(elemento, campo, None)
        if isinstance(valor, str):
            textos.append(valor)
    for campo in ("desde", "hasta"):  # «AAAA-MM»: solo cuenta el año, no el mes
        valor = getattr(elemento, campo, None)
        if isinstance(valor, str):
            textos.append(valor[:4])
    if isinstance(elemento, Experiencia):
        textos.extend(elemento.tareas)
    anio = getattr(elemento, "anio", None)
    if anio is not None:
        textos.append(str(anio))
    return textos


# --- Comprobaciones ------------------------------------------------------------------


class _Analizador:
    """Datos del perfil y de la oferta precalculados para comprobar varias frases."""

    def __init__(self, ctx: ContextoGuardian):
        self.ctx = ctx
        self.hoy = ctx.hoy or date.today()
        self.elementos = {e.id: e for _, _, e in ctx.perfil.elementos()}
        self.nombres = {id_: _nombres(e) for id_, e in self.elementos.items()}
        todos = [n for lista in self.nombres.values() for n in lista]
        self._todos_los_nombres = todos
        # Claves de G3: términos del vocabulario de la cita de un hueco que no están en el perfil.
        self.claves_huecos: list[tuple[str, str]] = []
        for requisito in ctx.requisitos:
            if requisito.estado != "hueco":
                continue
            cita = requisito.requisito.cita
            for termino in terminos_en_texto(cita, ctx.vocabulario):
                if not self._en_perfil(termino):
                    self.claves_huecos.append((termino, cita))

    def _en_perfil(self, termino: str) -> bool:
        """Un término del vocabulario es del perfil si es exactamente un nombre o alias de un elemento."""
        return termino in self._todos_los_nombres

    def _anios(self, elemento: ElementoBase) -> float | None:
        if isinstance(elemento, Experiencia):
            return elemento.anios(self.hoy)
        if isinstance(elemento, Tecnologia):
            return elemento.anios
        return None

    def frase(self, posicion: int, frase: FraseLLM, ids: list[str] | None) -> list[ErrorGuardian]:
        """Errores de una frase. `ids=None` significa «todos los del perfil» (modo edición)."""
        errores: list[ErrorGuardian] = []

        def error(codigo, mensaje):
            errores.append(ErrorGuardian(codigo=codigo, frase=posicion, mensaje=mensaje))

        if ids is None:
            citados = list(self.elementos)
        else:
            citados = [i for i in ids if i in self.elementos]
            for id_ in ids:
                if id_ not in self.elementos:
                    error("id_inexistente", f"el id «{id_}» no existe en el perfil")

        texto = normalizar(frase.texto)
        terminos = terminos_en_texto(frase.texto, self.ctx.vocabulario)

        # G3: nombra un requisito que es un hueco.
        con_g3: set[str] = set()
        for termino, cita in self.claves_huecos:
            if termino in terminos and termino not in con_g3:
                con_g3.add(termino)
                error("afirma_hueco", f"nombra «{termino}», de un requisito que el perfil no cumple («{cita}»)")

        # G4: elementos del perfil fuera de los ids, y términos del vocabulario que no son del perfil.
        permitidos = set(citados)
        for id_ in citados:
            elemento = self.elementos[id_]
            if isinstance(elemento, Proyecto):
                permitidos.update(t for t in elemento.tecnologias if t in self.elementos)
        for id_, nombres in self.nombres.items():
            if id_ not in permitidos and any(contiene_palabras(texto, n) for n in nombres):
                error("sin_respaldo", f"nombra «{self.elementos[id_].nombre}», que no está entre los ids de la frase")
        for termino in terminos:
            if termino in con_g3 or self._en_perfil(termino):
                continue  # el elemento exacto ya lo controla la comprobación por elemento
            if not any(contiene_palabras(n, termino) for id_ in permitidos for n in self.nombres[id_]):
                error("sin_respaldo", f"nombra «{termino}», que no está en el perfil")

        errores.extend(self._numeros(posicion, texto, citados))
        errores.extend(self._nivel(posicion, texto))
        return errores

    def _numeros(self, posicion: int, texto: str, citados: list[str]) -> list[ErrorGuardian]:
        """G5: años de experiencia (redondeados hacia abajo) y demás números respaldados por los datos."""
        anios = [a for a in (self._anios(self.elementos[i]) for i in citados) if a is not None]
        maximo = math.floor(max(anios)) if anios else None
        datos: set[str] | None = None
        errores = []
        for m in _PATRON_NUMERO.finditer(texto):
            valor = _canonico(_NUMEROS_ESCRITOS.get(m.group(), m.group()))
            if _PATRON_ANIOS.match(texto, m.end()):
                if maximo is None:
                    errores.append(
                        ErrorGuardian(
                            codigo="numero",
                            frase=posicion,
                            mensaje=f"dice {valor} años; los ids citados no tienen datos de años",
                        )
                    )
                elif float(valor) > maximo:
                    errores.append(
                        ErrorGuardian(
                            codigo="numero",
                            frase=posicion,
                            mensaje=f"dice {valor} años; los datos citados dan {maximo} como máximo",
                        )
                    )
                continue
            if datos is None:
                datos = set()
                for id_ in citados:
                    for t in _textos_de_datos(self.elementos[id_]):
                        datos |= _numeros(t)
            if valor not in datos:
                errores.append(
                    ErrorGuardian(
                        codigo="numero",
                        frase=posicion,
                        mensaje=f"el número {valor} no aparece en los datos de los ids citados",
                    )
                )
        return errores

    def _nivel(self, posicion: int, texto: str) -> list[ErrorGuardian]:
        """G6: una palabra de nivel alto solo acompaña a tecnologías avanzadas o idiomas C1, C2 o nativo."""
        if not any(contiene_palabras(texto, p) for p in PALABRAS_NIVEL_ALTO):
            return []
        bajos = []
        for id_, elemento in self.elementos.items():
            if not any(contiene_palabras(texto, n) for n in self.nombres[id_]):
                continue
            if (
                isinstance(elemento, Tecnologia)
                and elemento.nivel != "avanzado"
                or isinstance(elemento, IdiomaPerfil)
                and elemento.nivel not in NIVELES_IDIOMA_ALTOS
            ):
                bajos.append(f"{elemento.nombre} ({elemento.nivel})")
        if not bajos:
            return []
        return [
            ErrorGuardian(
                codigo="nivel",
                frase=posicion,
                mensaje=f"usa una palabra de nivel alto con {', '.join(bajos)}; el perfil no lo respalda",
            )
        ]

    def longitud(self, frases: list[FraseLLM]) -> list[ErrorGuardian]:
        """G8: número de palabras (`\\w+`) entre el mínimo y el máximo."""
        palabras = sum(len(_PALABRA.findall(f.texto)) for f in frases)
        if palabras < self.ctx.min_palabras:
            mensaje = f"tiene {palabras} palabras; el mínimo es {self.ctx.min_palabras}"
        elif palabras > self.ctx.max_palabras:
            mensaje = f"tiene {palabras} palabras; el máximo es {self.ctx.max_palabras}"
        else:
            return []
        return [ErrorGuardian(codigo="longitud", frase=None, mensaje=mensaje)]


def _avisos_de_texto(frases: list[FraseLLM], ctx: ContextoGuardian) -> list[Aviso]:
    """Avisos `sin_empresa`, `sin_puesto` e `idioma_distinto`."""
    texto = " ".join(f.texto for f in frases)
    normalizado = normalizar(texto)
    avisos = []
    if ctx.empresa and not contiene_palabras(normalizado, normalizar(ctx.empresa)):
        avisos.append(Aviso(codigo="sin_empresa", mensaje=f"El texto no nombra a la empresa ({ctx.empresa})."))
    if ctx.puesto and not contiene_palabras(normalizado, normalizar(ctx.puesto)):
        avisos.append(Aviso(codigo="sin_puesto", mensaje=f"El texto no nombra el puesto ({ctx.puesto})."))
    detectado, dudas = detectar_idioma(texto)
    if not dudas and detectado in ("es", "en") and detectado != ctx.idioma:
        avisos.append(
            Aviso(
                codigo="idioma_distinto",
                mensaje=f"El texto parece estar en «{detectado}» y se pidió «{ctx.idioma}».",
            )
        )
    return avisos


def comprobar(frases: list[FraseLLM], ctx: ContextoGuardian) -> tuple[list[ErrorGuardian], list[Aviso]]:
    """Comprueba las frases del redactor contra sus `ids`. Devuelve (errores bloqueantes, avisos).

    `frase` de cada error es la posición global de la frase, contada desde 1.
    """
    analizador = _Analizador(ctx)
    errores: list[ErrorGuardian] = []
    for posicion, frase in enumerate(frases, start=1):
        errores.extend(analizador.frase(posicion, frase, frase.ids))
    errores.extend(analizador.longitud(frases))
    return errores, _avisos_de_texto(frases, ctx)


# --- Comprobaciones con LLM: G7 y `exagera` (T20) ------------------------------------


def _aviso_llm_no_disponible(que: str, motivo: str) -> Aviso:
    return Aviso(
        codigo="guardian_llm_no_disponible",
        mensaje=f"No se pudo hacer la comprobación «{que}» con el modelo ({motivo}); la carta no se bloquea.",
    )


def mensaje_afirmaciones(frases: list[tuple[int, FraseLLM]]) -> tuple[str, str]:
    """Mensaje de G7: las frases sin `ids`, con su número global. Devuelve (sistema, usuario)."""
    lineas = [f"Frase {n}: {f.texto}" for n, f in frases]
    return prompts.PROMPT_AFIRMACIONES, "Frases a evaluar:\n" + "\n".join(lineas)


def _evidencia(elemento: ElementoBase) -> str:
    partes = [f"{elemento.nombre}: {elemento.evidencia}"]
    if isinstance(elemento, Experiencia) and elemento.tareas:
        partes.append("tareas: " + "; ".join(elemento.tareas))
    descripcion = getattr(elemento, "descripcion", None)
    if isinstance(descripcion, str):
        partes.append(f"descripción: {descripcion}")
    return " | ".join(partes)


def mensaje_exagera(frases: list[tuple[int, FraseLLM]], perfil: Perfil) -> tuple[str, str]:
    """Mensaje de `exagera`: las frases con `ids` y la evidencia de cada id. Devuelve (sistema, usuario)."""
    elementos = {e.id: e for _, _, e in perfil.elementos()}
    bloques = []
    for n, f in frases:
        evidencias = [f"  - {_evidencia(elementos[i])}" for i in f.ids if i in elementos]
        bloques.append(f"Frase {n}: {f.texto}\nEvidencia:\n" + "\n".join(evidencias))
    return prompts.PROMPT_EXAGERA, "Frases a evaluar:\n\n" + "\n\n".join(bloques)


def _preguntar(llm: LLM, mensaje: tuple[str, str], numeros: set[int]) -> list[VeredictoFrase]:
    """Una llamada al LLM. Devuelve los veredictos de las frases preguntadas; lanza `ErrorOllama` o `ValueError`."""
    sistema, usuario = mensaje
    texto = llm.completar(sistema, usuario, RespuestaGuardianLLM.model_json_schema())
    try:
        respuesta = RespuestaGuardianLLM.model_validate_json(texto)
    except ValidationError as error:
        raise ValueError("la respuesta no tiene el formato esperado") from error
    por_frase: dict[int, VeredictoFrase] = {}
    for v in respuesta.veredictos:
        if v.frase in numeros:
            por_frase.setdefault(v.frase, v)  # si el LLM repite una frase, vale el primer veredicto
    faltan = sorted(numeros - por_frase.keys())
    if faltan:
        # Una frase sin veredicto no puede pasar en silencio (D3): se trata como respuesta incompleta.
        raise ValueError("faltan veredictos de las frases " + ", ".join(str(n) for n in faltan))
    return [por_frase[n] for n in sorted(por_frase)]


def comprobar_afirmaciones(frases: list[FraseLLM], llm: LLM) -> tuple[list[ErrorGuardian], list[Aviso]]:
    """G7 `afirmacion_sin_id`: una sola llamada con todas las frases sin `ids`. Sin ellas no hay llamada."""
    sin_ids = [(n, f) for n, f in enumerate(frases, start=1) if not f.ids]
    if not sin_ids:
        return [], []
    try:
        veredictos = _preguntar(llm, mensaje_afirmaciones(sin_ids), {n for n, _ in sin_ids})
    except (ErrorOllama, ValueError) as error:
        return [], [_aviso_llm_no_disponible("frases sin respaldo", str(error))]
    errores = [
        ErrorGuardian(
            codigo="afirmacion_sin_id",
            frase=v.frase,
            mensaje=f"no lleva ids y afirma algo sobre el candidato: {v.motivo or 'sin motivo'}",
        )
        for v in veredictos
        if v.si_no == "si"
    ]
    return errores, []


def comprobar_exagera(frases: list[FraseLLM], perfil: Perfil, llm: LLM) -> list[Aviso]:
    """Aviso `exagera`: una sola llamada con todas las frases con `ids` y su evidencia. No bloquea."""
    con_ids = [(n, f) for n, f in enumerate(frases, start=1) if f.ids]
    if not con_ids:
        return []
    try:
        veredictos = _preguntar(llm, mensaje_exagera(con_ids, perfil), {n for n, _ in con_ids})
    except (ErrorOllama, ValueError) as error:
        return [_aviso_llm_no_disponible("exageración", str(error))]
    return [
        Aviso(codigo="exagera", mensaje=f"Frase {v.frase}: puede exagerar la evidencia: {v.motivo or 'sin motivo'}")
        for v in veredictos
        if v.si_no == "si"
    ]


def comprobar_con_llm(
    frases: list[FraseLLM], ctx: ContextoGuardian, llm: LLM
) -> tuple[list[ErrorGuardian], list[Aviso]]:
    """Guardián completo: código y, solo si no hay errores de código, G7 y `exagera` (diseño §4.4).

    Si hay errores de código se devuelven sin llamar al LLM, para no gastar llamadas en una carta que
    ya va a volver al redactor.
    """
    errores, avisos = comprobar(frases, ctx)
    if errores:
        return errores, avisos
    errores_g7, avisos_g7 = comprobar_afirmaciones(frases, llm)
    return errores_g7, [*avisos, *avisos_g7, *comprobar_exagera(frases, ctx.perfil, llm)]


def comprobar_edicion(texto: str, ctx: ContextoGuardian) -> list[Aviso]:
    """Comprueba un texto editado por el usuario contra todo el perfil (RF-60): G3 a G6 y G8, como avisos."""
    frases = [FraseLLM.model_construct(texto=t, ids=[]) for t in dividir_en_frases(texto)]
    analizador = _Analizador(ctx)
    errores: list[ErrorGuardian] = []
    for posicion, frase in enumerate(frases, start=1):
        errores.extend(analizador.frase(posicion, frase, None))
    errores.extend(analizador.longitud(frases))
    return [
        Aviso(
            codigo=e.codigo,
            mensaje=f"Frase {e.frase}: {e.mensaje}" if e.frase else f"El texto {e.mensaje}",
        )
        for e in errores
    ]
