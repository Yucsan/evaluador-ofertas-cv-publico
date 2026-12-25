// Tipos de las respuestas de la API, escritos a mano a partir de los modelos (diseño §3, §4.11).

export type ColorSemaforo = "verde" | "ambar" | "rojo" | "gris";

export type EstadoOferta = "en_cola" | "generando" | "en_revision" | "aprobada" | "descartada" | "error";

/** Fila de `GET /api/ofertas`. `estado` es null si la fase 2 no ha tocado la oferta. */
export interface OfertaResumen {
  identificador: string;
  numero: number;
  empresa: string;
  puesto: string;
  color: ColorSemaforo;
  puntuacion: number;
  estado: EstadoOferta | null;
  motivo: string | null;
  /** Huecos obligatorios (RF-67). Solo cuenta los obligatorios con estado `hueco`. */
  huecos_obligatorios: number;
}

/** `GET /api/sesion`. */
export interface Sesion {
  resultados: string | null;
  perfil: string | null;
  falta: ("resultados" | "perfil")[];
  avisos: string[];
  /** Comprobaciones de los enfoques del perfil (RF-88). */
  avisos_perfil?: Aviso[];
}

export interface ItemCola {
  identificador: string;
  tipo: "generar" | "cambios";
  empresa: string;
  puesto: string;
}

/** Progreso de una generación o de una exportación (D44, RF-82). Mide pasos hechos, no tiempo restante. */
export interface Progreso {
  paso: string;
  paso_numero: number;
  pasos_total: number;
  segundos: number;
  /** De 0 a 100; nunca retrocede. */
  porcentaje: number;
}

/** La oferta que se está generando, con su propio progreso (el porcentaje es el de la oferta). */
export interface OfertaEnCurso extends Progreso {
  identificador: string;
  empresa: string;
  puesto: string;
}

/**
 * `GET /api/cola`: `generando` es el identificador de la oferta en curso (o null).
 * `progreso` es el de la tanda (null sin cola); `hechas` y `total` son sus ofertas terminadas y totales.
 */
export interface EstadoCola {
  generando: string | null;
  pendientes: ItemCola[];
  hechas?: number;
  total?: number;
  progreso?: Progreso | null;
  en_curso?: OfertaEnCurso | null;
  /** Evaluación lanzada desde «Nuevas ofertas» (RF-99); no viene si no se ha lanzado ninguna. */
  evaluacion?: EstadoEvaluacion | null;
}

export interface EstadoEvaluacion extends Progreso {
  estado: "en_marcha" | "terminada" | "error";
  error: string | null;
}

/** `POST /api/separar`. */
export interface RespuestaSeparar {
  ofertas: { numero: number; empresa: string; primera_linea: string; caracteres: number; avisos: string[] }[];
  descartadas: { numero: number; motivo: string }[];
  avisos: string[];
}

export interface PeticionGenerar {
  numeros?: number[];
  rehacer?: boolean;
}

/** `POST /api/generar`. */
export interface RespuestaGenerar {
  resumen: Record<string, unknown>;
  encoladas: string[];
  retomadas: string[];
  omitidas: string[];
}

// --- Revisión de una oferta (T29): `GET /api/ofertas/{id}` y `POST /api/ofertas/{id}/decision` ---

export type EstadoRequisito = "cumple" | "parcial" | "hueco";
export type EstadoDocumento = "lista" | "requiere_revision" | "fallida";

export interface Aviso {
  codigo: string;
  mensaje: string;
}

export interface RequisitoComparado {
  requisito: { cita: string; tipo: "obligatorio" | "deseable"; categoria: string };
  estado: EstadoRequisito;
  ids: string[];
  justificacion: string;
  candidatos: string[];
  avisos: Aviso[];
}

/** Oferta de la vista: la de la fase 2 (verde o ámbar) o el detalle de la fase 1 (cualquier color). */
export interface OfertaVista {
  identificador: string;
  numero: number;
  empresa: string;
  url: string | null;
  puesto: string;
  texto: string;
  color: ColorSemaforo;
  puntuacion: number;
  requisitos: RequisitoComparado[];
  avisos: Aviso[];
}

export interface FraseLLM {
  texto: string;
  ids: string[];
}

export interface ContenidoCarta {
  saludo: string;
  parrafos: FraseLLM[][];
  despedida: string;
}

export interface ContenidoResumen {
  frases: FraseLLM[];
}

export interface VersionDocumento {
  numero: number;
  origen: "redactor" | "usuario";
  fecha: string;
  comentario: string | null;
  /** Objeto del redactor, texto libre si lo escribió el usuario, o null si la respuesta no validó. */
  contenido: ContenidoCarta | ContenidoResumen | string | null;
  errores: { codigo: string; frase: number | null; mensaje: string }[];
  avisos: Aviso[];
  quitadas: { texto: string; motivo: string }[];
}

export interface DocumentoVista {
  tipo: "carta" | "carta_alternativa" | "resumen";
  estado: EstadoDocumento;
  motivo: string | null;
  idioma: "es" | "en";
  versiones: VersionDocumento[];
  /** Texto final de la versión vigente (null si no hay ninguna con contenido). */
  texto: string | null;
  /** Carta descartada por el usuario: no se exporta (RF-41, T35). */
  descartada?: boolean;
}

/** Segundos de carta (con la alternativa), resumen y exportación, y total (RF-74, T35). `exportacion` es null sin aprobar. */
export interface Tiempos {
  carta: number;
  resumen: number;
  exportacion: number | null;
  total: number;
}

export interface CVArmado {
  experiencia: string[];
  /** Puestos de «Otras experiencias»: una línea cada uno, sin tareas (D44). */
  otras: string[];
  proyectos: string[];
  tecnologias: string[];
  formacion: string[];
  certificaciones: string[];
  idiomas: string[];
  tareas: Record<string, number[]>;
  compactos: string[];
  avisos: Aviso[];
  // Enfoques del CV (D46). Opcionales: un CV guardado antes de D46 no los trae.
  /** Enfoque con el que se armó (el detectado o el elegido). */
  enfoque?: string | null;
  enfoque_detectado?: string | null;
  puntuacion_enfoque?: number | null;
  /** Texto del usuario que sustituye la línea de titular (RF-86). */
  titular_editado?: string | null;
  sin_titular?: boolean;
  /** Ids de competencias del perfil relevantes para la oferta (RF-87). */
  competencias?: string[];
  /** Textos de competencias sugeridas que el usuario marcó. */
  competencias_marcadas?: string[];
}

export type ClaveSeccion = "experiencia" | "otras" | "proyectos" | "tecnologias" | "formacion" | "certificaciones" | "idiomas";

/** Sección de la vista previa del CV. `clave` e `ids` dicen qué elementos del perfil produjeron las líneas (null en cabecera y resumen). */
export interface SeccionCV {
  titulo: string;
  lineas: string[];
  clave: ClaveSeccion | "competencias" | null;
  ids: string[];
  /** Nombres de las tecnologías por id (solo en `tecnologias`), en el mismo orden que `ids`. */
  nombres?: string[];
}

/** Entrada del historial del CV que guarda el servidor al editarlo (RF-61). */
export interface EntradaHistorialCV {
  tipo: "cv";
  fecha: string;
  resumen: string;
  quitados: string[];
  anadidos: string[];
}

export type GrupoAvisos = "oferta" | "carta" | "carta_alternativa" | "resumen" | "cv";

/** `GET /api/ofertas/{id}`. Sin generación (`estado` null) solo trae la oferta de la fase 1. */
export interface VistaOferta {
  identificador: string;
  estado: EstadoOferta | null;
  motivo: string | null;
  nota: string | null;
  oferta: OfertaVista | null;
  carta: DocumentoVista | null;
  /** Carta en inglés cuando el idioma de la oferta no se detecta (RF-41, T35). */
  carta_alternativa?: DocumentoVista | null;
  resumen: DocumentoVista | null;
  cv: CVArmado | null;
  textos_cv: SeccionCV[];
  exportados: string[];
  avisos_exportacion: Aviso[];
  fecha_aprobacion: string | null;
  evidencia: Record<string, { nombre: string; evidencia: string }>;
  /** Elementos del perfil por sección (id y etiqueta), para añadirlos al CV. Vacío si no hay CV. */
  elementos_perfil: Partial<Record<ClaveSeccion, { id: string; etiqueta: string }[]>>;
  historial_cv: EntradaHistorialCV[];
  /** Enfoques del perfil (D46); vacío si el perfil no tiene. */
  enfoques?: { id: string; nombre: string }[];
  /** Competencias sugeridas del enfoque del CV (RF-87). */
  competencias_sugeridas?: string[];
  /** Titular del enfoque, o `contacto.titular` sin enfoques. */
  titular_base?: string | null;
  /** La carta y el resumen se montan con los textos del perfil: no se pueden pedir cambios (D50). */
  textos_fijos?: boolean;
  avisos: Record<Exclude<GrupoAvisos, "carta_alternativa">, Aviso[]> & { carta_alternativa?: Aviso[] };
  /** Aprobar exige confirmar: la versión vigente de la carta, el resumen o la alternativa tiene avisos (RF-59, T35). */
  requiere_confirmar?: boolean;
  tiempos?: Tiempos | null;
}

/** Cuerpo de `POST /api/ofertas/{id}/decision` (modelo `Decision`). */
export interface PeticionDecision {
  accion: "aprobar" | "editar" | "cambios" | "descartar" | "reabrir" | "enfoque";
  /** Id del enfoque para la acción `enfoque` (RF-86). */
  enfoque?: string;
  confirmar?: boolean;
  destino?: "carta" | "carta_alternativa" | "resumen";
  texto?: string;
  comentario?: string;
  cv?: CVArmado;
}

// --- Documentos exportados (T30): `GET /api/exportados` ---

/** Una oferta aprobada con los archivos que se llegaron a generar (puede faltar el PDF). */
export interface Exportado {
  identificador: string;
  numero: number;
  empresa: string;
  puesto: string;
  fecha_aprobacion: string | null;
  archivos: string[];
  avisos: Aviso[];
}

// --- Mis proyectos (T46): `/api/proyectos` ---

export interface FichaProyecto {
  id: string;
  nombre: string;
  nombre_en: string;
  anio: number;
  mes: number | null;
  url: string;
  descripcion: string;
  cv_es: string[];
  cv_en: string[];
  carta_es: string;
  carta_en: string;
  tecnologias: string[];
  destacado: boolean;
}

export interface TecnologiaNueva {
  nombre: string;
  nivel: string;
  area: string;
}

export type PeticionProyecto = Omit<FichaProyecto, "id" | "anio"> & {
  anio: number | null;
  tecnologias_nuevas: TecnologiaNueva[];
};

export interface DatosProyectos {
  proyectos: FichaProyecto[];
  tecnologias: { id: string; nombre: string }[];
}
