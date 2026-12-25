import { useState } from "react";
import type { Aviso, ContenidoCarta, FraseLLM, VistaOferta } from "../../tipos";

/** Números de frase (global, desde 1) citados en avisos del tipo «Frase N: …». */
export function frasesConAviso(avisos: Aviso[]): Set<number> {
  const numeros = new Set<number>();
  for (const a of avisos) {
    const m = /^Frase (\d+)\b/.exec(a.mensaje);
    if (m) numeros.add(Number(m[1]));
  }
  return numeros;
}

interface PropsFrases {
  frases: FraseLLM[];
  /** Posición global de la primera frase de este grupo, contando desde 1. */
  desde: number;
  conAviso: Set<number>;
  elegida: string | null;
  alElegir: (clave: string, frase: FraseLLM) => void;
}

function Frases({ frases, desde, conAviso, elegida, alElegir }: PropsFrases) {
  return (
    <>
      {frases.map((f, i) => {
        const n = desde + i;
        const clave = `f${n}`;
        const aviso = conAviso.has(n);
        return (
          <span key={clave}>
            <button
              type="button"
              className={`frase${aviso ? " frase-aviso" : ""}${elegida === clave ? " frase-elegida" : ""}`}
              aria-pressed={elegida === clave}
              title={aviso ? "Esta frase tiene un aviso del guardián" : undefined}
              onClick={() => alElegir(clave, f)}
              onMouseEnter={() => alElegir(clave, f)}
            >
              {f.texto}
            </button>{" "}
          </span>
        );
      })}
    </>
  );
}

interface Props {
  contenido: ContenidoCarta | string;
  avisos: Aviso[];
  evidencia: VistaOferta["evidencia"];
  /** La carta sale de los textos fijos del perfil (D50). */
  textoFijo?: boolean;
}

/** La carta por frases; al pulsar una se ven los datos del perfil que la respaldan, con su evidencia (RF-68). */
export default function CartaConEvidencia({ contenido, avisos, evidencia, textoFijo }: Props) {
  const [elegida, setElegida] = useState<{ clave: string; frase: FraseLLM } | null>(null);

  if (typeof contenido === "string") {
    return (
      <div>
        <p className="info">{textoFijo ? "Texto fijo de tu perfil" : "Texto escrito por ti"}: no lleva evidencia por frase.</p>
        {contenido.split(/\n{2,}/).map((p, i) => (
          <p key={i} className="parrafo">
            {p}
          </p>
        ))}
      </div>
    );
  }

  const conAviso = frasesConAviso(avisos);
  let siguiente = 1;
  const alElegir = (clave: string, frase: FraseLLM) => setElegida({ clave, frase });

  return (
    <div>
      <p className="parrafo">{contenido.saludo}</p>
      {contenido.parrafos.map((frases, i) => {
        const desde = siguiente;
        siguiente += frases.length;
        return (
          <p key={i} className="parrafo">
            <Frases frases={frases} desde={desde} conAviso={conAviso} elegida={elegida?.clave ?? null} alElegir={alElegir} />
          </p>
        );
      })}
      <p className="parrafo">{contenido.despedida}</p>

      <section className="evidencia" aria-label="Evidencia de la frase">
        <h4>Evidencia de la frase</h4>
        {!elegida && <p>Pulsa una frase para ver los datos del perfil que la respaldan.</p>}
        {elegida && elegida.frase.ids.length === 0 && <p>Esta frase no cita ningún dato del perfil.</p>}
        {elegida && (
          <ul>
            {elegida.frase.ids.map((id) => (
              <li key={id}>
                {evidencia[id] ? (
                  <>
                    <strong>{evidencia[id].nombre}</strong>
                    <span className="id-perfil"> ({id})</span>: <span>{evidencia[id].evidencia}</span>
                  </>
                ) : (
                  <>
                    <strong>{id}</strong>: no se ha encontrado este dato en el perfil.
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
