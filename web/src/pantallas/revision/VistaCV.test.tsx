import { describe, expect, test } from "vitest";
import type { CVArmado, SeccionCV } from "../../tipos";
import { render, screen } from "@testing-library/react";
import VistaCV, { mapearCV } from "./VistaCV";

const cv: CVArmado = {
  experiencia: ["e1"],
  otras: ["o1"],
  proyectos: ["p1", "p2"],
  tecnologias: ["python", "c", "sql"],
  formacion: [],
  certificaciones: [],
  idiomas: [],
  tareas: { e1: [0] },
  compactos: [],
  avisos: [],
};

const textos: SeccionCV[] = [
  { titulo: "", lineas: ["Ana Ficticia"], clave: null, ids: [] },
  {
    titulo: "Competencias técnicas",
    lineas: ["Programación: Python, C, C++", "Bases de datos: SQL"],
    clave: "tecnologias",
    ids: ["python", "c", "sql"],
    nombres: ["Python", "C, C++", "SQL"],
  },
  {
    titulo: "Proyectos",
    lineas: ["Uno | nov 2026", "Python, SQL", "• Descripción uno.", "Dos | 2025", "• Descripción dos."],
    clave: "proyectos",
    ids: ["p1", "p2"],
  },
  { titulo: "Experiencia", lineas: ["Dev | Alfa | ene 2020 – actualidad", "• Tarea."], clave: "experiencia", ids: ["e1"] },
  { titulo: "Otras experiencias", lineas: ["Reponedora | Beta | jun 2019 – sep 2019"], clave: "otras", ids: ["o1"] },
];

describe("mapearCV (D44)", () => {
  test("cp175_las_competencias_se_mapean_una_linea_por_area_con_sus_tecnologias_por_id", () => {
    const mapa = mapearCV(cv, textos)!;
    const tec = mapa.secciones.find((s) => s.clave === "tecnologias")!;
    expect(tec.grupos.map((g) => [g.area, g.tecnologias])).toEqual([
      ["Programación", [{ id: "python", nombre: "Python" }, { id: "c", nombre: "C, C++" }]],
      ["Bases de datos", [{ id: "sql", nombre: "SQL" }]],
    ]);
  });

  test("cp175_sin_nombres_o_con_otro_numero_de_ids_la_vista_es_de_solo_lectura", () => {
    const mal = textos.map((s) => (s.clave === "tecnologias" ? { ...s, nombres: ["Python"] } : s));
    expect(mapearCV(cv, mal)).toBeNull();
  });

  test("cp181_la_linea_de_tecnologias_del_proyecto_no_cuenta_como_otro_elemento", () => {
    const mapa = mapearCV(cv, textos)!;
    const proy = mapa.secciones.find((s) => s.clave === "proyectos")!;
    expect(proy.grupos.map((g) => [g.id, g.detalle, g.puntos.length])).toEqual([
      ["p1", "Python, SQL", 1],
      ["p2", undefined, 1],
    ]);
  });

  test("cp172_otras_experiencias_es_una_seccion_con_un_elemento_por_linea", () => {
    const mapa = mapearCV(cv, textos)!;
    const otras = mapa.secciones.find((s) => s.clave === "otras")!;
    expect(otras.grupos.map((g) => g.id)).toEqual(["o1"]);
    expect(otras.grupos[0].puntos).toEqual([]);
  });
});

describe("VistaCV competencias (D44)", () => {
  const props = { textos, cv, alQuitar: () => {}, alQuitarTarea: () => {}, elementosPerfil: {}, alAnadir: () => {} };

  test("cp175_la_vista_previa_muestra_una_linea_por_area", () => {
    render(<VistaCV {...props} borrador={null} />);
    expect(screen.getByText("Programación: Python, C, C++")).toBeTruthy();
    expect(screen.getByText("Bases de datos: SQL")).toBeTruthy();
    expect(screen.queryByText("Programación: Python")).toBeNull();
  });

  test("cp175_en_edicion_cada_tecnologia_tiene_su_boton_quitar_y_la_linea_refleja_el_borrador", () => {
    render(<VistaCV {...props} borrador={{ ...cv, tecnologias: ["python", "sql"] }} />);
    expect(screen.getByText("Programación: Python")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Quitar Python" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Quitar C, C++" })).toBeNull();
    expect(screen.getByRole("button", { name: "Quitar SQL" })).toBeTruthy();
  });
});
