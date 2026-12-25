import { type FormEvent, useEffect, useState } from "react";
import { anadirProyecto, borrarProyecto, editarProyecto, ErrorApi, listarProyectos, recargarPerfil } from "../api";
import type { DatosProyectos, FichaProyecto, TecnologiaNueva } from "../tipos";

const NIVELES = ["basico", "intermedio", "avanzado"];
const AREAS = ["programacion", "web", "bases_de_datos", "datos", "despliegue", "ia", "diseno", "otras"];

/** El formulario tal como se escribe: año y mes como texto y los puntos uno por línea. */
type Borrador = Omit<FichaProyecto, "id" | "anio" | "mes" | "cv_es" | "cv_en"> & {
  id: string | null;
  anio: string;
  mes: string;
  cv_es: string;
  cv_en: string;
  nuevas: TecnologiaNueva[];
};

const VACIO: Borrador = {
  id: null,
  nombre: "",
  nombre_en: "",
  anio: "",
  mes: "",
  url: "",
  descripcion: "",
  cv_es: "",
  cv_en: "",
  carta_es: "",
  carta_en: "",
  tecnologias: [],
  destacado: false,
  nuevas: [],
};

const aBorrador = (p: FichaProyecto): Borrador => ({
  ...p,
  anio: String(p.anio),
  mes: p.mes ? String(p.mes) : "",
  cv_es: p.cv_es.join("\n"),
  cv_en: p.cv_en.join("\n"),
  nuevas: [],
});

const lineas = (texto: string) => texto.split("\n").map((l) => l.trim()).filter(Boolean);
const numero = (texto: string) => (texto.trim() ? Number(texto) : null);

type CampoTexto = "nombre" | "nombre_en" | "anio" | "mes" | "url" | "descripcion" | "cv_es" | "cv_en" | "carta_es" | "carta_en";

const CAMPOS: { campo: CampoTexto; etiqueta: string; largo?: boolean }[] = [
  { campo: "nombre", etiqueta: "Nombre" },
  { campo: "nombre_en", etiqueta: "Nombre en inglés" },
  { campo: "anio", etiqueta: "Año" },
  { campo: "mes", etiqueta: "Mes (opcional, 1 a 12)" },
  { campo: "url", etiqueta: "Enlace (opcional)" },
  { campo: "descripcion", etiqueta: "Descripción", largo: true },
  { campo: "cv_es", etiqueta: "Puntos del CV (español, uno por línea)", largo: true },
  { campo: "cv_en", etiqueta: "Puntos del CV (inglés, uno por línea)", largo: true },
  { campo: "carta_es", etiqueta: "Párrafo de la carta (español)", largo: true },
  { campo: "carta_en", etiqueta: "Párrafo de la carta (inglés)", largo: true },
];

function Formulario({
  inicial,
  tecnologias,
  ocupado,
  alGuardar,
  alCancelar,
}: {
  inicial: Borrador;
  tecnologias: DatosProyectos["tecnologias"];
  ocupado: boolean;
  alGuardar: (b: Borrador) => void;
  alCancelar: () => void;
}) {
  const [b, setB] = useState(inicial);
  const [nueva, setNueva] = useState<TecnologiaNueva>({ nombre: "", nivel: "basico", area: "programacion" });

  const marcar = (id: string, si: boolean) =>
    setB({ ...b, tecnologias: si ? [...b.tecnologias, id] : b.tecnologias.filter((t) => t !== id) });

  function anadirTecnologia() {
    if (!nueva.nombre.trim()) return;
    setB({ ...b, nuevas: [...b.nuevas, { ...nueva, nombre: nueva.nombre.trim() }] });
    setNueva({ ...nueva, nombre: "" });
  }

  function enviar(e: FormEvent) {
    e.preventDefault();
    // Una tecnología escrita sin pulsar «Añadir» también se guarda.
    const nombre = nueva.nombre.trim();
    alGuardar(nombre ? { ...b, nuevas: [...b.nuevas, { ...nueva, nombre }] } : b);
  }

  return (
    <form className="zona formulario-proyecto" aria-label="Proyecto" onSubmit={enviar}>
      <h3>{inicial.id ? "Editar proyecto" : "Proyecto nuevo"}</h3>
      {CAMPOS.map(({ campo, etiqueta, largo }) => (
        <label key={campo}>
          {etiqueta}
          {largo ? (
            <textarea rows={3} value={b[campo]} onChange={(e) => setB({ ...b, [campo]: e.target.value })} />
          ) : (
            <input
              type={campo === "anio" || campo === "mes" ? "number" : "text"}
              value={b[campo]}
              onChange={(e) => setB({ ...b, [campo]: e.target.value })}
            />
          )}
        </label>
      ))}
      <fieldset>
        <legend>Tecnologías</legend>
        {tecnologias.map((t) => (
          <label key={t.id} className="casilla">
            <input type="checkbox" checked={b.tecnologias.includes(t.id)} onChange={(e) => marcar(t.id, e.target.checked)} />
            {t.nombre}
          </label>
        ))}
        {b.nuevas.map((t, i) => (
          <span key={`${t.nombre}-${i}`} className="casilla">
            {t.nombre} (nueva, {t.nivel}, {t.area})
            <button type="button" className="secundario" onClick={() => setB({ ...b, nuevas: b.nuevas.filter((_, j) => j !== i) })}>
              Quitar
            </button>
          </span>
        ))}
      </fieldset>
      <fieldset>
        <legend>Tecnología nueva</legend>
        <label>
          Nombre de la tecnología nueva
          <input value={nueva.nombre} onChange={(e) => setNueva({ ...nueva, nombre: e.target.value })} />
        </label>
        <label>
          Nivel
          <select value={nueva.nivel} onChange={(e) => setNueva({ ...nueva, nivel: e.target.value })}>
            {NIVELES.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        <label>
          Área
          <select value={nueva.area} onChange={(e) => setNueva({ ...nueva, area: e.target.value })}>
            {AREAS.map((a) => (
              <option key={a}>{a}</option>
            ))}
          </select>
        </label>
        <button type="button" onClick={anadirTecnologia}>
          Añadir tecnología
        </button>
      </fieldset>
      <label className="casilla">
        <input type="checkbox" checked={b.destacado} onChange={(e) => setB({ ...b, destacado: e.target.checked })} />
        Destacado
      </label>
      <div className="botones">
        <button type="submit" disabled={ocupado}>
          Guardar
        </button>
        <button type="button" className="secundario" onClick={alCancelar}>
          Cancelar
        </button>
      </div>
    </form>
  );
}

export default function Proyectos() {
  const [datos, setDatos] = useState<DatosProyectos | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [borrador, setBorrador] = useState<Borrador | null>(null);
  const [porBorrar, setPorBorrar] = useState<FichaProyecto | null>(null);
  const [ocupado, setOcupado] = useState(false);

  async function pedir(accion: () => Promise<DatosProyectos>, alTerminar?: () => void) {
    setOcupado(true);
    try {
      setDatos(await accion());
      setError(null);
      alTerminar?.();
    } catch (e) {
      setError(e instanceof ErrorApi ? e.message : "No se pudo completar la operación.");
    } finally {
      setOcupado(false);
    }
  }

  useEffect(() => {
    void pedir(listarProyectos);
  }, []);

  function guardar(b: Borrador) {
    const { id, nuevas, ...campos } = b;
    const cuerpo = {
      ...campos,
      anio: numero(b.anio),
      mes: numero(b.mes),
      cv_es: lineas(b.cv_es),
      cv_en: lineas(b.cv_en),
      tecnologias_nuevas: nuevas,
    };
    void pedir(
      () => (id ? editarProyecto(id, cuerpo) : anadirProyecto(cuerpo)),
      () => setBorrador(null),
    );
  }

  return (
    <section aria-labelledby="titulo-proyectos">
      <h2 id="titulo-proyectos">Mis proyectos</h2>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="botones">
        <button type="button" disabled={!datos} onClick={() => setBorrador({ ...VACIO })}>
          Añadir proyecto
        </button>
        <button type="button" className="secundario" disabled={ocupado} onClick={() => void pedir(recargarPerfil)}>
          Recargar el perfil
        </button>
      </div>
      {borrador && datos && (
        <Formulario
          key={borrador.id ?? "nuevo"}
          inicial={borrador}
          tecnologias={datos.tecnologias}
          ocupado={ocupado}
          alGuardar={guardar}
          alCancelar={() => setBorrador(null)}
        />
      )}
      {!error && datos === null && <p>Cargando…</p>}
      {datos && (
        <ul className="exportados">
          {datos.proyectos.map((p) => (
            <li key={p.id} className="exportado">
              <h3>{p.nombre}</h3>
              <p>
                {p.mes ? `${String(p.mes).padStart(2, "0")}/${p.anio}` : p.anio}
                {p.destacado && " · Destacado"}
              </p>
              <div className="botones">
                <button type="button" onClick={() => setBorrador(aBorrador(p))}>
                  Editar
                </button>
                <button type="button" className="peligro" onClick={() => setPorBorrar(p)}>
                  Borrar
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {porBorrar && (
        <div className="dialogo" role="alertdialog" aria-label="Confirmar borrado">
          <p>¿Borrar el proyecto «{porBorrar.nombre}» del perfil?</p>
          <div className="botones">
            <button
              type="button"
              className="peligro"
              disabled={ocupado}
              onClick={() => {
                const { id } = porBorrar;
                setPorBorrar(null);
                if (borrador?.id === id) setBorrador(null);
                void pedir(() => borrarProyecto(id));
              }}
            >
              Sí, borrar
            </button>
            <button type="button" className="secundario" onClick={() => setPorBorrar(null)}>
              Cancelar
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
