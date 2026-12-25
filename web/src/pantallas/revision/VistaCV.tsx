import { useState } from "react";
import type { CVArmado, ClaveSeccion, SeccionCV, VistaOferta } from "../../tipos";

export type { ClaveSeccion };

/** Orden de las secciones del CV y su nombre para el selector «Añadir». */
export const NOMBRE_SECCION: Record<ClaveSeccion, string> = {
  formacion: "Formación",
  tecnologias: "Competencias técnicas",
  proyectos: "Proyectos",
  experiencia: "Experiencia",
  otras: "Otras experiencias",
  certificaciones: "Certificaciones",
  idiomas: "Idiomas",
};

export interface GrupoCV {
  id: string;
  linea: string;
  /** Área de una línea de competencias técnicas («Programación»); `tecnologias` son sus tecnologías (id y nombre). */
  area?: string;
  tecnologias?: { id: string; nombre: string }[];
  /** Línea de tecnologías de un proyecto, bajo su fecha (D44). */
  detalle?: string;
  /** Líneas «• …» del elemento; `indice` es la posición de la tarea en la experiencia del perfil (solo experiencia). */
  puntos: { texto: string; indice: number | null }[];
}

export interface SeccionMapeada {
  /** `competencias` (D46) es una sola línea de texto, sin elementos quitables. */
  clave: ClaveSeccion | "competencias";
  titulo: string;
  grupos: GrupoCV[];
}

export interface CVMapeado {
  /** Secciones iniciales (cabecera y resumen) que no son elementos quitables. */
  cabecera: SeccionCV[];
  secciones: SeccionMapeada[];
}

/**
 * Relaciona cada línea de la vista previa con el `id` del perfil que la produjo, usando la `clave` y los `ids`
 * que da el servidor en cada sección (los elementos van en el mismo orden que las líneas sin «• »).
 * Devuelve `null` si el número de elementos no cuadra, y entonces la vista previa es solo de lectura.
 */
export function mapearCV(cv: CVArmado, textos: SeccionCV[]): CVMapeado | null {
  const cabecera = textos.filter((s) => s.clave === null);
  const secciones: SeccionMapeada[] = [];
  for (const seccion of textos) {
    const clave = seccion.clave;
    if (clave === null) continue;
    const grupos: GrupoCV[] = [];
    if (clave === "competencias") {
      secciones.push({ clave, titulo: seccion.titulo, grupos: seccion.lineas.map((linea, i) => ({ id: `competencias:${i}`, linea, puntos: [] })) });
      continue;
    }
    if (clave === "tecnologias") {
      // Una línea por área, «Área: A, B, C»; `ids` y `nombres` vienen en el mismo orden (los nombres pueden llevar comas).
      const nombres = seccion.nombres;
      if (!nombres || nombres.length !== seccion.ids.length) return null;
      let n = 0;
      for (const linea of seccion.lineas) {
        const corte = linea.indexOf(": ");
        const area = linea.slice(0, corte);
        const tecnologias: { id: string; nombre: string }[] = [];
        let resto = linea.slice(corte + 2);
        while (resto.length > 0) {
          if (n >= nombres.length || !resto.startsWith(nombres[n])) return null;
          tecnologias.push({ id: seccion.ids[n], nombre: nombres[n] });
          resto = resto.slice(nombres[n].length).replace(/^, /, "");
          n++;
        }
        grupos.push({ id: `area:${area}`, linea, area, tecnologias, puntos: [] });
      }
      if (n !== seccion.ids.length) return null;
      secciones.push({ clave, titulo: seccion.titulo, grupos });
      continue;
    }
    for (const linea of seccion.lineas) {
      if (clave === "proyectos" && !linea.startsWith("• ") && grupos.length > 0) {
        const ultimo = grupos[grupos.length - 1];
        if (ultimo.puntos.length === 0 && ultimo.detalle === undefined) {
          ultimo.detalle = linea;
          continue;
        }
      }
      if (linea.startsWith("• ") && grupos.length > 0) {
        const grupo = grupos[grupos.length - 1];
        const indices = clave === "experiencia" ? (cv.tareas[grupo.id] ?? []) : [];
        grupo.puntos.push({ texto: linea.slice(2), indice: clave === "experiencia" ? (indices[grupo.puntos.length] ?? null) : null });
      } else {
        if (grupos.length >= seccion.ids.length) return null;
        grupos.push({ id: seccion.ids[grupos.length], linea, puntos: [] });
      }
    }
    if (grupos.length !== seccion.ids.length) return null;
    secciones.push({ clave, titulo: seccion.titulo, grupos });
  }
  return { cabecera, secciones };
}

interface Props {
  textos: SeccionCV[];
  /** El CV tal como lo devuelve el servidor; fija la correspondencia línea ↔ id. */
  cv: CVArmado;
  /** Borrador en edición: solo se muestran los elementos que siguen en él. */
  borrador: CVArmado | null;
  alQuitar: (clave: ClaveSeccion, id: string) => void;
  alQuitarTarea: (id: string, indice: number) => void;
  /** Elementos del perfil por sección, para añadirlos en edición. */
  elementosPerfil: VistaOferta["elementos_perfil"];
  alAnadir: (clave: ClaveSeccion, id: string) => void;
  /** Controles de enfoque, titular y competencias sugeridas (D46); sin ellos no se muestran. */
  enfoque?: PropsEnfoque;
}

export interface PropsEnfoque {
  enfoques: { id: string; nombre: string }[];
  competenciasSugeridas: string[];
  /** Titular del enfoque (o del perfil sin enfoques) cuando el usuario no ha escrito otro. */
  titularBase: string | null;
  /** El desplegable solo se puede usar con la oferta en revisión. */
  puedeCambiarEnfoque: boolean;
  alCambiarEnfoque: (id: string) => void;
  /** `null` devuelve el titular al armado automático. */
  alCambiarTitular: (texto: string | null) => void;
  alCambiarSinTitular: (activo: boolean) => void;
  alAlternarCompetencia: (texto: string) => void;
}

/** Vista previa del CV por secciones (RF-68). En edición, cada elemento tiene su botón «Quitar». */
export default function VistaCV({ textos, cv, borrador, alQuitar, alQuitarTarea, elementosPerfil, alAnadir, enfoque }: Props) {
  const mapa = mapearCV(cv, textos);
  const editando = borrador !== null;

  if (mapa === null) {
    return (
      <div>
        {enfoque && <ControlesEnfoque cv={cv} borrador={borrador} {...enfoque} />}
        {editando && <p className="aviso">No se puede editar los elementos de este CV: la vista previa no coincide con sus datos.</p>}
        {textos.map((s, i) => (
          <SeccionPlana key={i} seccion={s} />
        ))}
      </div>
    );
  }

  const sigue = (clave: ClaveSeccion, id: string) => !borrador || borrador[clave].includes(id);
  // En edición el resumen se edita en su propio cuadro; solo se conserva la cabecera de contacto.
  const cabecera = editando ? mapa.cabecera.filter((s) => s.titulo === "") : mapa.cabecera;

  return (
    <div>
      {enfoque && <ControlesEnfoque cv={cv} borrador={borrador} {...enfoque} />}
      {cabecera.map((s, i) => (
        <SeccionPlana key={`c${i}`} seccion={s} />
      ))}
      {mapa.secciones.map((s) => {
        if (s.clave === "competencias")
          return (
          <section key={s.clave} className="seccion-cv">
            <h4>{s.titulo}</h4>
            {s.grupos.map((g) => (
              <p key={g.id}>{g.linea}</p>
            ))}
          </section>
          );
        const clave = s.clave;
        return (
        <section key={clave} className="seccion-cv">
          <h4>{s.titulo}</h4>
          <ul>
            {s.grupos
              .map((g) => (g.tecnologias ? { ...g, tecnologias: g.tecnologias.filter((t) => sigue(clave, t.id)) } : g))
              .filter((g) => (g.tecnologias ? g.tecnologias.length > 0 : sigue(clave, g.id)))
              .map((g) => (
                <li key={g.id}>
                  <span>{g.tecnologias ? `${g.area}: ${g.tecnologias.map((t) => t.nombre).join(", ")}` : g.linea}</span>
                  {g.tecnologias &&
                    editando &&
                    g.tecnologias.map((t) => (
                      <button key={t.id} type="button" className="secundario" onClick={() => alQuitar(clave, t.id)}>
                        Quitar {t.nombre}
                      </button>
                    ))}
                  {g.detalle && <small className="detalle"> {g.detalle}</small>}
                  {editando && !g.tecnologias && (
                    <button type="button" className="secundario" onClick={() => alQuitar(clave, g.id)}>
                      Quitar {g.linea}
                    </button>
                  )}
                  {g.puntos.length > 0 && (
                    <ul>
                      {g.puntos
                        .filter((p) => p.indice === null || !borrador || (borrador.tareas[g.id] ?? []).includes(p.indice))
                        .map((p, k) => (
                          <li key={k}>
                            <span>{p.texto}</span>
                            {editando && p.indice !== null && (
                              <button type="button" className="secundario" onClick={() => alQuitarTarea(g.id, p.indice as number)}>
                                Quitar tarea: {p.texto}
                              </button>
                            )}
                          </li>
                        ))}
                    </ul>
                  )}
                </li>
              ))}
          </ul>
        </section>
        );
      })}
      {borrador && <AnadirElementos borrador={borrador} cv={cv} elementosPerfil={elementosPerfil} alQuitar={alQuitar} alAnadir={alAnadir} />}
    </div>
  );
}

interface PropsControles extends PropsEnfoque {
  cv: CVArmado;
  borrador: CVArmado | null;
}

/** Enfoque, titular y competencias sugeridas del CV (RF-86, RF-87). Titular y casillas solo se cambian en edición. */
function ControlesEnfoque({
  cv,
  borrador,
  enfoques,
  competenciasSugeridas,
  titularBase,
  puedeCambiarEnfoque,
  alCambiarEnfoque,
  alCambiarTitular,
  alCambiarSinTitular,
  alAlternarCompetencia,
}: PropsControles) {
  const editando = borrador !== null;
  const actual = borrador ?? cv;
  const sinTitular = actual.sin_titular ?? false;
  const titular = actual.titular_editado ?? titularBase ?? "";
  const marcadas = actual.competencias_marcadas ?? [];
  return (
    <section className="seccion-cv controles-cv" aria-label="Enfoque, titular y competencias">
      {enfoques.length > 0 && (
        <p>
          <label>
            Enfoque{" "}
            <select value={cv.enfoque ?? ""} disabled={!puedeCambiarEnfoque} onChange={(e) => alCambiarEnfoque(e.target.value)}>
              {!enfoques.some((e) => e.id === cv.enfoque) && <option value="">—</option>}
              {enfoques.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.nombre}
                  {e.id === cv.enfoque_detectado ? " (detectado)" : ""}
                </option>
              ))}
            </select>
          </label>
        </p>
      )}
      <p>
        <label>
          Titular{" "}
          <input type="text" value={titular} disabled={!editando || sinTitular} onChange={(e) => alCambiarTitular(e.target.value === (titularBase ?? "") ? null : e.target.value)} />
        </label>{" "}
        <label>
          <input type="checkbox" checked={sinTitular} disabled={!editando} onChange={(e) => alCambiarSinTitular(e.target.checked)} /> Sin titular
        </label>
      </p>
      {competenciasSugeridas.length > 0 && (
        <fieldset>
          <legend>Competencias sugeridas</legend>
          {competenciasSugeridas.map((c) => (
            <label key={c} className="casilla">
              <input type="checkbox" checked={marcadas.includes(c)} disabled={!editando} onChange={() => alAlternarCompetencia(c)} /> {c}
            </label>
          ))}
        </fieldset>
      )}
    </section>
  );
}

interface PropsAnadir {
  borrador: CVArmado;
  cv: CVArmado;
  elementosPerfil: VistaOferta["elementos_perfil"];
  alQuitar: (clave: ClaveSeccion, id: string) => void;
  alAnadir: (clave: ClaveSeccion, id: string) => void;
}

/** Elementos del perfil que no están en el CV: añadidos en esta edición y selector por sección (RF-59). */
function AnadirElementos({ borrador, cv, elementosPerfil, alQuitar, alAnadir }: PropsAnadir) {
  const [elegidos, setElegidos] = useState<Partial<Record<ClaveSeccion, string>>>({});
  const claves = (Object.keys(NOMBRE_SECCION) as ClaveSeccion[]).filter((c) => (elementosPerfil[c] ?? []).length > 0);
  if (claves.length === 0) return null;
  return (
    <section className="seccion-cv anadir" aria-label="Añadir elementos del perfil">
      <h4>Añadir al CV</h4>
      {claves.map((clave) => {
        const todos = elementosPerfil[clave] ?? [];
        const etiqueta = (id: string) => todos.find((e) => e.id === id)?.etiqueta ?? id;
        const nuevos = borrador[clave].filter((id) => !cv[clave].includes(id));
        const libres = todos.filter((e) => !borrador[clave].includes(e.id));
        const nombre = NOMBRE_SECCION[clave];
        const valor = libres.some((e) => e.id === elegidos[clave]) ? (elegidos[clave] as string) : (libres[0]?.id ?? "");
        return (
          <div key={clave}>
            {nuevos.length > 0 && (
              <ul>
                {nuevos.map((id) => (
                  <li key={id}>
                    <span>{etiqueta(id)} (añadido)</span>
                    <button type="button" className="secundario" onClick={() => alQuitar(clave, id)}>
                      Quitar {etiqueta(id)} (añadido)
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {libres.length > 0 && (
              <p>
                <select
                  aria-label={`Elemento a añadir a ${nombre}`}
                  value={valor}
                  onChange={(e) => setElegidos({ ...elegidos, [clave]: e.target.value })}
                >
                  {libres.map((e) => (
                    <option key={e.id} value={e.id}>
                      {e.etiqueta}
                    </option>
                  ))}
                </select>
                <button type="button" className="secundario" aria-label={`Añadir a ${nombre}`} onClick={() => alAnadir(clave, valor)}>
                  Añadir
                </button>
              </p>
            )}
          </div>
        );
      })}
    </section>
  );
}

function SeccionPlana({ seccion }: { seccion: SeccionCV }) {
  return (
    <section className="seccion-cv">
      {seccion.titulo && <h4>{seccion.titulo}</h4>}
      {seccion.lineas.map((l, i) => (
        <p key={i}>{l}</p>
      ))}
    </section>
  );
}
