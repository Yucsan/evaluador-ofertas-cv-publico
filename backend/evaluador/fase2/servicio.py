"""Servicio de la fase 2: la única puerta de la CLI y de la API (RF-58 a RF-63, RF-70; diseño §4.10).

Reúne el bloqueo de la carpeta de salida, la sesión (`sesion.json`), el índice y la cola (`almacen.py`)
y el grafo de cada oferta (`grafo.py`). Toda la lógica de generar, decidir y retomar está aquí, para que la
línea de comandos y la web no la repitan.

- `generar` prepara y encola las ofertas; `trabajar_cola` las genera **de una en una** hasta la revisión.
- `decidir` aplica una decisión del usuario. Aprobar, editar, descartar y reabrir se resuelven al momento;
  pedir cambios se encola con prioridad sobre las ofertas sin generar (RF-63).
- Una cola de la que nunca se saca una oferta hasta que termina (`quitar` va al final) permite retomar tras
  un cierre del programa: la oferta sigue en la cola y el grafo continúa desde el último nodo guardado.
"""

import json
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from evaluador.config import Config, resolver_modelo, resolver_url
from evaluador.ejecucion import crear_ejecucion, evaluar_ofertas
from evaluador.fase2.almacen import (
    NOMBRE_SQLITE,
    Almacen,
    Bloqueo,
    ErrorBloqueo,
    FilaOferta,
    ItemCola,
    guardar_sesion,
    leer_sesion,
)
from evaluador.fase2.cv import elementos_perfil, enfoque_del_cv, ids_tecnologias_en_pantalla, secciones_cv, sin_borrados
from evaluador.fase2.enfoques import avisos_enfoques, competencias_sugeridas, enfoques_de
from evaluador.fase2.entrada import ErrorEntrada, cargar_ejecucion, identificador, preparar
from evaluador.fase2.grafo import (
    PASOS_GENERAR,
    ContextoGrafo,
    avisos_a_confirmar,
    comando_decision,
    config_hilo,
    construir_grafo,
    crear_contexto,
    documento,
    estado_inicial,
    motivo_rechazo,
    texto_carta_vigente,
    texto_resumen_vigente,
    tiempos,
    version_vigente,
)
from evaluador.fase2.modelos import CVArmado, Decision, OfertaFase2, Preparacion, Progreso
from evaluador.fase2.proyectos import ErrorGuardado, FormularioProyecto, guardar, vista
from evaluador.llm import LLM, ErrorOllama, OllamaLLM
from evaluador.modelos import Aviso, Ejecucion, OfertaEvaluada, Perfil
from evaluador.perfil import ErrorPerfil, cargar_perfil_con_huella
from evaluador.salida import ErrorSalida, escribir_resultados, preparar_carpeta, rutas_resultados
from evaluador.separacion import separar

NOMBRE_HILO = "trabajador-fase2"
MENSAJE_OLLAMA = "Ollama no responde: arráncalo y vuelve a pulsar Generar"
MENSAJE_EVALUANDO = "Hay una evaluación en marcha: espera a que termine."
# Nombres de las empresas corregidos por el usuario (RF-98): van aparte para no cambiar el identificador.
NOMBRE_EMPRESAS = "empresas.json"


class _Cancelada(Exception):
    """La web se cierra a mitad de una evaluación: no se escribe nada."""


def ids_de_seccion(cv: CVArmado, perfil: Perfil, clave: str) -> list[str]:
    """Ids de una sección del CV en el orden de sus líneas (las tecnologías van agrupadas por área)."""
    return ids_tecnologias_en_pantalla(cv, perfil) if clave == "tecnologias" else list(getattr(cv, clave))


class ErrorServicio(Exception):
    """Error con código HTTP para la API (diseño §4.11). El mensaje es para el usuario."""

    def __init__(self, codigo_http: int, mensaje: str):
        super().__init__(mensaje)
        self.codigo_http = codigo_http
        self.mensaje = mensaje


@dataclass
class ResultadoGenerar:
    """Qué hizo `generar`: la preparación (RF-39) y qué ocurrió con cada oferta seleccionada.

    - `encoladas`: se van a generar (nuevas, rehechas o que estaban en error).
    - `retomadas`: ya tenían trabajo hecho o en curso (en cola, generando o pendientes de revisión).
    - `omitidas`: descartadas por el usuario; solo se rehacen con `rehacer`.
    """

    preparacion: Preparacion
    encoladas: list[str] = field(default_factory=list)
    retomadas: list[str] = field(default_factory=list)
    omitidas: list[str] = field(default_factory=list)


def abrir(
    salida: str | Path,
    perfil: str | Path | None = None,
    resultados: str | Path | None = None,
    *,
    config: Config | None = None,
    modelo: str | None = None,
    url: str | None = None,
    contexto: ContextoGrafo | None = None,
    llm_evaluacion: LLM | None = None,
) -> "Servicio":
    """Abre la carpeta de salida: bloqueo, sesión, carga de datos y reanudación (diseño §4.10).

    Sin `perfil` o sin `resultados` se usan los de la última sesión (`sesion.json`); si aún faltan, el
    servicio se abre igualmente y `sesion()["falta"]` lo dice. Sin resultados en la sesión se abre la evaluación
    más reciente de la carpeta. `contexto` y `llm_evaluacion` permiten pasar LLMs ya creados (tests).
    """
    salida = Path(salida)
    bloqueo = Bloqueo(salida)
    try:
        aviso = bloqueo.adquirir()
    except ErrorBloqueo as error:
        raise ErrorServicio(409, str(error)) from None
    almacen = None
    try:
        almacen = Almacen(salida)
        config = config or (contexto.config if contexto else Config())
        servicio = Servicio(
            salida,
            config,
            almacen,
            bloqueo,
            modelo=resolver_modelo(modelo, config),
            url=resolver_url(url),
            contexto=contexto,
            llm_evaluacion=llm_evaluacion,
        )
        if aviso is not None:
            servicio.avisos.append(aviso)
        previa = leer_sesion(salida)
        if resultados is None:
            guardados = previa["resultados"]
            resultados = guardados if guardados and Path(guardados).is_file() else _ultima_evaluacion(salida)
        servicio.elegir_sesion(resultados, perfil or previa["perfil"])  # también recupera
        return servicio
    except BaseException:
        if almacen is not None:
            almacen.cerrar()
        bloqueo.liberar()
        raise


def _ultima_evaluacion(salida: Path) -> Path | None:
    """El `evaluacion_*.json` válido más reciente de la carpeta (el nombre lleva la fecha), o `None`."""
    for ruta in sorted(salida.glob("evaluacion_*.json"), reverse=True):
        try:
            cargar_ejecucion(ruta)
        except ErrorEntrada:
            continue
        return ruta
    return None


class Servicio:
    """Operaciones de la fase 2 sobre una carpeta de salida. Se crea con `abrir`."""

    def __init__(
        self,
        salida: Path,
        config: Config,
        almacen: Almacen,
        bloqueo: Bloqueo,
        modelo: str,
        url: str,
        contexto: ContextoGrafo | None = None,
        llm_evaluacion: LLM | None = None,
    ):
        self.salida = salida
        self.config = config
        self.almacen = almacen
        self.avisos: list[Aviso] = []
        self.perfil = None
        self.ejecucion: Ejecucion | None = None
        self.ruta_perfil: Path | None = None
        self.ruta_resultados: Path | None = None
        self._huella_perfil = ""  # del fichero cargado: si cambia en disco no se guarda (RF-114)
        self._lock_perfil = threading.Lock()
        self.error_trabajador: str | None = None
        self._bloqueo = bloqueo
        self._modelo, self._url = modelo, url
        self._ctx = contexto
        if contexto is not None:
            contexto.salida = salida
            self._enganchar(contexto)
        self._grafo_compilado: Any = None
        self._saver: SqliteSaver | None = None
        self._con_grafo: sqlite3.Connection | None = None
        self._candados: dict[str, threading.Lock] = {}
        self._guarda = threading.Lock()
        self._en_curso: str | None = None
        # Progreso (D44, RF-82): datos efímeros en memoria con su propio candado, distinto de los de las ofertas,
        # para que consultarlo nunca espere a una generación ni a una exportación.
        self._lock_progreso = threading.Lock()
        self._avance_generacion: dict[str, dict[str, Any]] = {}
        self._avance_exportacion: dict[str, dict[str, Any]] = {}
        self._hechas = 0  # ofertas terminadas de la tanda en curso
        self._maximo_tanda = 0
        self._parar = threading.Event()
        self._hilo: threading.Thread | None = None
        self._cerrado = False
        # Evaluación desde la web (RF-99): en su propio hilo, y nunca a la vez que una generación.
        self._llm_evaluacion = llm_evaluacion
        self._lock_tarea = threading.RLock()
        self._hilo_evaluacion: threading.Thread | None = None
        self._evaluacion: dict[str, Any] | None = None

    # -- ciclo de vida -----------------------------------------------------------------------------

    def cerrar(self) -> None:
        """Para el trabajador, cierra las conexiones y libera el bloqueo. Se puede llamar más de una vez."""
        if self._cerrado:
            return
        self._cerrado = True
        self.detener_trabajador()
        self.esperar_evaluacion()
        if self._con_grafo is not None:
            self._con_grafo.close()
        self.almacen.cerrar()
        self._bloqueo.liberar()

    def __enter__(self) -> "Servicio":
        return self

    def __exit__(self, *_) -> None:
        self.cerrar()

    # -- sesión ------------------------------------------------------------------------------------

    def sesion(self) -> dict[str, Any]:
        """Rutas actuales y lo que falta por elegir."""
        falta = [n for n, dato in (("resultados", self.ejecucion), ("perfil", self.perfil)) if dato is None]
        return {
            "resultados": str(self.ruta_resultados) if self.ruta_resultados else None,
            "perfil": str(self.ruta_perfil) if self.ruta_perfil else None,
            "falta": falta,
        }

    def avisos_perfil(self) -> list[dict[str, Any]]:
        """Avisos de los enfoques del perfil (RF-88); `[]` sin perfil o sin enfoques."""
        if self.perfil is None:
            return []
        return [a.model_dump(mode="json") for a in avisos_enfoques(self.perfil)]

    def elegir_sesion(self, resultados: str | Path | None = None, perfil: str | Path | None = None) -> None:
        """Carga el JSON de resultados y/o el perfil, y los guarda en `sesion.json`. Error 400 si no sirven."""
        nueva_ejecucion = nuevo_perfil = None
        if resultados is not None:
            try:
                nueva_ejecucion = cargar_ejecucion(resultados)
            except ErrorEntrada as error:
                raise ErrorServicio(400, str(error)) from None
        if perfil is not None:
            try:
                nuevo_perfil, nueva_huella = cargar_perfil_con_huella(perfil)
            except ErrorPerfil as error:
                raise ErrorServicio(400, str(error)) from None
        if nueva_ejecucion is not None:
            self.ejecucion, self.ruta_resultados = nueva_ejecucion, Path(resultados).absolute()  # type: ignore[arg-type]
        if nuevo_perfil is not None:
            self.perfil, self.ruta_perfil = nuevo_perfil, Path(perfil).absolute()  # type: ignore[arg-type]
            self._huella_perfil = nueva_huella
            if self._ctx is not None:
                self._ctx.perfil = nuevo_perfil
            elif not self._cerrado:
                self._ctx = crear_contexto(nuevo_perfil, self.config, self._modelo, self._url, salida=self.salida)
                self._enganchar(self._ctx)
        if nueva_ejecucion is not None or nuevo_perfil is not None:
            guardar_sesion(self.salida, self.ruta_resultados, self.ruta_perfil)
        self.recuperar()

    # -- nuevas ofertas (RF-99) ----------------------------------------------------------------------

    def separar_ofertas(self, texto: str) -> dict[str, Any]:
        """Qué ofertas hay en el texto pegado. No usa el LLM."""
        if not texto.strip():
            raise ErrorServicio(400, "Pega el texto de al menos una oferta.")
        separacion = separar(texto, self.config.minimo_caracteres_oferta)
        return {
            "ofertas": [
                {
                    "numero": o.numero,
                    "empresa": o.empresa,
                    "primera_linea": o.texto.split("\n", 1)[0].strip(),
                    "caracteres": len(o.texto),
                    "avisos": [a.mensaje for a in o.avisos],
                }
                for o in separacion.ofertas
            ],
            "descartadas": [{"numero": d.numero, "motivo": d.motivo} for d in separacion.descartadas],
            "avisos": [a.mensaje for a in separacion.avisos_generales],
        }

    def _exigir_sin_evaluacion(self) -> None:
        if self._evaluacion is not None and self._evaluacion["estado"] == "en_marcha":
            raise ErrorServicio(409, MENSAJE_EVALUANDO)

    def evaluar(self, texto: str) -> dict[str, Any]:
        """Comprueba que se puede evaluar y arranca la evaluación en segundo plano (RF-99)."""
        with self._lock_tarea:
            self._exigir_sin_evaluacion()
            if self.perfil is None or self.ruta_perfil is None:
                raise ErrorServicio(409, "Falta elegir el perfil antes de evaluar.")
            if not texto.strip():
                raise ErrorServicio(400, "Pega el texto de al menos una oferta.")
            if self._en_curso or self.almacen.pendientes():
                raise ErrorServicio(409, "Hay una generación en marcha: espera a que termine para evaluar.")
            separacion = separar(texto, self.config.minimo_caracteres_oferta)
            if not separacion.ofertas:
                motivos = "; ".join(d.motivo for d in separacion.descartadas)
                raise ErrorServicio(400, f"No queda ninguna oferta válida en el texto. {motivos}".strip())
            try:
                llm = self._llm_evaluacion or OllamaLLM(
                    self._modelo, self._url, num_ctx=self.config.num_ctx, num_predict=self.config.num_predict
                )
                comprobar = getattr(llm, "comprobar", None)
                if comprobar is not None:
                    comprobar()
            except ErrorOllama as error:
                raise ErrorServicio(503, str(error)) from None
            total = len(separacion.ofertas)
            self._evaluacion = {"estado": "en_marcha", "inicio": time.monotonic(), "numero": 0, "total": total}
            self._hilo_evaluacion = threading.Thread(
                target=self._evaluar_en_segundo_plano,
                args=(separacion, self.perfil, self.ruta_perfil.name, llm),
                name="evaluacion",
                daemon=True,
            )
            self._hilo_evaluacion.start()
            return self._estado_evaluacion()  # type: ignore[return-value]

    def _evaluar_en_segundo_plano(self, separacion, perfil: Perfil, nombre_perfil: str, llm: LLM) -> None:
        estado = self._evaluacion
        assert estado is not None

        def al_empezar(posicion: int, total: int, _oferta) -> None:
            if self._cerrado:
                raise _Cancelada
            estado["numero"] = posicion

        try:
            hoy = self._ctx.hoy if self._ctx is not None else None
            evaluadas = evaluar_ofertas(separacion, perfil, self.config, llm, hoy, al_empezar)
            momento = datetime.now().replace(microsecond=0)
            rutas = rutas_resultados(self.salida, momento)
            preparar_carpeta(self.salida, rutas)
            ejecucion = crear_ejecucion(momento, llm, self.config, nombre_perfil, separacion, evaluadas)
            escribir_resultados(ejecucion, perfil, rutas)
            self.elegir_sesion(resultados=rutas[0])
        except _Cancelada:
            estado.update(estado="error", error="La evaluación se ha interrumpido.")
        except (ErrorSalida, ErrorServicio) as error:
            estado.update(estado="error", error=str(error))
        except Exception as error:  # noqa: BLE001 - se muestra en la web; el hilo no puede propagarlo
            estado.update(estado="error", error=f"{type(error).__name__}: {error}")
        else:
            estado["estado"] = "terminada"

    def esperar_evaluacion(self, espera: float = 330) -> None:
        """Espera a que termine la evaluación en curso, si la hay."""
        if self._hilo_evaluacion is not None and self._hilo_evaluacion is not threading.current_thread():
            self._hilo_evaluacion.join(espera)

    def _estado_evaluacion(self) -> dict[str, Any] | None:
        estado = self._evaluacion
        if estado is None:
            return None
        numero, total = estado["numero"], estado["total"]
        terminada = estado["estado"] == "terminada"
        paso = f"Evaluando la oferta {numero} de {total}" if numero else "Empezando"
        return {
            "estado": estado["estado"],
            "paso": "Evaluación terminada" if terminada else paso,
            "paso_numero": numero,
            "pasos_total": total,
            "segundos": round(time.monotonic() - estado["inicio"], 1),
            "porcentaje": 100 if terminada else max(numero - 1, 0) * 100 // total,
            "error": estado.get("error"),
        }

    # -- nombre de la empresa (RF-98) ----------------------------------------------------------------

    def _empresas(self) -> dict[str, str]:
        try:
            datos = json.loads((self.salida / NOMBRE_EMPRESAS).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return datos if isinstance(datos, dict) else {}

    def corregir_empresa(self, ident: str, empresa: str) -> dict[str, Any]:
        """Cambia el nombre de la empresa de una oferta cuya carta todavía no se ha generado."""
        nombre = " ".join(empresa.split())
        if not nombre or len(nombre) > 100:
            raise ErrorServicio(400, "Escribe el nombre de la empresa (como mucho 100 caracteres).")
        with self._lock_tarea:
            self._exigir_sin_evaluacion()
            if ident not in {i for i, _ in self._evaluadas()}:
                raise ErrorServicio(404, f"No existe la oferta «{ident}».")
            fila = self.almacen.obtener(ident)
            if fila is not None and fila.estado != "error":
                raise ErrorServicio(409, "El nombre solo se puede cambiar antes de generar la carta.")
            datos = {**self._empresas(), ident: nombre}
            (self.salida / NOMBRE_EMPRESAS).write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
        return self.ver(ident)

    # -- mis proyectos (RF-111 a RF-115) -------------------------------------------------------------

    def proyectos(self) -> dict[str, Any]:
        if self.perfil is None:
            raise ErrorServicio(409, "Falta elegir el perfil.")
        return vista(self.perfil)

    def recargar_perfil(self) -> dict[str, Any]:
        self.proyectos()  # exige perfil
        self.elegir_sesion(perfil=self.ruta_perfil)
        return self.proyectos()

    def guardar_proyecto(self, ident: str | None, formulario: FormularioProyecto) -> dict[str, Any]:
        """Añade (`ident` None) o edita un proyecto y pasa a usar el perfil nuevo."""
        return self._guardar_perfil(ident, formulario)

    def borrar_proyecto(self, ident: str) -> dict[str, Any]:
        return self._guardar_perfil(ident, None)

    def _guardar_perfil(self, ident: str | None, formulario: FormularioProyecto | None) -> dict[str, Any]:
        with self._lock_perfil:
            self.proyectos()  # exige perfil
            assert self.ruta_perfil is not None
            if formulario is None and self._citado_sin_aprobar(ident):  # type: ignore[arg-type]
                raise ErrorServicio(409, "No se puede borrar: lo cita un documento pendiente de aprobar.")
            try:
                nuevo, nueva_huella = guardar(self.ruta_perfil, self._huella_perfil, ident, formulario)
            except ErrorGuardado as error:
                raise ErrorServicio(error.codigo, error.mensaje) from None
            self.perfil, self._huella_perfil = nuevo, nueva_huella
            if self._ctx is not None:
                self._ctx.perfil = nuevo
            return vista(nuevo)

    def _citado_sin_aprobar(self, ident: str) -> bool:
        """Si alguna oferta sin aprobar ni descartar lleva el proyecto en el CV, la carta o el resumen."""
        for fila in self.almacen.listar():
            if fila.estado in ("aprobada", "descartada") or self._ctx is None:
                continue
            valores = self._valores(fila.identificador)
            if ident in (valores.get("cv") or {}).get("proyectos", []):
                return True
            documentos = [documento(valores, t) for t in ("carta", "carta_alternativa", "resumen")]
            if ident in self._evidencia(self.perfil, documentos):
                return True
        return False

    def _enganchar(self, ctx: ContextoGrafo) -> None:
        """Conecta los avisos de paso del grafo con el progreso en memoria (RF-82)."""
        ctx.progreso = lambda ident, n, total, texto: self._registrar(self._avance_generacion, ident, n, total, texto)
        ctx.progreso_exportacion = lambda ident, n, total, texto: self._registrar(
            self._avance_exportacion, ident, n, total, texto
        )

    def comprobar_ollama(self) -> None:
        """Comprueba que Ollama responde y que el modelo está descargado, para el redactor y el guardián.

        Lanza `ErrorOllama`. Los LLM sin `comprobar` (los falsos de los tests) se aceptan tal cual.
        """
        if self._ctx is None:
            return
        for llm in (self._ctx.redactor, self._ctx.guardian):
            comprobar = getattr(llm, "comprobar", None)
            if comprobar is not None:
                comprobar()

    def _exigir_sesion(self) -> ContextoGrafo:
        falta = self.sesion()["falta"]
        if falta or self._ctx is None:
            raise ErrorServicio(409, "Falta elegir " + " y ".join(falta or ["el perfil"]) + " antes de generar.")
        return self._ctx

    # -- grafo -------------------------------------------------------------------------------------

    def _grafo(self):
        if self._grafo_compilado is None:
            if self._ctx is None:
                raise ErrorServicio(409, "Falta elegir el perfil.")
            self._con_grafo = sqlite3.connect(self.salida / NOMBRE_SQLITE, timeout=30, check_same_thread=False)
            self._saver = SqliteSaver(self._con_grafo)
            self._grafo_compilado = construir_grafo(self._ctx, self._saver)
        return self._grafo_compilado

    def _instantanea(self, ident: str):
        return self._grafo().get_state(config_hilo(ident))

    def _valores(self, ident: str) -> dict:
        return dict(self._instantanea(ident).values or {})

    def _candado(self, ident: str) -> threading.Lock:
        with self._guarda:
            return self._candados.setdefault(ident, threading.Lock())

    def _sincronizar(self, ident: str) -> None:
        """Copia al índice el estado que dejó el grafo."""
        estado = self._valores(ident).get("estado")
        if estado:
            self.almacen.actualizar_estado(ident, estado)

    def recuperar(self) -> None:
        """Al abrir: devuelve a la cola lo que se quedó a medias tras un cierre (RF-62)."""
        if self._ctx is None:
            return
        en_cola = {i.identificador for i in self.almacen.pendientes()}
        for fila in self.almacen.listar():
            if fila.estado not in ("generando", "en_revision") or fila.identificador in en_cola:
                continue
            instantanea = self._instantanea(fila.identificador)
            pausado = instantanea.next == ("revision_humana",)
            if pausado:
                if fila.estado == "generando":
                    self.almacen.actualizar_estado(fila.identificador, "en_revision")
            elif instantanea.next:  # a medias: una generación, una petición de cambios o una exportación
                tipo = "cambios" if (instantanea.values or {}).get("destino") else "generar"
                self.almacen.encolar(fila.identificador, tipo, "{}")
            elif fila.estado == "generando":
                self.almacen.actualizar_estado(fila.identificador, "error", "interrumpida antes de guardar nada")

    # -- generar y cola ----------------------------------------------------------------------------

    def generar(self, numeros: list[int] | None = None, rehacer: bool = False) -> ResultadoGenerar:
        """Prepara las ofertas verdes y ámbar y las encola. No genera nada: eso lo hace `trabajar_cola`."""
        with self._lock_tarea:
            self._exigir_sin_evaluacion()
            return self._generar(numeros, rehacer)

    def _generar(self, numeros: list[int] | None, rehacer: bool) -> ResultadoGenerar:
        self._exigir_sesion()
        assert self.ejecucion is not None and self.perfil is not None and self.ruta_perfil is not None
        aprobadas = set() if rehacer else self.almacen.aprobadas()
        nombre_resultados = self.ruta_resultados.name if self.ruta_resultados else ""
        try:
            preparacion = preparar(
                self.ejecucion, self.perfil, self.ruta_perfil.name, numeros, aprobadas, origen=nombre_resultados
            )
        except ErrorEntrada as error:
            raise ErrorServicio(400, str(error)) from None

        # Ollama se comprueba antes de encolar nada: con Ollama apagado la cola queda como estaba (RF-70, T35).
        # Con textos fijos no se usa el modelo al generar (D50).
        if self.perfil.textos is None and any(
            self._necesita_cola(o.identificador, rehacer) for o in preparacion.ofertas
        ):
            try:
                self.comprobar_ollama()
            except ErrorOllama as error:
                raise ErrorServicio(503, f"{MENSAJE_OLLAMA}. {error}") from None

        resultado = ResultadoGenerar(preparacion)
        corregidas = self._empresas()
        for oferta in preparacion.ofertas:
            ident = oferta.identificador
            if ident in corregidas:
                oferta = oferta.model_copy(update={"empresa": corregidas[ident]})
            fila = self.almacen.obtener(ident)
            reiniciar = fila is not None and (
                fila.estado == "error" or (rehacer and fila.estado in ("en_revision", "aprobada", "descartada"))
            )
            if fila is not None and not reiniciar:
                if fila.estado == "descartada":
                    resultado.omitidas.append(ident)
                else:
                    if fila.estado in ("en_cola", "generando"):
                        self.almacen.encolar(ident, "generar", oferta.model_dump_json())  # no hace nada si ya está
                    resultado.retomadas.append(ident)
                continue
            if reiniciar:
                self._grafo()
                assert self._saver is not None
                oferta = self._con_enfoque_elegido(oferta, self._valores(ident))
                self._saver.delete_thread(ident)
            self.almacen.guardar_oferta(
                FilaOferta(
                    identificador=ident,
                    numero=oferta.numero,
                    empresa=oferta.empresa,
                    puesto=oferta.puesto,
                    color=oferta.color,
                    puntuacion=oferta.puntuacion,
                    estado="en_cola",
                )
            )
            self.almacen.encolar(ident, "generar", oferta.model_dump_json())
            resultado.encoladas.append(ident)
        return resultado

    @staticmethod
    def _con_enfoque_elegido(oferta: OfertaFase2, valores: dict) -> OfertaFase2:
        """«Regenerar» mantiene el enfoque que el usuario eligió; si nunca lo cambió, se vuelve a detectar (RF-86)."""
        cv = valores.get("cv") or {}
        if cv.get("enfoque") and cv.get("enfoque") != cv.get("enfoque_detectado"):
            return oferta.model_copy(update={"enfoque_elegido": cv["enfoque"]})
        return oferta

    def _necesita_cola(self, ident: str, rehacer: bool) -> bool:
        """Si `generar` va a encolar (o a mantener en cola) esta oferta, es decir, si hará falta Ollama."""
        fila = self.almacen.obtener(ident)
        if fila is None:
            return True
        if fila.estado == "error" or (rehacer and fila.estado in ("en_revision", "aprobada", "descartada")):
            return True
        return fila.estado in ("en_cola", "generando")

    def trabajar_cola(
        self,
        parar: threading.Event | None = None,
        hasta_vaciar: bool = True,
        progreso: Callable[[str], None] | None = None,
    ) -> list[str]:
        """Genera las ofertas de la cola de una en una. Devuelve los identificadores procesados.

        Con `hasta_vaciar` (la CLI) termina cuando la cola se vacía; sin él (la web) espera trabajo nuevo
        hasta que se active `parar`. `progreso` se llama con el identificador al terminar cada oferta.
        """
        if not hasta_vaciar and parar is None:
            raise ValueError("sin `hasta_vaciar` hace falta un `parar` para poder terminar")
        hechos: list[str] = []
        while parar is None or not parar.is_set():
            if self.sesion()["falta"] or self._ctx is None:
                if hasta_vaciar:
                    self._exigir_sesion()  # lanza el error con lo que falta
                parar.wait(0.2)  # type: ignore[union-attr]  # la web espera a que se elijan los datos
                continue
            item = self.almacen.siguiente()
            if item is None:
                if hasta_vaciar:
                    break
                parar.wait(0.2)  # type: ignore[union-attr]
                continue
            self._procesar(item)
            hechos.append(item.identificador)
            if progreso is not None:
                progreso(item.identificador)
        return hechos

    def _procesar(self, item: ItemCola) -> None:
        """Una oferta de la cola. Un fallo inesperado la deja en `error` (RF-58); la cola sigue con las demás.

        La oferta no sale de la cola hasta que termina: si el programa se cierra a medias, se retoma al abrir.
        """
        ident = item.identificador
        with self._candado(ident):
            with self._lock_progreso:
                self._en_curso = ident
                self._avance_generacion[ident] = {"inicio": time.monotonic(), "maximo": 0, "paso": "Empezando"}
            terminada = False
            try:
                try:
                    self._ejecutar(item)
                except Exception as error:  # noqa: BLE001 - cualquier fallo fuera de Ollama es `error` (RF-58)
                    self.almacen.actualizar_estado(ident, "error", f"{type(error).__name__}: {error}")
                self.almacen.quitar(ident)
                terminada = True
            finally:
                self._terminar_oferta(ident, terminada)

    def _ejecutar(self, item: ItemCola) -> None:
        grafo, ident = self._grafo(), item.identificador
        cfg = config_hilo(ident)
        self.almacen.actualizar_estado(ident, "generando")
        instantanea = grafo.get_state(cfg)
        valores, pausado = instantanea.values or {}, instantanea.next == ("revision_humana",)
        if item.tipo == "generar":
            if not valores:
                grafo.invoke(estado_inicial(OfertaFase2.model_validate_json(item.datos)), cfg)
            elif instantanea.next and not pausado:  # retoma desde el último nodo guardado (RF-62)
                grafo.invoke(None, cfg)
        else:
            peticion = json.loads(item.datos)
            if pausado:
                # Si el token ya está en el estado, la petición se aplicó antes de un cierre: no se repite.
                if peticion and valores.get("ultimo_token") != peticion.get("token"):
                    grafo.invoke(Command(resume=peticion), cfg)
            elif instantanea.next:
                grafo.invoke(None, cfg)
        self._sincronizar(ident)

    # -- progreso (D44, RF-82) ---------------------------------------------------------------------

    def _registrar(self, tabla: dict[str, dict[str, Any]], ident: str, numero: int, total: int, texto: str) -> None:
        """Anota que empieza el paso `numero` de `total`. El porcentaje guardado es el máximo: nunca retrocede."""
        with self._lock_progreso:
            previo = tabla.get(ident) or {"inicio": time.monotonic(), "maximo": 0}
            hechos = min(max(numero - 1, 0), total)
            tabla[ident] = {
                "inicio": previo["inicio"],
                "maximo": max(previo["maximo"], hechos * 100 // total),
                "paso": texto,
                "paso_numero": numero,
                "pasos_total": total,
            }

    def _terminar_oferta(self, ident: str, terminada: bool) -> None:
        """Cierra el progreso de la oferta en curso; si la cola se vació, la tanda empieza de cero."""
        with self._lock_progreso:
            self._en_curso = None
            self._avance_generacion.pop(ident, None)
            if terminada:
                self._hechas += 1
            if not self.almacen.pendientes():
                self._hechas = 0
                self._maximo_tanda = 0

    @staticmethod
    def _progreso(avance: dict[str, Any], porcentaje: int) -> Progreso:
        return Progreso(
            paso=avance["paso"],
            paso_numero=avance.get("paso_numero", 0),
            pasos_total=avance.get("pasos_total", PASOS_GENERAR),
            segundos=round(time.monotonic() - avance["inicio"], 1),
            porcentaje=porcentaje,
        )

    def exportacion(self, ident: str) -> dict[str, Any] | None:
        """Progreso de la exportación en curso de una oferta, o `None` si no se está exportando (RF-82)."""
        with self._lock_progreso:
            avance = self._avance_exportacion.get(ident)
            return self._progreso(avance, avance["maximo"]).model_dump() if avance else None

    def estado_cola(self) -> dict[str, Any]:
        """La oferta que se está generando, las que esperan y el progreso de la tanda (RF-82).

        La tanda son las ofertas terminadas más la que está en curso y las pendientes. Con la cola vacía,
        `progreso` y `en_curso` son `None` y no se muestra barra.
        """
        with self._lock_progreso:
            en_curso = self._en_curso
            ids = {i.identificador for i in self.almacen.pendientes()} | ({en_curso} if en_curso else set())
            hechas, total = self._hechas, self._hechas + len(ids)
            avance = self._avance_generacion.get(en_curso) if en_curso else None
            propio = self._progreso(avance, avance["maximo"]) if avance else None
            progreso = oferta_en_curso = None
            if total and ids:
                hechos_oferta = avance["maximo"] * PASOS_GENERAR // 100 if avance else 0
                pasos_hechos = hechas * PASOS_GENERAR + hechos_oferta
                tanda = max(self._maximo_tanda, 100 * pasos_hechos // (PASOS_GENERAR * total))
                self._maximo_tanda = min(tanda, 99)  # llega a 100 solo cuando termina la tanda
                base = propio or Progreso(
                    paso="En espera", paso_numero=0, pasos_total=PASOS_GENERAR, segundos=0, porcentaje=0
                )
                progreso = base.model_copy(update={"porcentaje": self._maximo_tanda}).model_dump()
            if propio is not None and en_curso:
                fila = self.almacen.obtener(en_curso)
                oferta_en_curso = {
                    "identificador": en_curso,
                    "empresa": fila.empresa if fila else "",
                    "puesto": fila.puesto if fila else "",
                    **propio.model_dump(),
                }
        pendientes = []
        for item in self.almacen.pendientes():
            if item.identificador == en_curso:
                continue
            fila = self.almacen.obtener(item.identificador)
            pendientes.append(
                {
                    "identificador": item.identificador,
                    "tipo": item.tipo,
                    "empresa": fila.empresa if fila else "",
                    "puesto": fila.puesto if fila else "",
                }
            )
        estado = {
            "generando": en_curso,
            "pendientes": pendientes,
            "hechas": hechas,
            "total": total if ids else 0,
            "progreso": progreso,
            "en_curso": oferta_en_curso,
        }
        evaluacion = self._estado_evaluacion()
        return estado if evaluacion is None else {**estado, "evaluacion": evaluacion}

    def iniciar_trabajador(self) -> None:
        """Arranca el hilo que atiende la cola mientras la web está abierta."""
        if self._hilo is not None and self._hilo.is_alive():
            return
        self._parar.clear()
        self._hilo = threading.Thread(target=self._bucle_trabajador, name=NOMBRE_HILO, daemon=True)
        self._hilo.start()

    def _bucle_trabajador(self) -> None:
        try:
            self.trabajar_cola(self._parar, hasta_vaciar=False)
        except Exception as error:  # noqa: BLE001 - se guarda para mostrarlo; el hilo no puede propagarlo
            self.error_trabajador = f"{type(error).__name__}: {error}"

    def detener_trabajador(self, espera: float = 330) -> None:
        """Pide al hilo que pare y espera a que termine la oferta en curso (una redacción llega a 300 s)."""
        self._parar.set()
        if self._hilo is not None and self._hilo is not threading.current_thread():
            self._hilo.join(espera)
        self._hilo = None

    # -- consultas ---------------------------------------------------------------------------------

    def _evaluadas(self) -> list[tuple[str, OfertaEvaluada]]:
        if self.ejecucion is None:
            return []
        return [(identificador(o.comparada.extraida.oferta), o) for o in self.ejecucion.ofertas]

    def listar(self) -> list[dict[str, Any]]:
        """Todas las ofertas del JSON de resultados con su estado de la fase 2 (`None` si no se ha tocado, RF-67)."""
        filas = {f.identificador: f for f in self.almacen.listar()}
        resultado = []
        corregidas = self._empresas()
        for ident, evaluada in self._evaluadas():
            extraida = evaluada.comparada.extraida
            fila = filas.get(ident)
            resultado.append(
                {
                    "identificador": ident,
                    "numero": extraida.oferta.numero,
                    "empresa": corregidas.get(ident, extraida.oferta.empresa),
                    "puesto": extraida.puesto,
                    "color": evaluada.color,
                    "puntuacion": evaluada.puntuacion,
                    "huecos_obligatorios": sum(
                        1
                        for r in evaluada.comparada.requisitos
                        if r.estado == "hueco" and r.requisito.tipo == "obligatorio"
                    ),
                    "estado": fila.estado if fila else None,
                    "motivo": fila.motivo if fila else None,
                }
            )
        return resultado

    @staticmethod
    def _oferta_fase1(ident: str, evaluada: OfertaEvaluada) -> dict[str, Any]:
        extraida = evaluada.comparada.extraida
        base = extraida.oferta
        return {
            "identificador": ident,
            "numero": base.numero,
            "empresa": base.empresa,
            "url": base.url,
            "puesto": extraida.puesto,
            "texto": base.texto,
            "color": evaluada.color,
            "puntuacion": evaluada.puntuacion,
            "requisitos": [r.model_dump(mode="json") for r in evaluada.comparada.requisitos],
            "avisos": [a.model_dump(mode="json") for a in [*base.avisos, *extraida.avisos]],
        }

    def ver(self, ident: str) -> dict[str, Any]:
        """Detalle de una oferta: oferta, carta, resumen, CV, avisos, historial y evidencia citada (diseño §4.11)."""
        fila = self.almacen.obtener(ident)
        vista: dict[str, Any] = {
            "identificador": ident,
            "estado": fila.estado if fila else None,
            "motivo": fila.motivo if fila else None,
            "nota": None,
            "oferta": None,
            "carta": None,
            "carta_alternativa": None,
            "resumen": None,
            "cv": None,
            "textos_cv": [],
            "exportados": [],
            "avisos_exportacion": [],
            "fecha_aprobacion": None,
            "evidencia": {},
            "elementos_perfil": {},
            "historial_cv": [],
            "avisos": {"oferta": [], "carta": [], "carta_alternativa": [], "resumen": [], "cv": []},
            "requiere_confirmar": False,
            "tiempos": None,
            # D46: enfoques del perfil, competencias sugeridas del enfoque del CV y su titular base.
            "enfoques": [],
            "competencias_sugeridas": [],
            "titular_base": None,
            # D50: carta y resumen con los textos del perfil; no se pueden pedir cambios.
            "textos_fijos": self.perfil is not None and self.perfil.textos is not None,
        }
        valores = self._valores(ident) if fila is not None and self._ctx is not None else {}
        if not valores:
            evaluada = next((o for i, o in self._evaluadas() if i == ident), None)
            if evaluada is None and fila is None:
                raise ErrorServicio(404, f"No existe la oferta «{ident}».")
            if evaluada is not None:
                vista["oferta"] = self._oferta_fase1(ident, evaluada)
                vista["oferta"]["empresa"] = self._empresas().get(ident, vista["oferta"]["empresa"])
            return vista

        perfil = self._ctx.perfil  # type: ignore[union-attr]
        carta, resumen = documento(valores, "carta"), documento(valores, "resumen")
        alternativa = documento(valores, "carta_alternativa")
        vista["oferta"] = valores["oferta"]
        vista["nota"] = valores.get("nota")
        vista["exportados"] = valores.get("exportados", [])
        vista["avisos_exportacion"] = valores.get("avisos_exportacion", [])
        vista["fecha_aprobacion"] = valores.get("fecha_aprobacion")
        texto_resumen = texto_resumen_vigente(resumen) if resumen else None
        if carta is not None:
            vista["carta"] = {**carta.model_dump(mode="json"), "texto": texto_carta_vigente(carta, perfil)}
        if alternativa is not None:
            vista["carta_alternativa"] = {
                **alternativa.model_dump(mode="json"),
                "texto": texto_carta_vigente(alternativa, perfil),
            }
        if resumen is not None:
            vista["resumen"] = {**resumen.model_dump(mode="json"), "texto": texto_resumen}
        if valores.get("cv"):
            guardado = CVArmado.model_validate(valores["cv"])
            cv = sin_borrados(guardado, perfil)  # lo borrado del perfil después ya no se muestra
            vista["cv"] = valores["cv"] if cv == guardado else cv.model_dump(mode="json")
            incluir = texto_resumen if resumen is not None and resumen.estado != "fallida" else None
            idioma = carta.idioma if carta else "es"
            oferta = OfertaFase2.model_validate(valores["oferta"])
            nombres_tec = {t.id: t.nombre for t in perfil.tecnologias}
            vista["textos_cv"] = []
            for clave, titulo, lineas in secciones_cv(cv, perfil, idioma, incluir, oferta):
                ids = ids_de_seccion(cv, perfil, clave) if clave else []
                seccion = {"titulo": titulo, "lineas": lineas, "clave": clave, "ids": ids}
                if clave == "tecnologias":
                    seccion["nombres"] = [nombres_tec[i] for i in ids]
                vista["textos_cv"].append(seccion)
            enfoque = enfoque_del_cv(cv, perfil)
            vista["elementos_perfil"] = elementos_perfil(perfil, enfoque)
            vista["enfoques"] = [{"id": e.id, "nombre": e.nombre} for e in enfoques_de(perfil)]
            vista["competencias_sugeridas"] = competencias_sugeridas(enfoque, perfil)
            vista["titular_base"] = (
                enfoque.titular if enfoque is not None else (perfil.contacto.titular if perfil.contacto else None)
            )
            vista["historial_cv"] = valores.get("historial_cv", [])
        vista["evidencia"] = self._evidencia(perfil, [carta, alternativa, resumen])
        vista["requiere_confirmar"] = bool(avisos_a_confirmar(valores))
        vista["tiempos"] = tiempos(valores)
        vista["avisos"] = {
            "oferta": valores["oferta"].get("avisos", []),
            "carta": self._avisos_vigentes(carta),
            "carta_alternativa": self._avisos_vigentes(alternativa),
            "resumen": self._avisos_vigentes(resumen),
            "cv": (valores.get("cv") or {}).get("avisos", []),
        }
        return vista

    @staticmethod
    def _avisos_vigentes(doc) -> list[dict[str, Any]]:
        version = version_vigente(doc)
        return [a.model_dump(mode="json") for a in version.avisos] if version else []

    @staticmethod
    def _evidencia(perfil, documentos) -> dict[str, dict[str, str]]:
        """Nombre y evidencia de cada elemento del perfil citado por la versión vigente de la carta y el resumen."""
        elementos = {e.id: e for _, _, e in perfil.elementos()}
        citados: dict[str, None] = {}
        for doc in documentos:
            version = version_vigente(doc)
            contenido = version.contenido if version else None
            if contenido is None or isinstance(contenido, str):
                continue
            frases = (
                [f for parrafo in contenido.parrafos for f in parrafo]
                if hasattr(contenido, "parrafos")
                else contenido.frases
            )
            for frase in frases:
                citados.update(dict.fromkeys(frase.ids))
        return {
            id_: {"nombre": elementos[id_].nombre, "evidencia": elementos[id_].evidencia}
            for id_ in citados
            if id_ in elementos
        }

    # -- decisiones --------------------------------------------------------------------------------

    def decidir(self, ident: str, decision: Decision) -> dict[str, Any]:
        """Aplica una decisión del usuario en la revisión (RF-59). Rechaza con `ErrorServicio` si no procede.

        Aprobar, editar, descartar y reabrir se resuelven aquí mismo. Pedir cambios se encola con prioridad
        (RF-63) y la oferta pasa a `en_cola` hasta que `trabajar_cola` la atienda.
        """
        ctx = self._exigir_sesion()
        fila = self.almacen.obtener(ident)
        if fila is None:
            raise ErrorServicio(404, f"No existe la oferta «{ident}» en la fase 2.")
        if fila.estado in ("en_cola", "generando"):
            raise ErrorServicio(409, f"La oferta está «{fila.estado}»: espera a que termine para decidir.")
        candado = self._candado(ident)
        if not candado.acquire(blocking=False):
            raise ErrorServicio(409, "La oferta está ocupada: espera a que termine para decidir.")
        try:
            valores = self._valores(ident)
            if not valores:
                raise ErrorServicio(409, "La oferta todavía no se ha generado.")
            rechazo = motivo_rechazo(valores, decision, ctx.perfil)
            if rechazo is not None:
                raise ErrorServicio(*rechazo)
            token = uuid.uuid4().hex
            if decision.accion == "cambios":
                peticion = comando_decision(decision, token).resume
                with self._lock_tarea:
                    self._exigir_sin_evaluacion()  # usa el modelo: nunca a la vez que una evaluación
                    self.almacen.encolar(ident, "cambios", json.dumps(peticion))
                    self.almacen.actualizar_estado(ident, "en_cola")
            else:
                try:
                    self._grafo().invoke(comando_decision(decision, token), config_hilo(ident))
                finally:
                    with self._lock_progreso:
                        self._avance_exportacion.pop(ident, None)
                    self._sincronizar(ident)
        finally:
            candado.release()
        return self.ver(ident)

    # -- archivos exportados -----------------------------------------------------------------------

    def exportados(self) -> list[dict[str, Any]]:
        """Las ofertas aprobadas con sus archivos (pantalla de documentos exportados, RF-69)."""
        resultado = []
        for fila in self.almacen.listar():
            if fila.estado != "aprobada":
                continue
            valores = self._valores(fila.identificador)
            resultado.append(
                {
                    "identificador": fila.identificador,
                    "numero": fila.numero,
                    "empresa": fila.empresa,
                    "puesto": fila.puesto,
                    "fecha_aprobacion": valores.get("fecha_aprobacion"),
                    "archivos": valores.get("exportados", []),
                    "avisos": valores.get("avisos_exportacion", []),
                }
            )
        return resultado

    def eliminar_exportado(self, ident: str) -> list[dict[str, Any]]:
        """Borra los documentos de una oferta aprobada y la devuelve a revisión (RF-118). Devuelve la lista."""
        self._exigir_sesion()
        fila = self.almacen.obtener(ident)
        if fila is None:
            raise ErrorServicio(404, f"No existe la oferta «{ident}» en la fase 2.")
        if fila.estado != "aprobada":
            raise ErrorServicio(409, "La oferta no está aprobada: no tiene documentos que eliminar.")
        # Primero los archivos: si uno está abierto, la oferta sigue en la lista y se puede reintentar.
        for nombre in self._valores(ident).get("exportados", []):
            try:
                (self.salida / Path(nombre).name).unlink(missing_ok=True)
            except OSError:
                raise ErrorServicio(
                    409, f"No se pudo borrar «{nombre}». Si está abierto, ciérralo y vuelve a intentarlo."
                ) from None
        self.decidir(ident, Decision(accion="reabrir"))
        return self.exportados()

    def ruta_exportado(self, nombre: str) -> Path:
        """Ruta de un archivo exportado. Rechaza nombres con `..`, `/`, `\\` o unidad (RF-69)."""
        if (
            not nombre
            or nombre in (".", "..")
            or any(c in nombre for c in "/\\:")
            or Path(nombre).name != nombre
            or ".." in nombre
        ):
            raise ErrorServicio(400, "Nombre de archivo no válido.")
        if nombre not in {a for e in self.exportados() for a in e["archivos"]}:
            raise ErrorServicio(404, f"No hay ningún documento exportado llamado «{nombre}».")
        ruta = self.salida / nombre
        if not ruta.is_file():
            raise ErrorServicio(404, f"El archivo «{nombre}» ya no está en la carpeta de salida.")
        return ruta
