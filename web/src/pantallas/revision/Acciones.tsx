import { useState } from "react";
import type { Aviso, DocumentoVista, PeticionDecision, VistaOferta } from "../../tipos";
import { ListaAvisos } from "./PanelLateral";

interface Props {
  vista: VistaOferta;
  ocupado: boolean;
  editando: boolean;
  alEditar: () => void;
  /** Envía la decisión; devuelve si se aplicó. */
  alDecidir: (decision: PeticionDecision) => Promise<boolean>;
}

/** Avisos que el usuario debe tener delante al aprobar: los de las cartas, el resumen y el CV. */
export function avisosPendientes(vista: VistaOferta): Aviso[] {
  return [...vista.avisos.carta, ...(vista.avisos.carta_alternativa ?? []), ...vista.avisos.resumen, ...vista.avisos.cv];
}

type Confirmacion = "aprobar" | "descartar" | null;

/** Botones Aprobar, Editar, Pedir cambios, Descartar y Reabrir, con sus confirmaciones (RF-68). */
export default function Acciones({ vista, ocupado, editando, alEditar, alDecidir }: Props) {
  const [confirmando, setConfirmando] = useState<Confirmacion>(null);
  const [pidiendo, setPidiendo] = useState(false);
  const [destino, setDestino] = useState<"carta" | "carta_alternativa" | "resumen">("carta");
  const [comentario, setComentario] = useState("");

  const carta = vista.carta;
  const enRevision = vista.estado === "en_revision";
  const cerrada = vista.estado === "aprobada" || vista.estado === "descartada";
  // Se aprueban las cartas no descartadas (la principal y, si la hay, la alternativa).
  const activas = [carta, vista.carta_alternativa ?? null].filter((d): d is DocumentoVista => d !== null && !d.descartada);
  const fallidas = activas.filter((d) => d.estado === "fallida" || d.texto === null);
  const fallida = activas.length === 0 || fallidas.length > 0;
  const requiereRevision = activas.some((d) => d.estado === "requiere_revision");
  const pendientes = avisosPendientes(vista);

  const aprobar = () => {
    // El servidor decide si hace falta confirmar: carta que requiere revisión o avisos del guardián en lo vigente.
    if (requiereRevision || vista.requiere_confirmar) setConfirmando("aprobar");
    else void alDecidir({ accion: "aprobar", confirmar: false });
  };

  const confirmar = async () => {
    const que = confirmando;
    setConfirmando(null);
    if (que === "aprobar") await alDecidir({ accion: "aprobar", confirmar: true });
    if (que === "descartar") await alDecidir({ accion: "descartar" });
  };

  const enviarCambios = async () => {
    if (await alDecidir({ accion: "cambios", destino, comentario: comentario.trim() })) {
      setPidiendo(false);
      setComentario("");
    }
  };

  if (!enRevision && !cerrada) return null;

  return (
    <>
      <div role="group" aria-label="Acciones de revisión" className="acciones">
        <div className="botones">
          {enRevision && (
            <>
              <button type="button" onClick={aprobar} disabled={ocupado || fallida || editando} aria-describedby={fallida ? "motivo-aprobar" : undefined}>
                Aprobar
              </button>
              <button type="button" onClick={alEditar} disabled={ocupado || editando}>
                Editar
              </button>
              {!vista.textos_fijos && (
                <button type="button" onClick={() => setPidiendo(true)} disabled={ocupado || editando || pidiendo}>
                  Pedir cambios
                </button>
              )}
              <button type="button" className="peligro" onClick={() => setConfirmando("descartar")} disabled={ocupado || editando}>
                Descartar
              </button>
            </>
          )}
          {cerrada && (
            <button type="button" onClick={() => void alDecidir({ accion: "reabrir" })} disabled={ocupado}>
              Reabrir
            </button>
          )}
        </div>
        {enRevision && fallida && (
          <p id="motivo-aprobar" className="aviso">
            Aprobar no está disponible: la carta está fallida. <span>{fallidas[0]?.motivo ?? carta?.motivo ?? "No hay carta."}</span>{" "}
            Edítala tú{vista.textos_fijos ? "" : ", pide cambios"}
            {vista.carta_alternativa ? " o descarta esa carta" : ""}.
          </p>
        )}
        {enRevision && vista.textos_fijos && (
          <p className="info">
            «Pedir cambios» no está disponible: la carta y el resumen salen de los textos fijos de tu perfil, no los redacta el
            modelo. Edítalos aquí o cambia el perfil y regenera.
          </p>
        )}
        {enRevision && pendientes.length > 0 && (
          <div className="avisos-aprobar" aria-label="Avisos pendientes">
            <strong>Avisos pendientes antes de aprobar</strong>
            <ListaAvisos avisos={pendientes} />
          </div>
        )}
      </div>

      {pidiendo && (
        <form
          className="pedir-cambios"
          onSubmit={(e) => {
            e.preventDefault();
            void enviarCambios();
          }}
        >
          <label>
            Qué hay que rehacer
            <select value={destino} onChange={(e) => setDestino(e.target.value as "carta" | "carta_alternativa" | "resumen")}>
              <option value="carta">Carta</option>
              {vista.carta_alternativa && <option value="carta_alternativa">Carta alternativa</option>}
              <option value="resumen">Resumen del CV</option>
            </select>
          </label>
          <label>
            Comentario
            <textarea value={comentario} rows={3} onChange={(e) => setComentario(e.target.value)} />
          </label>
          <div className="botones">
            <button type="submit" disabled={ocupado || comentario.trim() === ""}>
              Enviar petición
            </button>
            <button type="button" className="secundario" onClick={() => setPidiendo(false)}>
              Cancelar
            </button>
          </div>
        </form>
      )}

      {confirmando && (
        <div
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="titulo-confirmar"
          className="dialogo"
          onKeyDown={(e) => {
            if (e.key === "Escape") setConfirmando(null);
          }}
        >
          <h3 id="titulo-confirmar">
            {confirmando === "aprobar" ? (requiereRevision ? "La carta requiere revisión" : "Hay avisos sin revisar") : "¿Descartar esta oferta?"}
          </h3>
          {confirmando === "aprobar" ? (
            <>
              <p>Revisa estos avisos antes de aprobar:</p>
              {pendientes.length > 0 ? <ListaAvisos avisos={pendientes} /> : <p>No hay avisos concretos; la carta está marcada para revisar.</p>}
              {requiereRevision && carta?.motivo && <p>{carta.motivo}</p>}
            </>
          ) : (
            <p>La oferta saldrá de la revisión. Podrás reabrirla más tarde.</p>
          )}
          <div className="botones">
            <button type="button" onClick={() => void confirmar()} disabled={ocupado}>
              Confirmar
            </button>
            <button type="button" className="secundario" autoFocus onClick={() => setConfirmando(null)}>
              Cancelar
            </button>
          </div>
        </div>
      )}
    </>
  );
}
