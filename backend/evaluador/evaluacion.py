"""Evaluación de la extracción (RF-17, diseño §6).

Dos partes:
- Carga y validación de `anotaciones.yaml` (T05). Diseño §6 pide que el script
  de métricas compruebe las anotaciones "antes de calcular nada".
- Métricas (T08): emparejamiento de requisitos anotados y extraídos, precisión,
  cobertura, F1, aciertos de tipo, categoría y puesto, citas rechazadas, ofertas
  no evaluadas y tiempo medio. Salida en JSON (`InformeMetricas`) y Markdown.

La validación recoge todos los errores (no para en el primero) y los devuelve
como mensajes en español, con el número de oferta y la cita afectada.
"""

import time
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import get_args

import yaml
from pydantic import ValidationError

from evaluador.cli import ErrorArchivo, leer_archivo_ofertas
from evaluador.config import Config
from evaluador.extraccion import extraer
from evaluador.llm import LLM
from evaluador.modelos import (
    Anotaciones,
    CategoriaRequisito,
    InformeMetricas,
    MetricasOferta,
    MetricasTotales,
    OfertaAnotada,
    OfertaExtraida,
    OfertaSeparada,
    RequisitoAnotado,
    RequisitoLLM,
    Separacion,
    TipoRequisito,
)
from evaluador.prompts import VERSION_EXTRACCION
from evaluador.separacion import separar
from evaluador.texto import aparece, contiene_palabras, normalizar

# Valores permitidos por campo, para explicar los errores de `Literal`.
VALORES_PERMITIDOS = {"tipo": get_args(TipoRequisito), "categoria": get_args(CategoriaRequisito)}

MENSAJE_NO_ES_MAPA = "El archivo tiene que ser un mapa con las claves archivo_ofertas y ofertas."


class ErrorAnotaciones(Exception):
    """El archivo de anotaciones no es válido. `errores` tiene todos los mensajes, para el usuario."""

    def __init__(self, errores: list[str]):
        super().__init__("\n".join(errores))
        self.errores = errores


def _ruta_campo(loc: tuple) -> str:
    """Convierte la posición de Pydantic en texto: ('requisitos', 2, 'tipo') -> 'requisitos[2].tipo'."""
    texto = ""
    for parte in loc:
        texto += f"[{parte}]" if isinstance(parte, int) else (f".{parte}" if texto else str(parte))
    return texto


def _mensaje_pydantic(error: dict) -> str:
    """Traduce un error de Pydantic a un mensaje en español."""
    tipo = error["type"]
    campo = error["loc"][-1] if error["loc"] else ""
    valor = error.get("input")
    if tipo == "missing":
        return "falta el campo"
    if tipo == "extra_forbidden":
        return "campo no permitido"
    if tipo == "literal_error":
        permitidos = VALORES_PERMITIDOS.get(campo)
        esperado = ", ".join(permitidos) if permitidos else error.get("ctx", {}).get("expected", "")
        return f"valor no válido {valor!r}; se espera uno de: {esperado}"
    if tipo in ("int_type", "int_parsing", "int_from_float"):
        return f"tiene que ser un número entero (hay {valor!r})"
    if tipo == "greater_than_equal":
        return f"tiene que ser mayor o igual que {error['ctx']['ge']} (hay {valor!r})"
    if tipo == "string_type":
        return f"tiene que ser un texto (hay {valor!r})"
    if tipo == "string_too_short":
        return "no puede estar vacío"
    if tipo == "list_type":
        return "tiene que ser una lista (usa [] si está vacía)"
    if tipo in ("model_type", "dict_type", "model_attributes_type"):
        return "tiene que ser un mapa de claves y valores"
    return error["msg"]  # pragma: no cover (tipos de error no previstos)


def _numero_valido(oferta: object) -> int | None:
    """Devuelve el `numero` de una oferta en bruto si es un entero >= 1; si no, `None`."""
    if not isinstance(oferta, dict):
        return None
    numero = oferta.get("numero")
    if isinstance(numero, int) and not isinstance(numero, bool) and numero >= 1:
        return numero
    return None


def validar_anotaciones(datos: object, separacion: Separacion | None) -> list[str]:
    """Valida el contenido leído de `anotaciones.yaml` y devuelve todos los errores (lista vacía si es válido).

    Comprueba el formato con Pydantic (campos, `tipo` y `categoria` permitidos) y,
    si se pasa la separación, que cada número sea una oferta válida no repetida,
    que la empresa coincida (con la regla de `normalizar`) y que el puesto (si no
    está vacío, D21) y cada cita aparezcan en su oferta (regla de `aparece`). Las comprobaciones se hacen sobre
    los datos en bruto, para que un error de formato en una oferta no impida
    revisar las demás.
    """
    if not isinstance(datos, dict):
        return [MENSAJE_NO_ES_MAPA]

    generales: list[str] = []
    por_oferta: dict[int, list[dict]] = {}
    try:
        Anotaciones.model_validate(datos)
    except ValidationError as excepcion:
        for error in excepcion.errors():
            loc = error["loc"]
            if len(loc) >= 3 and loc[0] == "ofertas" and isinstance(loc[1], int):
                por_oferta.setdefault(loc[1], []).append(error)
            else:
                generales.append(f"{_ruta_campo(loc)}: {_mensaje_pydantic(error)}.")

    errores = list(generales)
    ofertas = datos.get("ofertas")
    if not isinstance(ofertas, list):
        return errores

    validas = {oferta.numero: oferta for oferta in separacion.ofertas} if separacion else {}
    descartadas = {d.numero: d for d in separacion.descartadas} if separacion else {}
    vistos: set[int] = set()

    for i, bruta in enumerate(ofertas):
        numero = _numero_valido(bruta)
        # Errores de formato: con el número de oferta si se puede leer; si no, con su posición.
        for error in por_oferta.get(i, []):
            if numero is not None:
                errores.append(f"Oferta {numero}: {_ruta_campo(error['loc'][2:])}: {_mensaje_pydantic(error)}.")
            else:
                errores.append(f"{_ruta_campo(error['loc'])}: {_mensaje_pydantic(error)}.")
        if numero is None or separacion is None:
            continue

        if numero in vistos:
            errores.append(
                f"Oferta {numero}: está repetida en las anotaciones; cada número solo puede aparecer una vez."
            )
            continue
        vistos.add(numero)

        oferta = validas.get(numero)
        if oferta is None:
            if numero in descartadas:
                errores.append(
                    f"Oferta {numero}: está descartada en la separación ({descartadas[numero].motivo}); "
                    "quítala de las anotaciones."
                )
            else:
                lista = ", ".join(str(n) for n in validas) or "ninguna"
                errores.append(
                    f"Oferta {numero}: no hay ninguna oferta válida con ese número en el archivo de ofertas "
                    f"(las válidas son: {lista})."
                )
            continue

        empresa = bruta.get("empresa")
        if isinstance(empresa, str) and empresa.strip() and normalizar(empresa) != normalizar(oferta.empresa):
            errores.append(
                f'Oferta {numero}: la empresa anotada "{empresa}" no coincide con la de la separación, '
                f'"{oferta.empresa}".'
            )

        # D21: el puesto, si no está vacío, tiene que aparecer en la oferta (detecta erratas antes de T08).
        puesto = bruta.get("puesto")
        if isinstance(puesto, str) and puesto.strip() and not aparece(puesto, oferta.texto):
            errores.append(f'Oferta {numero}: el puesto "{puesto}" no aparece en el texto de la oferta.')

        requisitos = bruta.get("requisitos")
        if not isinstance(requisitos, list):
            continue
        for j, requisito in enumerate(requisitos):
            cita = requisito.get("cita") if isinstance(requisito, dict) else None
            if isinstance(cita, str) and cita and not aparece(cita, oferta.texto):
                errores.append(
                    f'Oferta {numero}: la cita "{cita}" (requisitos[{j}]) no aparece en el texto de la oferta.'
                )
    return errores


def cargar_anotaciones(ruta: Path) -> tuple[Anotaciones, Separacion]:
    """Lee y valida `anotaciones.yaml`. Devuelve las anotaciones y la separación de su archivo de ofertas.

    `archivo_ofertas` se resuelve respecto a la carpeta del YAML. Si hay algún
    problema, lanza `ErrorAnotaciones` con todos los errores encontrados.
    """
    try:
        contenido = leer_archivo_ofertas(ruta)
    except ErrorArchivo as error:
        raise ErrorAnotaciones([f"No se puede leer el archivo de anotaciones: {error}"]) from None
    try:
        datos = yaml.safe_load(contenido)
    except yaml.YAMLError as error:
        marca = getattr(error, "problem_mark", None)
        posicion = f" (línea {marca.line + 1}, columna {marca.column + 1})" if marca else ""
        motivo = getattr(error, "problem", None) or str(error)
        raise ErrorAnotaciones([f"El archivo '{ruta}' no es YAML válido{posicion}: {motivo}."]) from None

    separacion: Separacion | None = None
    archivo = datos.get("archivo_ofertas") if isinstance(datos, dict) else None
    if isinstance(archivo, str) and archivo.strip():
        ruta_ofertas = ruta.parent / archivo
        try:
            separacion = separar(leer_archivo_ofertas(ruta_ofertas))
        except ErrorArchivo as error:
            mensaje = f"No se puede leer el archivo de ofertas indicado en archivo_ofertas: {error}"
            raise ErrorAnotaciones([mensaje]) from None

    errores = validar_anotaciones(datos, separacion)
    if errores or separacion is None:
        # Sin errores, `archivo_ofertas` era válido y la separación existe; la segunda condición es defensiva.
        raise ErrorAnotaciones(errores or ["falta archivo_ofertas."])
    return Anotaciones.model_validate(datos), separacion


# --- Métricas de la extracción (T08) -----------------------------------------------

# Se muestra en el Markdown cuando una métrica no está definida (división por cero).
SIN_DEFINIR = "—"

Reloj = Callable[[], float]
# Se llama al empezar cada oferta (métricas `None`) y al terminarla (con sus métricas).
Progreso = Callable[[int, int, OfertaSeparada, MetricasOferta | None], None]


def esta_anotada(oferta: OfertaAnotada) -> bool:
    """Una oferta cuenta como anotada si tiene `puesto` no vacío o al menos un requisito.

    Las demás se excluyen de las métricas, para poder anotar poco a poco (D21).
    """
    return bool(oferta.puesto.strip()) or bool(oferta.requisitos)


def emparejar(anotados: Sequence[RequisitoAnotado], extraidos: Sequence[RequisitoLLM]) -> list[tuple[int, int]]:
    """Empareja requisitos anotados y extraídos (diseño §6, idea de V2).

    Primero, en una pasada completa, los de cita normalizada igual; después, los
    que quedan, si una cita contiene a la otra como palabras completas
    (`contiene_palabras`). Cada extraído se usa una sola vez.
    Devuelve pares `(índice anotado, índice extraído)` ordenados por el anotado.
    """
    citas_anotadas = [normalizar(r.cita) for r in anotados]
    citas_extraidas = [normalizar(r.cita) for r in extraidos]
    usados: set[int] = set()
    pares: dict[int, int] = {}

    def buscar(i: int, coincide: Callable[[str, str], bool]) -> None:
        for j, extraida in enumerate(citas_extraidas):
            if j not in usados and coincide(citas_anotadas[i], extraida):
                pares[i] = j
                usados.add(j)
                return

    for i in range(len(anotados)):
        buscar(i, lambda a, e: a == e)
    for i in range(len(anotados)):
        if i not in pares:
            buscar(i, lambda a, e: contiene_palabras(e, a) or contiene_palabras(a, e))
    return sorted(pares.items())


def proporcion(numerador: int, denominador: int) -> float | None:
    """`numerador / denominador`, o `None` si el denominador es 0 (métrica sin definir)."""
    return numerador / denominador if denominador else None


def calcular_f1(precision: float | None, cobertura: float | None) -> float | None:
    """Media armónica. `None` si falta alguna de las dos; 0 si las dos son 0."""
    if precision is None or cobertura is None:
        return None
    if precision + cobertura == 0:
        return 0.0
    return 2 * precision * cobertura / (precision + cobertura)


def _puesto_acertado(anotada: OfertaAnotada, extraida: OfertaExtraida) -> bool | None:
    """Solo cuenta si el puesto anotado no está vacío. Se compara con `normalizar`."""
    if not anotada.puesto.strip():
        return None
    return normalizar(anotada.puesto) == normalizar(extraida.puesto)


def metricas_oferta(anotada: OfertaAnotada, extraida: OfertaExtraida, segundos: float) -> MetricasOferta:
    """Métricas de una oferta. Una oferta no evaluada no tiene extraídos: sus anotados cuentan como no cubiertos."""
    extraidos = extraida.requisitos if extraida.estado == "extraida" else []
    pares = emparejar(anotada.requisitos, extraidos)
    emparejados_anotados = {i for i, _ in pares}
    emparejados_extraidos = {j for _, j in pares}
    aciertos_tipo = sum(anotada.requisitos[i].tipo == extraidos[j].tipo for i, j in pares)
    aciertos_categoria = sum(anotada.requisitos[i].categoria == extraidos[j].categoria for i, j in pares)
    rechazos = [aviso.mensaje for aviso in extraida.avisos if aviso.codigo == "cita_no_encontrada"]

    precision = proporcion(len(pares), len(extraidos))
    cobertura = proporcion(len(pares), len(anotada.requisitos))
    return MetricasOferta(
        numero=anotada.numero,
        empresa=extraida.oferta.empresa,
        estado=extraida.estado,
        motivo=extraida.motivo,
        anotados=len(anotada.requisitos),
        extraidos=len(extraidos),
        emparejados=len(pares),
        precision=precision,
        cobertura=cobertura,
        f1=calcular_f1(precision, cobertura),
        aciertos_tipo=aciertos_tipo,
        aciertos_categoria=aciertos_categoria,
        acierto_tipo=proporcion(aciertos_tipo, len(pares)),
        acierto_categoria=proporcion(aciertos_categoria, len(pares)),
        puesto_acertado=_puesto_acertado(anotada, extraida),
        citas_rechazadas=len(rechazos),
        segundos=segundos,
        no_extraidas=[r.cita for i, r in enumerate(anotada.requisitos) if i not in emparejados_anotados],
        sobrantes=[r.cita for j, r in enumerate(extraidos) if j not in emparejados_extraidos],
        avisos_rechazo=rechazos,
    )


def totalizar(ofertas: Sequence[MetricasOferta], sin_anotar: int) -> MetricasTotales:
    """Totales micro: se suman los conteos de todas las ofertas antes de dividir."""
    anotados = sum(m.anotados for m in ofertas)
    extraidos = sum(m.extraidos for m in ofertas)
    emparejados = sum(m.emparejados for m in ofertas)
    aciertos_tipo = sum(m.aciertos_tipo for m in ofertas)
    aciertos_categoria = sum(m.aciertos_categoria for m in ofertas)
    no_evaluadas = sum(m.estado == "no_evaluada" for m in ofertas)
    con_puesto = [m for m in ofertas if m.puesto_acertado is not None]
    puestos_acertados = sum(bool(m.puesto_acertado) for m in con_puesto)
    rechazadas = sum(m.citas_rechazadas for m in ofertas)
    # Citas devueltas por el LLM = las que pasan el guardrail + las rechazadas (sin contar duplicados).
    devueltas = extraidos + rechazadas
    tiempo_total = sum(m.segundos for m in ofertas)
    # Solo las extraídas: las no evaluadas (por ejemplo, demasiado largas) tardan casi nada y bajarían la media.
    tiempos_extraidas = [m.segundos for m in ofertas if m.estado == "extraida"]

    precision = proporcion(emparejados, extraidos)
    cobertura = proporcion(emparejados, anotados)
    return MetricasTotales(
        ofertas_evaluadas=len(ofertas),
        ofertas_sin_anotar=sin_anotar,
        ofertas_no_evaluadas=no_evaluadas,
        proporcion_no_evaluadas=proporcion(no_evaluadas, len(ofertas)),
        anotados=anotados,
        extraidos=extraidos,
        emparejados=emparejados,
        precision=precision,
        cobertura=cobertura,
        f1=calcular_f1(precision, cobertura),
        aciertos_tipo=aciertos_tipo,
        aciertos_categoria=aciertos_categoria,
        acierto_tipo=proporcion(aciertos_tipo, emparejados),
        acierto_categoria=proporcion(aciertos_categoria, emparejados),
        puestos_anotados=len(con_puesto),
        puestos_acertados=puestos_acertados,
        acierto_puesto=proporcion(puestos_acertados, len(con_puesto)),
        citas_devueltas=devueltas,
        citas_rechazadas=rechazadas,
        proporcion_citas_rechazadas=proporcion(rechazadas, devueltas),
        tiempo_total=tiempo_total,
        tiempo_medio=tiempo_total / len(ofertas) if ofertas else None,
        tiempo_medio_extraidas=sum(tiempos_extraidas) / len(tiempos_extraidas) if tiempos_extraidas else None,
    )


def evaluar_extraccion(
    anotaciones: Anotaciones,
    separacion: Separacion,
    llm: LLM,
    config: Config,
    reloj: Reloj = time.perf_counter,
    progreso: Progreso | None = None,
    ahora: datetime | None = None,
) -> InformeMetricas:
    """Extrae las ofertas anotadas y calcula sus métricas (RF-17).

    Las ofertas sin anotar no se envían al LLM (cada llamada real tarda más de un
    minuto) y se cuentan aparte. `reloj` mide el tiempo de cada oferta; los tests
    pasan uno falso.
    """
    por_numero = {o.numero: o for o in anotaciones.ofertas if esta_anotada(o)}
    pendientes = [(oferta, por_numero[oferta.numero]) for oferta in separacion.ofertas if oferta.numero in por_numero]
    total = len(pendientes)

    resultados: list[MetricasOferta] = []
    for posicion, (oferta, anotada) in enumerate(pendientes, start=1):
        if progreso:
            progreso(posicion, total, oferta, None)
        inicio = reloj()
        extraida = extraer(oferta, llm, config)
        segundos = max(reloj() - inicio, 0.0)
        metricas = metricas_oferta(anotada, extraida, segundos)
        resultados.append(metricas)
        if progreso:
            progreso(posicion, total, oferta, metricas)

    momento = (ahora or datetime.now()).replace(microsecond=0)
    return InformeMetricas(
        fecha=momento.isoformat(),
        modelo=llm.nombre,
        prompt=VERSION_EXTRACCION,
        totales=totalizar(resultados, sin_anotar=len(separacion.ofertas) - total),
        ofertas=resultados,
    )


# --- Markdown: solo cifras (D7: nunca textos de las ofertas) ----------------------------


def _decimal(valor: float, decimales: int = 1) -> str:
    """Número con coma decimal, como se escribe en español."""
    return f"{valor:.{decimales}f}".replace(".", ",")


def _porcentaje(valor: float | None, numerador: int | None = None, denominador: int | None = None) -> str:
    if valor is None:
        return SIN_DEFINIR
    texto = f"{_decimal(valor * 100)} %"
    return f"{texto} ({numerador}/{denominador})" if numerador is not None else texto


def _segundos(valor: float | None) -> str:
    return SIN_DEFINIR if valor is None else f"{_decimal(valor)} s"


def _si_no(valor: bool | None) -> str:
    return SIN_DEFINIR if valor is None else ("sí" if valor else "no")


def formatear_markdown(informe: InformeMetricas) -> str:
    """Tabla Markdown de las métricas. Solo lleva cifras: ni empresas, ni puestos, ni citas, ni motivos."""
    t = informe.totales
    fecha = informe.fecha.replace("T", " ")
    lineas = [
        "# Métricas de extracción",
        "",
        f"- Fecha: {fecha}",
        f"- Modelo: {informe.modelo}",
        f"- Prompt: {informe.prompt}",
        f"- Ofertas evaluadas: {t.ofertas_evaluadas} (sin anotar, excluidas: {t.ofertas_sin_anotar})",
        f"- Requisitos: {t.anotados} anotados, {t.extraidos} extraídos, {t.emparejados} emparejados",
        "",
        "## Totales",
        "",
        "| Métrica | Valor |",
        "|---|---|",
        f"| Precisión | {_porcentaje(t.precision, t.emparejados, t.extraidos)} |",
        f"| Cobertura | {_porcentaje(t.cobertura, t.emparejados, t.anotados)} |",
        f"| F1 | {_porcentaje(t.f1)} |",
        f"| Acierto de tipo | {_porcentaje(t.acierto_tipo, t.aciertos_tipo, t.emparejados)} |",
        f"| Acierto de categoría | {_porcentaje(t.acierto_categoria, t.aciertos_categoria, t.emparejados)} |",
        f"| Acierto del puesto | {_porcentaje(t.acierto_puesto, t.puestos_acertados, t.puestos_anotados)} |",
        f"| Citas rechazadas | {_porcentaje(t.proporcion_citas_rechazadas, t.citas_rechazadas, t.citas_devueltas)} |",
        "| Ofertas no evaluadas | "
        f"{_porcentaje(t.proporcion_no_evaluadas, t.ofertas_no_evaluadas, t.ofertas_evaluadas)} |",
        f"| Tiempo medio por oferta | {_segundos(t.tiempo_medio)} |",
        f"| Tiempo medio por oferta extraída | {_segundos(t.tiempo_medio_extraidas)} |",
        "",
        "## Por oferta",
        "",
        "| Nº | Estado | Anotados | Extraídos | Emparejados | Precisión | Cobertura | F1 | Tipo | Categoría "
        "| Puesto | Rechazadas | Tiempo |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for m in informe.ofertas:
        estado = "extraída" if m.estado == "extraida" else "no evaluada"
        lineas.append(
            f"| {m.numero} | {estado} | {m.anotados} | {m.extraidos} | {m.emparejados} | {_porcentaje(m.precision)} "
            f"| {_porcentaje(m.cobertura)} | {_porcentaje(m.f1)} | {_porcentaje(m.acierto_tipo)} "
            f"| {_porcentaje(m.acierto_categoria)} | {_si_no(m.puesto_acertado)} | {m.citas_rechazadas} "
            f"| {_segundos(m.segundos)} |"
        )
    return "\n".join(lineas) + "\n"
