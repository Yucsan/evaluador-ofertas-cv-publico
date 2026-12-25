import type { EstadoRequisito, OfertaVista } from "../../tipos";

export const NOMBRE_REQUISITO: Record<EstadoRequisito, string> = {
  cumple: "Verde",
  parcial: "Ámbar",
  hueco: "Rojo",
};

interface Tramo {
  inicio: number;
  fin: number;
  estado: EstadoRequisito;
  tipo: string;
}

/** Posición de la primera aparición de cada cita que no se solape con otra ya colocada. */
export function tramosDeCitas(texto: string, requisitos: OfertaVista["requisitos"]): Tramo[] {
  const tramos: Tramo[] = [];
  for (const r of requisitos) {
    const inicio = texto.indexOf(r.requisito.cita);
    if (inicio < 0 || r.requisito.cita === "") continue;
    const fin = inicio + r.requisito.cita.length;
    if (tramos.some((t) => inicio < t.fin && fin > t.inicio)) continue;
    tramos.push({ inicio, fin, estado: r.estado, tipo: r.requisito.tipo });
  }
  return tramos.sort((a, b) => a.inicio - b.inicio);
}

const ENLACE_MD = /\[([^\]\n]+)\]\((https?:\/\/[^)\s]+)\)/g;

/** Solo en pantalla: los enlaces markdown `[texto](url)` se muestran como el texto; el texto guardado no cambia. */
function conEnlaces(texto: string, prefijo: string): React.ReactNode[] {
  const partes: React.ReactNode[] = [];
  let cursor = 0;
  for (const m of texto.matchAll(ENLACE_MD)) {
    const inicio = m.index ?? 0;
    if (inicio > cursor) partes.push(texto.slice(cursor, inicio));
    partes.push(
      <a key={`${prefijo}-${inicio}`} href={m[2]} target="_blank" rel="noopener noreferrer">
        {m[1]}
      </a>,
    );
    cursor = inicio + m[0].length;
  }
  if (cursor < texto.length) partes.push(texto.slice(cursor));
  return partes;
}

/** Texto de la oferta con las citas de los requisitos resaltadas por estado (RF-68). Todo va como texto de React. */
export default function OfertaResaltada({ oferta }: { oferta: OfertaVista }) {
  const tramos = tramosDeCitas(oferta.texto, oferta.requisitos);
  const partes: React.ReactNode[] = [];
  let cursor = 0;
  tramos.forEach((t, i) => {
    if (t.inicio > cursor) partes.push(...conEnlaces(oferta.texto.slice(cursor, t.inicio), `t${i}`));
    partes.push(
      <mark key={i} className={`req req-${t.estado}`} data-estado={t.estado} title={`${NOMBRE_REQUISITO[t.estado]} (${t.tipo})`}>
        {conEnlaces(oferta.texto.slice(t.inicio, t.fin), `m${i}`)}
        <span className="sr-only"> ({NOMBRE_REQUISITO[t.estado]})</span>
      </mark>,
    );
    cursor = t.fin;
  });
  if (cursor < oferta.texto.length) partes.push(...conEnlaces(oferta.texto.slice(cursor), "fin"));

  return (
    <section aria-labelledby="titulo-oferta" className="zona">
      <h3 id="titulo-oferta">Oferta</h3>
      <p className="leyenda">
        <mark className="req req-cumple">Verde: cumple</mark> <mark className="req req-parcial">Ámbar: parcial</mark>{" "}
        <mark className="req req-hueco">Rojo: hueco</mark>
      </p>
      <p className="texto-oferta">{partes}</p>
    </section>
  );
}
