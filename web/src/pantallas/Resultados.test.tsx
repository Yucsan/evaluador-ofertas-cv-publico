import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { INTERVALO_COLA_MS } from "../api";
import type { EstadoCola, EstadoOferta, OfertaResumen } from "../tipos";
import Resultados from "./Resultados";

// Datos ficticios: empresas inventadas.
function oferta(numero: number, empresa: string, color: OfertaResumen["color"], puntuacion: number): OfertaResumen {
  return { identificador: `id${numero}`, numero, empresa, puesto: `Puesto ${numero}`, color, puntuacion, estado: null, motivo: null, huecos_obligatorios: numero === 4 ? 2 : 0 };
}

const OFERTAS = [
  oferta(1, "Alfa Ficticia", "verde", 90),
  oferta(2, "Beta Inventada", "verde", 80),
  oferta(3, "Gamma Falsa", "ambar", 60),
  oferta(4, "Delta Simulada", "rojo", 30),
  oferta(5, "Épsilon Ficticia", "gris", 0),
];

interface Simulacion {
  ofertas: OfertaResumen[];
  cola: EstadoCola;
  llamadas: { ruta: string; metodo: string; cuerpo?: string }[];
  /** Respuesta de POST /api/generar; por defecto, encola las verdes y ámbar. */
  alGenerar?: () => Response;
  /** Se ejecuta en cada GET /api/cola, para simular el avance del trabajador. */
  alConsultarCola?: () => void;
}

function json(cuerpo: unknown, estado = 200) {
  return new Response(JSON.stringify(cuerpo), { status: estado, headers: { "Content-Type": "application/json" } });
}

function simular(sim: Simulacion) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (ruta: string, opciones?: RequestInit) => {
      const metodo = opciones?.method ?? "GET";
      sim.llamadas.push({ ruta, metodo, cuerpo: opciones?.body as string | undefined });
      if (ruta === "/api/sesion") return json({ resultados: "r.json", perfil: "p.yaml", falta: [], avisos: [] });
      if (ruta === "/api/ofertas") return json(sim.ofertas);
      if (ruta === "/api/cola") {
        sim.alConsultarCola?.();
        return json(sim.cola);
      }
      if (ruta === "/api/generar" && metodo === "POST") {
        if (sim.alGenerar) return sim.alGenerar();
        return encolarGenerables(sim);
      }
      return json({ detalle: "Ruta desconocida" }, 404);
    }),
  );
}

function encolarGenerables(sim: Simulacion): Response {
  const ids: string[] = [];
  sim.ofertas = sim.ofertas.map((o) => {
    if ((o.color === "verde" || o.color === "ambar") && o.estado === null) {
      ids.push(o.identificador);
      return { ...o, estado: "en_cola" as EstadoOferta };
    }
    return o;
  });
  sim.cola = {
    generando: null,
    pendientes: ids.map((identificador) => ({ identificador, tipo: "generar", empresa: "", puesto: "" })),
  };
  return json({ resumen: {}, encoladas: ids, retomadas: [], omitidas: [] });
}

let sim: Simulacion;

beforeEach(() => {
  sim = { ofertas: OFERTAS.map((o) => ({ ...o })), cola: { generando: null, pendientes: [] }, llamadas: [] };
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const filas = () => screen.getAllByRole("row").slice(1);

describe("Pantalla de resultados", () => {
  test("cp136_muestra_las_5_y_solo_3_se_pueden_generar", async () => {
    simular(sim);
    render(<Resultados />);
    await waitFor(() => expect(filas()).toHaveLength(5));
    // Orden por puntuación descendente y color con su texto.
    expect(within(filas()[0]).getByText("Alfa Ficticia")).toBeTruthy();
    expect(within(filas()[2]).getByText("Ámbar")).toBeTruthy();
    expect(within(filas()[3]).getByText("Rojo")).toBeTruthy();
    expect(within(filas()[4]).getByText("Gris")).toBeTruthy();
    // Columna de huecos obligatorios (RF-67): la roja tiene 2, las demás 0.
    expect(within(filas()[3]).getAllByRole("cell")[6].textContent).toBe("2");
    expect(within(filas()[0]).getAllByRole("cell")[6].textContent).toBe("0");
    // Solo verdes y ámbar tienen casilla para marcar.
    expect(screen.getAllByRole("checkbox")).toHaveLength(3);
    expect(screen.queryByLabelText("Marcar oferta 4")).toBeNull();
    expect(screen.queryByLabelText("Marcar oferta 5")).toBeNull();
  });

  test("oferta_sin_puesto_tiene_enlace_con_texto_de_reserva", async () => {
    sim.ofertas = sim.ofertas.map((o) => (o.numero === 2 ? { ...o, puesto: "" } : o));
    simular(sim);
    render(<Resultados />);
    await waitFor(() => expect(filas()).toHaveLength(5));
    const enlace = within(filas()[1]).getByRole("link", { name: "(sin título) · oferta 2" });
    expect(enlace.getAttribute("href")).toBe("#/oferta/id2");
  });

  test("cp137_filtro_ambar_deja_solo_la_ambar", async () => {
    simular(sim);
    render(<Resultados />);
    await waitFor(() => expect(filas()).toHaveLength(5));
    fireEvent.change(screen.getByLabelText("Color"), { target: { value: "ambar" } });
    expect(filas()).toHaveLength(1);
    expect(within(filas()[0]).getByText("Gamma Falsa")).toBeTruthy();
  });

  test("cp137_filtro_por_estado", async () => {
    sim.ofertas[0] = { ...sim.ofertas[0], estado: "en_revision" };
    simular(sim);
    render(<Resultados />);
    await waitFor(() => expect(filas()).toHaveLength(5));
    fireEvent.change(screen.getByLabelText("Estado"), { target: { value: "en_revision" } });
    expect(filas()).toHaveLength(1);
    fireEvent.change(screen.getByLabelText("Estado"), { target: { value: "sin_generar" } });
    expect(filas()).toHaveLength(4);
  });

  test("cp138_generar_pone_3_en_cola_y_el_indicador_avanza", async () => {
    let consultas = 0;
    sim.alConsultarCola = () => {
      // A partir de la segunda consulta tras generar, el trabajador coge la primera oferta.
      if (sim.cola.pendientes.length > 0 && ++consultas >= 2) {
        const [primera, ...resto] = sim.cola.pendientes;
        sim.cola = { generando: primera.identificador, pendientes: resto };
        sim.ofertas = sim.ofertas.map((o) => (o.identificador === primera.identificador ? { ...o, estado: "generando" } : o));
      }
    };
    simular(sim);
    render(<Resultados intervaloMs={20} />);
    await waitFor(() => expect(filas()).toHaveLength(5));
    expect(screen.getByTestId("indicador-cola").textContent).toContain("vacía");

    fireEvent.click(screen.getByRole("button", { name: "Generar" }));
    await waitFor(() => expect(within(screen.getByRole("table")).getAllByText("En cola").length).toBeGreaterThan(0));
    expect(screen.getByTestId("indicador-cola").textContent).toContain("Faltan 3 en cola");

    await waitFor(() => expect(screen.getByTestId("indicador-cola").textContent).toContain("Generando: Alfa Ficticia"));
    expect(screen.getByTestId("indicador-cola").textContent).toContain("Faltan 2 en cola");
    // La fila pasa a «Generando» en la siguiente consulta (la simulación cambia la cola después de listar).
    await waitFor(() => expect(within(screen.getByRole("table")).getAllByText("Generando").length).toBeGreaterThan(0));
  });

  test("cp138_generar_con_marcadas_envia_solo_esos_numeros", async () => {
    simular(sim);
    render(<Resultados />);
    await waitFor(() => expect(filas()).toHaveLength(5));
    fireEvent.click(screen.getByLabelText("Marcar oferta 2"));
    fireEvent.click(screen.getByRole("button", { name: "Generar marcadas (1)" }));
    await waitFor(() => expect(sim.llamadas.some((l) => l.ruta === "/api/generar")).toBe(true));
    const llamada = sim.llamadas.find((l) => l.ruta === "/api/generar")!;
    expect(JSON.parse(llamada.cuerpo!)).toEqual({ numeros: [2] });
  });

  test("cp164_503_sin_encolar_muestra_el_mensaje_de_ollama_y_la_cola_sigue_vacia", async () => {
    // El servidor comprueba Ollama antes de encolar: con Ollama apagado no se encola nada.
    sim.alGenerar = () => json({ detalle: "Ollama no responde: arráncalo y vuelve a pulsar Generar. Ollama no responde en 127.0.0.1:11434." }, 503);
    simular(sim);
    render(<Resultados />);
    await waitFor(() => expect(filas()).toHaveLength(5));
    fireEvent.click(screen.getByRole("button", { name: "Generar" }));
    const alerta = await screen.findByRole("alert");
    expect(alerta.textContent).toContain("Ollama no responde: arráncalo y vuelve a pulsar Generar");
    expect(alerta.textContent).not.toContain("Encoladas");
    // No se encoló nada: ninguna oferta pasa a «En cola».
    expect(within(screen.getByRole("table")).queryAllByText("En cola")).toHaveLength(0);
  });

  test("cp138_consulta_la_cola_cada_2_s_solo_si_hay_algo", async () => {
    expect(INTERVALO_COLA_MS).toBe(2000);
    simular(sim);
    render(<Resultados intervaloMs={20} />);
    await waitFor(() => expect(filas()).toHaveLength(5));
    const antes = sim.llamadas.filter((l) => l.ruta === "/api/cola").length;
    await new Promise((r) => setTimeout(r, 120));
    expect(sim.llamadas.filter((l) => l.ruta === "/api/cola").length).toBe(antes);
    // Con trabajo pendiente, sí se sigue consultando.
    sim.cola = { generando: "id1", pendientes: [] };
    fireEvent.click(screen.getByRole("button", { name: "Generar" }));
    await waitFor(() => expect(sim.llamadas.filter((l) => l.ruta === "/api/cola").length).toBeGreaterThan(antes + 2));
  });

  test("cp136_muestra_avisos_y_lo_que_falta_de_la_sesion", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json({ resultados: null, perfil: "p.yaml", falta: ["resultados"], avisos: ["Ollama no responde: no se podrá generar."] })),
    );
    render(<Resultados />);
    expect(await screen.findByText("Falta elegir: resultados.")).toBeTruthy();
    expect(screen.getByText("Ollama no responde: no se podrá generar.")).toBeTruthy();
  });

  test("rf88_los_avisos_del_perfil_salen_en_un_bloque_plegable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (ruta: string) => {
        if (ruta === "/api/sesion")
          return json({
            resultados: "r.json",
            perfil: "p.yaml",
            falta: [],
            avisos: [],
            avisos_perfil: [{ codigo: "principal_sin_puestos", mensaje: "La etiqueta «ventas» no tiene ningún puesto." }],
          });
        if (ruta === "/api/ofertas") return json([]);
        return json({ generando: null, pendientes: [] });
      }),
    );
    render(<Resultados />);
    const texto = await screen.findByText("La etiqueta «ventas» no tiene ningún puesto.");
    const bloque = texto.closest("details") as HTMLDetailsElement;
    expect(bloque).not.toBeNull();
    expect(bloque.open).toBe(false);
    expect(within(bloque).getByText(/avisos del perfil/i)).toBeTruthy();
  });

  test("rf88_sin_avisos_del_perfil_no_hay_bloque", async () => {
    simular({ ofertas: OFERTAS, cola: { generando: null, pendientes: [] }, llamadas: [] });
    render(<Resultados />);
    await screen.findByText("Alfa Ficticia");
    expect(screen.queryByText(/avisos del perfil/i)).toBeNull();
  });

  test("cp187_con_la_tanda_en_marcha_muestra_la_barra_con_el_porcentaje_y_la_oferta", async () => {
    sim.ofertas[1] = { ...sim.ofertas[1], estado: "generando" };
    sim.cola = {
      generando: "id2",
      pendientes: [{ identificador: "id2", tipo: "generar", empresa: "Beta Inventada", puesto: "Puesto 2" }],
      hechas: 1,
      total: 2,
      progreso: { paso: "Redactando el resumen", paso_numero: 3, pasos_total: 5, segundos: 12, porcentaje: 70 },
      en_curso: { identificador: "id2", empresa: "Beta Inventada", puesto: "Puesto 2", paso: "Redactando el resumen", paso_numero: 3, pasos_total: 5, segundos: 12, porcentaje: 40 },
    };
    simular(sim);
    render(<Resultados />);
    const barra = await screen.findByRole("progressbar");
    expect(barra.getAttribute("aria-valuenow")).toBe("70");
    const texto = screen.getByTestId("texto-progreso").textContent ?? "";
    expect(texto).toContain("Beta Inventada · Puesto 2: Redactando el resumen");
    expect(texto).toContain("puede tardar unos minutos");
    expect(texto).toContain("12 s transcurridos");
  });

  test("cp189_con_la_cola_vacia_no_se_muestra_la_barra", async () => {
    sim.cola = { generando: null, pendientes: [], hechas: 0, total: 0, progreso: null, en_curso: null };
    simular(sim);
    render(<Resultados />);
    await waitFor(() => expect(filas()).toHaveLength(5));
    expect(screen.queryByRole("progressbar")).toBeNull();
  });

  test("cp188_la_barra_se_actualiza_en_cada_consulta_y_no_retrocede", async () => {
    const porcentajes = [10, 30, 30, 50];
    let consulta = 0;
    sim.alConsultarCola = () => {
      const p = porcentajes[Math.min(consulta, porcentajes.length - 1)];
      consulta += 1;
      sim.cola = {
        generando: "id1",
        pendientes: [{ identificador: "id1", tipo: "generar", empresa: "Alfa Ficticia", puesto: "Puesto 1" }],
        hechas: 0,
        total: 1,
        progreso: { paso: "Redactando la carta (redacción 2 de 3)", paso_numero: 1, pasos_total: 5, segundos: consulta, porcentaje: p },
        en_curso: null,
      };
    };
    simular(sim);
    render(<Resultados intervaloMs={20} />);
    const vistos: number[] = [];
    await waitFor(() => {
      vistos.push(Number(screen.getByRole("progressbar").getAttribute("aria-valuenow")));
      expect(vistos[vistos.length - 1]).toBe(50);
    });
    expect(vistos).toEqual([...vistos].sort((a, b) => a - b));
    expect(screen.getByTestId("texto-progreso").textContent).toContain("redacción 2 de 3");
  });
});
