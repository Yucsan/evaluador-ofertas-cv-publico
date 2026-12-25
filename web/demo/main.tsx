// Entrada de la demo pública: la misma aplicación, con un servidor simulado en el navegador (specs/demo.md).
import { instalarServidorDemo } from "./servidor";
import "./demo.css";

const REPO = "https://github.com/Yucsan/evaluador-ofertas-cv-publico";

document.getElementById("aviso-demo")!.innerHTML = `
  <p><strong>Demo con datos ficticios y respuestas grabadas</strong> del modelo qwen3.5:9b. Pulsa «Generar» para ver las cartas;
  al recargar la página, todo vuelve al principio.</p>
  <p><a href="${REPO}/issues/new?template=probar-oferta.yml">Pruébalo con tu oferta</a> (se evalúa de verdad, necesita cuenta de GitHub)
  · <a href="${REPO}">Código</a></p>`;

instalarServidorDemo();
void import("../src/main");
