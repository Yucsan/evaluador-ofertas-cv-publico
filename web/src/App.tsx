import { useEffect, useState } from "react";
import { verSesion } from "./api";
import NuevasOfertas from "./pantallas/NuevasOfertas";
import Exportados from "./pantallas/Exportados";
import Proyectos from "./pantallas/Proyectos";
import Resultados from "./pantallas/Resultados";
import Revision from "./pantallas/Revision";

/** Ruta actual a partir del hash: `#/`, `#/oferta/<id>`, `#/nuevas`, `#/exportados`, `#/proyectos`. */
export function rutaDeHash(hash: string): { pantalla: "resultados" | "oferta" | "nuevas" | "exportados" | "proyectos"; id?: string } {
  const limpio = hash.replace(/^#/, "");
  if (limpio === "/nuevas") return { pantalla: "nuevas" };
  if (limpio === "/exportados") return { pantalla: "exportados" };
  if (limpio === "/proyectos") return { pantalla: "proyectos" };
  const m = /^\/oferta\/(.+)$/.exec(limpio);
  if (m) return { pantalla: "oferta", id: decodeURIComponent(m[1]) };
  return { pantalla: "resultados" };
}

export default function App() {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const alCambiar = () => setHash(window.location.hash);
    window.addEventListener("hashchange", alCambiar);
    return () => window.removeEventListener("hashchange", alCambiar);
  }, []);
  // RF-116: si se abre la web sin ninguna evaluación, se empieza en «Nuevas ofertas».
  useEffect(() => {
    if (window.location.hash) return;
    verSesion()
      .then((s) => {
        if (!window.location.hash && s.falta.includes("resultados")) {
          window.location.hash = "#/nuevas";
          setHash("#/nuevas");
        }
      })
      .catch(() => undefined); // el error ya lo muestra Resultados
  }, []);
  const ruta = rutaDeHash(hash);

  return (
    <>
      <header className="cabecera">
        <h1>Evaluador de ofertas contra el CV</h1>
        <nav aria-label="Principal">
          <a href="#/" aria-current={ruta.pantalla === "resultados" ? "page" : undefined}>
            Resultados
          </a>
          <a href="#/nuevas" aria-current={ruta.pantalla === "nuevas" ? "page" : undefined}>
            Nuevas ofertas
          </a>
          <a href="#/exportados" aria-current={ruta.pantalla === "exportados" ? "page" : undefined}>
            Exportados
          </a>
          <a href="#/proyectos" aria-current={ruta.pantalla === "proyectos" ? "page" : undefined}>
            Mis proyectos
          </a>
        </nav>
      </header>
      <main>
        {ruta.pantalla === "resultados" && <Resultados />}
        {ruta.pantalla === "oferta" && ruta.id && <Revision key={ruta.id} identificador={ruta.id} />}
        {ruta.pantalla === "nuevas" && <NuevasOfertas />}
        {ruta.pantalla === "exportados" && <Exportados />}
        {ruta.pantalla === "proyectos" && <Proyectos />}
      </main>
    </>
  );
}
