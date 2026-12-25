import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";
import type { Progreso } from "../tipos";
import BarraProgreso, { formatearSegundos } from "./BarraProgreso";

afterEach(cleanup);

const progreso: Progreso = { paso: "Redactando la carta (redacción 2 de 3)", paso_numero: 1, pasos_total: 5, segundos: 75, porcentaje: 40 };

describe("Barra de progreso (RF-82)", () => {
  test("cp193_tiene_role_progressbar_con_aria_valuenow_y_el_texto_del_paso", () => {
    render(<BarraProgreso progreso={progreso} etiqueta="Progreso de la generación" quien="Alfa Ficticia · Desarrollador" puedeTardar />);
    const barra = screen.getByRole("progressbar", { name: "Progreso de la generación" });
    expect(barra.getAttribute("aria-valuenow")).toBe("40");
    expect(barra.getAttribute("aria-valuemin")).toBe("0");
    expect(barra.getAttribute("aria-valuemax")).toBe("100");
    expect(barra.getAttribute("aria-valuetext")).toContain("Redactando la carta");
    const texto = screen.getByTestId("texto-progreso").textContent ?? "";
    expect(texto).toContain("40 %");
    expect(texto).toContain("Alfa Ficticia · Desarrollador: Redactando la carta (redacción 2 de 3)");
    expect(texto).toContain("puede tardar unos minutos");
    expect(texto).toContain("1 min 15 s transcurridos");
  });

  test("cp193_sin_aviso_de_espera_no_dice_que_puede_tardar", () => {
    render(<BarraProgreso progreso={{ ...progreso, porcentaje: 80 }} etiqueta="Progreso" />);
    expect(screen.getByTestId("texto-progreso").textContent).not.toContain("puede tardar");
  });

  test("el_porcentaje_se_limita_a_0_100", () => {
    render(<BarraProgreso progreso={{ ...progreso, porcentaje: 140 }} etiqueta="Progreso" />);
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("100");
  });

  test("formatea_segundos", () => {
    expect(formatearSegundos(4.7)).toBe("4 s");
    expect(formatearSegundos(125)).toBe("2 min 5 s");
  });
});
