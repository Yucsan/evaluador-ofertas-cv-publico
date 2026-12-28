"""Evalúa la oferta pegada en una issue contra el perfil ficticio y escribe el comentario (specs/demo.md).

El cuerpo de la issue llega en la variable `ISSUE_BODY`: es texto de un desconocido y solo se trata como texto.

    python backend/scripts/probar_issue.py comentario.md
"""

import os
import re
import sys
from datetime import date
from pathlib import Path

from evaluador.config import Config, resolver_modelo, resolver_url
from evaluador.ejecucion import evaluar_ofertas
from evaluador.llm import ErrorOllama, OllamaLLM
from evaluador.modelos import OfertaEvaluada, OfertaSeparada, Perfil, Separacion
from evaluador.perfil import cargar_perfil
from evaluador.salida import EMOJI, NOMBRE_COLOR
from evaluador.semaforo import huecos, parciales

PERFIL = Path(__file__).resolve().parents[2] / "data" / "ejemplos" / "perfil_ejemplo.yaml"
TITULO_CAMPO = "### Texto de la oferta"
MINIMO, MAXIMO = 100, 12000
ANCHO_CERO = chr(0x200B)  # rompe menciones y enlaces sin que se vea
AVISO = (
    "_Comparada con un perfil **inventado** ([perfil_ejemplo.yaml](../blob/main/data/ejemplos/perfil_ejemplo.yaml)), "
    "no con el tuyo. El color lo decide el código con reglas fijas, no el modelo._"
)


def texto_de_la_issue(cuerpo: str) -> str:
    """El contenido del campo del formulario; sin formulario, el cuerpo entero."""
    cuerpo = cuerpo.replace("\r\n", "\n")
    if TITULO_CAMPO in cuerpo:
        cuerpo = cuerpo.split(TITULO_CAMPO, 1)[1]
    texto = cuerpo.strip()
    return "" if texto == "_No response_" else texto


def limpiar(texto: str) -> str:
    """Texto ajeno en una línea y sin efectos en Markdown: ni menciones, ni enlaces, ni HTML."""
    texto = " ".join(texto.split())
    texto = texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    texto = re.sub(r"([\\`*_\[\]|#~!])", r"\\\1", texto)
    for marca, rota in (("@", "@" + ANCHO_CERO), ("://", ":" + ANCHO_CERO + "//"), ("www.", "www" + ANCHO_CERO + ".")):
        texto = texto.replace(marca, rota)
    return texto


def comentario(evaluada: OfertaEvaluada, perfil: Perfil) -> str:
    extraida = evaluada.comparada.extraida
    nombres = {e.id: e.nombre for _, _, e in perfil.elementos()}
    if evaluada.color == "gris":
        motivo = evaluada.comparada.motivo or extraida.motivo or "no se han encontrado requisitos en el texto"
        return f"## ⚪ Sin evaluar\n\n{limpiar(motivo)}\n\n{AVISO}\n"

    lineas = [f"## {EMOJI[evaluada.color]} {NOMBRE_COLOR[evaluada.color]} · {evaluada.puntuacion}/100", ""]
    if extraida.puesto:
        lineas += [f"**Puesto detectado:** {limpiar(extraida.puesto)}", ""]

    def bloque(titulo: str, elementos: list[str]) -> None:
        if elementos:
            lineas.extend([f"### {titulo}", "", *(f"- {e}" for e in elementos), ""])

    def cita(r) -> str:
        return f"«{limpiar(r.requisito.cita)}» ({r.requisito.tipo})"

    bloque(
        "✅ Cumple",
        [
            f"{cita(r)} — {', '.join(nombres.get(i, i) for i in r.ids)}"
            for r in evaluada.comparada.requisitos
            if r.estado == "cumple"
        ],
    )
    bloque("🟨 Parcial", [f"{cita(r)}: {limpiar(r.justificacion)}" for r in parciales(evaluada)])
    bloque("❌ Huecos", [cita(r) for r in huecos(evaluada)])
    lineas.append(AVISO)
    return "\n".join(lineas) + "\n"


def responder(cuerpo: str, llm, config: Config, perfil: Perfil, hoy: date) -> str:
    texto = texto_de_la_issue(cuerpo)
    if not MINIMO <= len(texto) <= MAXIMO:
        return (
            f"No he evaluado nada: el texto tiene {len(texto)} caracteres y tiene que tener entre {MINIMO} "
            f"y {MAXIMO}. Abre otra issue con el texto de una sola oferta.\n"
        )
    # Toda la issue es una sola oferta: no se separa por cabeceras ni guiones.
    separacion = Separacion(ofertas=[OfertaSeparada(numero=1, empresa="Desconocida", url=None, texto=texto)])
    [evaluada] = evaluar_ofertas(separacion, perfil, config, llm, hoy, lambda *_: None)
    return comentario(evaluada, perfil)


def main() -> int:
    config = Config()
    llm = OllamaLLM(resolver_modelo(None, config), resolver_url(None), config.num_ctx, config.num_predict)
    try:
        llm.comprobar()
        salida = responder(os.environ["ISSUE_BODY"], llm, config, cargar_perfil(PERFIL), date.today())
    except ErrorOllama as error:
        print(error, file=sys.stderr)
        return 1
    Path(sys.argv[1]).write_text(salida, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
