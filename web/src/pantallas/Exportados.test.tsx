import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import type { Exportado } from "../tipos";
import Exportados from "./Exportados";

// Datos ficticios: empresas inventadas.
const COMPLETA: Exportado = {
  identificador: "ab12",
  numero: 1,
  empresa: "Alfa Ficticia",
  puesto: "Analista de datos",
  fecha_aprobacion: "2026-03-05T10:30:00",
  archivos: ["cv_alfa_ficticia_ab12.docx", "cv_alfa_ficticia_ab12.pdf", "carta_alfa_ficticia_ab12.docx", "carta_alfa_ficticia_ab12.pdf"],
  avisos: [{ codigo: "cv_largo", mensaje: "El CV ocupa 3 páginas; el máximo es 2." }],
};
const SIN_PDF: Exportado = {
  identificador: "cd34",
  numero: 2,
  empresa: "Beta Inventada",
  puesto: "Desarrolladora",
  fecha_aprobacion: "2026-03-06T09:00:00",
  archivos: ["cv_beta_inventada_cd34.docx", "carta_beta_inventada_cd34.docx"],
  avisos: [
    { codigo: "sin_pdf", mensaje: "No se generó el PDF (no se encuentra LibreOffice); se guardó solo el .docx." },
    { codigo: "sin_pdf", mensaje: "No se generó el PDF (no se encuentra LibreOffice); se guardó solo el .docx." },
  ],
};

function simular(lista: Exportado[] | Response) {
  const fetchFalso = vi.fn(async (ruta: string) => {
    if (ruta !== "/api/exportados") return new Response("{}", { status: 404 });
    if (lista instanceof Response) return lista;
    return new Response(JSON.stringify(lista), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetchFalso);
  return fetchFalso;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Exportados", () => {
  test("lista las aprobadas con los cuatro enlaces de descarga y la fecha", async () => {
    simular([COMPLETA]);
    render(<Exportados />);
    const fila = (await screen.findByText("Alfa Ficticia")).closest("li") as HTMLElement;
    expect(within(fila).getByText(/Analista de datos/)).toBeTruthy();
    expect(within(fila).getByText(/05\/03\/2026/)).toBeTruthy();
    const enlaces = within(fila).getAllByRole("link");
    expect(enlaces.map((a) => a.getAttribute("href"))).toEqual([
      "/api/archivos/carta_alfa_ficticia_ab12.docx",
      "/api/archivos/carta_alfa_ficticia_ab12.pdf",
      "/api/archivos/cv_alfa_ficticia_ab12.docx",
      "/api/archivos/cv_alfa_ficticia_ab12.pdf",
    ]);
    expect(within(fila).getByRole("link", { name: /Carta.*\.docx/ })).toBeTruthy();
    expect(within(fila).getByRole("link", { name: /CV.*PDF/ })).toBeTruthy();
    expect(within(fila).getByText(/El CV ocupa 3 páginas/)).toBeTruthy();
  });

  test("los archivos que faltan no llevan enlace y los avisos iguales no se repiten", async () => {
    simular([SIN_PDF]);
    render(<Exportados />);
    const fila = (await screen.findByText("Beta Inventada")).closest("li") as HTMLElement;
    expect(within(fila).getAllByRole("link")).toHaveLength(2);
    expect(within(fila).queryByRole("link", { name: /PDF/ })).toBeNull();
    expect(within(fila).getAllByText(/PDF.*no disponible/i)).toHaveLength(2);
    expect(within(fila).getAllByText(/No se generó el PDF/)).toHaveLength(1);
  });

  test("codifica los nombres con encodeURIComponent", async () => {
    simular([{ ...COMPLETA, archivos: ["carta_a b#1.docx"] }]);
    render(<Exportados />);
    const enlace = await screen.findByRole("link", { name: /Carta.*\.docx/ });
    expect(enlace.getAttribute("href")).toBe("/api/archivos/carta_a%20b%231.docx");
  });

  test("sin aprobadas, mensaje claro", async () => {
    simular([]);
    render(<Exportados />);
    expect(await screen.findByText(/Todavía no hay ofertas aprobadas/)).toBeTruthy();
    expect(screen.queryAllByRole("link")).toHaveLength(0);
  });

  test("error del servidor: muestra el detalle", async () => {
    simular(new Response(JSON.stringify({ detalle: "Falta elegir el JSON de resultados." }), { status: 409 }));
    render(<Exportados />);
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Falta elegir el JSON"));
  });
});

describe("Eliminar exportados", () => {
  test("cp279_pide_confirmacion_y_cancelar_no_borra", async () => {
    const fetchFalso = simular([COMPLETA]);
    render(<Exportados />);
    fireEvent.click(await screen.findByRole("button", { name: "Eliminar" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(screen.getByRole("button", { name: "Eliminar" })).toBeTruthy();
    expect(fetchFalso).toHaveBeenCalledTimes(1);
  });

  test("cp276_confirmar_borra_y_quita_la_tarjeta", async () => {
    const fetchFalso = vi.fn(async (_ruta: string, opciones?: RequestInit) => {
      const lista = opciones?.method === "DELETE" ? [] : [COMPLETA];
      return new Response(JSON.stringify(lista), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchFalso);
    render(<Exportados />);
    fireEvent.click(await screen.findByRole("button", { name: "Eliminar" }));
    fireEvent.click(screen.getByRole("button", { name: "Sí, eliminar" }));
    expect(await screen.findByText(/Todavía no hay ofertas aprobadas/)).toBeTruthy();
    expect(fetchFalso).toHaveBeenCalledWith("/api/exportados/ab12", { method: "DELETE" });
  });
});
