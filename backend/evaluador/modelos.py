"""Modelos Pydantic del evaluador (diseño §3).

Todos llevan `extra="forbid"`: un campo que no está en el modelo es un error (D3).
"""

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

# --- Bloque 1: separación de ofertas -------------------------------------------


class Aviso(BaseModel):
    """Problema que no impide procesar la oferta (o aviso general del archivo)."""

    model_config = ConfigDict(extra="forbid")

    codigo: str = Field(min_length=1)
    mensaje: str


class OfertaSeparada(BaseModel):
    """Oferta válida tras la separación (RF-08)."""

    model_config = ConfigDict(extra="forbid")

    numero: int = Field(ge=1)
    empresa: str = Field(min_length=1)
    url: str | None
    texto: str = Field(min_length=1)
    avisos: list[Aviso] = []
    # Separada solo con guiones (RF-97): la empresa se pregunta al evaluar (RF-98).
    # No se guarda en el JSON, que queda igual que con el formato de cabeceras.
    sin_cabecera: bool = Field(default=False, exclude=True)


class OfertaDescartada(BaseModel):
    """Oferta que no pasa a la extracción, con el motivo del error (RF-02, RF-06)."""

    model_config = ConfigDict(extra="forbid")

    numero: int = Field(ge=1)
    empresa: str
    motivo: str


class Separacion(BaseModel):
    """Resultado del bloque 1."""

    model_config = ConfigDict(extra="forbid")

    ofertas: list[OfertaSeparada] = []
    descartadas: list[OfertaDescartada] = []
    avisos_generales: list[Aviso] = []


# --- Valores permitidos de un requisito (RF-11, diseño §3 Bloque 2) -------------

TipoRequisito = Literal["obligatorio", "deseable"]
CategoriaRequisito = Literal["tecnologia", "experiencia", "formacion", "idioma", "certificacion", "otro"]


# --- Bloque 2: extracción de requisitos (RF-11 a RF-15) -------------------------

# Como máximo 40 requisitos por oferta (RF-12, guardrail 3).
MAX_REQUISITOS = 40


class RequisitoLLM(BaseModel):
    """Requisito tal como lo devuelve el modelo.

    La cita literal no se comprueba aquí sino en `extraccion.py`, porque RF-13
    pide descartar solo ese requisito y no toda la respuesta.
    """

    model_config = ConfigDict(extra="forbid")

    cita: str = Field(min_length=2, max_length=300)
    tipo: TipoRequisito
    categoria: CategoriaRequisito


class RespuestaExtraccion(BaseModel):
    """Esquema de la respuesta del LLM; su JSON Schema se pasa a Ollama (RF-10)."""

    model_config = ConfigDict(extra="forbid")

    puesto: str
    requisitos: list[RequisitoLLM] = Field(max_length=MAX_REQUISITOS)


class RespuestaEmpresa(BaseModel):
    """Respuesta del LLM a la pregunta de la empresa de una oferta sin cabecera (RF-98)."""

    model_config = ConfigDict(extra="forbid")

    empresa: str = Field(max_length=100)


class OfertaExtraida(BaseModel):
    """Resultado del bloque 2 para una oferta (RF-15)."""

    model_config = ConfigDict(extra="forbid")

    oferta: OfertaSeparada
    estado: Literal["extraida", "no_evaluada"]
    motivo: str | None = None
    puesto: str = ""
    requisitos: list[RequisitoLLM] = []
    avisos: list[Aviso] = []
    modelo: str
    intentos: int = Field(ge=0)


# --- Perfil (bloque 3, RF-18 y RF-19, diseño §3) ---------------------------------

# Texto obligatorio: se quitan los espacios de los extremos y no puede quedar vacío.
TextoNoVacio = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
# "AAAA-MM", con el mes entre 01 y 12.
AnioMes = Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
# "AAAA" o "AAAA-MM": en la formación el mes es opcional (D53).
AnioOMes = Annotated[str, StringConstraints(pattern=r"^\d{4}(-(0[1-9]|1[0-2]))?$")]
NivelIdioma = Literal["A1", "A2", "B1", "B2", "C1", "C2", "nativo"]


class ElementoBase(BaseModel):
    """Campos comunes a todos los elementos del perfil (RF-19). La evidencia es obligatoria (D3)."""

    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]+$")]
    nombre: TextoNoVacio
    alias: list[TextoNoVacio] = []
    evidencia: TextoNoVacio


# Traducciones opcionales al inglés para el CV con textos fijos (D51, RF-106).


class ContactoEn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    titular: TextoNoVacio | None = None
    ciudad: TextoNoVacio | None = None


class ExperienciaEn(BaseModel):
    """`tareas`: en el mismo orden y número que en español."""

    model_config = ConfigDict(extra="forbid")

    puesto: TextoNoVacio | None = None
    empresa: TextoNoVacio | None = None  # opcional de verdad: los nombres de empresa no se traducen
    tareas: list[TextoNoVacio] | None = None


class NombreEn(BaseModel):
    """Proyectos, certificaciones y competencias."""

    model_config = ConfigDict(extra="forbid")

    nombre: TextoNoVacio | None = None


class TituloEn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    titulo: TextoNoVacio | None = None


class FormacionEn(TituloEn):
    ciudad: TextoNoVacio | None = None


class IdiomaEn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: TextoNoVacio | None = None
    nivel: TextoNoVacio | None = None


class EnfoqueEn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    titular: TextoNoVacio | None = None


class Contacto(BaseModel):
    """Datos de la cabecera de la carta y del CV (RF-40). No son datos verificados: no llevan evidencia."""

    model_config = ConfigDict(extra="forbid")

    nombre: TextoNoVacio
    email: str | None = None
    telefono: str | None = None
    ciudad: str | None = None
    linkedin: str | None = None
    github: str | None = None
    web: str | None = None
    titular: str | None = None  # línea bajo el nombre en el CV (D44, RF-81)
    en: ContactoEn | None = None


AreaTecnologia = Literal["programacion", "web", "bases_de_datos", "datos", "despliegue", "ia", "diseno", "otras"]


class Tecnologia(ElementoBase):
    nivel: Literal["basico", "intermedio", "avanzado"]
    anios: float | None = Field(default=None, ge=0)
    area: AreaTecnologia | None = None  # sin área cuenta como `otras` (D44, RF-80)


class Experiencia(ElementoBase):
    """Puesto de trabajo. `hasta` vacío significa que es el actual."""

    puesto: TextoNoVacio
    empresa: TextoNoVacio
    desde: AnioMes
    hasta: AnioMes | None = None
    tareas: list[TextoNoVacio] = []
    otra: bool = False  # va en «Otras experiencias» del CV, en una línea (D44, RF-79); sin enfoques
    etiquetas: list[TextoNoVacio] = []  # el enfoque decide por ellas qué puestos van en Experiencia (D46, RF-84)
    en: ExperienciaEn | None = None

    @model_validator(mode="after")
    def _tareas_traducidas_completas(self) -> Self:
        if self.en is not None and self.en.tareas is not None and len(self.en.tareas) != len(self.tareas):
            raise ValueError(f"`en.tareas` tiene {len(self.en.tareas)} tareas y `tareas` tiene {len(self.tareas)}")
        return self

    @field_validator("hasta", mode="before")
    @classmethod
    def _hasta_vacio_es_actual(cls, valor: object) -> object:
        """`hasta: ""` equivale a no poner fecha: es el puesto actual (RF-19)."""
        if isinstance(valor, str) and not valor.strip():
            return None
        return valor

    def anios(self, hoy: date | None = None) -> float:
        """Años de experiencia calculados con las fechas, contando enteros el mes de inicio y el de fin.

        Si es el puesto actual, el mes de fin es el de `hoy` (por defecto, la fecha del sistema).
        """
        anio_desde, mes_desde = (int(parte) for parte in self.desde.split("-"))
        if self.hasta is None:
            hoy = hoy or date.today()
            anio_hasta, mes_hasta = hoy.year, hoy.month
        else:
            anio_hasta, mes_hasta = (int(parte) for parte in self.hasta.split("-"))
        meses = (anio_hasta - anio_desde) * 12 + (mes_hasta - mes_desde) + 1
        return max(meses, 0) / 12


class TextoBilingue(BaseModel):
    """Texto fijo escrito por el usuario en los dos idiomas (D50, RF-100)."""

    model_config = ConfigDict(extra="forbid")

    es: TextoNoVacio
    en: TextoNoVacio


class TextoProyecto(BaseModel):
    """Texto de un proyecto para el CV o la carta; cada idioma es opcional (D50, RF-100)."""

    model_config = ConfigDict(extra="forbid")

    es: TextoNoVacio | None = None
    en: TextoNoVacio | None = None


# Uno o varios puntos (D51, RF-105).
Puntos = TextoNoVacio | Annotated[list[TextoNoVacio], Field(min_length=1)]


class PuntosProyecto(BaseModel):
    """Descripción de un proyecto para el CV: un texto o una lista de puntos; cada idioma es opcional."""

    model_config = ConfigDict(extra="forbid")

    es: Puntos | None = None
    en: Puntos | None = None


class Textos(BaseModel):
    """Textos fijos de la carta y del resumen del CV (D50, RF-100). `presentacion` y `resumen`, por id de enfoque."""

    model_config = ConfigDict(extra="forbid")

    saludo: TextoBilingue
    saludo_sin_empresa: TextoBilingue
    apertura: TextoBilingue
    cierre: TextoBilingue
    despedida: TextoBilingue
    presentacion: dict[str, TextoBilingue] = {}
    resumen: dict[str, TextoBilingue] = {}


class Proyecto(ElementoBase):
    """Proyecto personal o profesional (RF-50). `tecnologias` son ids de tecnologías del perfil."""

    descripcion: TextoNoVacio
    tecnologias: list[str] = []
    url: str | None = None
    anio: int
    mes: int | None = Field(default=None, ge=1, le=12)
    cv: PuntosProyecto | None = None  # puntos del proyecto para el CV con textos fijos (D50, D51)
    en: NombreEn | None = None
    carta: TextoProyecto | None = None  # párrafo del proyecto para la carta con textos fijos (D50)
    destacado: bool = False  # sale siempre en el CV con textos fijos, como mucho en tercer puesto (D52)

    def fecha(self) -> str:
        """`MM/AAAA` si hay mes y `AAAA` si no (D43)."""
        return f"{self.mes:02d}/{self.anio}" if self.mes else str(self.anio)


class Formacion(ElementoBase):
    titulo: TextoNoVacio
    centro: TextoNoVacio
    anio: int
    desde: AnioOMes | None = None  # con `desde` sale «inicio – fin» en vez de `anio` (D53)
    hasta: AnioOMes | None = None
    ciudad: TextoNoVacio | None = None
    en: FormacionEn | None = None


class Idioma(ElementoBase):
    nivel: NivelIdioma
    en: IdiomaEn | None = None


class Certificacion(ElementoBase):
    emisor: TextoNoVacio
    anio: int
    en: NombreEn | None = None


class Competencia(ElementoBase):
    """Habilidades blandas, carné de conducir, vehículo propio, etc. Sin campos propios salvo la traducción."""

    en: NombreEn | None = None


# --- Enfoques del CV (D46, RF-83) ----------------------------------------------------

SeccionCV = Literal[
    "formacion", "tecnologias", "competencias", "proyectos", "experiencia", "otras", "certificaciones", "idiomas"
]


class Enfoque(BaseModel):
    """Forma de armar el CV según el tipo de oferta (RF-83). No es un elemento del perfil: sin evidencia."""

    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, StringConstraints(pattern=r"^\S+$")]
    nombre: TextoNoVacio
    titular: str | None = None
    palabras_clave: list[TextoNoVacio] = []
    contar_tecnologias: bool = False
    principales: list[TextoNoVacio] = []
    secciones: list[SeccionCV] | None = None  # `None`: el orden de RF-49
    tecnologias: Literal["todas", "relevantes", "ninguna"] = "todas"
    competencias_sugeridas: list[TextoNoVacio] = []
    en: EnfoqueEn | None = None

    @field_validator("secciones")
    @classmethod
    def _sin_repetidas(cls, valor: list[str] | None) -> list[str] | None:
        if valor is not None:
            repetidas = sorted({s for s in valor if valor.count(s) > 1})
            if repetidas:
                raise ValueError(f"sección repetida: {', '.join(repetidas)}")
        return valor


# Secciones del perfil, en el orden de RF-19.
SECCIONES_PERFIL = (
    "tecnologias",
    "experiencia",
    "proyectos",
    "formacion",
    "idiomas",
    "certificaciones",
    "competencias",
)


class Perfil(BaseModel):
    """Contenido de `perfil.yaml`: las secciones y el contacto opcional. Los `id` son únicos en todo el perfil."""

    model_config = ConfigDict(extra="forbid")

    contacto: Contacto | None = None
    tecnologias: list[Tecnologia] = []
    experiencia: list[Experiencia] = []
    proyectos: list[Proyecto] = []
    formacion: list[Formacion] = []
    idiomas: list[Idioma] = []
    certificaciones: list[Certificacion] = []
    competencias: list[Competencia] = []
    enfoques: list[Enfoque] = []
    textos: Textos | None = None  # con `textos`, carta y resumen se montan sin LLM (D50)

    def elementos(self) -> list[tuple[str, int, ElementoBase]]:
        """Todos los elementos con su sección y su posición: [("tecnologias", 0, ...), ...]."""
        return [
            (seccion, i, elemento) for seccion in SECCIONES_PERFIL for i, elemento in enumerate(getattr(self, seccion))
        ]

    @model_validator(mode="after")
    def _ids_unicos(self) -> Self:
        posiciones: dict[str, list[str]] = {}
        for seccion, i, elemento in self.elementos():
            posiciones.setdefault(elemento.id, []).append(f"{seccion}[{i}]")
        repetidos = [f"'{id_}' ({', '.join(lugares)})" for id_, lugares in posiciones.items() if len(lugares) > 1]
        if repetidos:
            raise ValueError(f"id repetido; cada id tiene que ser único en todo el perfil: {'; '.join(repetidos)}")
        return self

    @model_validator(mode="after")
    def _enfoques_de_los_textos(self) -> Self:
        """Las claves de `presentacion` y `resumen` son ids de enfoque (CP-260)."""
        if self.textos is None:
            return self
        validos = {e.id for e in self.enfoques} | {"desarrollo", "general"}
        errores = [
            f"`textos.{campo}.{clave}`: no existe ningún enfoque con ese id"
            for campo in ("presentacion", "resumen")
            for clave in getattr(self.textos, campo)
            if clave not in validos
        ]
        if errores:
            raise ValueError("; ".join(errores))
        return self

    @model_validator(mode="after")
    def _enfoques_unicos(self) -> Self:
        vistos: set[str] = set()
        errores = []
        for i, enfoque in enumerate(self.enfoques):
            if enfoque.id in vistos:
                errores.append(f"`enfoques[{i}].id`: el id {enfoque.id!r} está repetido entre los enfoques")
            vistos.add(enfoque.id)
        if errores:
            raise ValueError("; ".join(errores))
        return self


# --- Bloque 3: comparación con el perfil (RF-20 a RF-24, diseño §3) -------------

EstadoRequisito = Literal["cumple", "parcial", "hueco"]

# Justificación que devuelve el LLM en la comparación: como máximo 200 caracteres (diseño §3).
MAX_JUSTIFICACION_LLM = 200


class ResultadoLLM(BaseModel):
    """Decisión del LLM sobre un requisito (RF-21, paso 2).

    `indice` es el número con el que el requisito aparece en el mensaje (desde 1).
    Que haya un resultado por requisito y que los `id` existan lo comprueba
    `comparacion.py`, que conoce la oferta y el perfil (RF-22).
    """

    model_config = ConfigDict(extra="forbid")

    indice: int
    estado: EstadoRequisito
    ids: list[str]
    justificacion: str = Field(max_length=MAX_JUSTIFICACION_LLM)


class RespuestaComparacion(BaseModel):
    """Esquema de la respuesta del LLM en la comparación; su JSON Schema se pasa a Ollama."""

    model_config = ConfigDict(extra="forbid")

    resultados: list[ResultadoLLM]


class RequisitoComparado(BaseModel):
    """Resultado de comparar un requisito con el perfil (RF-20, RF-24).

    Guardrail de D3: `cumple` y `parcial` llevan al menos un `id` del perfil que los
    respalda; un `hueco` no lleva ninguno. Que los `id` existan en el perfil lo
    comprueba `comparacion.py`, que es quien tiene el perfil.
    """

    model_config = ConfigDict(extra="forbid")

    requisito: RequisitoLLM
    estado: EstadoRequisito
    ids: list[str] = []
    justificacion: str
    candidatos: list[str] = []
    avisos: list[Aviso] = []

    @model_validator(mode="after")
    def _ids_segun_estado(self) -> Self:
        if self.estado == "hueco" and self.ids:
            raise ValueError("un hueco no lleva ningún id del perfil")
        if self.estado != "hueco" and not self.ids:
            raise ValueError(f"'{self.estado}' necesita al menos un id del perfil que lo respalde")
        return self


class OfertaComparada(BaseModel):
    """Resultado del bloque 3 para una oferta (RF-24)."""

    model_config = ConfigDict(extra="forbid")

    extraida: OfertaExtraida
    estado: Literal["comparada", "no_evaluada"]
    motivo: str | None = None
    requisitos: list[RequisitoComparado] = []
    modo: Literal["codigo", "llm"]


# --- Bloque 4: semáforo (RF-25 a RF-27, diseño §3) -------------------------------

ColorSemaforo = Literal["verde", "ambar", "rojo", "gris"]


class OfertaEvaluada(BaseModel):
    """Resultado del bloque 4 para una oferta (RF-25, RF-26).

    `puntuacion` y `puntuacion_deseables` van de 0 a 100; son `None` si no hay
    requisitos con los que calcularlas (oferta gris o sin deseables).
    `eliminatorios` son los índices, en `comparada.requisitos`, de los requisitos
    que ponen la oferta en rojo sea cual sea la puntuación.
    """

    model_config = ConfigDict(extra="forbid")

    comparada: OfertaComparada
    color: ColorSemaforo
    puntuacion: int | None = Field(default=None, ge=0, le=100)
    puntuacion_deseables: int | None = Field(default=None, ge=0, le=100)
    eliminatorios: list[int] = []


class ConfigUsada(BaseModel):
    """Umbrales y valores del semáforo aplicados en una ejecución (RF-29).

    Es una copia de los campos de `config.Config` que deciden el color; no se usa
    `Config` directamente porque `config.py` importa este módulo.
    """

    model_config = ConfigDict(extra="forbid")

    umbral_verde: int = Field(ge=0, le=100)
    umbral_ambar: int = Field(ge=0, le=100)
    valor_parcial: float = Field(ge=0, le=1)
    max_huecos_verde: int = Field(ge=0)
    categorias_eliminatorias: list[CategoriaRequisito]


class Ejecucion(BaseModel):
    """Contenido del JSON de resultados de `evaluar` (RF-29, diseño §3 bloque 4).

    `fecha` en ISO 8601; `modelo` es el LLM usado en la extracción; `perfil` es
    solo el nombre del archivo, sin la ruta.
    """

    model_config = ConfigDict(extra="forbid")

    fecha: str
    modelo: str
    modo_comparacion: Literal["codigo", "llm"]
    perfil: str
    config: ConfigUsada
    separacion: Separacion
    ofertas: list[OfertaEvaluada]


# --- Conjunto de evaluación: anotaciones.yaml (RF-17, diseño §6) ----------------


class RequisitoAnotado(BaseModel):
    """Requisito anotado a mano por el usuario. La cita se comprueba aparte con `aparece()`."""

    model_config = ConfigDict(extra="forbid")

    cita: str = Field(min_length=1)
    tipo: TipoRequisito
    categoria: CategoriaRequisito


class OfertaAnotada(BaseModel):
    """Anotación de una oferta: el mismo `numero` y `empresa` que da `separar`."""

    model_config = ConfigDict(extra="forbid")

    numero: int = Field(ge=1, strict=True)
    empresa: str = Field(min_length=1)
    puesto: str
    requisitos: list[RequisitoAnotado]


class Anotaciones(BaseModel):
    """Contenido de `anotaciones.yaml`. `archivo_ofertas` es relativo a la carpeta del YAML."""

    model_config = ConfigDict(extra="forbid")

    archivo_ofertas: str = Field(min_length=1)
    ofertas: list[OfertaAnotada]


# --- Métricas de la extracción (RF-17, diseño §6) -------------------------------
# Las proporciones van de 0 a 1. `None` significa "sin definir" (división por cero,
# por ejemplo la precisión de una oferta sin requisitos extraídos).


class MetricasOferta(BaseModel):
    """Métricas de una oferta anotada. Las listas de citas solo van al JSON (repo privado), no al Markdown."""

    model_config = ConfigDict(extra="forbid")

    numero: int = Field(ge=1)
    empresa: str
    estado: Literal["extraida", "no_evaluada"]
    motivo: str | None = None
    anotados: int = Field(ge=0)
    extraidos: int = Field(ge=0)
    emparejados: int = Field(ge=0)
    precision: float | None
    cobertura: float | None
    f1: float | None
    aciertos_tipo: int = Field(ge=0)
    aciertos_categoria: int = Field(ge=0)
    acierto_tipo: float | None
    acierto_categoria: float | None
    puesto_acertado: bool | None
    citas_rechazadas: int = Field(ge=0)
    segundos: float = Field(ge=0)
    no_extraidas: list[str] = []
    sobrantes: list[str] = []
    avisos_rechazo: list[str] = []


class MetricasTotales(BaseModel):
    """Totales micro: se suman los pares, anotados y extraídos de todas las ofertas evaluadas."""

    model_config = ConfigDict(extra="forbid")

    ofertas_evaluadas: int = Field(ge=0)
    ofertas_sin_anotar: int = Field(ge=0)
    ofertas_no_evaluadas: int = Field(ge=0)
    proporcion_no_evaluadas: float | None
    anotados: int = Field(ge=0)
    extraidos: int = Field(ge=0)
    emparejados: int = Field(ge=0)
    precision: float | None
    cobertura: float | None
    f1: float | None
    aciertos_tipo: int = Field(ge=0)
    aciertos_categoria: int = Field(ge=0)
    acierto_tipo: float | None
    acierto_categoria: float | None
    puestos_anotados: int = Field(ge=0)
    puestos_acertados: int = Field(ge=0)
    acierto_puesto: float | None
    citas_devueltas: int = Field(ge=0)
    citas_rechazadas: int = Field(ge=0)
    proporcion_citas_rechazadas: float | None
    tiempo_total: float = Field(ge=0)
    tiempo_medio: float | None
    tiempo_medio_extraidas: float | None


class InformeMetricas(BaseModel):
    """Resultado de `evaluar_extraccion.py`: fecha, modelo y versión del prompt, totales y detalle por oferta."""

    model_config = ConfigDict(extra="forbid")

    fecha: str
    modelo: str
    prompt: str
    totales: MetricasTotales
    ofertas: list[MetricasOferta]
