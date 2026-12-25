import type { Aviso, DocumentoVista, EstadoDocumento, GrupoAvisos, Tiempos, VersionDocumento, VistaOferta } from "../../tipos";

export const NOMBRE_ESTADO_DOCUMENTO: Record<EstadoDocumento, string> = {
  lista: "Lista",
  requiere_revision: "Requiere revisión",
  fallida: "Fallida",
};

const TITULO_GRUPO: Record<GrupoAvisos, string> = {
  oferta: "Avisos de la oferta",
  carta: "Avisos de la carta",
  carta_alternativa: "Avisos de la carta alternativa",
  resumen: "Avisos del resumen",
  cv: "Avisos del CV",
};

/** Versión que se muestra y se exporta: la última con contenido (como `version_vigente` del servidor). */
export function versionVigente(doc: DocumentoVista | null): VersionDocumento | null {
  if (!doc) return null;
  return [...doc.versiones].reverse().find((v) => v.contenido !== null) ?? null;
}

export function ListaAvisos({ avisos }: { avisos: Aviso[] }) {
  return (
    <ul className="lista-avisos">
      {avisos.map((a, i) => (
        <li key={i}>
          <code>{a.codigo}</code> {a.mensaje}
        </li>
      ))}
    </ul>
  );
}

const NOMBRE_DOC: Record<DocumentoVista["tipo"], string> = { carta: "Carta", carta_alternativa: "Carta alternativa", resumen: "Resumen" };

/** Segundos con un decimal y coma («12,3 s»); «–» si no hay dato (por ejemplo, la exportación sin aprobar). */
export function formatearSegundos(valor: number | null): string {
  return valor === null ? "–" : `${valor.toFixed(1).replace(".", ",")} s`;
}

function ListaTiempos({ tiempos }: { tiempos: Tiempos }) {
  return (
    <section aria-label="Tiempos de generación">
      <h3>Tiempos</h3>
      <ul>
        <li>Carta: {formatearSegundos(tiempos.carta)}</li>
        <li>Resumen: {formatearSegundos(tiempos.resumen)}</li>
        <li>Exportación: {formatearSegundos(tiempos.exportacion)}</li>
        <li>Total: {formatearSegundos(tiempos.total)}</li>
      </ul>
    </section>
  );
}

interface Props {
  vista: VistaOferta;
}

/** Estado de carta y resumen, avisos agrupados, frases quitadas e historial de versiones (RF-68). */
export default function PanelLateral({ vista }: Props) {
  const grupos = (Object.keys(TITULO_GRUPO) as GrupoAvisos[]).filter((g) => (vista.avisos[g] ?? []).length > 0);
  const documentos = [vista.carta, vista.carta_alternativa ?? null, vista.resumen];
  const quitadas = documentos.flatMap((d) => versionVigente(d)?.quitadas ?? []);
  const historial = documentos.flatMap((d) => (d?.versiones ?? []).map((v) => ({ doc: d as DocumentoVista, v })));

  return (
    <aside className="panel" aria-label="Panel lateral de la oferta">
      <section aria-label="Estado de los documentos">
        <h3>Estado</h3>
        <ul>
          {vista.carta && (
            <li>
              Carta: {NOMBRE_ESTADO_DOCUMENTO[vista.carta.estado]}
              {vista.carta.descartada ? " (descartada)" : ""}
            </li>
          )}
          {vista.carta_alternativa && (
            <li>
              Carta alternativa: {NOMBRE_ESTADO_DOCUMENTO[vista.carta_alternativa.estado]}
              {vista.carta_alternativa.descartada ? " (descartada)" : ""}
            </li>
          )}
          {vista.resumen && <li>Resumen: {NOMBRE_ESTADO_DOCUMENTO[vista.resumen.estado]}</li>}
        </ul>
        {vista.carta?.motivo && vista.carta.estado !== "fallida" && <p className="aviso">{vista.carta.motivo}</p>}
        {vista.nota && <p className="info">{vista.nota}</p>}
      </section>

      {(grupos.length > 0 || vista.avisos_exportacion.length > 0) && (
        <section aria-label="Avisos del guardián">
          {grupos.map((g) => (
            <div key={g}>
              <h3>{TITULO_GRUPO[g]}</h3>
              <ListaAvisos avisos={vista.avisos[g] ?? []} />
            </div>
          ))}
          {vista.avisos_exportacion.length > 0 && (
            <div>
              <h3>Avisos de la exportación</h3>
              <ListaAvisos avisos={vista.avisos_exportacion} />
            </div>
          )}
        </section>
      )}

      {vista.tiempos && <ListaTiempos tiempos={vista.tiempos} />}

      {quitadas.length > 0 && (
        <section aria-label="Frases quitadas">
          <h3>Frases quitadas</h3>
          <ul>
            {quitadas.map((q, i) => (
              <li key={i}>
                <span>{q.texto}</span> <span className="motivo">({q.motivo})</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section aria-label="Historial de versiones">
        <h3>Historial de versiones</h3>
        {historial.length === 0 && vista.historial_cv.length === 0 && <p>Todavía no hay versiones.</p>}
        <ul>
          {historial.map(({ doc, v }) => (
            <li key={`${doc.tipo}${v.numero}`}>
              {`${NOMBRE_DOC[doc.tipo]} · versión ${v.numero} · ${v.origen} · ${v.fecha}`}
              {v.comentario && <span className="motivo"> — {v.comentario}</span>}
            </li>
          ))}
          {vista.historial_cv.map((c, i) => (
            <li key={`cv${i}`}>{`CV · ${c.fecha} · ${c.resumen}`}</li>
          ))}
        </ul>
      </section>
    </aside>
  );
}
