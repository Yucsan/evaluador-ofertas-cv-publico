// Sustituye a FastAPI: responde a las peticiones /api con lo grabado por backend/scripts/grabar_demo.py.
// El estado vive en memoria: al recargar la página se vuelve al principio.
import type { EstadoCola, EstadoOferta, OfertaResumen, Progreso, VistaOferta } from "../src/tipos";
import datos from "./datos.json";

type Vistas = Record<string, VistaOferta>;
const vistas = datos.vistas as unknown as { sin_generar: Vistas; en_revision: Vistas; aprobada: Vistas };
const base = datos.ofertas as unknown as OfertaResumen[];

/** Duración simulada de la redacción de cada oferta. */
const MS_POR_OFERTA = 4000;
const PASOS = ["Redactando la carta", "Comprobando la carta", "Redactando el resumen", "Comprobando el resumen", "Montando el CV"];
export const SOLO_LOCAL =
  "Esto no está disponible en la demo: usa respuestas grabadas. Para evaluar una oferta tuya, pulsa «Pruébalo con tu oferta» arriba.";

const estados = new Map<string, EstadoOferta>();
/** Ofertas que se están «generando», en orden, y cuándo empezó la primera. */
let cola: string[] = [];
let inicio = 0;
let tanda = 0;

class ErrorDemo extends Error {
  constructor(
    readonly codigo: number,
    mensaje: string,
  ) {
    super(mensaje);
  }
}

function avanzar() {
  while (cola.length > 0 && Date.now() - inicio >= MS_POR_OFERTA) {
    estados.set(cola.shift()!, "en_revision");
    inicio += MS_POR_OFERTA;
  }
  if (cola.length > 0) estados.set(cola[0], "generando");
}

const fila = (id: string) => base.find((o) => o.identificador === id)!;
const listar = () => base.map((o) => ({ ...o, estado: estados.get(o.identificador) ?? null }));

function ver(id: string): VistaOferta {
  if (!vistas.sin_generar[id]) throw new ErrorDemo(404, `No existe la oferta «${id}».`);
  const estado = estados.get(id);
  if (estado === "aprobada") return vistas.aprobada[id];
  if (estado === "en_revision" || estado === "descartada") return { ...vistas.en_revision[id], estado };
  return { ...vistas.sin_generar[id], estado: estado ?? null };
}

function estadoCola(): EstadoCola {
  if (cola.length === 0) return { generando: null, pendientes: [], hechas: 0, total: 0, progreso: null, en_curso: null };
  const hecho = Math.min((Date.now() - inicio) / MS_POR_OFERTA, 0.99);
  const paso = Math.floor(hecho * PASOS.length);
  const propio: Progreso = {
    paso: PASOS[paso],
    paso_numero: paso + 1,
    pasos_total: PASOS.length,
    segundos: Math.round((Date.now() - inicio) / 100) / 10,
    porcentaje: Math.floor(hecho * 100),
  };
  const hechas = tanda - cola.length;
  const de = (id: string) => ({ identificador: id, empresa: fila(id).empresa, puesto: fila(id).puesto });
  return {
    generando: cola[0],
    pendientes: cola.slice(1).map((id) => ({ ...de(id), tipo: "generar" as const })),
    hechas,
    total: tanda,
    progreso: { ...propio, porcentaje: Math.floor(((hechas + hecho) * 100) / tanda) },
    en_curso: { ...propio, ...de(cola[0]) },
  };
}

function generar(numeros?: number[]) {
  const nuevas = base
    .filter((o) => vistas.en_revision[o.identificador] && !estados.has(o.identificador))
    .filter((o) => !numeros || numeros.includes(o.numero))
    .map((o) => o.identificador);
  if (cola.length === 0) {
    inicio = Date.now();
    tanda = 0;
  }
  cola.push(...nuevas);
  tanda += nuevas.length;
  nuevas.forEach((id) => estados.set(id, "en_cola"));
  avanzar();
  return { resumen: {}, encoladas: nuevas, retomadas: [], omitidas: [] };
}

function decidir(id: string, accion: string): VistaOferta {
  if (accion === "aprobar" && vistas.aprobada[id]) estados.set(id, "aprobada");
  else if (accion === "descartar") estados.set(id, "descartada");
  else if (accion === "reabrir") estados.set(id, "en_revision");
  else throw new ErrorDemo(409, SOLO_LOCAL);
  return ver(id);
}

const exportados = () =>
  base
    .filter((o) => estados.get(o.identificador) === "aprobada")
    .map((o) => {
      const vista = vistas.aprobada[o.identificador];
      return {
        identificador: o.identificador,
        numero: o.numero,
        empresa: o.empresa,
        puesto: o.puesto,
        fecha_aprobacion: vista.fecha_aprobacion,
        archivos: vista.exportados,
        avisos: vista.avisos_exportacion,
      };
    });

/** Lo que contestaría el servidor a `metodo ruta`. */
export function responder(metodo: string, ruta: string, cuerpo?: Record<string, unknown>): unknown {
  avanzar();
  const [, seccion, id, accion] = ruta.split("/").slice(1).map(decodeURIComponent);
  const clave = `${metodo} ${seccion}${id ? "/*" : ""}${accion ? `/${accion}` : ""}`;
  switch (clave) {
    case "GET sesion":
      return datos.sesion;
    case "GET ofertas":
      return listar();
    case "GET ofertas/*":
      return ver(id);
    case "GET ofertas/*/exportacion":
      return null;
    case "POST ofertas/*/decision":
      return decidir(id, String(cuerpo?.accion));
    case "GET cola":
      return estadoCola();
    case "POST generar":
      if (cuerpo?.rehacer) throw new ErrorDemo(409, SOLO_LOCAL);
      return generar(cuerpo?.numeros as number[] | undefined);
    case "GET exportados":
      return exportados();
    case "DELETE exportados/*":
      estados.set(id, "en_revision");
      return exportados();
    case "GET proyectos":
      return datos.proyectos;
    default:
      throw new ErrorDemo(409, SOLO_LOCAL);
  }
}

const json = (cuerpo: unknown, status = 200) =>
  new Response(JSON.stringify(cuerpo), { status, headers: { "Content-Type": "application/json" } });

export function instalarServidorDemo() {
  const original = window.fetch.bind(window);
  window.fetch = async (entrada, opciones) => {
    if (typeof entrada !== "string" || !entrada.startsWith("/api/")) return original(entrada, opciones);
    try {
      const cuerpo = typeof opciones?.body === "string" ? JSON.parse(opciones.body) : undefined;
      return json(responder(opciones?.method ?? "GET", entrada, cuerpo));
    } catch (e) {
      if (e instanceof ErrorDemo) return json({ detalle: e.message }, e.codigo);
      throw e;
    }
  };
  // Los documentos son archivos estáticos junto a la página.
  document.addEventListener(
    "click",
    (e) => {
      const enlace = (e.target as Element).closest?.('a[href^="/api/archivos/"]');
      if (enlace) enlace.setAttribute("href", enlace.getAttribute("href")!.replace("/api/", ""));
    },
    true,
  );
}
