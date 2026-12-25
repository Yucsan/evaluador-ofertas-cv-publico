import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App from "../App";
import NuevasOfertas from "./NuevasOfertas";
import Resultados from "./Resultados";

// Datos ficticios.
const json = (cuerpo: unknown, estado = 200) =>
  new Response(JSON.stringify(cuerpo), { status: estado, headers: { "Content-Type": "application/json" } });

const progreso = {
  paso: "Evaluando la oferta 2 de 3", paso_numero: 2, pasos_total: 3, segundos: 5, porcentaje: 33, error: null,
};

interface Simulacion {
  falta: string[];
  evaluaciones: unknown[];
  llamadas: { ruta: string; metodo: string; cuerpo?: string }[];
  alEvaluar?: () => Response;
}

let sim: Simulacion;

function simular() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (ruta: string, opciones?: RequestInit) => {
      const metodo = opciones?.method ?? "GET";
      sim.llamadas.push({ ruta, metodo, cuerpo: opciones?.body as string | undefined });
      if (ruta === "/api/sesion") return json({ resultados: null, perfil: "p.yaml", falta: sim.falta, avisos: [] });
      if (ruta === "/api/cola") {
        const evaluacion = sim.evaluaciones.length > 1 ? sim.evaluaciones.shift() : sim.evaluaciones[0];
        return json({ generando: null, pendientes: [], evaluacion });
      }
      if (ruta === "/api/separar") {
        const oferta = (numero: number) => ({
          numero, empresa: "Desconocida", primera_linea: `Primera ${numero}`,
          caracteres: 100 + numero, avisos: ["Posiblemente cortada"],
        });
        return json({ ofertas: [oferta(1), oferta(2)], descartadas: [], avisos: [] });
      }
      if (ruta === "/api/evaluar") return sim.alEvaluar ? sim.alEvaluar() : json({ ...progreso, estado: "en_marcha" });
      if (ruta === "/api/ofertas") {
        return json([{
          identificador: "id1", numero: 1, empresa: "Desconocida", puesto: "Puesto 1", color: "verde",
          puntuacion: 90, estado: null, motivo: null, huecos_obligatorios: 0,
        }]);
      }
      if (ruta === "/api/ofertas/id1/empresa") return json({});
      return json({ detalle: "Ruta desconocida" }, 404);
    }),
  );
}

const escribir = () => fireEvent.change(screen.getByLabelText(/Ofertas/), { target: { value: "uno\n-----\ndos" } });

beforeEach(() => {
  sim = { falta: ["resultados"], evaluaciones: [null], llamadas: [] };
  window.location.hash = "";
  simular();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Nuevas ofertas (RF-99)", () => {
  test("cp245_separar_muestra_cuantas_hay_y_su_primera_linea", async () => {
    render(<NuevasOfertas />);
    escribir();
    fireEvent.click(screen.getByRole("button", { name: "Separar" }));
    expect(await screen.findByText("2 ofertas")).toBeTruthy();
    expect(screen.getByText("Primera 2")).toBeTruthy();
    expect(screen.getByText(/102 caracteres/)).toBeTruthy();
    expect(screen.getAllByText("Posiblemente cortada")).toHaveLength(2);
  });

  test("cp246_evaluar_muestra_el_progreso_y_abre_resultados_al_terminar", async () => {
    const terminada = { ...progreso, estado: "terminada", porcentaje: 100 };
    sim.evaluaciones = [null, { ...progreso, estado: "en_marcha" }, terminada];
    render(<NuevasOfertas intervaloMs={5} />);
    escribir();
    fireEvent.click(screen.getByRole("button", { name: "Evaluar" }));
    expect(await screen.findByRole("progressbar")).toBeTruthy();
    await waitFor(() => expect(window.location.hash).toBe("#/"));
    expect(sim.llamadas.find((l) => l.ruta === "/api/evaluar")?.cuerpo).toContain("-----");
  });

  test("cp247_si_no_se_puede_evaluar_se_explica", async () => {
    sim.alEvaluar = () => json({ detalle: "Ollama no responde." }, 503);
    render(<NuevasOfertas />);
    escribir();
    fireEvent.click(screen.getByRole("button", { name: "Evaluar" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Ollama no responde.");
    expect(screen.queryByRole("progressbar")).toBeNull();
  });

  test("cp248_corregir_el_nombre_de_la_empresa", async () => {
    sim.falta = [];
    render(<Resultados />);
    fireEvent.click(await screen.findByRole("button", { name: "Cambiar la empresa de la oferta 1" }));
    fireEvent.change(screen.getByLabelText("Empresa de la oferta 1"), { target: { value: "Nubia Ficticia" } });
    fireEvent.click(screen.getByRole("button", { name: "Guardar nombre" }));
    await waitFor(() => expect(sim.llamadas.some((l) => l.ruta === "/api/ofertas/id1/empresa")).toBe(true));
    expect(sim.llamadas.find((l) => l.metodo === "POST")?.cuerpo).toBe(JSON.stringify({ empresa: "Nubia Ficticia" }));
  });

  test("cp275_sin_evaluacion_la_web_arranca_en_nuevas_ofertas", async () => {
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Nuevas ofertas" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Nuevas ofertas" })).toBeTruthy();
  });

  test("cp275_con_evaluacion_arranca_en_resultados", async () => {
    sim.falta = [];
    render(<App />);
    expect(await screen.findByText("Puesto 1")).toBeTruthy();
    expect(window.location.hash).toBe("");
    expect(screen.getByRole("link", { name: "Nuevas ofertas" })).toBeTruthy();
  });
});
