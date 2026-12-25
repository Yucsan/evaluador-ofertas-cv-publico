import { useEffect, useState } from "react";
import { ErrorApi, eliminarExportado, listarExportados, rutaArchivo } from "../api";
import type { Aviso, Exportado } from "../tipos";

type Tipo = "carta" | "cv";
type Formato = "docx" | "pdf";

const DOCUMENTOS: { tipo: Tipo; formato: Formato; etiqueta: string }[] = [
  { tipo: "carta", formato: "docx", etiqueta: "Carta (.docx)" },
  { tipo: "carta", formato: "pdf", etiqueta: "Carta (PDF)" },
  { tipo: "cv", formato: "docx", etiqueta: "CV (.docx)" },
  { tipo: "cv", formato: "pdf", etiqueta: "CV (PDF)" },
];

/** Los nombres son `<tipo>_<empresa>_<id>.<extensión>` (diseño §4.7). */
function buscar(archivos: string[], tipo: Tipo, formato: Formato): string | undefined {
  return archivos.find((a) => a.startsWith(`${tipo}_`) && a.toLowerCase().endsWith(`.${formato}`));
}

/** `2026-03-05T10:30:00` → `05/03/2026 10:30`; si no se entiende, el texto tal cual. */
export function formatearFecha(iso: string | null): string {
  if (!iso) return "fecha desconocida";
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(iso);
  if (!m) return iso;
  return `${m[3]}/${m[2]}/${m[1]}${m[4] ? ` ${m[4]}:${m[5]}` : ""}`;
}

function avisosUnicos(avisos: Aviso[]): Aviso[] {
  const vistos = new Set<string>();
  return avisos.filter((a) => {
    const clave = `${a.codigo}|${a.mensaje}`;
    if (vistos.has(clave)) return false;
    vistos.add(clave);
    return true;
  });
}

export default function Exportados() {
  const [lista, setLista] = useState<Exportado[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [confirmando, setConfirmando] = useState<string | null>(null);
  const [borrando, setBorrando] = useState(false);
  const [fallo, setFallo] = useState<string | null>(null);

  const eliminar = async (identificador: string) => {
    setBorrando(true);
    setFallo(null);
    try {
      setLista(await eliminarExportado(identificador));
    } catch (e) {
      setFallo(e instanceof ErrorApi ? e.message : "No se pudieron eliminar los documentos.");
    }
    setBorrando(false);
    setConfirmando(null);
  };

  useEffect(() => {
    let vivo = true;
    listarExportados().then(
      (datos) => vivo && setLista(datos),
      (e) => vivo && setError(e instanceof ErrorApi ? e.message : "No se pudo cargar la lista de documentos."),
    );
    return () => {
      vivo = false;
    };
  }, []);

  return (
    <section aria-labelledby="titulo-exportados">
      <h2 id="titulo-exportados">Documentos exportados</h2>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {fallo && (
        <p className="error" role="alert">
          {fallo}
        </p>
      )}
      {!error && lista === null && <p>Cargando…</p>}
      {lista !== null && lista.length === 0 && (
        <p className="info">Todavía no hay ofertas aprobadas. Al aprobar una oferta, sus documentos aparecen aquí.</p>
      )}
      {lista !== null && lista.length > 0 && (
        <ul className="exportados">
          {lista.map((e) => (
            <li key={e.identificador} className="exportado">
              <h3>{e.empresa}</h3>
              <p>
                {e.puesto} · Aprobada el {formatearFecha(e.fecha_aprobacion)}
              </p>
              <ul className="descargas">
                {DOCUMENTOS.map(({ tipo, formato, etiqueta }) => {
                  const nombre = buscar(e.archivos, tipo, formato);
                  return (
                    <li key={etiqueta}>
                      {nombre ? (
                        <a href={rutaArchivo(nombre)} download>
                          {etiqueta}
                        </a>
                      ) : (
                        <span>{etiqueta}: no disponible</span>
                      )}
                    </li>
                  );
                })}
              </ul>
              {avisosUnicos(e.avisos).map((a) => (
                <p key={`${a.codigo}|${a.mensaje}`} className="aviso">
                  {a.mensaje}
                </p>
              ))}
              {confirmando === e.identificador ? (
                <div role="group" aria-label="Confirmar eliminación">
                  <p>
                    Se borrarán la carta y el CV de {e.empresa} (también los retoques que hayas hecho en esos
                    archivos) y la oferta volverá a «en revisión».
                  </p>
                  <button type="button" className="peligro" disabled={borrando} onClick={() => void eliminar(e.identificador)}>
                    Sí, eliminar
                  </button>{" "}
                  <button type="button" disabled={borrando} onClick={() => setConfirmando(null)}>
                    Cancelar
                  </button>
                </div>
              ) : (
                <p>
                  <button type="button" className="peligro" onClick={() => setConfirmando(e.identificador)}>
                    Eliminar
                  </button>
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
