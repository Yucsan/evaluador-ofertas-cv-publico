import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import type { DatosProyectos } from "../tipos";
import Proyectos from "./Proyectos";

// Datos ficticios.
const DATOS: DatosProyectos = {
  proyectos: [
    {
      id: "proy-huerto",
      nombre: "Huerto ficticio",
      nombre_en: "",
      anio: 2025,
      mes: 3,
      url: "",
      descripcion: "Lecturas de sensores inventados.",
      cv_es: ["Punto uno.", "Punto dos."],
      cv_en: [],
      carta_es: "",
      carta_en: "",
      tecnologias: ["python"],
      destacado: true,
    },
  ],
  tecnologias: [
    { id: "python", nombre: "Python" },
    { id: "sql", nombre: "SQL" },
  ],
};

function simular(respuesta: (metodo: string) => Response | undefined = () => undefined) {
  const fetchFalso = vi.fn(async (_ruta: string, opciones?: RequestInit) => {
    return (
      respuesta(opciones?.method ?? "GET") ??
      new Response(JSON.stringify(DATOS), { status: 200, headers: { "Content-Type": "application/json" } })
    );
  });
  vi.stubGlobal("fetch", fetchFalso);
  return fetchFalso;
}

const escribir = (etiqueta: RegExp, valor: string) =>
  fireEvent.change(screen.getByLabelText(etiqueta), { target: { value: valor } });
const pulsar = (nombre: RegExp) => fireEvent.click(screen.getByRole("button", { name: nombre }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Mis proyectos", () => {
  test("cp269_lista_y_anade_un_proyecto_sin_mostrar_el_id", async () => {
    const fetchFalso = simular();
    render(<Proyectos />);
    const fila = (await screen.findByText("Huerto ficticio")).closest("li") as HTMLElement;
    expect(fila.textContent).toContain("03/2025");
    expect(fila.textContent).toContain("Destacado");
    expect(document.body.textContent).not.toContain("proy-huerto");

    pulsar(/Añadir proyecto/);
    escribir(/^Nombre$/, "Otro proyecto");
    escribir(/^Año$/, "2026");
    escribir(/^Descripción/, "Inventado.");
    escribir(/Puntos del CV \(español/, "Uno.\n\nDos.");
    fireEvent.click(screen.getByLabelText("SQL"));
    pulsar(/^Guardar$/);

    await waitFor(() => expect(fetchFalso).toHaveBeenCalledTimes(2));
    const [ruta, opciones] = fetchFalso.mock.calls[1];
    expect([ruta, opciones?.method]).toEqual(["/api/proyectos", "POST"]);
    expect(JSON.parse(String(opciones?.body))).toMatchObject({
      nombre: "Otro proyecto",
      anio: 2026,
      mes: null,
      cv_es: ["Uno.", "Dos."],
      tecnologias: ["sql"],
      destacado: false,
      tecnologias_nuevas: [],
    });
  });

  test("cp270_edita_y_borra_pidiendo_confirmacion", async () => {
    const fetchFalso = simular();
    render(<Proyectos />);
    await screen.findByText("Huerto ficticio");

    pulsar(/Borrar/);
    expect(fetchFalso).toHaveBeenCalledTimes(1);
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: /Sí, borrar/ }));
    await waitFor(() => expect(fetchFalso).toHaveBeenCalledTimes(2));
    expect(fetchFalso.mock.calls[1][0]).toBe("/api/proyectos/proy-huerto");
    expect(fetchFalso.mock.calls[1][1]?.method).toBe("DELETE");

    pulsar(/Editar/);
    expect((screen.getByLabelText(/Puntos del CV \(español/) as HTMLTextAreaElement).value).toBe("Punto uno.\nPunto dos.");
    pulsar(/^Guardar$/);
    await waitFor(() => expect(fetchFalso).toHaveBeenCalledTimes(3));
    expect(fetchFalso.mock.calls[2][1]?.method).toBe("PUT");
  });

  test("cp271_cp272_muestra_el_error_conserva_el_formulario_y_permite_recargar", async () => {
    const detalle = "El perfil cambió en disco desde que se cargó: recarga antes de guardar.";
    const fetchFalso = simular((metodo) =>
      metodo === "PUT" ? new Response(JSON.stringify({ detalle }), { status: 409 }) : undefined,
    );
    render(<Proyectos />);
    await screen.findByText("Huerto ficticio");
    pulsar(/Editar/);
    escribir(/^Nombre$/, "Cambiado");
    pulsar(/^Guardar$/);
    expect((await screen.findByRole("alert")).textContent).toContain(detalle);
    expect((screen.getByLabelText(/^Nombre$/) as HTMLInputElement).value).toBe("Cambiado");
    pulsar(/Recargar/);
    await waitFor(() => expect(fetchFalso.mock.calls.at(-1)?.[0]).toBe("/api/proyectos/recargar"));
  });

  test("cp274_una_tecnologia_escrita_sin_pulsar_anadir_se_guarda", async () => {
    const fetchFalso = simular();
    render(<Proyectos />);
    await screen.findByText("Huerto ficticio");
    pulsar(/Editar/);
    escribir(/Nombre de la tecnología nueva/, "Rust Ficticio");
    pulsar(/^Guardar$/);
    await waitFor(() => expect(fetchFalso).toHaveBeenCalledTimes(2));
    expect(JSON.parse(String(fetchFalso.mock.calls[1][1]?.body)).tecnologias_nuevas).toEqual([
      { nombre: "Rust Ficticio", nivel: "basico", area: "programacion" },
    ]);
  });

  test("cp274_tecnologia_nueva_con_nivel_y_area", async () => {
    const fetchFalso = simular();
    render(<Proyectos />);
    await screen.findByText("Huerto ficticio");
    pulsar(/Editar/);
    escribir(/Nombre de la tecnología nueva/, "Rust Ficticio");
    escribir(/^Nivel/, "intermedio");
    escribir(/^Área/, "programacion");
    pulsar(/Añadir tecnología/);
    pulsar(/^Guardar$/);
    await waitFor(() => expect(fetchFalso).toHaveBeenCalledTimes(2));
    expect(JSON.parse(String(fetchFalso.mock.calls[1][1]?.body)).tecnologias_nuevas).toEqual([
      { nombre: "Rust Ficticio", nivel: "intermedio", area: "programacion" },
    ]);
  });
});
