// Llamadas a /api. Los errores llevan el `detalle` en español que devuelve el servidor.

import type {
  EstadoCola,
  DatosProyectos,
  Exportado,
  OfertaResumen,
  PeticionDecision,
  PeticionGenerar,
  PeticionProyecto,
  Progreso,
  RespuestaGenerar,
  RespuestaSeparar,
  EstadoEvaluacion,
  Sesion,
  VistaOferta,
} from "./tipos";

/** Cada cuántos milisegundos se consulta la cola mientras haya algo pendiente (RF-67). */
export const INTERVALO_COLA_MS = 2000;

/** Cada cuántos milisegundos se consulta el progreso de una exportación (RF-82). */
export const INTERVALO_EXPORTACION_MS = 1000;

export class ErrorApi extends Error {
  readonly estado: number;

  constructor(estado: number, mensaje: string) {
    super(mensaje);
    this.name = "ErrorApi";
    this.estado = estado;
  }
}

async function peticion<T>(ruta: string, opciones?: RequestInit): Promise<T> {
  let respuesta: Response;
  try {
    respuesta = await fetch(ruta, opciones);
  } catch {
    throw new ErrorApi(0, "No se puede conectar con el servidor local.");
  }
  if (!respuesta.ok) {
    let detalle = `Error ${respuesta.status} del servidor.`;
    try {
      const cuerpo = (await respuesta.json()) as { detalle?: unknown };
      if (typeof cuerpo.detalle === "string") detalle = cuerpo.detalle;
    } catch {
      // cuerpo sin JSON: se queda el mensaje genérico
    }
    throw new ErrorApi(respuesta.status, detalle);
  }
  return (await respuesta.json()) as T;
}

export const verSesion = () => peticion<Sesion>("/api/sesion");
export const listarOfertas = () => peticion<OfertaResumen[]>("/api/ofertas");
export const verCola = () => peticion<EstadoCola>("/api/cola");
/** Progreso de la exportación en curso de una oferta, o `null` si no se está exportando (RF-82). */
export const verExportacion = (identificador: string) =>
  peticion<Progreso | null>(`/api/ofertas/${encodeURIComponent(identificador)}/exportacion`);
export const listarExportados = () => peticion<Exportado[]>("/api/exportados");

/** Borra los documentos de una oferta aprobada; devuelve la lista que queda (RF-118). */
export const eliminarExportado = (identificador: string) =>
  peticion<Exportado[]>(`/api/exportados/${encodeURIComponent(identificador)}`, { method: "DELETE" });

/** Enlace de descarga de un archivo exportado: ruta relativa, con el nombre codificado (RF-69). */
export const rutaArchivo = (nombre: string) => `/api/archivos/${encodeURIComponent(nombre)}`;

export const generar = (cuerpo: PeticionGenerar = {}) =>
  peticion<RespuestaGenerar>("/api/generar", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(cuerpo),
  });

export const verOferta = (identificador: string) =>
  peticion<VistaOferta>(`/api/ofertas/${encodeURIComponent(identificador)}`);

export const decidir = (identificador: string, decision: PeticionDecision) =>
  peticion<VistaOferta>(`/api/ofertas/${encodeURIComponent(identificador)}/decision`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(decision),
  });

// --- Nuevas ofertas (RF-98 y RF-99) ---

const enviar = (cuerpo: object): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(cuerpo),
});

export const separarOfertas = (texto: string) => peticion<RespuestaSeparar>("/api/separar", enviar({ texto }));
export const evaluarOfertas = (texto: string) => peticion<EstadoEvaluacion>("/api/evaluar", enviar({ texto }));
export const corregirEmpresa = (identificador: string, empresa: string) =>
  peticion<VistaOferta>(`/api/ofertas/${encodeURIComponent(identificador)}/empresa`, enviar({ empresa }));

// --- Mis proyectos (RF-111 a RF-115) ---

const conCuerpo = (method: string, cuerpo: PeticionProyecto): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(cuerpo),
});

export const listarProyectos = () => peticion<DatosProyectos>("/api/proyectos");
export const anadirProyecto = (cuerpo: PeticionProyecto) =>
  peticion<DatosProyectos>("/api/proyectos", conCuerpo("POST", cuerpo));
export const editarProyecto = (id: string, cuerpo: PeticionProyecto) =>
  peticion<DatosProyectos>(`/api/proyectos/${encodeURIComponent(id)}`, conCuerpo("PUT", cuerpo));
export const borrarProyecto = (id: string) =>
  peticion<DatosProyectos>(`/api/proyectos/${encodeURIComponent(id)}`, { method: "DELETE" });
export const recargarPerfil = () => peticion<DatosProyectos>("/api/proyectos/recargar", { method: "POST" });
