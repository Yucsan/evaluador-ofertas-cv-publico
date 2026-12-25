"""Enfoques del CV por oferta (D46, RF-83 a RF-88; diseño_fase2 «Diseño de D46»).

Son funciones puras, sin LLM: el enfoque lo decide una puntuación por palabras clave y el usuario puede
cambiarlo. El enfoque determina el titular, el reparto de los puestos, las secciones y sus competencias.
"""

from evaluador.fase2.modelos import OfertaFase2
from evaluador.fase2.vocabulario import terminos_en_texto
from evaluador.modelos import Aviso, Enfoque, Perfil
from evaluador.texto import contiene_palabras, normalizar

ID_GENERAL = "general"
# Orden de RF-49 (sin «competencias»: en D44 no había y un enfoque sin `secciones` la mantiene fuera).
ORDEN_POR_DEFECTO = (
    "formacion",
    "tecnologias",
    "proyectos",
    "experiencia",
    "otras",
    "certificaciones",
    "idiomas",
)

# El enfoque `general` que añade la app si el perfil no define el suyo (RF-83).
ENFOQUE_GENERAL = Enfoque(
    id=ID_GENERAL,
    nombre="General",
    titular=None,
    principales=[],
    secciones=["experiencia", "competencias", "formacion", "tecnologias", "certificaciones", "idiomas"],
    tecnologias="relevantes",
    competencias_sugeridas=[
        "Trabajo en equipo",
        "Puntualidad",
        "Organización",
        "Responsabilidad",
        "Capacidad de aprendizaje",
        "Comunicación",
    ],
)


def enfoques_de(perfil: Perfil) -> list[Enfoque]:
    """Los enfoques del perfil más `general` si falta; `[]` si el perfil no tiene enfoques (RF-83)."""
    if not perfil.enfoques:
        return []
    if any(e.id == ID_GENERAL for e in perfil.enfoques):
        return list(perfil.enfoques)
    return [*perfil.enfoques, ENFOQUE_GENERAL]


def enfoque_por_id(perfil: Perfil, id_: str | None) -> Enfoque | None:
    """El enfoque con ese `id` (incluido `general`); `None` si no existe o el perfil no tiene enfoques."""
    return next((e for e in enfoques_de(perfil) if e.id == id_), None)


def secciones_del_enfoque(enfoque: Enfoque | None) -> tuple[str, ...]:
    """Las secciones del CV, en orden, que salen con este enfoque (sin enfoque, el orden de RF-49)."""
    if enfoque is None or enfoque.secciones is None:
        return ORDEN_POR_DEFECTO
    return tuple(enfoque.secciones)


def _coincide(texto_normalizado: str, palabras_clave: list[str]) -> bool:
    return any(contiene_palabras(texto_normalizado, normalizar(p)) for p in palabras_clave)


def puntuar_enfoque(enfoque: Enfoque, oferta: OfertaFase2, perfil: Perfil, vocabulario: list[str]) -> int:
    """Puntuación de RF-85: 3 por el puesto, 1 por requisito con palabra clave y 1 por requisito de tecnología."""
    puntos = 3 if _coincide(normalizar(oferta.puesto), enfoque.palabras_clave) else 0
    tecnologias = {t.id for t in perfil.tecnologias}
    for r in oferta.requisitos:
        if _coincide(normalizar(r.requisito.cita), enfoque.palabras_clave):
            puntos += 1
        elif enfoque.contar_tecnologias and (
            any(i in tecnologias for i in r.ids) or terminos_en_texto(r.requisito.cita, vocabulario)
        ):
            puntos += 1  # un requisito que ya sumó por palabra clave no suma dos veces
    return puntos


def detectar_enfoque(oferta: OfertaFase2, perfil: Perfil, vocabulario: list[str]) -> tuple[str, int]:
    """`(id del enfoque, puntuación)`: gana la puntuación más alta, y en empate el primero del perfil (RF-85).

    Si todos puntúan 0 se usa `general`. Sin enfoques en el perfil devuelve `("general", 0)`.
    """
    mejor, mejor_puntos = ID_GENERAL, 0
    for enfoque in perfil.enfoques:  # los del perfil; el `general` añadido por la app no puntúa
        puntos = puntuar_enfoque(enfoque, oferta, perfil, vocabulario)
        if puntos > mejor_puntos:
            mejor, mejor_puntos = enfoque.id, puntos
    return mejor, mejor_puntos


def competencias_sugeridas(enfoque: Enfoque | None, perfil: Perfil) -> list[str]:
    """Las del enfoque sin las que el perfil ya tiene con el mismo nombre o alias (RF-87).

    Solo se proponen si el enfoque lleva la sección `competencias`.
    """
    if enfoque is None or "competencias" not in secciones_del_enfoque(enfoque):
        return []
    del_perfil = {normalizar(n) for c in perfil.competencias for n in (c.nombre, *c.alias)}
    return [c for c in enfoque.competencias_sugeridas if normalizar(c) not in del_perfil]


def avisos_enfoques(perfil: Perfil) -> list[Aviso]:
    """Comprobaciones de RF-88. Son avisos: el perfil carga igualmente. Sin enfoques no hay avisos."""
    enfoques = enfoques_de(perfil)
    if not enfoques:
        return []
    avisos: list[Aviso] = []
    principales = {normalizar(p) for e in enfoques for p in e.principales}
    etiquetas_de_puestos = {normalizar(t) for p in perfil.experiencia for t in p.etiquetas}

    vistas: set[str] = set()
    for puesto in perfil.experiencia:
        for etiqueta in puesto.etiquetas:
            if normalizar(etiqueta) not in principales and normalizar(etiqueta) not in vistas:
                vistas.add(normalizar(etiqueta))
                avisos.append(
                    Aviso(
                        codigo="etiqueta_sin_enfoque",
                        mensaje=(
                            f"La etiqueta «{etiqueta}» de «{puesto.id}» no está en los principales de ningún enfoque."
                        ),
                    )
                )
    for enfoque in enfoques:
        for etiqueta in enfoque.principales:
            if normalizar(etiqueta) not in etiquetas_de_puestos:
                avisos.append(
                    Aviso(
                        codigo="principal_sin_puestos",
                        mensaje=(
                            f"La etiqueta «{etiqueta}» de los principales del enfoque «{enfoque.id}» "
                            "no tiene ningún puesto."
                        ),
                    )
                )
    for enfoque in enfoques:
        if enfoque.id != ID_GENERAL and not enfoque.palabras_clave and not enfoque.contar_tecnologias:
            avisos.append(
                Aviso(
                    codigo="enfoque_no_detectable",
                    mensaje=(
                        f"El enfoque «{enfoque.id}» no tiene palabras clave ni cuenta tecnologías: "
                        "solo se puede elegir a mano."
                    ),
                )
            )
    con_otra = [p.id for p in perfil.experiencia if p.otra]
    if con_otra:
        avisos.append(
            Aviso(
                codigo="otra_ignorado",
                mensaje=f"Con enfoques, `otra` no se usa (puestos: {', '.join(con_otra)}): usa etiquetas.",
            )
        )
    if perfil.contacto is not None and perfil.contacto.titular:
        avisos.append(
            Aviso(
                codigo="titular_ignorado",
                mensaje="Con enfoques, `contacto.titular` no se usa: el titular lo da cada enfoque.",
            )
        )
    for puesto in perfil.experiencia:
        if not puesto.etiquetas:
            avisos.append(
                Aviso(
                    codigo="puesto_sin_etiquetas",
                    mensaje=(
                        f"El puesto «{puesto.id}» no tiene etiquetas: "
                        "en los enfoques con principales irá a «Otras experiencias»."
                    ),
                )
            )
    return avisos
