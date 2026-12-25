import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App from "../App";
import type { EstadoDocumento, EstadoOferta, PeticionDecision, SeccionCV, VistaOferta } from "../tipos";
import Revision from "./Revision";

// Datos ficticios: empresa y persona inventadas.
const TEXTO_OFERTA = "Alfa Ficticia busca experiencia con Python y Kubernetes. Se valora inglés.";

function requisito(cita: string, estado: "cumple" | "parcial" | "hueco") {
  return {
    requisito: { cita, tipo: "obligatorio" as const, categoria: "tecnologia" },
    estado,
    ids: estado === "hueco" ? [] : ["python"],
    justificacion: "",
    candidatos: [],
    avisos: [],
  };
}

const OFERTA = {
  identificador: "of1",
  numero: 1,
  empresa: "Alfa Ficticia",
  url: null,
  puesto: "Desarrolladora de backend",
  texto: TEXTO_OFERTA,
  color: "verde" as const,
  puntuacion: 85,
  requisitos: [requisito("Python", "cumple"), requisito("Kubernetes", "hueco"), requisito("inglés", "parcial")],
  avisos: [],
};

function vistaBase(estadoCarta: EstadoDocumento = "lista", estado: EstadoOferta = "en_revision"): VistaOferta {
  const contenido = {
    saludo: "Estimado equipo de Alfa Ficticia:",
    parrafos: [
      [
        { texto: "Trabajo con Python a diario.", ids: ["python"] },
        { texto: "Me encantan los retos.", ids: [] },
      ],
      [{ texto: "Despliego con Docker.", ids: ["docker"] }],
      [{ texto: "Quedo a su disposición.", ids: [] }],
    ],
    despedida: "Un saludo,",
  };
  const fallida = estadoCarta === "fallida";
  return {
    identificador: "of1",
    estado,
    motivo: null,
    nota: null,
    oferta: OFERTA,
    carta: {
      tipo: "carta",
      estado: estadoCarta,
      motivo: fallida ? "El redactor no produjo una carta válida tras 3 intentos." : null,
      idioma: "es",
      versiones: fallida
        ? [{ numero: 1, origen: "redactor", fecha: "2026-01-01T10:00:00", comentario: null, contenido: null, errores: [], avisos: [], quitadas: [] }]
        : [
            {
              numero: 1,
              origen: "redactor",
              fecha: "2026-01-01T10:00:00",
              comentario: null,
              contenido,
              errores: [],
              avisos: [{ codigo: "exagera", mensaje: "Frase 2: puede exagerar la evidencia: sin datos" }],
              quitadas: [{ texto: "Soy la mejor del mundo.", motivo: "afirmación sin respaldo" }],
            },
          ],
      texto: fallida ? null : "Estimado equipo de Alfa Ficticia:\n\nTrabajo con Python a diario. Me encantan los retos.\n\nUn saludo,",
    },
    resumen: {
      tipo: "resumen",
      estado: "lista",
      motivo: null,
      idioma: "es",
      versiones: [
        {
          numero: 1,
          origen: "redactor",
          fecha: "2026-01-01T10:01:00",
          comentario: null,
          contenido: { frases: [{ texto: "Desarrolladora de servicios con Python.", ids: ["python"] }] },
          errores: [],
          avisos: [],
          quitadas: [],
        },
      ],
      texto: "Desarrolladora de servicios con Python.",
    },
    cv: {
      experiencia: ["exp1"],
      proyectos: [],
      tecnologias: ["python", "docker"],
      formacion: [],
      certificaciones: [],
      idiomas: [],
      otras: [],
      tareas: { exp1: [0] },
      compactos: [],
      avisos: [],
    },
    textos_cv: [
      { titulo: "", lineas: ["Ana Ficticia", "Ciudad Inventada"], clave: null, ids: [] },
      { titulo: "Resumen", lineas: ["Desarrolladora de servicios con Python."], clave: null, ids: [] },
      {
        titulo: "Experiencia",
        lineas: ["Desarrolladora | Alfa Ficticia | 2020 – Actual", "• Mantuve servicios internos."],
        clave: "experiencia",
        ids: ["exp1"],
      },
      {
        titulo: "Competencias técnicas",
        lineas: ["Programación: Python", "Despliegue y herramientas: Docker"],
        clave: "tecnologias",
        ids: ["python", "docker"],
        nombres: ["Python", "Docker"],
      },
    ],
    exportados: [],
    avisos_exportacion: [],
    fecha_aprobacion: null,
    evidencia: {
      python: { nombre: "Python", evidencia: "Tres años desarrollando servicios con Python." },
      docker: { nombre: "Docker", evidencia: "Contenedores en producción en el proyecto Beta." },
    },
    elementos_perfil: {
      tecnologias: [
        { id: "python", etiqueta: "Python" },
        { id: "docker", etiqueta: "Docker" },
        { id: "go", etiqueta: "Go" },
      ],
      experiencia: [{ id: "exp1", etiqueta: "Desarrolladora | Alfa Ficticia" }],
    },
    historial_cv: [],
    avisos: { oferta: [], carta: [{ codigo: "exagera", mensaje: "Frase 2: puede exagerar la evidencia: sin datos" }], resumen: [], cv: [] },
  };
}

interface Simulacion {
  vista: VistaOferta;
  decisiones: PeticionDecision[];
  consultas: number;
  /** Respuesta a una decisión; por defecto, la vista actual sin cambios. */
  alDecidir?: (d: PeticionDecision) => Response;
}

const json = (cuerpo: unknown, estado = 200) =>
  new Response(JSON.stringify(cuerpo), { status: estado, headers: { "Content-Type": "application/json" } });

function simular(sim: Simulacion) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (ruta: string, opciones?: RequestInit) => {
      if (ruta === "/api/ofertas/of1" && (opciones?.method ?? "GET") === "GET") {
        sim.consultas += 1;
        return json(sim.vista);
      }
      if (ruta === "/api/ofertas/of1/decision" && opciones?.method === "POST") {
        const decision = JSON.parse(opciones.body as string) as PeticionDecision;
        sim.decisiones.push(decision);
        return sim.alDecidir ? sim.alDecidir(decision) : json(sim.vista);
      }
      return json({ detalle: "Ruta desconocida" }, 404);
    }),
  );
}

let sim: Simulacion;
beforeEach(() => {
  sim = { vista: vistaBase(), decisiones: [], consultas: 0 };
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const boton = (nombre: string | RegExp) => screen.getByRole("button", { name: nombre }) as HTMLButtonElement;

async function abrir(intervaloMs?: number) {
  simular(sim);
  render(<Revision identificador="of1" intervaloMs={intervaloMs} />);
  await screen.findByText("Trabajo con Python a diario.");
}

describe("Pantalla de revisión", () => {
  test("cp139_pulsar_una_frase_muestra_el_dato_del_perfil_con_su_evidencia", async () => {
    await abrir();
    fireEvent.click(screen.getByRole("button", { name: "Trabajo con Python a diario." }));
    const panel = screen.getByRole("region", { name: /evidencia de la frase/i });
    expect(within(panel).getByText("Python")).toBeTruthy();
    expect(within(panel).getByText("Tres años desarrollando servicios con Python.")).toBeTruthy();
    // Otra frase sin ids: lo dice, no inventa respaldo.
    fireEvent.click(screen.getByRole("button", { name: "Me encantan los retos." }));
    expect(within(screen.getByRole("region", { name: /evidencia de la frase/i })).getByText(/no cita ningún dato/i)).toBeTruthy();
  });

  test("cp140_requisito_hueco_resaltado_en_rojo_con_su_texto", async () => {
    await abrir();
    const marca = screen.getByText("Kubernetes").closest("mark") as HTMLElement;
    expect(marca.className).toContain("req-hueco");
    expect(marca.getAttribute("data-estado")).toBe("hueco");
    expect(marca.textContent).toContain("Rojo");
    expect((screen.getByText("Python", { selector: "mark" }).closest("mark") as HTMLElement).className).toContain("req-cumple");
    expect((screen.getByText("inglés", { selector: "mark" }).closest("mark") as HTMLElement).className).toContain("req-parcial");
  });

  test("cp141_aprobar_con_requiere_revision_pide_confirmar_y_cancelar_no_aprueba", async () => {
    sim.vista = vistaBase("requiere_revision");
    sim.alDecidir = () => json({ ...sim.vista, estado: "aprobada" });
    await abrir();
    fireEvent.click(boton("Aprobar"));
    const dialogo = screen.getByRole("alertdialog");
    expect(within(dialogo).getByText(/puede exagerar/i)).toBeTruthy(); // avisos pendientes
    fireEvent.click(within(dialogo).getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(sim.decisiones).toHaveLength(0);

    fireEvent.click(boton("Aprobar"));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirmar" }));
    await waitFor(() => expect(sim.decisiones).toEqual([{ accion: "aprobar", confirmar: true }]));
  });

  test("cp141_aprobar_con_carta_lista_no_pide_confirmacion", async () => {
    await abrir();
    fireEvent.click(boton("Aprobar"));
    await waitFor(() => expect(sim.decisiones).toEqual([{ accion: "aprobar", confirmar: false }]));
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  test("cp162_aprobar_tras_editar_con_avisos_muestra_el_dialogo_de_avisos", async () => {
    // Carta «lista» (el usuario la editó), pero la versión vigente tiene avisos: el servidor pide confirmar.
    sim.vista = { ...vistaBase("lista"), requiere_confirmar: true };
    await abrir();
    fireEvent.click(boton("Aprobar"));
    const dialogo = screen.getByRole("alertdialog");
    expect(within(dialogo).getByText(/puede exagerar/i)).toBeTruthy();
    expect(sim.decisiones).toHaveLength(0);
    fireEvent.click(within(dialogo).getByRole("button", { name: "Confirmar" }));
    await waitFor(() => expect(sim.decisiones).toEqual([{ accion: "aprobar", confirmar: true }]));
  });

  test("cp142_carta_fallida_desactiva_aprobar_y_muestra_el_motivo", async () => {
    sim.vista = vistaBase("fallida");
    simular(sim);
    render(<Revision identificador="of1" />);
    await screen.findByText(/Aprobar no está disponible/i);
    expect(boton("Aprobar").disabled).toBe(true);
    expect(screen.getByText(/El redactor no produjo una carta válida/)).toBeTruthy();
    fireEvent.click(boton("Aprobar"));
    expect(sim.decisiones).toHaveLength(0);
  });

  test("cp144_quitar_una_tecnologia_del_cv_y_guardar_la_quita_y_queda_en_el_historial", async () => {
    sim.alDecidir = (d) => {
      expect(d.cv?.tecnologias).toEqual(["python"]);
      sim.vista = {
        ...sim.vista,
        cv: { ...sim.vista.cv!, tecnologias: ["python"] },
        textos_cv: sim.vista.textos_cv.map((s) =>
          s.titulo === "Competencias técnicas" ? { ...s, lineas: ["Programación: Python"], ids: ["python"], nombres: ["Python"] } : s,
        ),
        historial_cv: [
          { tipo: "cv", fecha: "2026-01-02T09:00:00", resumen: "CV editado. Quitado: Docker.", quitados: ["Docker"], anadidos: [] },
        ],
      };
      return json(sim.vista);
    };
    await abrir();
    fireEvent.click(screen.getByRole("tab", { name: "CV" }));
    expect(screen.getByText("Despliegue y herramientas: Docker")).toBeTruthy();
    fireEvent.click(boton("Editar"));
    fireEvent.click(boton("Quitar Docker"));
    fireEvent.click(boton("Guardar cambios"));
    await waitFor(() => expect(screen.queryByText("Despliegue y herramientas: Docker")).toBeNull());
    expect(sim.decisiones[0].accion).toBe("editar");
    expect(sim.decisiones[0].cv?.tecnologias).toEqual(["python"]);
    expect(sim.decisiones[0].cv?.tareas).toEqual({ exp1: [0] });
    const historial = screen.getByRole("region", { name: /historial/i });
    expect(within(historial).getByText(/CV editado\. Quitado: Docker/)).toBeTruthy();
  });

  test("cp144_anadir_un_elemento_del_perfil_no_elegido_lo_envia_en_el_cv", async () => {
    await abrir();
    fireEvent.click(screen.getByRole("tab", { name: "CV" }));
    fireEvent.click(boton("Editar"));
    const selector = screen.getByLabelText("Elemento a añadir a Competencias técnicas") as HTMLSelectElement;
    const opciones = [...selector.options].map((o) => o.textContent);
    expect(opciones).toContain("Go");
    expect(opciones).not.toContain("Python"); // ya está en el CV
    fireEvent.change(selector, { target: { value: "go" } });
    fireEvent.click(boton("Añadir a Competencias técnicas"));
    expect(screen.getByText("Go (añadido)")).toBeTruthy();
    fireEvent.click(boton("Guardar cambios"));
    await waitFor(() => expect(sim.decisiones).toHaveLength(1));
    expect(sim.decisiones[0].cv?.tecnologias).toEqual(["python", "docker", "go"]);
  });

  test("cp144_quitar_una_tarea_y_editar_el_resumen_en_la_misma_decision", async () => {
    await abrir();
    fireEvent.click(screen.getByRole("tab", { name: "CV" }));
    fireEvent.click(boton("Editar"));
    fireEvent.click(boton("Quitar tarea: Mantuve servicios internos."));
    fireEvent.change(screen.getByLabelText("Resumen del CV"), { target: { value: "Resumen nuevo ficticio." } });
    fireEvent.click(boton("Guardar cambios"));
    await waitFor(() => expect(sim.decisiones).toHaveLength(1));
    expect(sim.decisiones[0]).toMatchObject({ accion: "editar", destino: "resumen", texto: "Resumen nuevo ficticio." });
    expect(sim.decisiones[0].cv?.tareas).toEqual({ exp1: [] });
  });

  test("editar_la_carta_envia_el_texto_y_muestra_los_avisos_devueltos", async () => {
    sim.alDecidir = () => {
      sim.vista = {
        ...sim.vista,
        avisos: { ...sim.vista.avisos, carta: [{ codigo: "sin_respaldo", mensaje: "El texto afirma algo sin respaldo en el perfil." }] },
      };
      return json(sim.vista);
    };
    await abrir();
    fireEvent.click(boton("Editar"));
    fireEvent.change(screen.getByLabelText("Texto de la carta"), { target: { value: "Carta mía." } });
    fireEvent.click(boton("Guardar cambios"));
    await waitFor(() => expect(sim.decisiones).toEqual([{ accion: "editar", destino: "carta", texto: "Carta mía." }]));
    // Los avisos tras editar se ven junto al botón Aprobar.
    const zona = await screen.findByRole("group", { name: /acciones de revisión/i });
    expect(within(zona).getByText(/sin respaldo en el perfil/)).toBeTruthy();
  });

  test("pedir_cambios_exige_comentario_y_envia_destino", async () => {
    await abrir();
    fireEvent.click(boton("Pedir cambios"));
    const enviar = boton("Enviar petición");
    expect(enviar.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Qué hay que rehacer"), { target: { value: "resumen" } });
    fireEvent.change(screen.getByLabelText("Comentario"), { target: { value: "Más breve." } });
    fireEvent.click(enviar);
    await waitFor(() => expect(sim.decisiones).toEqual([{ accion: "cambios", destino: "resumen", comentario: "Más breve." }]));
  });

  test("descartar_pide_confirmacion", async () => {
    await abrir();
    fireEvent.click(boton("Descartar"));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Cancelar" }));
    expect(sim.decisiones).toHaveLength(0);
    fireEvent.click(boton("Descartar"));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirmar" }));
    await waitFor(() => expect(sim.decisiones).toEqual([{ accion: "descartar" }]));
  });

  test("reabrir_solo_aparece_en_aprobada_o_descartada", async () => {
    sim.vista = vistaBase("lista", "descartada");
    await abrir();
    expect(screen.queryByRole("button", { name: "Aprobar" })).toBeNull();
    fireEvent.click(boton("Reabrir"));
    await waitFor(() => expect(sim.decisiones).toEqual([{ accion: "reabrir" }]));
  });

  test("un_409_del_servidor_se_muestra_tal_cual", async () => {
    sim.alDecidir = () => json({ detalle: "La carta requiere revisión: tras revisarla, confirma la aprobación (confirmar)." }, 409);
    await abrir();
    fireEvent.click(boton("Aprobar"));
    const alerta = await screen.findByRole("alert");
    expect(alerta.textContent).toContain("La carta requiere revisión");
  });

  test("avisos_agrupados_frases_quitadas_e_historial_en_el_panel", async () => {
    await abrir();
    const panel = screen.getByRole("complementary", { name: /panel/i });
    expect(within(panel).getByText("Carta: Lista")).toBeTruthy(); // estado de la carta, con texto
    expect(within(panel).getByRole("heading", { name: "Avisos de la carta" })).toBeTruthy();
    expect(within(panel).getByText("Soy la mejor del mundo.")).toBeTruthy();
    expect(within(panel).getByText(/Carta · versión 1 · redactor/)).toBeTruthy();
    expect(within(panel).getByText(/Resumen · versión 1 · redactor/)).toBeTruthy();
    // La frase con aviso (Frase 2) va marcada.
    expect(screen.getByRole("button", { name: "Me encantan los retos." }).className).toContain("frase-aviso");
    expect(screen.getByRole("button", { name: "Trabajo con Python a diario." }).className).not.toContain("frase-aviso");
  });

  test("mientras_se_genera_muestra_el_estado_y_refresca_hasta_que_termina", async () => {
    sim.vista = { ...vistaBase(), estado: "generando", carta: null, resumen: null, cv: null, textos_cv: [], evidencia: {}, elementos_perfil: {} };
    simular(sim);
    render(<Revision identificador="of1" intervaloMs={20} />);
    await screen.findByText(/Generando/);
    expect(screen.queryByRole("button", { name: "Aprobar" })).toBeNull();
    sim.vista = vistaBase();
    await screen.findByText("Trabajo con Python a diario.");
    expect(boton("Aprobar")).toBeTruthy();
    const n = sim.consultas;
    await new Promise((r) => setTimeout(r, 80));
    expect(sim.consultas).toBe(n); // ya no consulta
  });

  test("sin_dangerouslysetinnerhtml_el_texto_con_html_se_ve_como_texto", async () => {
    sim.vista.oferta = { ...OFERTA, texto: "<img src=x onerror=alert(1)> Python y Kubernetes" };
    await abrir();
    expect(document.querySelector("img")).toBeNull();
    expect(screen.getByText(/<img src=x/)).toBeTruthy();
  });
});

describe("Detalle de solo lectura (ofertas rojas y grises, fase 1)", () => {
  const soloLectura = (color: "rojo" | "gris"): VistaOferta => ({
    ...vistaBase(),
    estado: null,
    nota: null,
    carta: null,
    resumen: null,
    cv: null,
    textos_cv: [],
    evidencia: {},
    elementos_perfil: {},
    oferta: { ...OFERTA, color, puntuacion: color === "rojo" ? 30 : 0 },
  });

  test.each(["rojo", "gris"] as const)("cp140_oferta_%s_muestra_la_oferta_sin_botones_de_carta_ni_cv", async (color) => {
    sim.vista = soloLectura(color);
    simular(sim);
    render(<Revision identificador="of1" />);
    await screen.findByText(/solo lectura/i);
    expect(screen.getByText("Kubernetes").closest("mark")?.className).toContain("req-hueco");
    for (const nombre of ["Aprobar", "Editar", "Pedir cambios", "Descartar", "Reabrir"]) {
      expect(screen.queryByRole("button", { name: nombre })).toBeNull();
    }
    expect(screen.queryByRole("tab")).toBeNull();
  });

  test("la_ruta_oferta_de_la_app_abre_la_pantalla_de_revision", async () => {
    sim.vista = soloLectura("rojo");
    simular(sim);
    window.location.hash = "#/oferta/of1";
    render(<App />);
    await screen.findByText(/solo lectura/i);
  });

  test("cp163_el_panel_lateral_muestra_los_tiempos_de_carta_resumen_exportacion_y_total", async () => {
    sim.vista = { ...vistaBase(), tiempos: { carta: 12.34, resumen: 4.1, exportacion: 2.5, total: 18.94 } };
    await abrir();
    const panel = screen.getByRole("region", { name: /tiempos/i });
    expect(within(panel).getByText(/Carta: 12,3 s/)).toBeTruthy();
    expect(within(panel).getByText(/Resumen: 4,1 s/)).toBeTruthy();
    expect(within(panel).getByText(/Exportación: 2,5 s/)).toBeTruthy();
    expect(within(panel).getByText(/Total: 18,9 s/)).toBeTruthy();
  });

  test("cp163_sin_exportar_la_exportacion_se_muestra_como_guion", async () => {
    sim.vista = { ...vistaBase(), tiempos: { carta: 1, resumen: 2, exportacion: null, total: 3 } };
    await abrir();
    expect(within(screen.getByRole("region", { name: /tiempos/i })).getByText(/Exportación: –/)).toBeTruthy();
  });

  describe("carta alternativa", () => {
    function conAlternativa(): VistaOferta {
      const base = vistaBase();
      return {
        ...base,
        carta_alternativa: {
          tipo: "carta_alternativa",
          estado: "lista",
          motivo: null,
          idioma: "en",
          descartada: false,
          versiones: [
            {
              numero: 1,
              origen: "redactor",
              fecha: "2026-01-01T10:00:30",
              comentario: null,
              contenido: {
                saludo: "Dear Alfa Ficticia team:",
                parrafos: [[{ texto: "I work with Python every day.", ids: ["python"] }], [{ texto: "I deploy with Docker.", ids: ["docker"] }], [{ texto: "Thank you.", ids: [] }]],
                despedida: "Best regards,",
              },
              errores: [],
              avisos: [],
              quitadas: [],
            },
          ],
          texto: "Dear Alfa Ficticia team:\n\nI work with Python every day.\n\nBest regards,",
        },
        avisos: { ...base.avisos, carta_alternativa: [] },
      };
    }

    test("cp155_hay_una_pestana_por_idioma_y_se_cambia_entre_las_dos_cartas", async () => {
      sim.vista = conAlternativa();
      await abrir();
      expect(screen.getByRole("tab", { name: "Carta (es)" })).toBeTruthy();
      fireEvent.click(screen.getByRole("tab", { name: "Carta alternativa (en)" }));
      expect(screen.getByText("I work with Python every day.")).toBeTruthy();
      expect(screen.queryByText("Trabajo con Python a diario.")).toBeNull();
      fireEvent.click(screen.getByRole("tab", { name: "Carta (es)" }));
      expect(screen.getByText("Trabajo con Python a diario.")).toBeTruthy();
    });

    test("cp159_descartar_una_de_las_dos_cartas_envia_el_destino", async () => {
      sim.vista = conAlternativa();
      await abrir();
      fireEvent.click(screen.getByRole("tab", { name: "Carta alternativa (en)" }));
      fireEvent.click(boton("Descartar esta carta"));
      await waitFor(() => expect(sim.decisiones).toEqual([{ accion: "descartar", destino: "carta_alternativa" }]));
    });

    test("cp159_una_carta_descartada_se_marca_y_se_puede_recuperar", async () => {
      const vista = conAlternativa();
      sim.vista = { ...vista, carta_alternativa: { ...vista.carta_alternativa!, descartada: true } };
      await abrir();
      fireEvent.click(screen.getByRole("tab", { name: /Carta alternativa/ }));
      expect(screen.getByText(/Carta descartada: no se exportará/)).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Descartar esta carta" })).toBeNull();
      fireEvent.click(boton("Recuperar esta carta"));
      await waitFor(() => expect(sim.decisiones).toEqual([{ accion: "reabrir", destino: "carta_alternativa" }]));
    });

    test("cp159_editar_la_alternativa_envia_su_destino", async () => {
      sim.vista = conAlternativa();
      await abrir();
      fireEvent.click(screen.getByRole("tab", { name: "Carta alternativa (en)" }));
      fireEvent.click(boton("Editar"));
      const texto = screen.getByLabelText("Texto de la carta alternativa") as HTMLTextAreaElement;
      fireEvent.change(texto, { target: { value: "Dear team, I would like to join you." } });
      fireEvent.click(boton("Guardar cambios"));
      await waitFor(() =>
        expect(sim.decisiones).toEqual([{ accion: "editar", destino: "carta_alternativa", texto: "Dear team, I would like to join you." }]),
      );
    });

    test("cp159_pedir_cambios_ofrece_la_carta_alternativa", async () => {
      sim.vista = conAlternativa();
      await abrir();
      fireEvent.click(boton("Pedir cambios"));
      fireEvent.change(screen.getByLabelText("Qué hay que rehacer"), { target: { value: "carta_alternativa" } });
      fireEvent.change(screen.getByLabelText("Comentario"), { target: { value: "más corta" } });
      fireEvent.click(boton("Enviar petición"));
      await waitFor(() => expect(sim.decisiones).toEqual([{ accion: "cambios", destino: "carta_alternativa", comentario: "más corta" }]));
    });

    test("cp159_con_la_alternativa_fallida_aprobar_se_desactiva_hasta_descartarla", async () => {
      const vista = conAlternativa();
      sim.vista = { ...vista, carta_alternativa: { ...vista.carta_alternativa!, estado: "fallida", motivo: "sin respuesta", texto: null } };
      await abrir();
      expect(boton("Aprobar").disabled).toBe(true);
      sim.vista = { ...sim.vista, carta_alternativa: { ...sim.vista.carta_alternativa!, descartada: true } };
      cleanup();
      await abrir();
      expect(boton("Aprobar").disabled).toBe(false);
    });
  });
});

describe("Regenerar y texto de la oferta", () => {
  function simularGenerar(cuerpos: unknown[], vistaTras: VistaOferta) {
    let actual = sim.vista;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (ruta: string, opciones?: RequestInit) => {
        if (ruta === "/api/generar" && opciones?.method === "POST") {
          cuerpos.push(JSON.parse(opciones.body as string));
          actual = vistaTras;
          return json({ resumen: {}, encoladas: ["of1"], retomadas: [], omitidas: [] });
        }
        if (ruta === "/api/ofertas/of1") return json(actual);
        return json({ detalle: "Ruta desconocida" }, 404);
      }),
    );
  }

  test("cp_regenerar_visible_con_carta_fallida_pide_confirmacion_y_llama_con_rehacer", async () => {
    sim.vista = vistaBase("fallida");
    const cuerpos: unknown[] = [];
    simularGenerar(cuerpos, { ...vistaBase("fallida", "generando"), carta: null, cv: null });
    render(<Revision identificador="of1" intervaloMs={60000} />);
    await screen.findByText(/Aprobar no está disponible/i);
    fireEvent.click(boton("Regenerar"));
    const dialogo = screen.getByRole("alertdialog");
    expect(within(dialogo).getByText(/Se descartarán las versiones actuales y se generará de nuevo/)).toBeTruthy();
    expect(cuerpos).toHaveLength(0);
    fireEvent.click(within(dialogo).getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(cuerpos).toHaveLength(0);

    fireEvent.click(boton("Regenerar"));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirmar" }));
    await waitFor(() => expect(cuerpos).toEqual([{ numeros: [1], rehacer: true }]));
    await screen.findByText(/Estado: Generando/);
    expect(screen.queryByRole("button", { name: "Regenerar" })).toBeNull();
  });

  test("cp_regenerar_no_aparece_en_el_detalle_de_solo_lectura", async () => {
    sim.vista = { ...vistaBase(), estado: null };
    simular(sim);
    render(<Revision identificador="of1" />);
    await screen.findByText(/solo lectura/i);
    expect(screen.queryByRole("button", { name: "Regenerar" })).toBeNull();
  });

  test("cp_texto_oferta_muestra_enlaces_markdown_acortados_sin_cambiar_el_texto", async () => {
    const url = "https://www.ejemplo.test/jobs/view/123456789?trackingId=abcdefghijklmnopqrstuvwxyz";
    const texto = `Alfa Ficticia busca Python. Aplica [aquí](${url}) ya.`;
    sim.vista = { ...vistaBase(), oferta: { ...OFERTA, texto, requisitos: [requisito("Python", "cumple")] } };
    await abrir();
    const enlace = screen.getByRole("link", { name: "aquí" }) as HTMLAnchorElement;
    expect(enlace.getAttribute("href")).toBe(url);
    expect(screen.queryByText(/trackingId/)).toBeNull();
    expect(screen.getByText("Python", { selector: "mark" })).toBeTruthy();
  });
});

describe("Enfoques del CV (D46)", () => {
  const ENFOQUES = [
    { id: "desarrollo", nombre: "Desarrollo de software" },
    { id: "operario", nombre: "Operario y logística" },
    { id: "general", nombre: "General" },
  ];

  function conEnfoques(): VistaOferta {
    const base = vistaBase();
    return {
      ...base,
      enfoques: ENFOQUES,
      competencias_sugeridas: ["Trabajo en equipo", "Orden y limpieza"],
      titular_base: "Desarrolladora de software",
      cv: {
        ...base.cv!,
        enfoque: "operario",
        enfoque_detectado: "operario",
        puntuacion_enfoque: 3,
        titular_editado: null,
        sin_titular: false,
        competencias: [],
        competencias_marcadas: [],
      },
    };
  }

  async function abrirCV() {
    await abrir();
    fireEvent.click(screen.getByRole("tab", { name: "CV" }));
  }

  const desplegable = () => screen.getByLabelText("Enfoque") as HTMLSelectElement;

  test("cp215_el_desplegable_lista_los_enfoques_y_marca_el_detectado", async () => {
    sim.vista = conEnfoques();
    await abrirCV();
    const opciones = [...desplegable().options].map((o) => [o.value, o.textContent]);
    expect(opciones).toEqual([
      ["desarrollo", "Desarrollo de software"],
      ["operario", "Operario y logística (detectado)"],
      ["general", "General"],
    ]);
    expect(desplegable().value).toBe("operario");
  });

  test("cp215_sin_enfoques_en_el_perfil_no_hay_desplegable_ni_competencias_sugeridas", async () => {
    await abrirCV();
    expect(screen.queryByLabelText("Enfoque")).toBeNull();
    expect(screen.queryByText("Competencias sugeridas")).toBeNull();
  });

  test("cp215_cambiar_de_enfoque_sin_cambios_manuales_envia_la_accion_enfoque", async () => {
    sim.vista = conEnfoques();
    sim.alDecidir = (d) => {
      sim.vista = { ...sim.vista, cv: { ...sim.vista.cv!, enfoque: d.enfoque ?? null } };
      return json(sim.vista);
    };
    await abrirCV();
    fireEvent.change(desplegable(), { target: { value: "desarrollo" } });
    await waitFor(() => expect(sim.decisiones).toEqual([{ accion: "enfoque", enfoque: "desarrollo" }]));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    await waitFor(() => expect(desplegable().value).toBe("desarrollo"));
  });

  test("cp216_con_un_elemento_quitado_en_edicion_pide_confirmacion_antes_de_cambiar", async () => {
    sim.vista = conEnfoques();
    await abrirCV();
    fireEvent.click(boton("Editar"));
    fireEvent.click(boton("Quitar Docker"));
    fireEvent.change(desplegable(), { target: { value: "desarrollo" } });
    const dialogo = screen.getByRole("alertdialog");
    expect(within(dialogo).getByText(/se perder/i)).toBeTruthy();
    expect(sim.decisiones).toHaveLength(0);

    fireEvent.click(within(dialogo).getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(sim.decisiones).toHaveLength(0);
    expect(desplegable().value).toBe("operario");

    fireEvent.change(desplegable(), { target: { value: "desarrollo" } });
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirmar" }));
    await waitFor(() => expect(sim.decisiones).toEqual([{ accion: "enfoque", enfoque: "desarrollo" }]));
    // Tras confirmar se sale de la edición: la selección manual se pierde.
    await waitFor(() => expect(screen.queryByRole("button", { name: "Guardar cambios" })).toBeNull());
  });

  test("cp216_con_elementos_ya_guardados_a_mano_tambien_pide_confirmacion", async () => {
    sim.vista = {
      ...conEnfoques(),
      historial_cv: [{ tipo: "cv", fecha: "2026-01-02T09:00:00", resumen: "CV editado. Quitado: Docker.", quitados: ["Docker"], anadidos: [] }],
    };
    await abrirCV();
    fireEvent.change(desplegable(), { target: { value: "general" } });
    expect(screen.getByRole("alertdialog")).toBeTruthy();
    expect(sim.decisiones).toHaveLength(0);
  });

  test("cp213_el_titular_editado_se_envia_en_la_decision_editar", async () => {
    sim.vista = conEnfoques();
    await abrirCV();
    const campo = () => screen.getByLabelText("Titular") as HTMLInputElement;
    expect(campo().value).toBe("Desarrolladora de software");
    expect(campo().disabled).toBe(true); // solo se edita en modo edición
    fireEvent.click(boton("Editar"));
    fireEvent.change(campo(), { target: { value: "Mozo de almacén" } });
    fireEvent.click(boton("Guardar cambios"));
    await waitFor(() => expect(sim.decisiones).toHaveLength(1));
    expect(sim.decisiones[0].accion).toBe("editar");
    expect(sim.decisiones[0].cv?.titular_editado).toBe("Mozo de almacén");
    expect(sim.decisiones[0].cv?.sin_titular).toBe(false);
  });

  test("cp213_el_campo_muestra_el_titular_editado_guardado", async () => {
    const v = conEnfoques();
    sim.vista = { ...v, cv: { ...v.cv!, titular_editado: "Mozo de almacén" } };
    await abrirCV();
    expect((screen.getByLabelText("Titular") as HTMLInputElement).value).toBe("Mozo de almacén");
  });

  test("cp213_sin_enfoques_el_titular_del_perfil_tambien_es_editable", async () => {
    sim.vista = { ...vistaBase(), titular_base: "Titular del perfil" };
    await abrirCV();
    fireEvent.click(boton("Editar"));
    const campo = screen.getByLabelText("Titular") as HTMLInputElement;
    expect(campo.value).toBe("Titular del perfil");
    fireEvent.change(campo, { target: { value: "Otro titular" } });
    fireEvent.click(boton("Guardar cambios"));
    await waitFor(() => expect(sim.decisiones[0]?.cv?.titular_editado).toBe("Otro titular"));
  });

  test("cp214_la_casilla_sin_titular_desactiva_el_campo_y_se_envia", async () => {
    sim.vista = conEnfoques();
    await abrirCV();
    fireEvent.click(boton("Editar"));
    const campo = screen.getByLabelText("Titular") as HTMLInputElement;
    expect(campo.disabled).toBe(false);
    fireEvent.click(screen.getByLabelText("Sin titular"));
    expect(campo.disabled).toBe(true);
    fireEvent.click(boton("Guardar cambios"));
    await waitFor(() => expect(sim.decisiones).toHaveLength(1));
    expect(sim.decisiones[0].cv?.sin_titular).toBe(true);
  });

  test("cp217_las_competencias_sugeridas_salen_sin_marcar", async () => {
    sim.vista = conEnfoques();
    await abrirCV();
    const grupo = screen.getByRole("group", { name: "Competencias sugeridas" });
    const casillas = within(grupo).getAllByRole("checkbox") as HTMLInputElement[];
    expect(casillas.map((c) => [c.getAttribute("aria-label") ?? c.parentElement?.textContent?.trim(), c.checked])).toEqual([
      ["Trabajo en equipo", false],
      ["Orden y limpieza", false],
    ]);
  });

  test("cp218_las_marcadas_se_envian_en_la_decision_editar", async () => {
    sim.vista = conEnfoques();
    await abrirCV();
    fireEvent.click(boton("Editar"));
    fireEvent.click(screen.getByLabelText("Orden y limpieza"));
    fireEvent.click(boton("Guardar cambios"));
    await waitFor(() => expect(sim.decisiones).toHaveLength(1));
    expect(sim.decisiones[0].cv?.competencias_marcadas).toEqual(["Orden y limpieza"]);
  });

  test("cp218_las_ya_marcadas_aparecen_marcadas_y_la_seccion_competencias_se_ve_en_la_vista_previa", async () => {
    const v = conEnfoques();
    sim.vista = {
      ...v,
      cv: { ...v.cv!, competencias: ["python"], competencias_marcadas: ["Trabajo en equipo"] },
      textos_cv: ([
        ...v.textos_cv,
        { titulo: "Competencias", lineas: ["Python, Trabajo en equipo"], clave: "competencias", ids: ["python"] },
        { titulo: "Experiencia", lineas: ["Operario | Beta | 2019 – 2020"], clave: "experiencia", ids: ["exp1"] },
      ] as SeccionCV[]).filter((s, i, a) => a.findIndex((x) => x.titulo === s.titulo) === i),
    };
    await abrirCV();
    expect((screen.getByLabelText("Trabajo en equipo") as HTMLInputElement).checked).toBe(true);
    expect((screen.getByLabelText("Orden y limpieza") as HTMLInputElement).checked).toBe(false);
    expect(screen.getByText("Competencias", { selector: "h4" })).toBeTruthy();
    expect(screen.getByText("Python, Trabajo en equipo")).toBeTruthy();
    // Con la sección Competencias la vista previa sigue siendo editable.
    fireEvent.click(boton("Editar"));
    expect(screen.getByRole("button", { name: "Quitar Docker" })).toBeTruthy();
  });
});

describe("Barra de progreso de la exportación (RF-82)", () => {
  test("cp190_al_aprobar_se_ve_la_barra_con_los_botones_desactivados_y_desaparece_al_terminar", async () => {
    let terminar: (r: Response) => void = () => undefined;
    let consultas = 0;
    const lecturas = [
      { paso: "Guardando el CV (.docx)", paso_numero: 1, pasos_total: 4, segundos: 0, porcentaje: 0 },
      { paso: "Guardando la carta (.docx)", paso_numero: 3, pasos_total: 4, segundos: 2, porcentaje: 50 },
      { paso: "Convirtiendo la carta a PDF", paso_numero: 4, pasos_total: 4, segundos: 3, porcentaje: 75 },
    ];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (ruta: string, opciones?: RequestInit) => {
        if (ruta === "/api/ofertas/of1/exportacion") return json(lecturas[Math.min(consultas++, lecturas.length - 1)]);
        if (ruta === "/api/ofertas/of1/decision" && opciones?.method === "POST") return new Promise<Response>((r) => (terminar = r));
        if (ruta === "/api/ofertas/of1") return json(sim.vista);
        return json({ detalle: "Ruta desconocida" }, 404);
      }),
    );
    render(<Revision identificador="of1" intervaloExportacionMs={10} />);
    await screen.findByText("Trabajo con Python a diario.");
    expect(screen.queryByRole("progressbar")).toBeNull();

    fireEvent.click(boton("Aprobar"));
    await waitFor(() => expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("75"));
    expect(screen.getByTestId("texto-progreso").textContent).toContain("Convirtiendo la carta a PDF");
    expect(boton("Aprobar").disabled).toBe(true);
    expect(boton("Descartar").disabled).toBe(true);

    terminar(json({ ...sim.vista, estado: "aprobada" }));
    await waitFor(() => expect(screen.queryByRole("progressbar")).toBeNull());
  });
});


describe("Textos fijos (D50)", () => {
  test("cp258_la_web_no_ofrece_pedir_cambios_y_explica_por_que", async () => {
    sim.vista = { ...vistaBase(), textos_fijos: true };
    await abrir();
    expect(screen.queryByRole("button", { name: "Pedir cambios" })).toBeNull();
    expect(screen.getByText(/«Pedir cambios» no está disponible/)).toBeTruthy();
  });
});
