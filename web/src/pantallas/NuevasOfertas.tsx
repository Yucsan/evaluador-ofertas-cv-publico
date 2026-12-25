import { useCallback, useEffect, useState } from "react";
import { INTERVALO_COLA_MS, evaluarOfertas, separarOfertas, verCola } from "../api";
import BarraProgreso from "./BarraProgreso";
import type { EstadoEvaluacion, RespuestaSeparar } from "../tipos";

interface Props {
  /** Milisegundos entre consultas del progreso; por defecto, 2 s. */
  intervaloMs?: number;
}

export default function NuevasOfertas({ intervaloMs = INTERVALO_COLA_MS }: Props) {
  const [texto, setTexto] = useState("");
  const [separadas, setSeparadas] = useState<RespuestaSeparar | null>(null);
  const [evaluacion, setEvaluacion] = useState<EstadoEvaluacion | null>(null);
  const [error, setError] = useState("");
  const [enviando, setEnviando] = useState(false);
  const activa = evaluacion?.estado === "en_marcha";

  // Si ya había una evaluación en marcha (se cambió de pantalla), se sigue su progreso.
  useEffect(() => {
    let vivo = true;
    verCola()
      .then((c) => {
        if (vivo && c.evaluacion?.estado === "en_marcha") setEvaluacion(c.evaluacion);
      })
      .catch((e: Error) => vivo && setError(e.message));
    return () => {
      vivo = false;
    };
  }, []);

  const consultar = useCallback(async () => {
    const actual = (await verCola()).evaluacion ?? null;
    setEvaluacion(actual);
    if (actual?.estado === "terminada") window.location.hash = "#/";
    if (actual?.estado === "error") setError(actual.error ?? "La evaluación ha fallado.");
  }, []);

  useEffect(() => {
    if (!activa) return;
    const temporizador = setInterval(() => {
      consultar().catch((e: Error) => setError(e.message));
    }, intervaloMs);
    return () => clearInterval(temporizador);
  }, [activa, intervaloMs, consultar]);

  const alSeparar = async () => {
    setError("");
    try {
      setSeparadas(await separarOfertas(texto));
    } catch (e) {
      setSeparadas(null);
      setError((e as Error).message);
    }
  };

  const alEvaluar = async () => {
    setError("");
    setEnviando(true);
    try {
      setEvaluacion(await evaluarOfertas(texto));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <section aria-labelledby="titulo-nuevas">
      <h2 id="titulo-nuevas">Nuevas ofertas</h2>
      <div className="editor">
        <label htmlFor="texto-ofertas">Ofertas (separa una de otra con una línea de cinco guiones o más)</label>
        <textarea
          id="texto-ofertas"
          rows={16}
          value={texto}
          disabled={activa}
          onChange={(e) => {
            setTexto(e.target.value);
            setSeparadas(null);
          }}
        />
      </div>
      <div className="botones">
        <button type="button" onClick={alSeparar} disabled={activa}>
          Separar
        </button>
        <button type="button" onClick={alEvaluar} disabled={activa || enviando}>
          Evaluar
        </button>
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {activa && <BarraProgreso progreso={evaluacion} etiqueta="Progreso de la evaluación" puedeTardar />}

      {separadas && (
        <>
          <h3>{separadas.ofertas.length === 1 ? "1 oferta" : `${separadas.ofertas.length} ofertas`}</h3>
          {separadas.avisos.map((a) => (
            <p key={a} className="aviso">
              {a}
            </p>
          ))}
          <ol className="exportados">
            {separadas.ofertas.map((o) => (
              <li key={o.numero} className="exportado">
                <h3>{o.primera_linea}</h3>
                <p className="motivo">
                  Oferta {o.numero}
                  {o.empresa !== "Desconocida" && ` · ${o.empresa}`} · {o.caracteres} caracteres
                </p>
                {o.avisos.map((a) => (
                  <p key={a} className="aviso">
                    {a}
                  </p>
                ))}
              </li>
            ))}
          </ol>
          {separadas.descartadas.map((d) => (
            <p key={d.numero} className="aviso">
              Oferta {d.numero} descartada: {d.motivo}
            </p>
          ))}
        </>
      )}
    </section>
  );
}
