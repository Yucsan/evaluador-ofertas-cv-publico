import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { ErrorApi, INTERVALO_COLA_MS, corregirEmpresa, generar, listarOfertas, verCola, verSesion } from "../api";
import BarraProgreso from "./BarraProgreso";
import type { ColorSemaforo, EstadoCola, EstadoOferta, OfertaResumen, Sesion } from "../tipos";

export const NOMBRE_COLOR: Record<ColorSemaforo, string> = {
  verde: "Verde",
  ambar: "Ámbar",
  rojo: "Rojo",
  gris: "Gris",
};

export const NOMBRE_ESTADO: Record<EstadoOferta, string> = {
  en_cola: "En cola",
  generando: "Generando",
  en_revision: "En revisión",
  aprobada: "Aprobada",
  descartada: "Descartada",
  error: "Error",
};

const SIN_GENERAR = "sin_generar";

/** Solo las verdes y ámbar se pueden generar (RF-67). */
export const esGenerable = (o: OfertaResumen) => o.color === "verde" || o.color === "ambar";

interface Mensaje {
  tipo: "info" | "error" | "aviso";
  texto: string;
}

interface Props {
  /** Milisegundos entre consultas de la cola; por defecto, 2 s. */
  intervaloMs?: number;
}

export default function Resultados({ intervaloMs = INTERVALO_COLA_MS }: Props) {
  const [sesion, setSesion] = useState<Sesion | null>(null);
  const [ofertas, setOfertas] = useState<OfertaResumen[]>([]);
  const [cola, setCola] = useState<EstadoCola>({ generando: null, pendientes: [] });
  const [filtroColor, setFiltroColor] = useState("");
  const [filtroEstado, setFiltroEstado] = useState("");
  const [marcadas, setMarcadas] = useState<Set<number>>(new Set());
  const [mensaje, setMensaje] = useState<Mensaje | null>(null);
  const [ocupado, setOcupado] = useState(false);
  // Oferta cuyo nombre de empresa se está corrigiendo (RF-98).
  const [edicion, setEdicion] = useState<{ id: string; nombre: string } | null>(null);

  const refrescar = useCallback(async () => {
    const [nuevas, nuevaCola] = await Promise.all([listarOfertas(), verCola()]);
    setOfertas(nuevas);
    setCola(nuevaCola);
  }, []);

  useEffect(() => {
    let vivo = true;
    (async () => {
      try {
        const s = await verSesion();
        if (!vivo) return;
        setSesion(s);
        if (s.falta.length === 0) await refrescar();
      } catch (e) {
        if (vivo) setMensaje({ tipo: "error", texto: (e as Error).message });
      }
    })();
    return () => {
      vivo = false;
    };
  }, [refrescar]);

  // La cola se consulta cada 2 s solo mientras haya algo en cola o generando.
  const activa = cola.generando !== null || cola.pendientes.length > 0;
  useEffect(() => {
    if (!activa) return;
    const temporizador = setInterval(() => {
      refrescar().catch((e: Error) => setMensaje({ tipo: "error", texto: e.message }));
    }, intervaloMs);
    return () => clearInterval(temporizador);
  }, [activa, intervaloMs, refrescar]);

  const visibles = useMemo(() => {
    return ofertas
      .filter((o) => !filtroColor || o.color === filtroColor)
      .filter((o) => {
        if (!filtroEstado) return true;
        return filtroEstado === SIN_GENERAR ? o.estado === null : o.estado === filtroEstado;
      })
      .sort((a, b) => b.puntuacion - a.puntuacion);
  }, [ofertas, filtroColor, filtroEstado]);

  const generables = ofertas.filter(esGenerable);
  const numerosMarcados = [...marcadas];

  const alternar = (numero: number) =>
    setMarcadas((previas) => {
      const nuevas = new Set(previas);
      if (nuevas.has(numero)) nuevas.delete(numero);
      else nuevas.add(numero);
      return nuevas;
    });

  const alGenerar = async () => {
    setOcupado(true);
    setMensaje(null);
    try {
      const r = await generar(numerosMarcados.length > 0 ? { numeros: numerosMarcados } : {});
      setMensaje({ tipo: "info", texto: `Encoladas: ${r.encoladas.length}. Ya retomadas: ${r.retomadas.length}.` });
      setMarcadas(new Set());
    } catch (e) {
      if (e instanceof ErrorApi && e.estado === 503) {
        // El servidor comprueba Ollama antes de encolar: con un 503 no se ha encolado nada.
        setMensaje({ tipo: "aviso", texto: `No se ha encolado nada. ${e.message}` });
      } else {
        setMensaje({ tipo: "error", texto: (e as Error).message });
      }
    }
    try {
      await refrescar();
    } catch (e) {
      setMensaje({ tipo: "error", texto: (e as Error).message });
    } finally {
      setOcupado(false);
    }
  };

  const alGuardarEmpresa = async (e: FormEvent) => {
    e.preventDefault();
    if (!edicion) return;
    setMensaje(null);
    try {
      await corregirEmpresa(edicion.id, edicion.nombre);
      setEdicion(null);
      await refrescar();
    } catch (error) {
      setMensaje({ tipo: "error", texto: (error as Error).message });
    }
  };

  const enCurso = cola.generando ? ofertas.find((o) => o.identificador === cola.generando) : undefined;
  const textoCola = activa
    ? [
        cola.generando
          ? `Generando: ${enCurso ? `${enCurso.empresa} · ${enCurso.puesto}` : cola.generando}.`
          : "Ninguna oferta en curso.",
        `Faltan ${cola.pendientes.length} en cola.`,
      ].join(" ")
    : "La cola está vacía.";

  return (
    <section aria-labelledby="titulo-resultados">
      <h2 id="titulo-resultados">Resultados de la evaluación</h2>

      {sesion?.avisos.map((a) => (
        <p key={a} className="aviso" role="status">
          {a}
        </p>
      ))}
      {sesion?.avisos_perfil && sesion.avisos_perfil.length > 0 && (
        <details className="aviso">
          <summary>Avisos del perfil ({sesion.avisos_perfil.length})</summary>
          <ul>
            {sesion.avisos_perfil.map((a, i) => (
              <li key={i}>{a.mensaje}</li>
            ))}
          </ul>
        </details>
      )}
      {sesion && sesion.falta.length > 0 && (
        <p className="aviso" role="status">
          Falta elegir: {sesion.falta.join(" y ")}.
        </p>
      )}
      {sesion && sesion.falta.includes("resultados") && (
        <p>
          Pega ofertas en <a href="#/nuevas">Nuevas ofertas</a>.
        </p>
      )}
      {mensaje && (
        <p className={mensaje.tipo === "error" ? "error" : mensaje.tipo === "aviso" ? "aviso" : "info"} role="alert">
          {mensaje.texto}
        </p>
      )}

      <div className="barra">
        <label>
          Color
          <select value={filtroColor} onChange={(e) => setFiltroColor(e.target.value)}>
            <option value="">Todos</option>
            {(Object.keys(NOMBRE_COLOR) as ColorSemaforo[]).map((c) => (
              <option key={c} value={c}>
                {NOMBRE_COLOR[c]}
              </option>
            ))}
          </select>
        </label>
        <label>
          Estado
          <select value={filtroEstado} onChange={(e) => setFiltroEstado(e.target.value)}>
            <option value="">Todos</option>
            <option value={SIN_GENERAR}>Sin generar</option>
            {(Object.keys(NOMBRE_ESTADO) as EstadoOferta[]).map((s) => (
              <option key={s} value={s}>
                {NOMBRE_ESTADO[s]}
              </option>
            ))}
          </select>
        </label>
        <button type="button" onClick={alGenerar} disabled={ocupado || generables.length === 0}>
          {numerosMarcados.length > 0 ? `Generar marcadas (${numerosMarcados.length})` : "Generar"}
        </button>
      </div>

      <p className="cola" role="status" aria-live="polite" data-testid="indicador-cola">
        {textoCola}
      </p>
      {cola.progreso && (
        <BarraProgreso
          progreso={cola.progreso}
          etiqueta="Progreso de la generación"
          quien={cola.en_curso ? `${cola.en_curso.empresa} · ${cola.en_curso.puesto}` : undefined}
          puedeTardar={cola.en_curso ? cola.en_curso.paso_numero >= 1 && cola.en_curso.paso_numero <= 4 : false}
        />
      )}

      <table>
        <caption className="sr-only">Ofertas evaluadas, ordenadas por puntuación</caption>
        <thead>
          <tr>
            <th scope="col">Marcar</th>
            <th scope="col" className="num">Nº</th>
            <th scope="col">Empresa</th>
            <th scope="col">Puesto</th>
            <th scope="col">Color</th>
            <th scope="col" className="num">Puntuación</th>
            <th scope="col" className="num">Huecos obligatorios</th>
            <th scope="col">Estado</th>
          </tr>
        </thead>
        <tbody>
          {visibles.map((o) => (
            <tr key={o.identificador}>
              <td>
                {esGenerable(o) && (
                  <input
                    type="checkbox"
                    aria-label={`Marcar oferta ${o.numero}`}
                    checked={marcadas.has(o.numero)}
                    onChange={() => alternar(o.numero)}
                  />
                )}
              </td>
              <td className="num">{o.numero}</td>
              <td>
                {edicion?.id === o.identificador ? (
                  <form onSubmit={alGuardarEmpresa}>
                    <input
                      aria-label={`Empresa de la oferta ${o.numero}`}
                      maxLength={100}
                      value={edicion.nombre}
                      onChange={(e) => setEdicion({ id: o.identificador, nombre: e.target.value })}
                    />
                    <button type="submit">Guardar nombre</button>
                    <button type="button" className="secundario" onClick={() => setEdicion(null)}>
                      Cancelar
                    </button>
                  </form>
                ) : (
                  <>
                    {o.empresa}
                    {esGenerable(o) && (o.estado === null || o.estado === "error") && (
                      <button
                        type="button"
                        className="secundario"
                        aria-label={`Cambiar la empresa de la oferta ${o.numero}`}
                        onClick={() => setEdicion({ id: o.identificador, nombre: o.empresa })}
                      >
                        Cambiar
                      </button>
                    )}
                  </>
                )}
              </td>
              <td>
                <a href={`#/oferta/${encodeURIComponent(o.identificador)}`}>{o.puesto.trim() || `(sin título) · oferta ${o.numero}`}</a>
              </td>
              <td>
                <span className={`color color-${o.color}`}>{NOMBRE_COLOR[o.color]}</span>
              </td>
              <td className="num">{o.puntuacion}</td>
              <td className="num">{o.huecos_obligatorios}</td>
              <td>{o.estado ? NOMBRE_ESTADO[o.estado] : "Sin generar"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {sesion && sesion.falta.length === 0 && ofertas.length > 0 && visibles.length === 0 && (
        <p>Ninguna oferta cumple los filtros.</p>
      )}
    </section>
  );
}
