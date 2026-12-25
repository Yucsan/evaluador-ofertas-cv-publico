import { afterEach, describe, expect, test, vi } from "vitest";
import type { OfertaResumen, VistaOferta } from "../src/tipos";
import { responder } from "./servidor";

afterEach(() => vi.useRealTimers());

describe("servidor de la demo", () => {
  test("genera_las_ofertas_grabadas_y_permite_aprobar_una", () => {
    vi.useFakeTimers();
    const lista = () => responder("GET", "/api/ofertas") as OfertaResumen[];
    expect(lista().every((o) => o.estado === null)).toBe(true);

    const { encoladas } = responder("POST", "/api/generar", {}) as { encoladas: string[] };
    expect(encoladas.length).toBeGreaterThan(0);
    vi.advanceTimersByTime(60_000);
    expect(lista().filter((o) => o.estado === "en_revision")).toHaveLength(encoladas.length);

    const id = encoladas[0];
    const vista = responder("POST", `/api/ofertas/${id}/decision`, { accion: "aprobar" }) as VistaOferta;
    expect(vista.estado).toBe("aprobada");
    expect(vista.exportados.length).toBeGreaterThan(0);
    expect(responder("GET", "/api/exportados")).toHaveLength(1);
  });

  test("lo_que_necesita_el_modelo_se_rechaza_con_un_mensaje", () => {
    expect(() => responder("POST", "/api/evaluar", { texto: "x" })).toThrow(/no está disponible en la demo/);
  });
});
