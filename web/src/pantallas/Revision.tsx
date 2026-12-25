import { useCallback, useEffect, useState } from "react";
import { ErrorApi, INTERVALO_COLA_MS, INTERVALO_EXPORTACION_MS, decidir, generar, verExportacion, verOferta } from "../api";
import type { CVArmado, ClaveSeccion, DocumentoVista, PeticionDecision, Progreso, VistaOferta } from "../tipos";
import BarraProgreso from "./BarraProgreso";
import { NOMBRE_COLOR, NOMBRE_ESTADO } from "./Resultados";
import Acciones from "./revision/Acciones";
import CartaConEvidencia from "./revision/CartaConEvidencia";
import OfertaResaltada from "./revision/OfertaResaltada";
import PanelLateral, { versionVigente } from "./revision/PanelLateral";
import VistaCV from "./revision/VistaCV";

interface Props {
  identificador: string;
  /** Milisegundos entre consultas mientras la oferta está en cola o generándose; por defecto, 2 s. */
  intervaloMs?: number;
  /** Milisegundos entre consultas del progreso de la exportación; por defecto, 1 s (RF-82). */
  intervaloExportacionMs?: number;
}

type Pestana = "carta" | "carta_alternativa" | "cv";

interface Borrador {
  carta: string;
  alternativa: string;
  resumen: string;
  cv: CVArmado | null;
}

const CLAVES = ["formacion", "tecnologias", "proyectos", "experiencia", "otras", "certificaciones", "idiomas"] as const;

const copiaCV = (cv: CVArmado): CVArmado => ({ ...cv, tareas: Object.fromEntries(Object.entries(cv.tareas).map(([k, v]) => [k, [...v]])) });

/** Pantalla 2 (RF-68): revisión de una oferta. Sin generación (fase 1) es un detalle de solo lectura. */
export default function Revision({ identificador, intervaloMs = INTERVALO_COLA_MS, intervaloExportacionMs = INTERVALO_EXPORTACION_MS }: Props) {
  const [vista, setVista] = useState<VistaOferta | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [pestana, setPestana] = useState<Pestana>("carta");
  const [borrador, setBorrador] = useState<Borrador | null>(null);
  const [confirmandoRegenerar, setConfirmandoRegenerar] = useState(false);
  /** Enfoque elegido pendiente de confirmar porque rearmar el CV pierde cambios manuales (CP-216). */
  const [enfoquePendiente, setEnfoquePendiente] = useState<string | null>(null);
  /** Mientras Aprobar exporta (una sola petición), el progreso se consulta aparte (RF-82). */
  const [exportando, setExportando] = useState(false);
  const [progresoExportacion, setProgresoExportacion] = useState<Progreso | null>(null);

  useEffect(() => {
    let vivo = true;
    setVista(null);
    setError(null);
    setBorrador(null);
    verOferta(identificador)
      .then((v) => vivo && setVista(v))
      .catch((e: Error) => vivo && setError(e.message));
    return () => {
      vivo = false;
    };
  }, [identificador]);

  const generandose = vista?.estado === "en_cola" || vista?.estado === "generando";
  const refrescar = useCallback(() => verOferta(identificador).then(setVista), [identificador]);
  useEffect(() => {
    if (!generandose) return;
    const temporizador = setInterval(() => {
      refrescar().catch((e: Error) => setError(e.message));
    }, intervaloMs);
    return () => clearInterval(temporizador);
  }, [generandose, intervaloMs, refrescar]);

  useEffect(() => {
    if (!exportando) return;
    let vivo = true;
    const consultar = () =>
      verExportacion(identificador)
        .then((p) => {
          // El servidor ya no retrocede; aquí tampoco, aunque dos respuestas lleguen cruzadas.
          if (vivo && p) setProgresoExportacion((previo) => (previo && previo.porcentaje > p.porcentaje ? previo : p));
        })
        .catch(() => undefined); // un fallo al consultar no interrumpe la exportación
    const temporizador = setInterval(() => void consultar(), intervaloExportacionMs);
    return () => {
      vivo = false;
      clearInterval(temporizador);
    };
  }, [exportando, identificador, intervaloExportacionMs]);

  const enviar = async (decision: PeticionDecision): Promise<boolean> => {
    setOcupado(true);
    setError(null);
    if (decision.accion === "aprobar") {
      setProgresoExportacion(null);
      setExportando(true);
    }
    try {
      setVista(await decidir(identificador, decision));
      return true;
    } catch (e) {
      setError((e as Error).message);
      // Un 409 suele indicar que el estado cambió: se vuelve a leer para no mostrar botones obsoletos.
      if (e instanceof ErrorApi && e.estado === 409) refrescar().catch(() => undefined);
      return false;
    } finally {
      setExportando(false);
      setOcupado(false);
    }
  };

  /** Rehace carta, resumen y CV de esta oferta: el servidor descarta las versiones y el historial actuales. */
  const regenerar = async () => {
    if (!vista?.oferta) return;
    setConfirmandoRegenerar(false);
    setOcupado(true);
    setError(null);
    try {
      await generar({ numeros: [vista.oferta.numero], rehacer: true });
      setBorrador(null);
      await refrescar();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setOcupado(false);
    }
  };

  /** Rearma el CV con otro enfoque, sin LLM (RF-86); sale de la edición porque la selección manual se pierde. */
  const cambiarEnfoque = async (id: string) => {
    setEnfoquePendiente(null);
    if (await enviar({ accion: "enfoque", enfoque: id })) setBorrador(null);
  };

  if (error && !vista) {
    return (
      <section>
        <p className="error" role="alert">
          {error}
        </p>
        <a href="#/">← Volver a los resultados</a>
      </section>
    );
  }
  if (!vista) return <p role="status">Cargando la oferta…</p>;
  if (!vista.oferta) {
    return (
      <section>
        <p className="aviso">Esta oferta todavía no tiene datos para mostrar.</p>
        <a href="#/">← Volver a los resultados</a>
      </section>
    );
  }

  const oferta = vista.oferta;
  const soloLectura = vista.estado === null;
  const editando = borrador !== null;

  const empezarEdicion = () =>
    setBorrador({ carta: vista.carta?.texto ?? "", alternativa: vista.carta_alternativa?.texto ?? "", resumen: vista.resumen?.texto ?? "", cv: vista.cv ? copiaCV(vista.cv) : null });

  const quitarElemento = (clave: ClaveSeccion, id: string) =>
    setBorrador((b) => {
      if (!b?.cv) return b;
      const cv = copiaCV(b.cv);
      cv[clave] = cv[clave].filter((x) => x !== id);
      if (clave === "experiencia") {
        delete cv.tareas[id];
        cv.compactos = cv.compactos.filter((x) => x !== id);
      }
      return { ...b, cv };
    });

  const quitarTarea = (id: string, indice: number) =>
    setBorrador((b) => {
      if (!b?.cv) return b;
      const cv = copiaCV(b.cv);
      cv.tareas[id] = (cv.tareas[id] ?? []).filter((i) => i !== indice);
      return { ...b, cv };
    });

  const anadirElemento = (clave: ClaveSeccion, id: string) =>
    setBorrador((b) => {
      if (!b?.cv || b.cv[clave].includes(id)) return b;
      const cv = copiaCV(b.cv);
      cv[clave] = [...cv[clave], id];
      return { ...b, cv };
    });

  /** Si el borrador cambia algo del CV (elementos o tareas) respecto al guardado. */
  const cvCambiado = (b: Borrador): boolean => {
    if (!vista.cv || !b.cv) return false;
    const huella = (cv: CVArmado) =>
      JSON.stringify([...CLAVES.map((c) => cv[c]), cv.tareas, cv.titular_editado ?? null, cv.sin_titular ?? false, cv.competencias_marcadas ?? []]);
    return huella(vista.cv) !== huella(b.cv);
  };

  /** Hay algo que el cambio de enfoque descartaría: ediciones sin guardar o elementos quitados/añadidos ya guardados. */
  const hayCambiosManuales = (): boolean =>
    vista.historial_cv.length > 0 ||
    // Con textos fijos, cambiar el enfoque también rehace la carta y el resumen (CP-259).
    (!!vista.textos_fijos &&
      [vista.carta, vista.carta_alternativa, vista.resumen].some((d) => d?.versiones.at(-1)?.origen === "usuario")) ||
    (borrador !== null &&
      (borrador.carta !== (vista.carta?.texto ?? "") ||
        borrador.alternativa !== (vista.carta_alternativa?.texto ?? "") ||
        borrador.resumen !== (vista.resumen?.texto ?? "") ||
        cvCambiado(borrador)));

  const alElegirEnfoque = (id: string) => {
    if (id === vista.cv?.enfoque) return;
    if (hayCambiosManuales()) setEnfoquePendiente(id);
    else void cambiarEnfoque(id);
  };

  const cambiarCV = (cambio: (cv: CVArmado) => void) =>
    setBorrador((b) => {
      if (!b?.cv) return b;
      const cv = copiaCV(b.cv);
      cambio(cv);
      return { ...b, cv };
    });

  const guardar = async () => {
    if (!borrador || !vista) return;
    const decisiones: PeticionDecision[] = [];
    if (borrador.carta !== (vista.carta?.texto ?? "")) {
      if (borrador.carta.trim() === "") return setError("El texto de la carta está vacío.");
      decisiones.push({ accion: "editar", destino: "carta", texto: borrador.carta });
    }
    if (vista.carta_alternativa && borrador.alternativa !== (vista.carta_alternativa.texto ?? "")) {
      if (borrador.alternativa.trim() === "") return setError("El texto de la carta alternativa está vacío.");
      decisiones.push({ accion: "editar", destino: "carta_alternativa", texto: borrador.alternativa });
    }
    const resumenCambiado = borrador.resumen !== (vista.resumen?.texto ?? "");
    const cambioCV = cvCambiado(borrador);
    if (resumenCambiado && borrador.resumen.trim() === "") return setError("El texto del resumen está vacío.");
    if (resumenCambiado || cambioCV) {
      decisiones.push({
        accion: "editar",
        ...(resumenCambiado ? { destino: "resumen" as const, texto: borrador.resumen } : {}),
        ...(cambioCV && borrador.cv ? { cv: borrador.cv } : {}),
      });
    }
    if (decisiones.length === 0) return setError("No hay cambios que guardar.");
    for (const d of decisiones) {
      if (!(await enviar(d))) return;
    }
    setBorrador(null);
  };

  const alternativa = vista.carta_alternativa ?? null;
  const pestanas: { clave: Pestana; nombre: string }[] = [
    { clave: "carta", nombre: alternativa && vista.carta ? `Carta (${vista.carta.idioma})` : "Carta" },
    ...(alternativa ? [{ clave: "carta_alternativa" as const, nombre: `Carta alternativa (${alternativa.idioma})` }] : []),
    { clave: "cv", nombre: "CV" },
  ];
  const cartasActivas = [vista.carta, alternativa].filter((d) => d !== null && !d.descartada).length;
  const enRevision = vista.estado === "en_revision";

  /** Contenido de la pestaña de una carta (la principal o la alternativa): lectura con evidencia o editor. */
  const panelCarta = (doc: DocumentoVista | null, clave: "carta" | "carta_alternativa") => {
    const version = versionVigente(doc);
    const contenido =
      version && version.contenido !== null && (typeof version.contenido === "string" || "parrafos" in version.contenido) ? version.contenido : null;
    const alternativaClave = clave === "carta_alternativa";
    return (
      <>
        {doc?.descartada && (
          <p className="aviso">
            Carta descartada: no se exportará.{" "}
            {enRevision && (
              <button type="button" className="secundario" disabled={ocupado || editando} onClick={() => void enviar({ accion: "reabrir", destino: clave })}>
                Recuperar esta carta
              </button>
            )}
          </p>
        )}
        {editando ? (
          <label className="editor">
            {alternativaClave ? "Texto de la carta alternativa" : "Texto de la carta"}
            <textarea
              rows={16}
              value={alternativaClave ? borrador.alternativa : borrador.carta}
              onChange={(e) => setBorrador(alternativaClave ? { ...borrador, alternativa: e.target.value } : { ...borrador, carta: e.target.value })}
            />
          </label>
        ) : contenido ? (
          <CartaConEvidencia
            contenido={contenido}
            avisos={version?.avisos ?? []}
            evidencia={vista.evidencia}
            textoFijo={vista.textos_fijos && version?.origen === "redactor"}
          />
        ) : (
          <p>{generandose ? "La carta se está generando…" : "No hay una carta válida: edítala tú o pide cambios."}</p>
        )}
        {enRevision && alternativa && !doc?.descartada && cartasActivas > 1 && (
          <p>
            <button
              type="button"
              className="peligro"
              disabled={ocupado || editando}
              onClick={() => void enviar({ accion: "descartar", destino: clave })}
            >
              Descartar esta carta
            </button>
          </p>
        )}
      </>
    );
  };

  return (
    <section aria-labelledby="titulo-revision" className="revision">
      <p>
        <a href="#/">← Volver a los resultados</a>
      </p>
      <h2 id="titulo-revision">
        {oferta.puesto.trim() || `(sin título) · oferta ${oferta.numero}`} · {oferta.empresa}
      </h2>
      <p>
        <span className={`color color-${oferta.color}`}>{NOMBRE_COLOR[oferta.color]}</span> Puntuación: {oferta.puntuacion}
      </p>

      {soloLectura ? (
        <p className="info" role="status">
          Detalle de solo lectura:{" "}
          {oferta.color === "verde" || oferta.color === "ambar"
            ? "esta oferta todavía no se ha generado; hazlo desde la pantalla de resultados."
            : "las ofertas rojas y grises no generan carta ni CV."}
        </p>
      ) : generandose ? (
        <p className="info" role="status">
          Estado: {vista.estado === "generando" ? "Generando" : "En cola"}. Esta pantalla se actualiza sola.
        </p>
      ) : (
        <p>
          Estado: {vista.estado ? NOMBRE_ESTADO[vista.estado] : ""}{" "}
          {!soloLectura && (
            <button type="button" className="secundario" disabled={ocupado || editando} onClick={() => setConfirmandoRegenerar(true)}>
              Regenerar
            </button>
          )}
        </p>
      )}
      {vista.motivo && vista.estado === "error" && <p className="error">{vista.motivo}</p>}
      {vista.estado === "aprobada" && vista.fecha_aprobacion && (
        <p>
          Aprobada el {vista.fecha_aprobacion}. <a href="#/exportados">Ver documentos exportados</a>
        </p>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <div className="rejilla-revision">
        <OfertaResaltada oferta={oferta} />

        {!soloLectura && (
          <section aria-label="Documento" className="zona">
            <div role="tablist" aria-label="Documento" className="pestanas">
              {pestanas.map((p) => (
                <button
                  key={p.clave}
                  type="button"
                  role="tab"
                  aria-selected={pestana === p.clave}
                  className={pestana === p.clave ? "pestana activa" : "pestana"}
                  onClick={() => setPestana(p.clave)}
                >
                  {p.nombre}
                </button>
              ))}
            </div>
            <div role="tabpanel">
              {pestana === "carta" && panelCarta(vista.carta, "carta")}
              {pestana === "carta_alternativa" && alternativa && panelCarta(alternativa, "carta_alternativa")}
              {pestana === "cv" &&
                (vista.cv ? (
                  <>
                    {editando && (
                      <label className="editor">
                        Resumen del CV
                        <textarea rows={4} value={borrador.resumen} onChange={(e) => setBorrador({ ...borrador, resumen: e.target.value })} />
                      </label>
                    )}
                    <VistaCV
                      textos={vista.textos_cv}
                      cv={vista.cv}
                      borrador={borrador?.cv ?? null}
                      alQuitar={quitarElemento}
                      alQuitarTarea={quitarTarea}
                      elementosPerfil={vista.elementos_perfil}
                      alAnadir={anadirElemento}
                      enfoque={{
                        enfoques: vista.enfoques ?? [],
                        competenciasSugeridas: vista.competencias_sugeridas ?? [],
                        titularBase: vista.titular_base ?? null,
                        puedeCambiarEnfoque: enRevision && !ocupado,
                        alCambiarEnfoque: alElegirEnfoque,
                        alCambiarTitular: (texto) => cambiarCV((cv) => void (cv.titular_editado = texto)),
                        alCambiarSinTitular: (activo) => cambiarCV((cv) => void (cv.sin_titular = activo)),
                        alAlternarCompetencia: (texto) =>
                          cambiarCV((cv) => {
                            const marcadas = cv.competencias_marcadas ?? [];
                            cv.competencias_marcadas = marcadas.includes(texto) ? marcadas.filter((c) => c !== texto) : [...marcadas, texto];
                          }),
                      }}
                    />
                  </>
                ) : (
                  <p>{generandose ? "El CV se está generando…" : "Todavía no hay CV."}</p>
                ))}
              {editando && (
                <div className="botones">
                  <button type="button" onClick={() => void guardar()} disabled={ocupado}>
                    Guardar cambios
                  </button>
                  <button type="button" className="secundario" onClick={() => setBorrador(null)} disabled={ocupado}>
                    Cancelar edición
                  </button>
                </div>
              )}
            </div>
          </section>
        )}

        {!soloLectura && <PanelLateral vista={vista} />}
        {soloLectura && oferta.avisos.length > 0 && (
          <aside className="panel" aria-label="Avisos de la oferta">
            <h3>Avisos de la oferta</h3>
            <ul>
              {oferta.avisos.map((a, i) => (
                <li key={i}>{a.mensaje}</li>
              ))}
            </ul>
          </aside>
        )}
      </div>

      {exportando && (
        <BarraProgreso
          etiqueta="Progreso de la exportación"
          progreso={progresoExportacion ?? { paso: "Preparando la exportación", paso_numero: 0, pasos_total: 4, segundos: 0, porcentaje: 0 }}
        />
      )}

      {!soloLectura && <Acciones vista={vista} ocupado={ocupado} editando={editando} alEditar={empezarEdicion} alDecidir={enviar} />}

      {enfoquePendiente !== null && (
        <div
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="titulo-enfoque"
          className="dialogo"
          onKeyDown={(e) => {
            if (e.key === "Escape") setEnfoquePendiente(null);
          }}
        >
          <h3 id="titulo-enfoque">¿Cambiar el enfoque del CV?</h3>
          <p>El CV se armará de nuevo con las reglas del nuevo enfoque y se perderán las ediciones manuales (elementos quitados o añadidos, titular y competencias marcadas). {vista.textos_fijos ? "La carta y el resumen se montan de nuevo con los textos del perfil." : "El resumen se mantiene."}</p>
          <div className="botones">
            <button type="button" onClick={() => void cambiarEnfoque(enfoquePendiente)} disabled={ocupado}>
              Confirmar
            </button>
            <button type="button" className="secundario" autoFocus onClick={() => setEnfoquePendiente(null)}>
              Cancelar
            </button>
          </div>
        </div>
      )}

      {confirmandoRegenerar && (
        <div
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="titulo-regenerar"
          className="dialogo"
          onKeyDown={(e) => {
            if (e.key === "Escape") setConfirmandoRegenerar(false);
          }}
        >
          <h3 id="titulo-regenerar">¿Regenerar esta oferta?</h3>
          <p>Se descartarán las versiones actuales y se generará de nuevo.</p>
          <div className="botones">
            <button type="button" onClick={() => void regenerar()} disabled={ocupado}>
              Confirmar
            </button>
            <button type="button" className="secundario" autoFocus onClick={() => setConfirmandoRegenerar(false)}>
              Cancelar
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
