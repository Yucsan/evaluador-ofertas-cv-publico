"""Modelos Pydantic de la fase 2 (diseño_fase2.md §3). Todos con `extra="forbid"`, como en la fase 1.

De momento, el bloque 1 (entrada) y los modelos de la redacción que usa el guardián.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from evaluador.modelos import Aviso, RequisitoComparado

# --- Bloque 1: entrada (RF-32 a RF-37) ---------------------------------------------


class OfertaFase2(BaseModel):
    """Oferta verde o ámbar lista para la fase 2, con sus requisitos ya revisados contra el perfil (RF-37)."""

    model_config = ConfigDict(extra="forbid")

    identificador: str = Field(min_length=1)
    numero: int = Field(ge=1)
    empresa: str
    url: str | None
    puesto: str
    texto: str
    color: Literal["verde", "ambar"]
    puntuacion: int = Field(ge=0, le=100)
    requisitos: list[RequisitoComparado]
    avisos: list[Aviso] = []
    origen: str = ""
    modo_comparacion: Literal["codigo", "llm"]
    # Enfoque que eligió el usuario antes de «Regenerar» (RF-86); `None`: se detecta.
    enfoque_elegido: str | None = None


class Repetida(BaseModel):
    """Oferta saltada por repetida: `numero` es la saltada y `de_numero` la que sí se procesa (RF-35)."""

    model_config = ConfigDict(extra="forbid")

    numero: int
    de_numero: int


class Preparacion(BaseModel):
    """Resultado del bloque 1: lo que se va a procesar y el resumen de RF-39."""

    model_config = ConfigDict(extra="forbid")

    ofertas: list[OfertaFase2] = []
    repetidas: list[Repetida] = []
    ya_aprobadas: list[str] = []
    total: int = Field(ge=0)
    verdes: int = Field(ge=0)
    ambar: int = Field(ge=0)
    avisos_generales: list[Aviso] = []


# --- Bloque 2: redacción y guardián (RF-43, RF-44) ----------------------------------


class FraseLLM(BaseModel):
    """Frase de la carta o del resumen con los `id` del perfil que la respaldan (RF-43)."""

    model_config = ConfigDict(extra="forbid")

    texto: str = Field(min_length=1, max_length=600)
    ids: list[str] = []


class RespuestaCarta(BaseModel):
    """Esquema de la respuesta del redactor para la carta; se pasa a Ollama (RF-43)."""

    model_config = ConfigDict(extra="forbid")

    saludo: str
    parrafos: list[list[FraseLLM]] = Field(min_length=3, max_length=4)
    despedida: str


class RespuestaResumen(BaseModel):
    """Esquema de la respuesta del redactor para el resumen del CV (RF-51)."""

    model_config = ConfigDict(extra="forbid")

    frases: list[FraseLLM] = Field(min_length=2, max_length=3)


class VeredictoFrase(BaseModel):
    """Respuesta del LLM del guardián sobre una frase: `si_no` y un motivo breve (diseño §4.4)."""

    model_config = ConfigDict(extra="forbid")

    frase: int = Field(ge=1)
    si_no: Literal["si", "no"]
    motivo: str = Field(default="", max_length=300)

    @field_validator("motivo", mode="before")
    @classmethod
    def _recortar_motivo(cls, valor):
        """Un motivo largo se recorta en lugar de invalidar toda la respuesta."""
        return valor[:300] if isinstance(valor, str) else valor


class RespuestaGuardianLLM(BaseModel):
    """Esquema de G7 y de `exagera`: una lista de veredictos."""

    model_config = ConfigDict(extra="forbid")

    veredictos: list[VeredictoFrase]


CodigoError = Literal[
    "formato",
    "id_inexistente",
    "afirma_hueco",
    "sin_respaldo",
    "numero",
    "nivel",
    "afirmacion_sin_id",
    "longitud",
]


class ErrorGuardian(BaseModel):
    """Error bloqueante del guardián. `frase` es la posición global de la frase, contada desde 1."""

    model_config = ConfigDict(extra="forbid")

    codigo: CodigoError
    frase: int | None = Field(default=None, ge=1)
    mensaje: str


class FraseQuitada(BaseModel):
    """Frase que `quitar_frases` ha eliminado y por qué (RF-46)."""

    model_config = ConfigDict(extra="forbid")

    texto: str
    motivo: str


# --- Bloque 3: CV adaptado (RF-52, RF-56) --------------------------------------------


class CVArmado(BaseModel):
    """Elementos del perfil elegidos para el CV, por sección y en orden (RF-56). No lleva textos, solo `id`."""

    model_config = ConfigDict(extra="forbid")

    experiencia: list[str] = []
    otras: list[str] = []  # puestos `otra` (D44, RF-79): una línea cada uno, sin tareas
    proyectos: list[str] = []
    tecnologias: list[str] = []
    formacion: list[str] = []
    certificaciones: list[str] = []
    idiomas: list[str] = []
    # Índices de las tareas elegidas de cada experiencia, en el orden en que se muestran.
    tareas: dict[str, list[int]] = {}
    # Puestos que salen solo con puesto, empresa y fechas.
    compactos: list[str] = []
    avisos: list[Aviso] = []
    # D46 (RF-56, RF-83): todos opcionales, para que los CV guardados antes sigan valiendo.
    enfoque: str | None = None  # el enfoque con el que se armó (el detectado o el elegido)
    enfoque_detectado: str | None = None
    puntuacion_enfoque: int | None = None
    titular_editado: str | None = None  # texto del usuario que sustituye la línea de titular
    sin_titular: bool = False
    competencias: list[str] = []  # ids de competencias del perfil relevantes para la oferta (RF-87)
    competencias_marcadas: list[str] = []  # textos de competencias sugeridas que el usuario marcó


# --- Bloque 4: documentos, versiones y estado del grafo (RF-47, RF-57 a RF-61) ----------------


class CartaGuardada(RespuestaCarta):
    """Carta guardada en una versión: como `RespuestaCarta` pero sin el mínimo de párrafos.

    Tras `quitar_frases` (RF-46) una carta puede tener menos de 3 párrafos; el esquema del redactor
    (3–4) no se relaja, solo el que se guarda.
    """

    parrafos: list[list[FraseLLM]]


class ResumenGuardado(RespuestaResumen):
    """Resumen guardado en una versión: sin el mínimo de 2 frases (tras `quitar_frases`)."""

    frases: list[FraseLLM]


class Version(BaseModel):
    """Una versión de la carta o del resumen (RF-61). `contenido` es `None` si la respuesta no validó (G1)."""

    model_config = ConfigDict(extra="forbid")

    numero: int = Field(ge=1)
    origen: Literal["redactor", "usuario"]
    fecha: str
    comentario: str | None = None
    contenido: CartaGuardada | ResumenGuardado | str | None = None
    errores: list[ErrorGuardian] = []
    avisos: list[Aviso] = []
    quitadas: list[FraseQuitada] = []


class Documento(BaseModel):
    """Carta o resumen de una oferta con su estado y su historial de versiones (diseño §3, RF-47)."""

    model_config = ConfigDict(extra="forbid")

    tipo: Literal["carta", "carta_alternativa", "resumen"]
    estado: Literal["lista", "requiere_revision", "fallida"]
    motivo: str | None = None
    idioma: Literal["es", "en"]
    versiones: list[Version] = []
    redacciones: int = Field(default=0, ge=0)
    modelo: str = ""
    prompt: str = ""
    segundos: float = Field(default=0, ge=0)
    # Una carta (principal o alternativa) descartada por el usuario no se exporta (RF-41, RF-59, T35).
    descartada: bool = False


class Progreso(BaseModel):
    """Progreso de una generación o de una exportación (D44, RF-82). Dato efímero: solo vive en memoria.

    `paso_numero` es el paso en marcha (1 a `pasos_total`); los pasos hechos son uno menos. El porcentaje
    mide pasos hechos, no tiempo, y nunca retrocede.
    """

    model_config = ConfigDict(extra="forbid")

    paso: str
    paso_numero: int = Field(ge=0)
    pasos_total: int = Field(ge=1)
    segundos: float = Field(ge=0)
    porcentaje: int = Field(ge=0, le=100)


EstadoOferta = Literal["en_cola", "generando", "en_revision", "aprobada", "descartada", "error"]


class Decision(BaseModel):
    """Decisión del usuario en la revisión (RF-59)."""

    model_config = ConfigDict(extra="forbid")

    accion: Literal["aprobar", "editar", "cambios", "descartar", "reabrir", "enfoque"]
    confirmar: bool = False
    destino: Literal["carta", "carta_alternativa", "resumen"] | None = None
    texto: str | None = None
    comentario: str | None = None
    cv: CVArmado | None = None
    enfoque: str | None = None  # id del enfoque para la acción `enfoque` (D46, RF-86)
