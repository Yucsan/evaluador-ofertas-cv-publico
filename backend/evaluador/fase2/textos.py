"""Carta y resumen con los textos fijos del perfil, sin LLM (D50, RF-100 y RF-101)."""

from evaluador.config import Config
from evaluador.fase2.cv import ordenar_proyectos
from evaluador.fase2.enfoques import enfoque_por_id, secciones_del_enfoque
from evaluador.fase2.idioma import Idioma, detectar_idioma
from evaluador.fase2.modelos import Documento, OfertaFase2, Version
from evaluador.fase2.redaccion import firma
from evaluador.modelos import Aviso, Perfil
from evaluador.texto import normalizar

ENFOQUE_DE_RESERVA = "desarrollo"
MAX_PROYECTOS_CARTA = 2
MODELO = "textos fijos"
# Lo que se pone en `{empresa}` y `{puesto}` cuando la oferta no los trae.
SIN_EMPRESA = {"es": "su empresa", "en": "your company"}
SIN_PUESTO = {"es": "ofertado", "en": "advertised"}


def idioma_textos(oferta: OfertaFase2, config: Config) -> tuple[Idioma, list[Aviso]]:
    """`en` si la oferta está en inglés; si no, `es` (RF-101). Respeta el idioma forzado por configuración."""
    if config.idioma_forzado:
        return config.idioma_forzado, []
    idioma, avisos = detectar_idioma(oferta.texto)
    # El aviso de idioma indeterminado habla de una carta alternativa que aquí no existe.
    return ("en" if idioma == "en" else "es"), [a for a in avisos if a.codigo == "idioma_no_soportado"]


def textos_fijos(
    oferta: OfertaFase2, perfil: Perfil, enfoque_id: str | None, config: Config | None = None
) -> tuple[str, str | None, Idioma]:
    """`(carta sin firma, resumen o None, idioma)` para una oferta y el enfoque de su CV."""
    textos = perfil.textos
    assert textos is not None
    idioma, _ = idioma_textos(oferta, config or Config())
    enfoque = enfoque_por_id(perfil, enfoque_id)
    empresa = oferta.empresa.strip()
    sin_empresa = normalizar(empresa) in ("", "desconocida")
    puesto = oferta.puesto.strip() or SIN_PUESTO[idioma]

    def rellenar(texto: str) -> str:
        return texto.replace("{puesto}", puesto).replace("{empresa}", SIN_EMPRESA[idioma] if sin_empresa else empresa)

    bloques = [
        getattr(textos.saludo_sin_empresa if sin_empresa else textos.saludo, idioma),
        getattr(textos.apertura, idioma),
    ]
    presentacion = textos.presentacion.get(enfoque_id or "") or textos.presentacion.get(ENFOQUE_DE_RESERVA)
    if presentacion is not None:
        bloques.append(getattr(presentacion, idioma))
    if "proyectos" in secciones_del_enfoque(enfoque):
        parrafos = [getattr(p.carta, idioma) for p in ordenar_proyectos(perfil, oferta) if p.carta is not None]
        bloques += [p for p in parrafos if p][:MAX_PROYECTOS_CARTA]
    bloques += [getattr(textos.cierre, idioma), getattr(textos.despedida, idioma)]
    resumen = textos.resumen.get(enfoque_id or ENFOQUE_DE_RESERVA)
    texto_resumen = rellenar(getattr(resumen, idioma)) if resumen is not None else None
    return "\n\n".join(rellenar(b.strip()) for b in bloques), texto_resumen, idioma


def documentos_fijos(
    oferta: OfertaFase2,
    perfil: Perfil,
    enfoque_id: str | None,
    config: Config,
    fecha: str,
    previos: dict[str, Documento | None],
) -> dict[str, Documento]:
    """La carta, el resumen y, si ya existía, la alternativa, con una versión nueva de los textos fijos.

    Sin texto de resumen para el enfoque, el documento queda `fallida`: el CV sale sin resumen y se puede escribir.
    """
    idioma, _ = idioma_textos(oferta, config)
    resultado: dict[str, Documento] = {}
    for tipo in ("carta", "carta_alternativa", "resumen"):
        previo = previos.get(tipo)
        if tipo == "carta_alternativa" and previo is None:
            continue
        propio = previo.idioma if tipo == "carta_alternativa" and previo else idioma
        en_ese_idioma = config.model_copy(update={"idioma_forzado": propio})
        carta, resumen, _ = textos_fijos(oferta, perfil, enfoque_id, en_ese_idioma)
        doc = previo or Documento(tipo=tipo, estado="lista", idioma=propio)  # type: ignore[arg-type]
        doc.idioma, doc.modelo, doc.prompt = propio, MODELO, ""
        if tipo == "resumen":
            contenido = resumen or ""
            avisos: list[Aviso] = []
        else:
            nombre, avisos = firma(perfil)
            contenido = f"{carta}\n\n{nombre}" if nombre else carta
        if contenido:
            doc.estado, doc.motivo = "lista", None
        else:
            motivo = f"no hay texto de resumen para el enfoque «{enfoque_id or ENFOQUE_DE_RESERVA}»"
            doc.estado, doc.motivo = "fallida", motivo
        doc.versiones.append(
            Version(numero=len(doc.versiones) + 1, origen="redactor", fecha=fecha, contenido=contenido, avisos=avisos)
        )
        resultado[tipo] = doc
    return resultado
