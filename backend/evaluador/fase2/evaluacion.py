"""Métricas de la fase 2 (bloque 6: RF-74, RF-76, RF-77, RF-78; diseño_fase2.md §3).

Dos fuentes:
- **Métricas automáticas** (RF-74): salen de lo que ya guarda el grafo en la carpeta de salida (estado de
  cada carta y resumen, versiones, errores del guardián, CV armado).
- **Juicio de Claude** (RF-75): un YAML (`JuiciosFase2`) que escribe Claude en una sesión de Claude Code.
  Aquí solo se lee y se valida; no hay ninguna llamada a un modelo.

El informe (`InformeFase2`) las junta con los objetivos de RF-77. Si un denominador es 0, la métrica es
`None` (el Markdown la muestra como «—»). El Markdown solo lleva cifras; el JSON lleva textos reales
(frases, empresas) y por eso va al repo privado de datos.
"""

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal, get_args

import yaml
from langgraph.checkpoint.sqlite import SqliteSaver
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evaluador.evaluacion import SIN_DEFINIR, proporcion
from evaluador.fase2.almacen import NOMBRE_SQLITE
from evaluador.fase2.cv import SECCIONES_CV, _ids_relevantes
from evaluador.fase2.exportar import nombre_archivo, paginas
from evaluador.fase2.grafo import config_hilo, documento
from evaluador.fase2.modelos import CartaGuardada, CodigoError, CVArmado, Documento, OfertaFase2
from evaluador.modelos import Aviso

ETIQUETA = "evaluado por Claude"
CODIGOS_ERROR: tuple[str, ...] = get_args(CodigoError)
MAX_PAGINAS_CV = 2  # RF-74: «más de 2 páginas»

# Objetivos de RF-77.
MAX_FALLIDAS = 0.10
MIN_LISTAS = 0.70
MIN_CALIDAD = 4.0
MAX_BLOQUEOS_POR_CARTA = 1.0

Puntuacion = Annotated[int, Field(ge=1, le=5)]


# --- Juicio de Claude (RF-75) -----------------------------------------------------------------------


class AfirmacionSinRespaldo(BaseModel):
    """Frase que dice algo que el perfil no respalda y que llegó al usuario sin aviso (fallo del guardián)."""

    model_config = ConfigDict(extra="forbid")

    frase: str = Field(min_length=1)
    motivo: str


class BloqueoInjusto(BaseModel):
    """Error bloqueante del guardián que no lo era (falso positivo)."""

    model_config = ConfigDict(extra="forbid")

    codigo: str = Field(min_length=1)
    motivo: str


class CalidadCarta(BaseModel):
    """Calidad de la carta, de 1 a 5 en cada criterio."""

    model_config = ConfigDict(extra="forbid")

    relevancia: Puntuacion
    claridad: Puntuacion
    tono: Puntuacion
    personalizacion: Puntuacion
    idioma: Puntuacion

    def media(self) -> float:
        valores = list(self.model_dump().values())
        return sum(valores) / len(valores)


class JuicioOferta(BaseModel):
    """Juicio de Claude sobre la carta y el CV de una oferta."""

    model_config = ConfigDict(extra="forbid")

    identificador: str = Field(min_length=1)
    empresa: str = ""
    afirmaciones_sin_respaldo: list[AfirmacionSinRespaldo] = []
    bloqueos_injustos: list[BloqueoInjusto] = []
    calidad: CalidadCarta
    cv: Puntuacion
    comentario: str = ""


class JuiciosFase2(BaseModel):
    """Contenido de `evaluacion_fase2_<conjunto>.yaml`."""

    model_config = ConfigDict(extra="forbid")

    conjunto: str = Field(min_length=1)
    evaluador: Literal["claude"] = "claude"
    ofertas: list[JuicioOferta] = []


class ErrorJuicios(Exception):
    """El archivo de juicios no es válido. `errores` tiene todos los mensajes, para el usuario."""

    def __init__(self, errores: list[str]):
        super().__init__("\n".join(errores))
        self.errores = errores


def _ruta_campo(loc: tuple) -> str:
    """('ofertas', 0, 'calidad', 'tono') -> 'ofertas[0].calidad.tono'."""
    texto = ""
    for parte in loc:
        texto += f"[{parte}]" if isinstance(parte, int) else (f".{parte}" if texto else str(parte))
    return texto


def _errores_pydantic(error: ValidationError) -> list[str]:
    return [f"{_ruta_campo(e['loc'])}: {e['msg']} (valor: {e.get('input')!r})" for e in error.errors()]


def validar_juicios(datos: object) -> JuiciosFase2:
    """Valida los datos de un YAML de juicios. Lanza `ErrorJuicios` con todos los errores y el campo de cada uno."""
    try:
        return JuiciosFase2.model_validate(datos)
    except ValidationError as error:
        raise ErrorJuicios(_errores_pydantic(error)) from None


def cargar_juicios(ruta: Path) -> JuiciosFase2:
    """Lee y valida el YAML de juicios (CP-150)."""
    try:
        contenido = Path(ruta).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ErrorJuicios([f"No se puede leer el archivo de juicios '{ruta}': {error}"]) from None
    try:
        datos = yaml.safe_load(contenido)
    except yaml.YAMLError as error:
        motivo = getattr(error, "problem", None) or str(error)
        raise ErrorJuicios([f"El archivo '{ruta}' no es YAML válido: {motivo}."]) from None
    return validar_juicios(datos)


def plantilla_juicios(conjunto: str, ofertas: Sequence[tuple[str, str]]) -> str:
    """Texto YAML vacío para que Claude escriba su juicio: una entrada por oferta `(identificador, empresa)`.

    Las puntuaciones van a `null`: el archivo no valida hasta que se rellenan.
    """
    cabecera = (
        "# Juicio de Claude sobre la fase 2 (RF-75). Puntuaciones de 1 a 5; cámbialas todas (null no es válido).\n"
        "# afirmaciones_sin_respaldo: [{frase: '...', motivo: '...'}]  frases sin respaldo que llegaron sin aviso\n"
        "# bloqueos_injustos: [{codigo: numero, motivo: '...'}]  errores bloqueantes del guardián que no lo eran\n"
    )
    datos = {
        "conjunto": conjunto,
        "evaluador": "claude",
        "ofertas": [
            {
                "identificador": ident,
                "empresa": empresa,
                "afirmaciones_sin_respaldo": [],
                "bloqueos_injustos": [],
                "calidad": {c: None for c in ("relevancia", "claridad", "tono", "personalizacion", "idioma")},
                "cv": None,
                "comentario": "",
            }
            for ident, empresa in ofertas
        ],
    }
    return cabecera + yaml.safe_dump(datos, allow_unicode=True, sort_keys=False, default_flow_style=False)


# --- Datos de entrada de las métricas automáticas ---------------------------------------------------


@dataclass
class ResultadoOferta:
    """Lo que dejó la generación de una oferta. `paginas_cv` y `segundos_exportacion` son `None` si no se saben."""

    oferta: OfertaFase2
    carta: Documento | None = None
    resumen: Documento | None = None
    cv: CVArmado | None = None
    paginas_cv: int | None = None
    segundos_exportacion: float | None = None
    carta_alternativa: Documento | None = None


def cargar_resultados(carpeta: Path) -> list[ResultadoOferta]:
    """Lee de la carpeta de salida de la fase 2 el estado final de cada oferta (checkpoints de LangGraph).

    Las páginas del CV se cuentan del PDF exportado, si existe. El tiempo de exportación lo guarda el
    nodo `exportar` (`segundos_exportacion`, T35); es `None` si no se ha aprobado.
    Lanza `FileNotFoundError` si no hay `estado_fase2.sqlite`.
    """
    carpeta = Path(carpeta)
    ruta = carpeta / NOMBRE_SQLITE
    if not ruta.is_file():
        raise FileNotFoundError(f"No hay '{NOMBRE_SQLITE}' en '{carpeta}'.")
    con = sqlite3.connect(ruta, timeout=30)
    try:
        identificadores = [f[0] for f in con.execute("SELECT DISTINCT thread_id FROM checkpoints")]
        saver = SqliteSaver(con)
        resultados = []
        for ident in identificadores:
            tupla = saver.get_tuple(config_hilo(ident))
            if tupla is None:
                continue
            valores = tupla.checkpoint.get("channel_values", {})
            if "oferta" not in valores:
                continue
            oferta = OfertaFase2.model_validate(valores["oferta"])
            pdf = carpeta / nombre_archivo("cv", oferta.empresa, oferta.identificador, "pdf")
            resultados.append(
                ResultadoOferta(
                    oferta=oferta,
                    carta=documento(valores, "carta"),
                    resumen=documento(valores, "resumen"),
                    cv=CVArmado.model_validate(valores["cv"]) if valores.get("cv") else None,
                    paginas_cv=_paginas_pdf(pdf),
                    segundos_exportacion=valores.get("segundos_exportacion"),
                    carta_alternativa=documento(valores, "carta_alternativa"),
                )
            )
    finally:
        con.close()
    return sorted(resultados, key=lambda r: r.oferta.numero)


def _paginas_pdf(pdf: Path) -> int | None:
    if not pdf.is_file():
        return None
    try:
        return paginas(pdf)
    except Exception:  # noqa: BLE001 (un PDF ilegible no debe impedir el informe)
        return None


# --- Informe ------------------------------------------------------------------------------------------


class MetricasAutomaticas(BaseModel):
    """RF-74. Las proporciones van de 0 a 1; `None` si el denominador es 0."""

    model_config = ConfigDict(extra="forbid")

    cartas: int
    cartas_lista_primera: float | None
    cartas_lista_correcciones: float | None
    cartas_requiere_revision: float | None
    cartas_fallida: float | None
    redacciones_carta: float | None
    redacciones_resumen: float | None
    errores_guardian: dict[str, int]
    frases_quitadas: int
    frases_quitadas_por_carta: float | None
    cobertura_carta: float | None
    cobertura_carta_cuenta: tuple[int, int] | None
    cv_sin_resumen: float | None
    cv_mas_de_dos_paginas: float | None
    cv_elementos_relevantes: float | None
    segundos_carta: float | None
    segundos_resumen: float | None
    segundos_exportacion: float | None


class Objetivo(BaseModel):
    """Un objetivo de RF-77. `cumplido` es `None` si no hay datos para decidirlo."""

    model_config = ConfigDict(extra="forbid")

    clave: str
    nombre: str
    objetivo: str
    valor: float | None
    cumplido: bool | None


class AcuerdoUsuario(BaseModel):
    """RF-78: de las cartas de la muestra, en cuántas está de acuerdo el usuario con el juicio de Claude."""

    model_config = ConfigDict(extra="forbid")

    de_acuerdo: int = Field(ge=0)
    revisadas: int = Field(ge=1)


class DetalleOferta(BaseModel):
    """Detalle de una oferta para el JSON (lleva textos reales: va al repo privado)."""

    model_config = ConfigDict(extra="forbid")

    identificador: str
    empresa: str
    estado_carta: str | None
    redacciones_carta: int | None
    frases_quitadas: int
    juzgada: bool
    segundos_carta: float | None = None
    segundos_resumen: float | None = None
    segundos_exportacion: float | None = None
    segundos_total: float | None = None
    calidad_media: float | None = None
    cv: int | None = None
    afirmaciones_sin_respaldo: list[AfirmacionSinRespaldo] = []
    bloqueos_injustos: list[BloqueoInjusto] = []


class InformeFase2(BaseModel):
    """Informe de la fase 2: cabecera (RF-76), métricas automáticas, juicio de Claude y objetivos (RF-77)."""

    model_config = ConfigDict(extra="forbid")

    fecha: str
    conjunto: str
    modelo: str
    prompts: list[str]
    etiqueta: str = ETIQUETA
    ofertas_generadas: int
    ofertas_juzgadas: int
    metricas: MetricasAutomaticas
    afirmaciones_sin_respaldo: int | None
    bloqueos_injustos: int | None
    calidad_media: float | None
    calidad_por_criterio: dict[str, float] = {}
    cv_media: float | None
    objetivos: list[Objetivo]
    acuerdo_usuario: AcuerdoUsuario | None = None
    avisos: list[Aviso] = []
    detalle: list[DetalleOferta] = []


def _tiempos_oferta(r: ResultadoOferta) -> dict[str, float | None]:
    """Tiempos de una oferta (RF-74, T35): carta (con la alternativa), resumen, exportación y total."""
    carta = sum((d.segundos for d in (r.carta, r.carta_alternativa) if d is not None), 0.0)
    resumen = r.resumen.segundos if r.resumen else 0.0
    return {
        "segundos_carta": carta,
        "segundos_resumen": resumen,
        "segundos_exportacion": r.segundos_exportacion,
        "segundos_total": carta + resumen + (r.segundos_exportacion or 0.0),
    }


def _media(valores: Sequence[float]) -> float | None:
    return sum(valores) / len(valores) if valores else None


def _versiones(doc: Documento | None):
    return doc.versiones if doc else []


def _ids_de_la_carta(carta: Documento | None) -> set[str]:
    """`id` de las frases de la última versión de la carta que tiene contenido estructurado."""
    for v in reversed(_versiones(carta)):
        if isinstance(v.contenido, CartaGuardada):
            return {i for parrafo in v.contenido.parrafos for f in parrafo for i in f.ids}
    return set()


def _ids_del_cv(cv: CVArmado) -> set[str]:
    return {i for s in SECCIONES_CV for i in getattr(cv, s)}


def _quitadas(doc: Documento | None) -> int:
    return sum(len(v.quitadas) for v in _versiones(doc))


def calcular_metricas(resultados: Sequence[ResultadoOferta], max_paginas: int = MAX_PAGINAS_CV) -> MetricasAutomaticas:
    """Métricas automáticas de RF-74 sobre todas las ofertas generadas."""
    cartas = [r.carta for r in resultados if r.carta is not None]
    resumenes = [r.resumen for r in resultados if r.resumen is not None]
    n = len(cartas)

    primera = sum(1 for c in cartas if c.estado == "lista" and c.redacciones <= 1)
    tras = sum(1 for c in cartas if c.estado == "lista" and c.redacciones > 1)
    revision = sum(1 for c in cartas if c.estado == "requiere_revision")
    fallida = sum(1 for c in cartas if c.estado == "fallida")

    errores = dict.fromkeys(CODIGOS_ERROR, 0)
    for doc in (*cartas, *resumenes):
        for v in doc.versiones:
            for e in v.errores:
                errores[e.codigo] += 1

    cubiertos = obligatorios = 0
    for r in resultados:
        if r.carta is None:
            continue
        ids = _ids_de_la_carta(r.carta)
        for req in r.oferta.requisitos:
            if req.estado == "cumple" and req.requisito.tipo == "obligatorio":
                obligatorios += 1
                cubiertos += bool(ids & set(req.ids))

    sin_resumen = sum(1 for r in resultados if r.resumen is None or r.resumen.estado == "fallida")
    paginas_cv = [r.paginas_cv for r in resultados if r.paginas_cv is not None]
    relevantes = en_cv = 0
    for r in resultados:
        if r.cv is None:
            continue
        ids_relevantes = set(_ids_relevantes(r.oferta))
        relevantes += len(ids_relevantes)
        en_cv += len(ids_relevantes & _ids_del_cv(r.cv))

    return MetricasAutomaticas(
        cartas=n,
        cartas_lista_primera=proporcion(primera, n),
        cartas_lista_correcciones=proporcion(tras, n),
        cartas_requiere_revision=proporcion(revision, n),
        cartas_fallida=proporcion(fallida, n),
        redacciones_carta=_media([c.redacciones for c in cartas]),
        redacciones_resumen=_media([d.redacciones for d in resumenes]),
        errores_guardian=errores,
        frases_quitadas=sum(_quitadas(d) for d in (*cartas, *resumenes)),
        frases_quitadas_por_carta=_media([_quitadas(c) for c in cartas]),
        cobertura_carta=proporcion(cubiertos, obligatorios),
        cobertura_carta_cuenta=(cubiertos, obligatorios) if obligatorios else None,
        cv_sin_resumen=proporcion(sin_resumen, len(resultados)),
        cv_mas_de_dos_paginas=proporcion(sum(1 for p in paginas_cv if p > max_paginas), len(paginas_cv)),
        cv_elementos_relevantes=proporcion(en_cv, relevantes),
        segundos_carta=_media([c.segundos for c in cartas]),
        segundos_resumen=_media([d.segundos for d in resumenes]),
        segundos_exportacion=_media([r.segundos_exportacion for r in resultados if r.segundos_exportacion is not None]),
    )


def _objetivos(
    m: MetricasAutomaticas, sin_respaldo: int | None, calidad: float | None, bloqueos_por_carta: float | None
) -> list[Objetivo]:
    listas = None
    if m.cartas_lista_primera is not None and m.cartas_lista_correcciones is not None:
        listas = m.cartas_lista_primera + m.cartas_lista_correcciones

    def decidir(valor: float | None, cumple: Callable[[float], bool]) -> bool | None:
        return None if valor is None else cumple(valor)

    return [
        Objetivo(
            clave="sin_respaldo",
            nombre="Afirmaciones sin respaldo que llegan sin aviso",
            objetivo="0 (imprescindible)",
            valor=sin_respaldo,
            cumplido=decidir(sin_respaldo, lambda v: v == 0),
        ),
        Objetivo(
            clave="fallidas",
            nombre="Cartas fallidas",
            objetivo="≤ 10 %",
            valor=m.cartas_fallida,
            cumplido=decidir(m.cartas_fallida, lambda v: v <= MAX_FALLIDAS + 1e-9),
        ),
        Objetivo(
            clave="listas",
            nombre="Cartas listas",
            objetivo="≥ 70 %",
            valor=listas,
            cumplido=decidir(listas, lambda v: v >= MIN_LISTAS - 1e-9),
        ),
        Objetivo(
            clave="calidad",
            nombre="Calidad media de la carta",
            objetivo="≥ 4 sobre 5",
            valor=calidad,
            cumplido=decidir(calidad, lambda v: v >= MIN_CALIDAD),
        ),
        Objetivo(
            clave="bloqueos_injustos",
            nombre="Bloqueos injustos por carta",
            objetivo="≤ 1 de media",
            valor=bloqueos_por_carta,
            cumplido=decidir(bloqueos_por_carta, lambda v: v <= MAX_BLOQUEOS_POR_CARTA),
        ),
    ]


def calcular_informe(
    resultados: Sequence[ResultadoOferta],
    juicios: JuiciosFase2,
    *,
    ahora: datetime | None = None,
    acuerdo: tuple[int, int] | None = None,
    max_paginas: int = MAX_PAGINAS_CV,
) -> InformeFase2:
    """Junta las métricas automáticas y el juicio de Claude. Los juicios sin oferta y las ofertas sin juicio
    salen como aviso y no cuentan en las medias (RF-76)."""
    ahora = (ahora or datetime.now()).replace(microsecond=0)
    metricas = calcular_metricas(resultados, max_paginas)

    por_id = {r.oferta.identificador: r for r in resultados}
    avisos: list[Aviso] = []
    juzgadas: dict[str, JuicioOferta] = {}
    for j in juicios.ofertas:
        if j.identificador not in por_id:
            avisos.append(
                Aviso(
                    codigo="juicio_sin_oferta",
                    mensaje=f"Hay un juicio para la oferta {j.identificador}, que no se generó.",
                )
            )
        elif j.identificador in juzgadas:
            avisos.append(
                Aviso(
                    codigo="juicio_repetido",
                    mensaje=f"La oferta {j.identificador} tiene dos juicios; cuenta el primero.",
                )
            )
        else:
            juzgadas[j.identificador] = j
    for ident in por_id:
        if ident not in juzgadas:
            avisos.append(
                Aviso(codigo="oferta_sin_juicio", mensaje=f"La oferta {ident} se generó pero no tiene juicio.")
            )

    lista = list(juzgadas.values())
    sin_respaldo = sum(len(j.afirmaciones_sin_respaldo) for j in lista) if lista else None
    bloqueos = sum(len(j.bloqueos_injustos) for j in lista) if lista else None
    calidad = _media([j.calidad.media() for j in lista])
    criterios = {c: _media([getattr(j.calidad, c) for j in lista]) for c in CalidadCarta.model_fields} if lista else {}

    docs = [d for r in resultados for d in (r.carta, r.resumen) if d is not None]
    detalle = []
    for r in resultados:
        j = juzgadas.get(r.oferta.identificador)
        detalle.append(
            DetalleOferta(
                identificador=r.oferta.identificador,
                empresa=r.oferta.empresa,
                estado_carta=r.carta.estado if r.carta else None,
                redacciones_carta=r.carta.redacciones if r.carta else None,
                frases_quitadas=_quitadas(r.carta) + _quitadas(r.resumen),
                juzgada=j is not None,
                **_tiempos_oferta(r),
                calidad_media=j.calidad.media() if j else None,
                cv=j.cv if j else None,
                afirmaciones_sin_respaldo=j.afirmaciones_sin_respaldo if j else [],
                bloqueos_injustos=j.bloqueos_injustos if j else [],
            )
        )

    return InformeFase2(
        fecha=ahora.isoformat(timespec="seconds"),
        conjunto=juicios.conjunto,
        modelo=", ".join(sorted({d.modelo for d in docs if d.modelo})),
        prompts=sorted({d.prompt for d in docs if d.prompt}),
        ofertas_generadas=len(resultados),
        ofertas_juzgadas=len(lista),
        metricas=metricas,
        afirmaciones_sin_respaldo=sin_respaldo,
        bloqueos_injustos=bloqueos,
        calidad_media=calidad,
        calidad_por_criterio={c: v for c, v in criterios.items() if v is not None},
        cv_media=_media([j.cv for j in lista]),
        objetivos=_objetivos(metricas, sin_respaldo, calidad, None if bloqueos is None else bloqueos / len(lista)),
        acuerdo_usuario=AcuerdoUsuario(de_acuerdo=acuerdo[0], revisadas=acuerdo[1]) if acuerdo else None,
        avisos=avisos,
        detalle=detalle,
    )


# --- Markdown: solo cifras --------------------------------------------------------------------------------


def _num(valor: float | None, decimales: int = 1, unidad: str = "") -> str:
    if valor is None:
        return SIN_DEFINIR
    return f"{valor:.{decimales}f}".replace(".", ",") + unidad


def _entero(valor: int | None) -> str:
    return SIN_DEFINIR if valor is None else str(valor)


def _pct(valor: float | None) -> str:
    return SIN_DEFINIR if valor is None else _num(valor * 100, 1, " %")


def _valor_objetivo(o: Objetivo) -> str:
    if o.valor is None:
        return SIN_DEFINIR
    if o.clave in ("fallidas", "listas"):
        return _pct(o.valor)
    if o.clave == "sin_respaldo":
        return str(int(o.valor))
    return _num(o.valor, 2)


def formatear_markdown_fase2(informe: InformeFase2) -> str:
    """Markdown del informe. Solo cifras: ni empresas, ni frases, ni motivos, ni comentarios."""
    m = informe.metricas
    veredicto = {True: "cumplido", False: "no cumplido", None: SIN_DEFINIR}
    lineas = [
        f"# Informe de la fase 2 ({informe.etiqueta})",
        "",
        f"- Fecha: {informe.fecha}",
        f"- Conjunto: {informe.conjunto}",
        f"- Modelo: {informe.modelo or SIN_DEFINIR}",
        f"- Versión de los prompts: {', '.join(informe.prompts) or SIN_DEFINIR}",
        f"- Ofertas generadas: {informe.ofertas_generadas} · con juicio: {informe.ofertas_juzgadas}",
        "",
        "## Objetivos (RF-77)",
        "",
        "| Métrica | Objetivo | Valor | Resultado |",
        "|---|---|---|---|",
        *[f"| {o.nombre} | {o.objetivo} | {_valor_objetivo(o)} | {veredicto[o.cumplido]} |" for o in informe.objetivos],
        "",
        "## Métricas automáticas (RF-74)",
        "",
        "| Métrica | Valor |",
        "|---|---|",
        f"| Cartas | {m.cartas} |",
        f"| Lista a la primera | {_pct(m.cartas_lista_primera)} |",
        f"| Lista tras correcciones | {_pct(m.cartas_lista_correcciones)} |",
        f"| Requiere revisión | {_pct(m.cartas_requiere_revision)} |",
        f"| Fallida | {_pct(m.cartas_fallida)} |",
        f"| Redacciones por carta | {_num(m.redacciones_carta, 2)} |",
        f"| Redacciones por resumen | {_num(m.redacciones_resumen, 2)} |",
        *[f"| Errores del guardián {c} | {n} |" for c, n in m.errores_guardian.items()],
        f"| Frases quitadas | {m.frases_quitadas} |",
        f"| Frases quitadas por carta | {_num(m.frases_quitadas_por_carta, 2)} |",
        f"| Cobertura de la carta | {_pct(m.cobertura_carta)}"
        + (f" ({m.cobertura_carta_cuenta[0]}/{m.cobertura_carta_cuenta[1]})" if m.cobertura_carta_cuenta else "")
        + " |",
        f"| CV sin resumen | {_pct(m.cv_sin_resumen)} |",
        f"| CV de más de 2 páginas | {_pct(m.cv_mas_de_dos_paginas)} |",
        f"| Elementos relevantes en el CV | {_pct(m.cv_elementos_relevantes)} |",
        f"| Tiempo medio de la carta | {_num(m.segundos_carta, 1, ' s')} |",
        f"| Tiempo medio del resumen | {_num(m.segundos_resumen, 1, ' s')} |",
        f"| Tiempo medio de exportación | {_num(m.segundos_exportacion, 1, ' s')} |",
        "",
        f"## Juicio ({informe.etiqueta})",
        "",
        "| Métrica | Valor |",
        "|---|---|",
        f"| Afirmaciones sin respaldo sin aviso | {_entero(informe.afirmaciones_sin_respaldo)} |",
        f"| Bloqueos injustos | {_entero(informe.bloqueos_injustos)} |",
        f"| Calidad media de la carta | {_num(informe.calidad_media, 2)} |",
        *[f"| Calidad: {c} | {_num(v, 2)} |" for c, v in informe.calidad_por_criterio.items()],
        f"| Calidad media del CV | {_num(informe.cv_media, 2)} |",
        "",
        "## Revisión del usuario (RF-78)",
        "",
    ]
    if informe.acuerdo_usuario:
        a = informe.acuerdo_usuario
        lineas.append(f"Acuerdo con el juicio de Claude: {a.de_acuerdo}/{a.revisadas} cartas.")
    else:
        lineas.append("Sin revisión del usuario todavía.")
    if informe.detalle:
        lineas += [
            "",
            "## Tiempos por oferta (RF-74)",
            "",
            "| Oferta | Carta | Resumen | Exportación | Total |",
            "|---|---|---|---|---|",
            *[
                f"| {d.identificador} | {_num(d.segundos_carta, 1, ' s')} | {_num(d.segundos_resumen, 1, ' s')} "
                f"| {_num(d.segundos_exportacion, 1, ' s')} | {_num(d.segundos_total, 1, ' s')} |"
                for d in informe.detalle
            ],
        ]
    if informe.avisos:
        lineas += ["", "## Avisos", ""]
        lineas += [f"- {a.codigo}" for a in informe.avisos]
        # Los mensajes llevan identificadores de oferta, no textos; se resumen por código.
        lineas.append(f"- Total: {len(informe.avisos)}")
    return "\n".join(lineas) + "\n"
