// CP-146: página cargada sin conexión a internet. Funciona; ninguna petición sale del equipo (RF-66).
import { describe, expect, test } from "vitest";

// Sin `node:fs` (no hay tipos de Node en el proyecto): Vite lee los archivos como texto en la compilación del test.
const HTML = import.meta.glob<string>("../index.html", { query: "?raw", import: "default", eager: true });
const CODIGO = import.meta.glob<string>(["./**/*.{ts,tsx,css}", "!./**/*.test.{ts,tsx}"], { query: "?raw", import: "default", eager: true });
const DIST = import.meta.glob<string>("../dist/**/*.{html,js,css,svg,json}", { query: "?raw", import: "default", eager: true });

const esTest = (ruta: string) => /\.test\.(ts|tsx)$/.test(ruta);

/** URLs absolutas http(s) y de protocolo relativo (`//host`) en un texto. */
const RE_URL = /(?:https?:)?\/\/[A-Za-z0-9][A-Za-z0-9.-]*(?::\d+)?[^\s"'`)<>]*/g;

/** Identificadores de espacio de nombres XML y texto de errores de React: no son peticiones. */
const PERMITIDAS_EN_BUNDLE = [/^http:\/\/www\.w3\.org\//, /^https:\/\/react\.dev\/errors\//];

function urlsExternas(texto: string, permitidas: RegExp[] = []): string[] {
  const sinComentarios = texto.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
  const encontradas: string[] = [];
  for (const m of sinComentarios.matchAll(RE_URL)) {
    const url = m[0];
    // `a//b` o `https://` dentro de una ruta ya cubierta: solo cuenta si empieza un token nuevo.
    const antes = sinComentarios[m.index! - 1] ?? "";
    if (/[A-Za-z0-9_.:/-]/.test(antes) && !url.startsWith("http")) continue;
    if (permitidas.some((p) => p.test(url))) continue;
    encontradas.push(url);
  }
  return encontradas;
}

const PATRONES_PROHIBIDOS: [string, RegExp][] = [
  ["@import", /@import/],
  ["<link> externo", /<link\b[^>]*href\s*=\s*["']?(?:https?:)?\/\//i],
  ["<script src> externo", /<script\b[^>]*src\s*=\s*["']?(?:https?:)?\/\//i],
  ["url() externo", /url\(\s*["']?(?:https?:)?\/\//i],
  ["fuente remota (@font-face con url externa)", /@font-face[^}]*url\(\s*["']?(?:https?:)?\/\//i],
  ["fuentes de Google", /fonts\.(?:googleapis|gstatic)\.com/],
  ["import() dinámico externo", /import\(\s*["'`]https?:/],
  ["WebSocket o EventSource externo", /new\s+(?:WebSocket|EventSource)\(\s*["'`](?:https?|wss?):/],
  ["navigator.sendBeacon", /sendBeacon\s*\(/],
];

function fuentes(): { ruta: string; texto: string; enBundle: boolean }[] {
  const lista: { ruta: string; texto: string; enBundle: boolean }[] = [];
  for (const [ruta, texto] of Object.entries(HTML)) lista.push({ ruta: ruta.slice(3), texto, enBundle: false });
  for (const [ruta, texto] of Object.entries(CODIGO)) {
    if (!esTest(ruta)) lista.push({ ruta: "src/" + ruta.slice(2), texto, enBundle: false });
  }
  // `web/dist` solo existe tras `npm run build`; si está, se escanea igual.
  for (const [ruta, texto] of Object.entries(DIST)) lista.push({ ruta: ruta.slice(3), texto, enBundle: ruta.endsWith(".js") });
  return lista;
}

describe("sin conexión (RF-66)", () => {
  test("cp146_la_busqueda_encuentra_los_archivos_de_la_web", () => {
    const rutas = fuentes().map((f) => f.ruta);
    expect(rutas).toContain("index.html");
    expect(rutas).toContain("src/api.ts");
    expect(rutas).toContain("src/pantallas/Exportados.tsx");
  });

  test("cp146_ninguna_url_absoluta_ni_de_protocolo_relativo", () => {
    const halladas = fuentes().flatMap((f) =>
      urlsExternas(f.texto, f.enBundle ? PERMITIDAS_EN_BUNDLE : []).map((u) => `${f.ruta}: ${u}`),
    );
    expect(halladas).toEqual([]);
  });

  test("cp146_ni_import_ni_link_ni_script_externos_ni_fuentes_remotas", () => {
    const halladas = fuentes().flatMap((f) =>
      PATRONES_PROHIBIDOS.filter(([, re]) => re.test(f.texto)).map(([nombre]) => `${f.ruta}: ${nombre}`),
    );
    expect(halladas).toEqual([]);
  });

  test("cp146_el_detector_sabe_detectar_urls_externas", () => {
    expect(urlsExternas('<script src="https://cdn.ejemplo.invalid/x.js"></script>')).toHaveLength(1);
    expect(urlsExternas('<link href="//fonts.ejemplo.invalid/css">')).toHaveLength(1);
    expect(urlsExternas('fetch("http://127.0.0.1:8000/api")')).toHaveLength(1);
    expect(urlsExternas('fetch("/api/ofertas")')).toHaveLength(0);
    expect(PATRONES_PROHIBIDOS.some(([, re]) => re.test('@import url("x.css");'))).toBe(true);
  });

  test("cp146_todas_las_llamadas_de_api_son_rutas_relativas_api", () => {
    const codigo = CODIGO["./api.ts"];
    const sinComentarios = codigo.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
    // Todo literal pasado a `peticion` o `fetch` empieza por /api/.
    const llamadas = [...sinComentarios.matchAll(/\b(?:peticion(?:<[^>]*>)?|fetch)\(\s*([`"'])([^`"']*)\1/g)];
    expect(llamadas.length).toBeGreaterThanOrEqual(7);
    for (const [, , ruta] of llamadas) expect(ruta).toMatch(/^\/api\/[A-Za-z]/);
    // Y no hay llamadas con otro primer argumento (variables o concatenaciones con un origen).
    const todas = [...sinComentarios.matchAll(/\b(?:peticion(?:<[^>]*>)?|fetch)\(\s*([^\s)]+)/g)].map((m) => m[1]);
    for (const arg of todas) {
      // La definición de `peticion(ruta: string…)` y su `fetch(ruta, …)` reciben la ruta ya validada arriba.
      if (/^ruta[:,]?$/.test(arg)) continue;
      expect(arg).toMatch(/^[`"']\/api\//);
    }
    expect(sinComentarios).not.toMatch(/https?:\/\//);
    expect(sinComentarios).not.toMatch(/XMLHttpRequest|WebSocket|EventSource/);
  });
});
