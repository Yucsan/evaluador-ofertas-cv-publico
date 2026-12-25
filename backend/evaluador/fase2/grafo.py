"""Grafo de generación de una oferta hasta la revisión humana (RF-45 a RF-47, RF-51, RF-57, RF-58, RF-62; §4.9).

    redactar_carta ⇄ guardian_carta → redactar_resumen ⇄ guardian_resumen → armar_cv → revision_humana

Con `textos` en el perfil (D50), `textos_fijos → armar_cv → revision_humana`: sin LLM ni guardián.

Cada redacción y cada comprobación son nodos distintos, así el *checkpointer* guarda el estado entre
ellas y una oferta que se interrumpe se retoma en el nodo siguiente al último completado (RF-62).

Tras `revision_humana` el grafo **no termina nunca** (diseño §4.9): cada decisión se aplica en un nodo
(`exportar`, `aplicar_edicion`, `preparar_cambios` y la vuelta a la redacción, `descartar`, `reabrir`) y vuelve a
`revision_humana`, que se pausa otra vez. Así una oferta aprobada o descartada se puede reabrir (RF-59).

Notas de implementación (LangGraph 1.x):
- El estado guarda **datos JSON** (`model_dump(mode="json")`), no objetos de Pydantic: el serializador del
  *checkpointer* los reconstruye como diccionarios y avisa de que bloqueará los tipos no registrados.
  `documento()` y los `model_validate` de los nodos devuelven los modelos.
- Al reanudar tras un `interrupt`, el nodo que lo llamó se ejecuta otra vez desde el principio: en
  `revision_humana` no debe haber nada con efectos antes de `interrupt`.
- Los fallos que no son de Ollama (excepciones inesperadas) no se atrapan aquí: salen de `invoke` y
  `servicio.py` marca la oferta como `error`.
- La decisión llega como `{"decision": {...}, "token": "..."}` (`comando_decision`). El token permite a
  `servicio.py` saber si una petición de cambios ya se aplicó antes de un cierre del programa.
"""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import START, StateGraph
from langgraph.types import Command, interrupt

from evaluador import prompts
from evaluador.config import Config
from evaluador.fase2.cv import (
    SECCIONES_CV,
    armar_cv,
    avisos_de_textos,
    elementos_de_seccion,
    enfoque_del_cv,
    etiqueta_elemento,
    sin_borrados,
    textos_cv,
    version_de_partida,
    versiones_cv,
)
from evaluador.fase2.enfoques import competencias_sugeridas, detectar_enfoque, enfoque_por_id
from evaluador.fase2.exportar import exportar_carta, exportar_cv
from evaluador.fase2.guardian import (
    ContextoGuardian,
    comprobar,
    comprobar_afirmaciones,
    comprobar_con_llm,
    comprobar_edicion,
    comprobar_exagera,
    dividir_en_frases,
)
from evaluador.fase2.idioma import detectar_idioma
from evaluador.fase2.modelos import (
    CartaGuardada,
    CVArmado,
    Decision,
    Documento,
    ErrorGuardian,
    FraseLLM,
    OfertaFase2,
    RespuestaCarta,
    RespuestaResumen,
    ResumenGuardado,
    Version,
)
from evaluador.fase2.redaccion import (
    crear_llms,
    firma,
    mensaje_carta,
    mensaje_resumen,
    quitar_frases,
    redactar,
    texto_carta,
)
from evaluador.fase2.textos import documentos_fijos, idioma_textos
from evaluador.fase2.vocabulario import cargar_vocabulario
from evaluador.llm import LLM, ErrorOllama
from evaluador.modelos import Aviso, Perfil

_PALABRA = re.compile(r"\w+")


class EstadoGrafo(TypedDict, total=False):
    """Estado de una oferta (diseño §3, con datos JSON en lugar de modelos: ver el aviso del módulo).

    `ronda_carta` y `ronda_resumen` cuentan las redacciones de la ronda en curso (el máximo es
    `max_redacciones`); `siguiente` es la decisión de las aristas condicionales.

    Para las peticiones de cambios (RF-59): `destino` es lo que se está rehaciendo (`carta` o `resumen`),
    `comentario` el del usuario y `previo` el estado de ese documento antes de empezar, por si Ollama falla.
    `nota` es un aviso para el usuario sobre la última decisión (rechazada, o cambios que no se pudieron
    hacer); `avisos_exportacion` los de la última exportación y `ultimo_token` el de la última decisión.
    """

    oferta: dict
    carta: dict | None
    resumen: dict | None
    cv: dict | None
    estado: str
    decision_pendiente: dict | None
    exportados: list[str]
    fecha_aprobacion: str | None
    ronda_carta: int
    ronda_resumen: int
    siguiente: str
    comentario: str | None
    destino: str | None
    previo: dict | None
    nota: str | None
    avisos_exportacion: list[dict]
    ultimo_token: str | None
    historial_cv: list[dict]
    # T35: segunda carta (en inglés) cuando el idioma de la oferta no se detecta, y tiempo de la última exportación.
    carta_alternativa: dict | None
    ronda_carta_alternativa: int
    segundos_exportacion: float | None


PASOS_GENERAR = 5  # carta, comprobar carta, resumen, comprobar resumen, armar el CV (RF-82)


@dataclass
class ContextoGrafo:
    """Lo que necesitan los nodos y que no se guarda en el estado: perfil, configuración, LLMs y carpeta de salida."""

    perfil: Perfil
    config: Config
    redactor: LLM
    guardian: LLM
    vocabulario: list[str]
    hoy: date | None = None
    salida: Path | None = None  # carpeta donde `exportar` guarda los .docx y PDF (RF-55)
    # RF-82: `(identificador, paso_numero, pasos_total, texto)`; avisan del paso que empieza al generar y al exportar.
    progreso: Callable[[str, int, int, str], None] | None = None
    progreso_exportacion: Callable[[str, int, int, str], None] | None = None

    def avisar(self, identificador: str, paso_numero: int, texto: str) -> None:
        """Avisa de que empieza el paso `paso_numero` (de `PASOS_GENERAR`) de la generación de una oferta."""
        if self.progreso is not None:
            self.progreso(identificador, paso_numero, PASOS_GENERAR, texto)


def crear_contexto(
    perfil: Perfil, config: Config, modelo: str, url: str, hoy: date | None = None, salida: Path | None = None
) -> ContextoGrafo:
    """Contexto con Ollama: redactor a `temperatura_redaccion` y guardián a 0 (diseño §4.5).

    No llama a `comprobar()`: lo hace quien arranque la sesión.
    """
    redactor, guardian = crear_llms(modelo, url, config)
    return ContextoGrafo(perfil, config, redactor, guardian, cargar_vocabulario(), hoy, salida)


def config_hilo(identificador: str) -> dict:
    """Configuración de LangGraph para el hilo de una oferta: `thread_id` = identificador (RF-62)."""
    return {"configurable": {"thread_id": identificador}}


def estado_inicial(oferta: OfertaFase2) -> EstadoGrafo:
    return {
        "oferta": oferta.model_dump(mode="json"),
        "carta": None,
        "resumen": None,
        "cv": None,
        "estado": "generando",
        "decision_pendiente": None,
        "exportados": [],
        "fecha_aprobacion": None,
        "ronda_carta": 0,
        "ronda_resumen": 0,
        "siguiente": "",
        "comentario": None,
        "destino": None,
        "previo": None,
        "nota": None,
        "avisos_exportacion": [],
        "ultimo_token": None,
        "historial_cv": [],
        "carta_alternativa": None,
        "ronda_carta_alternativa": 0,
        "segundos_exportacion": None,
    }


CARTAS = ("carta", "carta_alternativa")


def documento(estado: dict, tipo: str) -> Documento | None:
    """La carta, la alternativa o el resumen del estado guardado, como `Documento` (`None` si no existe todavía)."""
    datos = estado.get(tipo)
    return Documento.model_validate(datos) if datos else None


def comando_decision(decision: Decision, token: str) -> Command:
    """Lo que hay que pasar a `invoke` para reanudar `revision_humana` con una decisión del usuario."""
    return Command(resume={"decision": decision.model_dump(mode="json"), "token": token})


# --- Texto vigente de la carta y el resumen -------------------------------------------------------


def version_vigente(doc: Documento | None) -> Version | None:
    """La última versión con contenido: la que se muestra y se exporta (una respuesta sin formato no cuenta)."""
    if doc is None:
        return None
    return next((v for v in reversed(doc.versiones) if v.contenido is not None), None)


def texto_carta_vigente(doc: Documento | None, perfil: Perfil) -> str | None:
    """Texto final de la carta: el del usuario tal cual, o el del redactor con la firma del perfil (RF-40)."""
    version = version_vigente(doc)
    if version is None:
        return None
    if isinstance(version.contenido, str):
        return version.contenido
    return texto_carta(version.contenido, firma(perfil)[0])  # type: ignore[arg-type]


def texto_resumen_vigente(doc: Documento | None) -> str | None:
    """Texto del resumen del CV (`None` si no hay ninguna frase)."""
    version = version_vigente(doc)
    if version is None:
        return None
    if isinstance(version.contenido, str):
        return version.contenido or None
    return " ".join(f.texto for f in version.contenido.frases) or None  # type: ignore[union-attr]


def cartas_activas(estado: dict) -> list[tuple[str, Documento]]:
    """Las cartas que se revisan y se exportan: la principal y la alternativa, sin las descartadas (RF-41)."""
    pares = [(t, documento(estado, t)) for t in CARTAS]
    return [(t, d) for t, d in pares if d is not None and not d.descartada]


def avisos_a_confirmar(estado: dict) -> dict[str, list[Aviso]]:
    """Avisos del guardián en la versión vigente de lo que se va a exportar (RF-59, T35).

    Cartas no descartadas y resumen (si no está fallido). Si hay alguno, aprobar exige `confirmar`.
    """
    docs = [*cartas_activas(estado)]
    resumen = documento(estado, "resumen")
    if resumen is not None and resumen.estado != "fallida":
        docs.append(("resumen", resumen))
    resultado = {}
    for tipo, doc in docs:
        version = version_vigente(doc)
        if version is not None and version.avisos:
            resultado[tipo] = list(version.avisos)
    return resultado


def tiempos(estado: dict) -> dict[str, float | None]:
    """Segundos de carta (con la alternativa, si la hay), resumen y exportación, y el total (RF-74, T35).

    `exportacion` y el total que la incluye solo existen tras aprobar; sin exportar, `total` suma lo generado.
    """
    carta = sum((d.segundos for _, d in ((t, documento(estado, t)) for t in CARTAS) if d is not None), 0.0)
    resumen_doc = documento(estado, "resumen")
    resumen = resumen_doc.segundos if resumen_doc else 0.0
    exportacion = estado.get("segundos_exportacion")
    return {
        "carta": carta,
        "resumen": resumen,
        "exportacion": exportacion,
        "total": carta + resumen + (exportacion or 0.0),
    }


# --- Validación de decisiones (RF-59, diseño §4.9) ---------------------------------------------------


def errores_cv(cv: CVArmado, perfil: Perfil) -> list[str]:
    """Problemas de un CV editado: solo vale elegir y ordenar elementos del perfil, nunca texto libre (RF-59)."""
    errores: list[str] = []
    enfoque = enfoque_del_cv(cv, perfil)
    for clave in SECCIONES_CV:
        validos = {e.id for e in elementos_de_seccion(perfil, clave, enfoque)}
        errores += [
            f"«{id_}» no es un elemento de la sección «{clave}» del perfil."
            for id_ in getattr(cv, clave)
            if id_ not in validos
        ]
    experiencias = {e.id: e for e in perfil.experiencia}
    for id_, indices in cv.tareas.items():
        if id_ not in experiencias:
            errores.append(f"«{id_}» no es una experiencia del perfil (tareas).")
            continue
        total = len(experiencias[id_].tareas)
        errores += [f"la experiencia «{id_}» no tiene la tarea {i}." for i in indices if not 0 <= i < total]
    errores += [
        f"«{id_}» (compacto) no es una experiencia elegida del CV." for id_ in cv.compactos if id_ not in cv.experiencia
    ]
    validas = {c.id for c in perfil.competencias}
    errores += [f"«{id_}» no es una competencia del perfil." for id_ in cv.competencias if id_ not in validas]
    return errores


def cv_editado(guardado: dict, editado: CVArmado, config: Config) -> CVArmado:
    """El CV que envía el usuario con lo que decide el servidor puesto encima: el enfoque y su detección.

    Las competencias (las del perfil y las marcadas) suman como máximo `cv_max_competencias` (RF-87).
    """
    fijos = {k: guardado.get(k) for k in ("enfoque", "enfoque_detectado", "puntuacion_enfoque")}
    competencias = editado.competencias[: config.cv_max_competencias]
    marcadas = editado.competencias_marcadas[: max(0, config.cv_max_competencias - len(competencias))]
    return editado.model_copy(update={**fijos, "competencias": competencias, "competencias_marcadas": marcadas})


NOMBRES_DOC = {"carta": "carta", "carta_alternativa": "carta alternativa", "resumen": "resumen"}


def motivo_rechazo(valores: dict, decision: Decision, perfil: Perfil) -> tuple[int, str] | None:
    """Por qué no se puede aplicar una decisión al estado actual: `(código HTTP, mensaje)` o `None` si vale.

    409 si la decisión no corresponde al estado de la oferta; 422 si la decisión está mal formada.
    """
    estado, accion = valores.get("estado"), decision.accion
    if estado in ("aprobada", "descartada"):
        if accion != "reabrir":
            return 409, f"La oferta está {estado}: solo se puede reabrir."
        return None
    if estado != "en_revision":
        return 409, f"La oferta está «{estado}»: todavía no admite decisiones."
    if accion == "reabrir":
        doc = documento(valores, decision.destino) if decision.destino in CARTAS else None
        if doc is not None and doc.descartada:  # recuperar una carta descartada (T35)
            return None
        return 409, "La oferta ya está en revisión."
    if decision.destino in CARTAS and accion in ("editar", "cambios") and documento(valores, decision.destino) is None:
        return 422, "Esta oferta no tiene carta alternativa."
    if accion == "aprobar":
        cartas = cartas_activas(valores)
        if not cartas or any(d.estado == "fallida" or version_vigente(d) is None for _, d in cartas):
            return 409, (
                "No se puede aprobar con la carta fallida: escríbela tú (editar), pide que se rehaga (cambios) "
                "o descártala si hay otra carta."
            )
        if any(d.estado == "requiere_revision" for _, d in cartas) and not decision.confirmar:
            return 409, "La carta requiere revisión: tras revisarla, confirma la aprobación (confirmar)."
        pendientes = avisos_a_confirmar(valores)
        if pendientes and not decision.confirmar:
            donde = ", ".join(NOMBRES_DOC[t] for t in pendientes)
            return 409, f"Hay avisos del guardián sin confirmar ({donde}): revísalos y confirma (confirmar)."
    elif accion == "descartar":
        if decision.destino == "resumen":
            return 422, "El resumen no se descarta: edítalo o pide cambios."
        if decision.destino in CARTAS:
            doc, otra = documento(valores, decision.destino), cartas_activas(valores)
            if doc is None:
                return 422, "Esta oferta no tiene carta alternativa: descarta la oferta entera."
            if doc.descartada:
                return 409, "Esa carta ya está descartada."
            if not [t for t, _ in otra if t != decision.destino]:
                return 409, "No se pueden descartar las dos cartas: descarta la oferta."
    elif accion == "editar":
        if decision.texto is None and decision.cv is None:
            return 422, "Indica qué editar: un texto (con su destino, carta o resumen) o el CV."
        if decision.texto is not None:
            if decision.destino is None:
                return 422, "Indica el destino del texto editado (carta o resumen)."
            if not decision.texto.strip():
                return 422, "El texto editado está vacío."
        if decision.cv is not None:
            cv = decision.cv.model_copy(update={"enfoque": (valores.get("cv") or {}).get("enfoque")})
            if valores.get("cv"):
                cv = sin_borrados(cv, perfil, CVArmado.model_validate(valores["cv"]))
            if problemas := errores_cv(cv, perfil):
                return 422, "El CV editado tiene elementos que no son del perfil: " + " ".join(problemas)
            sugeridas = competencias_sugeridas(enfoque_del_cv(cv, perfil), perfil)
            fuera = [c for c in cv.competencias_marcadas if c not in sugeridas]
            if fuera:
                return 400, "Hay competencias marcadas que no están entre las sugeridas del enfoque: " + ", ".join(
                    f"«{c}»" for c in fuera
                )
    elif accion == "enfoque":
        if enfoque_por_id(perfil, decision.enfoque) is None:
            return 400, f"No existe el enfoque «{decision.enfoque}» en el perfil."
    elif accion == "cambios":
        if perfil.textos is not None:
            return 409, (
                "«Pedir cambios» no está disponible: la carta y el resumen se montan con los textos fijos del perfil "
                "y no los redacta el modelo. Edítalos a mano o cambia `textos` en el perfil y regenera."
            )
        if decision.destino is None:
            return 422, "Indica qué hay que rehacer (carta o resumen)."
        if not (decision.comentario or "").strip():
            return 422, "Escribe un comentario para pedir cambios."
    return None


def entrada_historial_cv(antes: CVArmado, despues: CVArmado, perfil: Perfil) -> dict | None:
    """Entrada de historial de una edición del CV (RF-61): lo quitado y lo añadido. `None` si no cambia nada."""
    elementos = {e.id: (seccion, e) for seccion, _, e in perfil.elementos()}

    def nombre(id_: str) -> str:
        return etiqueta_elemento(*elementos[id_]) if id_ in elementos else id_

    quitados: list[str] = []
    anadidos: list[str] = []
    for seccion in SECCIONES_CV:
        previos, nuevos = getattr(antes, seccion), getattr(despues, seccion)
        quitados += [nombre(i) for i in previos if i not in nuevos]
        anadidos += [nombre(i) for i in nuevos if i not in previos]
    for id_ in despues.experiencia:
        previas, nuevas = antes.tareas.get(id_, []), despues.tareas.get(id_, [])
        if id_ in antes.experiencia and id_ in elementos:
            experiencia = elementos[id_][1]
            quitados += [f"tarea de {nombre(id_)}: {experiencia.tareas[i]}" for i in previas if i not in nuevas]
            anadidos += [f"tarea de {nombre(id_)}: {experiencia.tareas[i]}" for i in nuevas if i not in previas]
    if not quitados and not anadidos:
        return None
    partes = []
    if quitados:
        partes.append("Quitado: " + "; ".join(quitados))
    if anadidos:
        partes.append("Añadido: " + "; ".join(anadidos))
    return {
        "tipo": "cv",
        "fecha": _ahora(),
        "resumen": "CV editado. " + ". ".join(partes) + ".",
        "quitados": quitados,
        "anadidos": anadidos,
    }


# --- Utilidades ------------------------------------------------------------------------------


def _frases(contenido: CartaGuardada | ResumenGuardado | str | None) -> list[FraseLLM]:
    if isinstance(contenido, RespuestaCarta):
        return [f for parrafo in contenido.parrafos for f in parrafo]
    if isinstance(contenido, RespuestaResumen):
        return list(contenido.frases)
    return []


def _guardable(respuesta: RespuestaCarta | RespuestaResumen) -> CartaGuardada | ResumenGuardado:
    """Pasa una respuesta (posiblemente recortada por `quitar_frases`) al modelo que se guarda."""
    destino = CartaGuardada if isinstance(respuesta, RespuestaCarta) else ResumenGuardado
    return destino.model_validate(respuesta.model_dump())


def _ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _palabras(frases: list[FraseLLM]) -> int:
    return len(_PALABRA.findall(" ".join(f.texto for f in frases)))


def _renumerar_avisos_llm(avisos: list[Aviso], quitadas: set[int]) -> list[Aviso]:
    """Avisos del guardián de LLM de una versión, con «Frase N» renumerado tras quitar las frases `quitadas`.

    Los avisos de una frase quitada se descartan; `guardian_llm_no_disponible` se conserva tal cual.
    """
    resultado = []
    for aviso in avisos:
        if aviso.codigo == "guardian_llm_no_disponible":
            resultado.append(aviso)
        elif aviso.codigo == "exagera" and (m := re.match(r"Frase (\d+):", aviso.mensaje)):
            n = int(m.group(1))
            if n not in quitadas:
                nuevo = n - sum(1 for q in quitadas if q < n)
                resultado.append(Aviso(codigo="exagera", mensaje=f"Frase {nuevo}:" + aviso.mensaje[m.end() :]))
    return resultado


class _Etapas:
    """Los nodos de la carta y del resumen comparten código: solo cambian los datos de cada `tipo`."""

    def __init__(self, ctx: ContextoGrafo):
        self.ctx = ctx

    def enfoque_nombre(self, estado: EstadoGrafo, oferta: OfertaFase2) -> str | None:
        """Nombre del enfoque de la candidatura para la línea de orientación (RF-86); `None` sin enfoques en el perfil.

        Si el CV ya está armado, el suyo (puede haberlo cambiado el usuario); si no, el elegido antes de
        «Regenerar» o el detectado.
        """
        perfil = self.ctx.perfil
        if not perfil.enfoques:
            return None
        cv = estado.get("cv") or {}
        enfoque = enfoque_por_id(perfil, cv.get("enfoque")) or enfoque_por_id(perfil, oferta.enfoque_elegido)
        if enfoque is None:
            enfoque = enfoque_por_id(perfil, detectar_enfoque(oferta, perfil, self.ctx.vocabulario)[0])
        return enfoque.nombre if enfoque else None

    def limites(self, tipo: str) -> tuple[int, int]:
        c = self.ctx.config
        if tipo in CARTAS:
            return c.carta_min_palabras, c.carta_max_palabras
        return c.resumen_min_palabras, c.resumen_max_palabras

    # -- redactar ------------------------------------------------------------------------------

    def redactar(self, tipo: str, estado: EstadoGrafo) -> dict[str, Any]:
        """Una redacción del redactor. Guarda la versión; las comprobaciones las hace el guardián."""
        ctx = self.ctx
        oferta = OfertaFase2.model_validate(estado["oferta"])
        cambios: dict[str, Any] = {"estado": "generando"}
        doc = documento(estado, tipo)
        if doc is None:
            if tipo == "carta" and ctx.config.idioma_forzado:
                idioma = ctx.config.idioma_forzado  # idioma forzado por configuración: sin detección
            elif tipo == "carta":
                idioma, avisos = detectar_idioma(oferta.texto)
                nuevos = [a for a in avisos if a.codigo not in {x.codigo for x in oferta.avisos}]
                if nuevos:
                    cambios["oferta"] = oferta.model_copy(update={"avisos": [*oferta.avisos, *nuevos]}).model_dump(
                        mode="json"
                    )
                if idioma == "indeterminado":  # la principal va en español; la alternativa, en inglés (RF-41)
                    idioma = "es"
            elif tipo == "carta_alternativa":
                idioma = "en"
            else:
                idioma = documento(estado, "carta").idioma  # type: ignore[union-attr]
            doc = Documento(
                tipo=tipo,  # type: ignore[arg-type]
                estado="fallida",
                motivo="en generación",
                idioma=idioma,
                modelo=ctx.redactor.nombre,
                prompt=prompts.VERSION_CARTA if tipo in CARTAS else prompts.VERSION_RESUMEN,
            )

        ronda_previa = estado.get(f"ronda_{tipo}", 0)
        nombre = {"carta": "la carta", "carta_alternativa": "la carta alternativa", "resumen": "el resumen"}[tipo]
        repeticion = f" (redacción {ronda_previa + 1} de {ctx.config.max_redacciones})" if ronda_previa > 0 else ""
        ctx.avisar(oferta.identificador, 3 if tipo == "resumen" else 1, f"Redactando {nombre}{repeticion}")
        en_cambios = estado.get("destino") == tipo  # petición de cambios del usuario (RF-59)
        ultima = doc.versiones[-1] if doc.versiones else None
        # La primera redacción de una petición de cambios parte de la versión vigente, sin errores antiguos.
        errores = ultima.errores if ultima and ronda_previa > 0 else []
        origen = ultima if ultima and ultima.contenido is not None else version_vigente(doc)
        anterior = self.anterior(tipo, origen)
        comentario = estado.get("comentario") if en_cambios else None
        minimo, maximo = self.limites(tipo)
        mensaje_fn = mensaje_carta if tipo in CARTAS else mensaje_resumen
        mensaje = mensaje_fn(
            oferta,
            ctx.perfil,
            doc.idioma,
            anterior,
            errores,
            comentario,
            minimo,
            maximo,
            ctx.hoy,
            enfoque_nombre=self.enfoque_nombre(estado, oferta),
        )

        inicio = time.perf_counter()
        try:
            resultado = redactar(ctx.redactor, mensaje, RespuestaCarta if tipo in CARTAS else RespuestaResumen)
        except ErrorOllama as error:  # RF-45: sin reintento
            if en_cambios:  # una petición de cambios no estropea una versión buena: se avisa y se sigue
                nota = f"No se pudo rehacer la {tipo}: {error}"
                return {**cambios, "nota": nota, "siguiente": "avanzar"}
            doc.estado, doc.motivo = "fallida", str(error)
            doc.segundos += time.perf_counter() - inicio
            return {**cambios, tipo: doc.model_dump(mode="json"), "siguiente": "avanzar"}

        ronda = ronda_previa + 1
        doc.redacciones += 1
        doc.segundos += time.perf_counter() - inicio
        numero = len(doc.versiones) + 1
        version = Version(numero=numero, origen="redactor", fecha=_ahora(), comentario=comentario)
        if isinstance(resultado, ErrorGuardian):  # G1: no hay frases que comprobar
            version.errores = [resultado]
            doc.versiones.append(version)
            if ronda >= ctx.config.max_redacciones:
                siguiente = "avanzar"
                if en_cambios:  # se conserva el estado que tenía el documento antes de la petición
                    previo = estado.get("previo") or {}
                    doc.estado, doc.motivo = previo.get("estado", doc.estado), previo.get("motivo")
                    cambios["nota"] = (
                        f"No se pudo rehacer la {tipo}: {ronda} respuestas del redactor sin formato válido."
                    )
                else:
                    doc.estado = "fallida"
                    doc.motivo = f"{ronda} respuestas del redactor sin formato válido (última: {resultado.mensaje})"
            else:
                siguiente = "redactar"
        else:
            version.contenido = _guardable(resultado)
            doc.versiones.append(version)
            siguiente = "guardian"
        return {**cambios, tipo: doc.model_dump(mode="json"), f"ronda_{tipo}": ronda, "siguiente": siguiente}

    @staticmethod
    def anterior(tipo: str, version: Version | None) -> RespuestaCarta | RespuestaResumen | None:
        """La versión anterior que se manda al redactor. Un texto del usuario no tiene `ids`: se trocea en frases."""
        if version is None or version.contenido is None:
            return None
        if not isinstance(version.contenido, str):
            return version.contenido
        frases = [FraseLLM.model_construct(texto=t, ids=[]) for t in dividir_en_frases(version.contenido)]
        if tipo in CARTAS:
            return RespuestaCarta.model_construct(saludo="", parrafos=[frases], despedida="")
        return RespuestaResumen.model_construct(frases=frases)

    # -- guardián ------------------------------------------------------------------------------

    def contexto_guardian(self, tipo: str, oferta: OfertaFase2, doc: Documento) -> ContextoGuardian:
        minimo, maximo = self.limites(tipo)
        return ContextoGuardian(
            perfil=self.ctx.perfil,
            requisitos=oferta.requisitos,
            vocabulario=self.ctx.vocabulario,
            idioma=doc.idioma,
            min_palabras=minimo,
            max_palabras=maximo,
            empresa=oferta.empresa if tipo in CARTAS else None,
            puesto=oferta.puesto if tipo in CARTAS else None,
            hoy=self.ctx.hoy,
        )

    def guardian(self, tipo: str, estado: EstadoGrafo) -> dict[str, Any]:
        """Comprueba la última versión (código y, si pasa, LLM) y decide: terminar, repetir o quitar frases."""
        ctx = self.ctx
        oferta = OfertaFase2.model_validate(estado["oferta"])
        doc = documento(estado, tipo)
        assert doc is not None
        nombre = {"carta": "la carta", "carta_alternativa": "la carta alternativa", "resumen": "el resumen"}[tipo]
        ctx.avisar(oferta.identificador, 4 if tipo == "resumen" else 2, f"Comprobando {nombre}")
        version = doc.versiones[-1]
        ctx_g = self.contexto_guardian(tipo, oferta, doc)

        inicio = time.perf_counter()
        errores, avisos = comprobar_con_llm(_frases(version.contenido), ctx_g, ctx.guardian)
        avisos = [*avisos, *(firma(ctx.perfil)[1] if tipo in CARTAS else [])]
        version.errores, version.avisos = errores, avisos

        if not errores:
            doc.estado, doc.motivo, siguiente = "lista", None, "avanzar"
        elif estado.get(f"ronda_{tipo}", 0) < ctx.config.max_redacciones:
            siguiente = "redactar"
        else:
            self.quitar(tipo, doc, ctx_g, errores)
            siguiente = "avanzar"
        doc.segundos += time.perf_counter() - inicio
        return {tipo: doc.model_dump(mode="json"), "siguiente": siguiente}

    def quitar(self, tipo: str, doc: Documento, ctx_g: ContextoGuardian, errores: list[ErrorGuardian]) -> None:
        """Tras la última redacción: quita las frases con errores y fija el estado (RF-46 y RF-51).

        Se añade una versión nueva con el texto limpio, así la redacción original y sus errores se conservan.
        """
        original = doc.versiones[-1]
        limpia, quitadas = quitar_frases(original.contenido, errores)  # type: ignore[type-var]
        if all(e.codigo == "afirmacion_sin_id" for e in errores):
            # G7 y `exagera` ya se ejecutaron en esta redacción (§4.4: una llamada cada uno): no se repiten.
            # Las frases de G7 ya se han quitado; los avisos del LLM se reutilizan con la numeración nueva.
            frases = _frases(limpia)
            avisos_llm = _renumerar_avisos_llm(original.avisos, {e.frase for e in errores if e.frase})
        else:
            # G7 y `exagera` no se ejecutaron (había errores de código o de longitud): se hacen ahora sobre lo que
            # queda. Las frases sin `ids` que afirman algo (G7) también se quitan; `exagera` solo avisa (D3).
            errores_g7, avisos_llm = comprobar_afirmaciones(_frases(limpia), self.ctx.guardian)
            if errores_g7:
                limpia, quitadas_g7 = quitar_frases(limpia, errores_g7)  # type: ignore[type-var]
                quitadas = [*quitadas, *quitadas_g7]
            frases = _frases(limpia)
            avisos_llm += comprobar_exagera(frases, self.ctx.perfil, self.ctx.guardian)
        palabras = _palabras(frases)
        _, avisos = comprobar(frases, ctx_g)
        avisos = [*avisos, *avisos_llm, *(firma(self.ctx.perfil)[1] if tipo in CARTAS else [])]
        avisos += [
            Aviso(codigo="frase_quitada", mensaje=f"Se quitó la frase «{q.texto}»: {q.motivo}") for q in quitadas
        ]
        minimo, maximo = ctx_g.min_palabras, ctx_g.max_palabras
        if not minimo <= palabras <= maximo:
            avisos.append(
                Aviso(codigo="longitud", mensaje=f"El texto tiene {palabras} palabras (de {minimo} a {maximo}).")
            )
        doc.versiones.append(
            Version(
                numero=len(doc.versiones) + 1,
                origen="redactor",
                fecha=_ahora(),
                contenido=_guardable(limpia),
                avisos=avisos,
                quitadas=quitadas,
            )
        )
        if tipo in CARTAS and not any(f.ids for f in frases):
            doc.estado, doc.motivo = "fallida", "tras quitar las frases con errores no queda ninguna frase con ids"
        elif tipo in CARTAS and palabras < minimo:
            doc.estado = "fallida"
            doc.motivo = f"tras quitar las frases con errores quedan {palabras} palabras (mínimo {minimo})"
        elif tipo == "resumen" and not frases:
            doc.estado, doc.motivo = "fallida", "tras quitar las frases con errores no queda ninguna frase"
        else:
            doc.estado, doc.motivo = "requiere_revision", None


# --- Construcción del grafo ----------------------------------------------------------------------


def idioma_indeterminado(estado: dict) -> bool:
    """Si la detección del idioma de la oferta dio `indeterminado` (aviso `idioma_indeterminado`, RF-41)."""
    return any(a.get("codigo") == "idioma_indeterminado" for a in estado["oferta"].get("avisos", []))


def _aviso_sin_resumen(resumen: Documento | None) -> Aviso | None:
    """Aviso `sin_resumen` del CV si el resumen no existe o quedó `fallida` (RF-51); `None` si el CV lo lleva."""
    if resumen is not None and resumen.estado != "fallida":
        return None
    motivo = resumen.motivo if resumen and resumen.motivo else "no se generó"
    return Aviso(codigo="sin_resumen", mensaje=f"El CV sale sin resumen: {motivo}.")


def _cv_con_aviso_resumen(cv: dict, resumen: Documento | None) -> dict:
    """El CV guardado con el aviso `sin_resumen` al día (cambia al rehacer o editar el resumen)."""
    avisos = [a for a in cv["avisos"] if a["codigo"] != "sin_resumen"]
    if (aviso := _aviso_sin_resumen(resumen)) is not None:
        avisos.append(aviso.model_dump(mode="json"))
    return {**cv, "avisos": avisos}


def construir_grafo(ctx: ContextoGrafo, checkpointer: BaseCheckpointSaver) -> Any:
    """Compila el grafo de una oferta con el *checkpointer* dado (`MemorySaver` o `SqliteSaver`)."""
    etapas = _Etapas(ctx)

    def enfoque_de_la_oferta(oferta: OfertaFase2) -> str | None:
        if not ctx.perfil.enfoques:
            return None
        if enfoque_por_id(ctx.perfil, oferta.enfoque_elegido):
            return oferta.enfoque_elegido
        return detectar_enfoque(oferta, ctx.perfil, ctx.vocabulario)[0]

    def montar_fijos(estado: EstadoGrafo, oferta: OfertaFase2, enfoque: str | None) -> dict[str, Any]:
        previos = {t: documento(estado, t) for t in (*CARTAS, "resumen")}
        docs = documentos_fijos(oferta, ctx.perfil, enfoque, ctx.config, _ahora(), previos)
        return {tipo: doc.model_dump(mode="json") for tipo, doc in docs.items()}

    def textos_fijos(estado: EstadoGrafo) -> dict[str, Any]:
        """Carta y resumen con los textos del perfil (D50, RF-101): sin Ollama ni guardián."""
        oferta = OfertaFase2.model_validate(estado["oferta"])
        ctx.avisar(oferta.identificador, 1, "Montando la carta y el resumen")
        cambios = montar_fijos(estado, oferta, enfoque_de_la_oferta(oferta))
        _, avisos = idioma_textos(oferta, ctx.config)
        nuevos = [a for a in avisos if a.codigo not in {x.codigo for x in oferta.avisos}]
        if nuevos:
            cambios["oferta"] = oferta.model_copy(update={"avisos": [*oferta.avisos, *nuevos]}).model_dump(mode="json")
        return {**cambios, "estado": "generando"}

    def armar(estado: EstadoGrafo) -> dict[str, Any]:
        oferta = OfertaFase2.model_validate(estado["oferta"])
        carta = documento(estado, "carta")
        resumen = documento(estado, "resumen")
        ctx.avisar(oferta.identificador, 5, "Armando el CV")
        idioma = carta.idioma if carta else "es"  # el CV sale una vez, con el idioma de la carta principal
        elegido = oferta.enfoque_elegido if enfoque_por_id(ctx.perfil, oferta.enfoque_elegido) else None
        cv = armar_cv(oferta, ctx.perfil, ctx.config, ctx.hoy or date.today(), idioma, elegido, ctx.vocabulario)
        if (aviso := _aviso_sin_resumen(resumen)) is not None:  # el CV nunca queda bloqueado por el resumen (RF-51)
            cv.avisos.append(aviso)
        return {"cv": cv.model_dump(mode="json"), "estado": "en_revision"}

    def revision_humana(estado: EstadoGrafo) -> dict[str, Any]:
        # Nada con efectos antes de `interrupt`: al reanudar, el nodo se ejecuta otra vez desde el principio.
        respuesta = interrupt({"identificador": estado["oferta"]["identificador"], "estado": estado["estado"]})
        # `comando_decision` envía `{"decision": ..., "token": ...}`; también vale la decisión sola.
        datos, token = (respuesta["decision"], respuesta.get("token")) if "decision" in respuesta else (respuesta, None)
        try:
            rechazo = motivo_rechazo(estado, Decision.model_validate(datos), ctx.perfil)
        except ValueError as error:  # Pydantic: decisión mal formada
            rechazo = (422, f"Decisión no válida: {error}")
        resultado: dict[str, Any] = {"decision_pendiente": datos, "ultimo_token": token}
        if rechazo is not None:  # el servicio ya filtra estas decisiones; aquí es la segunda barrera
            return {**resultado, "nota": rechazo[1], "siguiente": "rechazada"}
        return {**resultado, "nota": None, "siguiente": datos["accion"]}

    def decision(estado: EstadoGrafo) -> Decision:
        return Decision.model_validate(estado["decision_pendiente"])

    def exportar(estado: EstadoGrafo) -> dict[str, Any]:
        """Aprobar: .docx y PDF de la carta y el CV en la carpeta de salida (RF-55). Sobrescribe si ya existían."""
        if ctx.salida is None:
            raise RuntimeError("no hay carpeta de salida para exportar")
        oferta = OfertaFase2.model_validate(estado["oferta"])
        carta = documento(estado, "carta")
        resumen = documento(estado, "resumen")
        cv = CVArmado.model_validate(estado["cv"])
        assert carta is not None and cartas_activas(estado)  # `motivo_rechazo` ya lo comprobó
        resumen_texto = texto_resumen_vigente(resumen) if resumen and resumen.estado != "fallida" else None
        secciones = textos_cv(cv, ctx.perfil, carta.idioma, resumen_texto, oferta)
        fijos = ctx.perfil.textos is not None  # D51: CV en color, el más completo que quepa en 1 página
        versiones = versiones_cv(cv, ctx.perfil, carta.idioma, resumen_texto, oferta) if fijos else None
        activas = cartas_activas(estado)
        total, hechos = 2 * (1 + len(activas)), [0]  # RF-82: .docx y PDF del CV y de cada carta (4 o 6 pasos)

        def avisar(texto: str) -> None:
            hechos[0] += 1
            if ctx.progreso_exportacion is not None:
                ctx.progreso_exportacion(oferta.identificador, hechos[0], total, texto)

        inicio = time.perf_counter()
        r_cv = exportar_cv(
            secciones,
            ctx.salida,
            oferta.empresa,
            oferta.identificador,
            ctx.config.soffice,
            1 if fijos else ctx.config.cv_max_paginas,
            avisar=avisar,
            color=fijos,
            versiones=versiones,
            de_partida=version_de_partida(cv),
        )
        r_cartas = [
            exportar_carta(
                texto_carta_vigente(doc, ctx.perfil) or "",
                ctx.salida,
                oferta.empresa,
                oferta.identificador,
                ctx.config.soffice,
                tipo=tipo,
                avisar=avisar,
            )
            for tipo, doc in activas
        ]
        segundos = time.perf_counter() - inicio
        resultados = [r_cv, *r_cartas]
        rutas = [ruta for r in resultados for ruta in (r.docx, r.pdf)]
        return {
            "estado": "aprobada",
            "exportados": [r.name for r in rutas if r is not None],
            "avisos_exportacion": [a.model_dump(mode="json") for r in resultados for a in r.avisos],
            "fecha_aprobacion": _ahora(),
            "segundos_exportacion": segundos,
            "siguiente": "revision",
        }

    def aplicar_edicion(estado: EstadoGrafo) -> dict[str, Any]:
        """Editar: guarda la edición como versión del usuario. El guardián solo avisa, no bloquea (RF-60)."""
        d = decision(estado)
        oferta = OfertaFase2.model_validate(estado["oferta"])
        cambios: dict[str, Any] = {"estado": "en_revision", "siguiente": "revision"}
        cv = estado["cv"]
        if d.texto is not None and d.destino is not None:
            doc = documento(estado, d.destino)
            assert doc is not None
            texto = d.texto.strip()
            avisos = []  # con textos fijos no pasa el guardián (RF-101)
            if ctx.perfil.textos is None:
                avisos = comprobar_edicion(texto, etapas.contexto_guardian(d.destino, oferta, doc))
            doc.versiones.append(
                Version(numero=len(doc.versiones) + 1, origen="usuario", fecha=_ahora(), contenido=texto, avisos=avisos)
            )
            doc.estado, doc.motivo = "lista", None  # el texto es del usuario: ya no «requiere revisión»
            cambios[d.destino] = doc.model_dump(mode="json")
            if d.destino == "resumen":
                cv = _cv_con_aviso_resumen(cv, doc)
        if d.cv is not None:
            guardado = CVArmado.model_validate(cv)
            cv = {**cv, **sin_borrados(guardado, ctx.perfil).model_dump(mode="json", exclude={"avisos"})}
            editado = cv_editado(cv, sin_borrados(d.cv, ctx.perfil, guardado), ctx.config)
            nuevo = {**editado.model_dump(mode="json"), "avisos": cv["avisos"]}  # los avisos del armado no se borran
            if ctx.perfil.textos is not None:  # salvo los que dependen de lo que sale en el CV, que se recalculan
                carta = documento(estado, "carta")
                propios = avisos_de_textos(editado, ctx.perfil, carta.idioma if carta else "es", oferta)
                otros = [a for a in cv["avisos"] if a["codigo"] not in ("proyecto_sin_cv", "cv_sin_traducir")]
                nuevo["avisos"] = [*otros, *(a.model_dump(mode="json") for a in propios)]
            entrada = entrada_historial_cv(CVArmado.model_validate(cv), editado, ctx.perfil)
            if entrada is not None:
                cambios["historial_cv"] = [*estado.get("historial_cv", []), entrada]
            cv = nuevo
        cambios["cv"] = cv
        return cambios

    def cambiar_enfoque(estado: EstadoGrafo) -> dict[str, Any]:
        """Cambiar el enfoque: vuelve a armar el CV con sus reglas, sin LLM y conservando el resumen (RF-86)."""
        d = decision(estado)
        oferta = OfertaFase2.model_validate(estado["oferta"])
        nuevos = montar_fijos(estado, oferta, d.enfoque) if ctx.perfil.textos is not None else {}
        carta = documento({**estado, **nuevos}, "carta")
        idioma = carta.idioma if carta else "es"
        cv = armar_cv(oferta, ctx.perfil, ctx.config, ctx.hoy or date.today(), idioma, d.enfoque, ctx.vocabulario)
        return {
            **nuevos,
            "cv": _cv_con_aviso_resumen(cv.model_dump(mode="json"), documento({**estado, **nuevos}, "resumen")),
            "estado": "en_revision",
            "siguiente": "revision",
        }

    def preparar_cambios(estado: EstadoGrafo) -> dict[str, Any]:
        """Pedir cambios: nueva ronda de 3 redacciones con el comentario del usuario (RF-59)."""
        d = decision(estado)
        tipo = d.destino
        assert tipo is not None and d.comentario is not None
        doc = documento(estado, tipo)
        assert doc is not None
        return {
            "estado": "generando",
            "destino": tipo,
            "comentario": d.comentario.strip(),
            f"ronda_{tipo}": 0,
            "previo": {"estado": doc.estado, "motivo": doc.motivo},
            "siguiente": tipo,
        }

    def terminar_cambios(estado: EstadoGrafo) -> dict[str, Any]:
        cambios: dict[str, Any] = {
            "estado": "en_revision",
            "destino": None,
            "comentario": None,
            "previo": None,
            "siguiente": "revision",
        }
        if estado.get("destino") == "resumen" and estado.get("cv"):
            cambios["cv"] = _cv_con_aviso_resumen(estado["cv"], documento(estado, "resumen"))
        return cambios

    def descartar(estado: EstadoGrafo) -> dict[str, Any]:
        d = decision(estado)
        if d.destino in CARTAS:  # descarta solo una carta; la oferta sigue en revisión (T35)
            doc = documento(estado, d.destino)
            assert doc is not None
            doc.descartada = True
            return {d.destino: doc.model_dump(mode="json"), "siguiente": "revision"}
        return {"estado": "descartada", "siguiente": "revision"}

    def reabrir(estado: EstadoGrafo) -> dict[str, Any]:
        d = decision(estado)
        solo_una = estado["estado"] == "en_revision" and d.destino in CARTAS
        cambios: dict[str, Any] = {"siguiente": "revision"}
        if not solo_una:
            cambios |= {"estado": "en_revision", "fecha_aprobacion": None, "avisos_exportacion": []}
        for tipo in [d.destino] if solo_una else CARTAS:
            doc = documento(estado, tipo)  # type: ignore[arg-type]
            if doc is not None and doc.descartada:
                doc.descartada = False
                cambios[tipo] = doc.model_dump(mode="json")  # type: ignore[index]
        return cambios

    def elegir(estado: EstadoGrafo) -> str:
        return estado["siguiente"]

    def elegir_tras(tipo: str):
        """Tras la última redacción de una petición de cambios se vuelve a la revisión, no a la fase siguiente.

        Tras la carta principal, si el idioma no se detectó y aún no hay alternativa, se redacta la alternativa.
        """

        def _elegir(estado: EstadoGrafo) -> str:
            siguiente = estado["siguiente"]
            if siguiente != "avanzar":
                return siguiente
            if estado.get("destino") == tipo:
                return "terminar"
            forzado = ctx.config.idioma_forzado is not None
            if tipo == "carta" and not forzado and idioma_indeterminado(estado) and not estado.get("carta_alternativa"):
                return "alternativa"
            return siguiente

        return _elegir

    g = StateGraph(EstadoGrafo)
    g.add_node("redactar_carta", lambda e: etapas.redactar("carta", e))
    g.add_node("guardian_carta", lambda e: etapas.guardian("carta", e))
    g.add_node("redactar_carta_alternativa", lambda e: etapas.redactar("carta_alternativa", e))
    g.add_node("guardian_carta_alternativa", lambda e: etapas.guardian("carta_alternativa", e))
    g.add_node("redactar_resumen", lambda e: etapas.redactar("resumen", e))
    g.add_node("guardian_resumen", lambda e: etapas.guardian("resumen", e))
    g.add_node("textos_fijos", textos_fijos)
    g.add_node("armar_cv", armar)
    g.add_node("revision_humana", revision_humana)
    g.add_node("exportar", exportar)
    g.add_node("aplicar_edicion", aplicar_edicion)
    g.add_node("cambiar_enfoque", cambiar_enfoque)
    g.add_node("preparar_cambios", preparar_cambios)
    g.add_node("terminar_cambios", terminar_cambios)
    g.add_node("descartar", descartar)
    g.add_node("reabrir", reabrir)

    g.add_conditional_edges(
        START,
        lambda _: "textos_fijos" if ctx.perfil.textos is not None else "redactar_carta",
        ["textos_fijos", "redactar_carta"],
    )
    g.add_edge("textos_fijos", "armar_cv")
    for tipo, siguiente_fase in (
        ("carta", "redactar_resumen"),
        ("carta_alternativa", "redactar_resumen"),
        ("resumen", "armar_cv"),
    ):
        destinos = {"redactar": f"redactar_{tipo}", "avanzar": siguiente_fase, "terminar": "terminar_cambios"}
        if tipo == "carta":
            destinos["alternativa"] = "redactar_carta_alternativa"
        g.add_conditional_edges(f"redactar_{tipo}", elegir_tras(tipo), {**destinos, "guardian": f"guardian_{tipo}"})
        g.add_conditional_edges(f"guardian_{tipo}", elegir_tras(tipo), destinos)
    g.add_edge("armar_cv", "revision_humana")
    g.add_conditional_edges(
        "revision_humana",
        elegir,
        {
            "aprobar": "exportar",
            "editar": "aplicar_edicion",
            "enfoque": "cambiar_enfoque",
            "cambios": "preparar_cambios",
            "descartar": "descartar",
            "reabrir": "reabrir",
            "rechazada": "revision_humana",
        },
    )
    g.add_conditional_edges(
        "preparar_cambios",
        elegir,
        {
            "carta": "redactar_carta",
            "carta_alternativa": "redactar_carta_alternativa",
            "resumen": "redactar_resumen",
        },
    )
    for nodo in ("exportar", "aplicar_edicion", "cambiar_enfoque", "terminar_cambios", "descartar", "reabrir"):
        g.add_edge(nodo, "revision_humana")  # el grafo nunca termina: siempre se puede reabrir (§4.9)
    return g.compile(checkpointer=checkpointer)
