"""CV adaptado a la oferta, por código (RF-49, RF-52, RF-53 y RF-56; diseño §4.6).

Son funciones puras: `armar_cv` elige y ordena elementos del perfil (solo `id`) y `textos_cv`
los convierte en el texto que usan el .docx y la vista previa de la web. Nunca se añade un texto
que no esté en el perfil, salvo el resumen, que se pasa ya redactado.
"""

import re
from datetime import date

from evaluador.config import Config
from evaluador.fase2.enfoques import (
    ID_GENERAL,
    detectar_enfoque,
    enfoque_por_id,
    secciones_del_enfoque,
)
from evaluador.fase2.idioma import Idioma, detectar_idioma
from evaluador.fase2.modelos import CVArmado, OfertaFase2
from evaluador.fase2.vocabulario import cargar_vocabulario
from evaluador.modelos import Aviso, ElementoBase, Enfoque, Experiencia, Formacion, Perfil, Proyecto, Tecnologia
from evaluador.texto import contiene_palabras, normalizar

_ORDEN_NIVEL = {"avanzado": 0, "intermedio": 1, "basico": 2}

TITULOS = {
    "es": {
        "resumen": "Resumen profesional",
        "formacion": "Formación",
        "tecnologias": "Competencias técnicas",
        "competencias": "Competencias",
        "proyectos": "Proyectos",
        "experiencia": "Experiencia",
        "otras": "Otras experiencias",
        "certificaciones": "Certificaciones",
        "idiomas": "Idiomas",
    },
    "en": {
        "resumen": "Professional summary",
        "formacion": "Education",
        "tecnologias": "Technical skills",
        "competencias": "Skills",
        "proyectos": "Projects",
        "experiencia": "Experience",
        "otras": "Other experience",
        "certificaciones": "Certifications",
        "idiomas": "Languages",
    },
}
# Áreas de las competencias técnicas, en el orden fijo de RF-80.
AREAS = {
    "es": {
        "programacion": "Programación",
        "web": "Desarrollo web",
        "bases_de_datos": "Bases de datos",
        "datos": "Datos",
        "despliegue": "Despliegue y herramientas",
        "ia": "Inteligencia artificial",
        "diseno": "Diseño y multimedia",
        "otras": "Otras herramientas",
    },
    "en": {
        "programacion": "Programming",
        "web": "Web development",
        "bases_de_datos": "Databases",
        "datos": "Data",
        "despliegue": "Deployment and tools",
        "ia": "Artificial intelligence",
        "diseno": "Design and multimedia",
        "otras": "Other tools",
    },
}
MESES = {
    "es": ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"],
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
}
ACTUAL = {"es": "actualidad", "en": "Present"}
# Secciones del CV con id de elemento del perfil y la sección del perfil de la que salen.
SECCIONES_CV = {
    "experiencia": "experiencia",
    "otras": "experiencia",
    "proyectos": "proyectos",
    "tecnologias": "tecnologias",
    "formacion": "formacion",
    "certificaciones": "certificaciones",
    "idiomas": "idiomas",
}
MAX_TECNOLOGIAS_TITULAR = 3
# CV con textos fijos: versión de partida y topes al ampliar o recortar para que quepa en 1 página (D51, RF-107).
MIN_PROYECTOS_FIJOS = 3
PROYECTOS_FIJOS = 4
MAX_PROYECTOS_FIJOS = 5
PUNTOS_FIJOS = 2
MAX_PUNTOS_FIJOS = 3
MAX_TAREAS_FIJAS = 3
MAX_TECNOLOGIAS_FIJAS = 24
DE_PARTIDA = 2  # posición de la versión de partida en `versiones_cv`


class Linea(str):
    """Línea del CV con lo que necesita el diseño en color (RF-108). Se compara y serializa como su texto.

    Con `fecha`, el .docx pone `izquierda` y la fecha alineada a la derecha. `negrita` es el principio de la
    línea que va en negrita y `enlaces`, pares `(texto visible, dirección)`.
    """

    def __new__(
        cls,
        texto: str,
        *,
        izquierda: str = "",
        fecha: str = "",
        negrita: str = "",
        cursiva: bool = False,
        enlaces: tuple[tuple[str, str], ...] = (),
    ):
        linea = super().__new__(cls, texto)
        linea.izquierda, linea.fecha = izquierda or texto, fecha
        linea.negrita, linea.cursiva, linea.enlaces = negrita, cursiva, enlaces
        return linea


def _enlace(url: str) -> tuple[str, str]:
    """`(texto visible sin https://, dirección completa)`."""
    visible = re.sub(r"^https?://", "", url)
    return visible, url if visible != url else f"https://{url}"


def _tr(elemento, campo: str, idioma: Idioma):
    """El campo traducido (`en.<campo>`) si la oferta está en inglés y existe; si no, el de siempre (RF-106)."""
    traducido = getattr(elemento.en, campo, None) if idioma == "en" and elemento.en else None
    return traducido or getattr(elemento, campo)


def version_de_partida(cv: CVArmado) -> int:
    """La versión de `versiones_cv` que se ve en la vista previa: con más de 4 proyectos, la que los lleva todos."""
    return DE_PARTIDA - 1 if len(cv.proyectos) > PROYECTOS_FIJOS else DE_PARTIDA


def _proyectos_posibles(cv: CVArmado, perfil: Perfil, oferta: OfertaFase2) -> list[str]:
    """Los proyectos que pueden salir: los del CV y, si el usuario no ha cambiado la lista, el quinto."""
    ordenados = [p.id for p in ordenar_proyectos(perfil, oferta)]
    return ordenados[:MAX_PROYECTOS_FIJOS] if cv.proyectos == ordenados[:PROYECTOS_FIJOS] else list(cv.proyectos)


def avisos_de_textos(cv: CVArmado, perfil: Perfil, idioma: Idioma, oferta: OfertaFase2) -> list[Aviso]:
    """Avisos `proyecto_sin_cv` y `cv_sin_traducir` del CV con textos fijos; se recalculan al editarlo."""
    cv = sin_borrados(cv, perfil)
    avisos: list[Aviso] = []
    posibles = _proyectos_posibles(cv, perfil, oferta) if cv.proyectos else []
    sin_cv = [p.nombre for p in perfil.proyectos if p.id in posibles and not getattr(p.cv, idioma, None)]
    if sin_cv:
        mensaje = f"Sin descripción `cv` en «{idioma}», sale `descripcion`: {', '.join(sin_cv)}."
        avisos.append(Aviso(codigo="proyecto_sin_cv", mensaje=mensaje))
    if idioma == "en" and (faltan := _sin_traducir(cv, perfil, posibles)):
        mensaje = f"Sin traducción en `en`, sale en español: {', '.join(faltan)}."
        avisos.append(Aviso(codigo="cv_sin_traducir", mensaje=mensaje))
    return avisos


def sin_borrados(cv: CVArmado, perfil: Perfil, guardado: CVArmado | None = None) -> CVArmado:
    """El CV sin los ids que ya no están en el perfil (RF-115).

    Con `guardado` (el CV antes de editarlo) solo se quitan los que ya estaban en él: un id que nunca estuvo
    se sigue rechazando como error.
    """
    existentes = {e.id for _, _, e in perfil.elementos()}
    listas = [*SECCIONES_CV, "competencias", "compactos"]
    conocidos = None if guardado is None else {i for c in listas for i in getattr(guardado, c)} | set(guardado.tareas)

    def vale(i: str) -> bool:
        return i in existentes or (conocidos is not None and i not in conocidos)

    cambios: dict = {c: [i for i in getattr(cv, c) if vale(i)] for c in listas}
    cambios["tareas"] = {i: t for i, t in cv.tareas.items() if vale(i)}
    return cv.model_copy(update=cambios)


def _sin_traducir(cv: CVArmado, perfil: Perfil, proyectos: list[str]) -> list[str]:
    """Lo que sale en el CV y no tiene traducción al inglés (RF-106)."""
    por_id = {e.id: e for _, _, e in perfil.elementos()}
    enfoque = enfoque_del_cv(cv, perfil)
    faltan: list[str] = []

    def mirar(elemento, campo: str, nombre: str) -> None:
        if not (elemento.en and getattr(elemento.en, campo)):
            faltan.append(f"{nombre} ({campo})")

    contacto = perfil.contacto
    titular_propio = cv.sin_titular or bool(cv.titular_editado and cv.titular_editado.strip())
    if enfoque is not None and enfoque.titular and not titular_propio:
        mirar(enfoque, "titular", f"enfoque «{enfoque.nombre}»")
    elif enfoque is None and contacto is not None and contacto.titular and not titular_propio:
        mirar(contacto, "titular", "contacto")
    if contacto is not None and contacto.ciudad:
        mirar(contacto, "ciudad", "contacto")
    for i in proyectos:
        mirar(por_id[i], "nombre", f"proyecto «{por_id[i].nombre}»")
    for i in [*cv.experiencia, *cv.otras]:
        mirar(por_id[i], "puesto", f"experiencia «{por_id[i].nombre}»")
        if cv.tareas.get(i):
            mirar(por_id[i], "tareas", f"experiencia «{por_id[i].nombre}»")
    for seccion, campo, ids in (
        ("formación", "titulo", cv.formacion),
        ("certificación", "nombre", cv.certificaciones),
        ("idioma", "nombre", cv.idiomas),
        ("competencia", "nombre", cv.competencias),
    ):
        for i in ids:
            mirar(por_id[i], campo, f"{seccion} «{por_id[i].nombre}»")
    # Las sugeridas son texto suelto del enfoque: no tienen traducción.
    faltan += [f"competencia sugerida «{c}»" for c in cv.competencias_marcadas]
    for i in cv.idiomas:
        if por_id[i].nivel == "nativo":  # los niveles de A1 a C2 no se traducen
            mirar(por_id[i], "nivel", f"idioma «{por_id[i].nombre}»")
    return faltan


def _fecha_mes(aaaa_mm: str, idioma: Idioma) -> str:
    """`2026-11` como `nov 2026` (español) o `Nov 2026` (inglés), RF-81."""
    anio, mes = aaaa_mm.split("-")
    return f"{MESES[idioma][int(mes) - 1]} {anio}"


def _fecha_formacion(f: Formacion, idioma: Idioma) -> str | int:
    """`sep 2023 – sep 2025` o `2023 – 2025`; sin `desde`, solo el año de `anio` (RF-110)."""
    if not f.desde:
        return f.anio
    desde, hasta = (_fecha_mes(x, idioma) if "-" in x else x for x in (f.desde, f.hasta or str(f.anio)))
    return f"{desde} – {hasta}"


def _fecha_proyecto(p: Proyecto, idioma: Idioma) -> str:
    return _fecha_mes(f"{p.anio}-{p.mes:02d}", idioma) if p.mes else str(p.anio)


def _ids_obligatorios(oferta: OfertaFase2) -> set[str]:
    return {
        i for r in oferta.requisitos if r.estado in ("cumple", "parcial") and r.requisito.tipo == "obligatorio"
        for i in r.ids
    }  # fmt: skip


def _ids_relevantes(oferta: OfertaFase2) -> list[str]:
    """Ids que respaldan algún requisito `cumple` o `parcial`, sin repetir y en el orden de los requisitos."""
    vistos: dict[str, None] = {}
    for r in oferta.requisitos:
        if r.estado in ("cumple", "parcial"):
            for id_ in r.ids:
                vistos.setdefault(id_, None)
    return list(vistos)


def _nombradas(perfil: Perfil, texto: str) -> set[str]:
    """Ids de las tecnologías cuyo `nombre` sale como palabra en la oferta, distinguiendo mayúsculas (RF-102)."""
    return {
        t.id for t in perfil.tecnologias if re.search(rf"(?<![^\W_]|[+#]){re.escape(t.nombre)}(?![^\W_]|[+#])", texto)
    }


def ordenar_proyectos(perfil: Perfil, oferta: OfertaFase2) -> list[Proyecto]:
    """Más puntos por las tecnologías de la oferta; a igualdad, los destacados y después el más reciente.

    Un destacado nunca queda por debajo del tercer puesto, así sale siempre en el CV (RF-109).
    """
    respaldan = set(_ids_relevantes(oferta)) | _nombradas(perfil, oferta.texto)
    obligatorios = _ids_obligatorios(oferta)

    def puntos(p: Proyecto) -> int:
        return sum(2 if t in obligatorios else 1 if t in respaldan else 0 for t in set(p.tecnologias))

    orden = sorted(perfil.proyectos, key=lambda p: (puntos(p), p.destacado, p.anio, p.mes or 0), reverse=True)
    arriba = orden[:MIN_PROYECTOS_FIJOS]
    libres = [p.id for p in arriba if not p.destacado]
    suben = [p for p in orden[MIN_PROYECTOS_FIJOS:] if p.destacado][: len(libres)]
    if not suben:
        return orden
    bajan = set(libres[-len(suben) :])
    arriba = [p for p in arriba if p.id not in bajan] + suben
    puestos = {p.id for p in arriba}
    return arriba + [p for p in orden if p.id not in puestos]


def _meses_desde(hasta: str, hoy: date) -> int:
    anio, mes = (int(p) for p in hasta.split("-"))
    return (hoy.year - anio) * 12 + (hoy.month - mes)


def _tareas_elegidas(exp: Experiencia, terminos: list[str], maximo: int) -> list[int]:
    """Índices de las tareas: primero las que nombran un elemento relevante y después el resto, hasta `maximo`."""
    relevantes, otras = [], []
    for i, tarea in enumerate(exp.tareas):
        texto = normalizar(tarea)
        (relevantes if any(contiene_palabras(texto, t) for t in terminos) else otras).append(i)
    return (relevantes + otras)[:maximo]


def _primero_relevantes[T: ElementoBase](elementos: list[T], relevantes: set[str], maximo: int) -> list[str]:
    """Relevantes antes que el resto, cada grupo en su orden; como máximo `maximo`."""
    elegidos = [e.id for e in elementos if e.id in relevantes] + [e.id for e in elementos if e.id not in relevantes]
    return elegidos[:maximo]


def _perfil_en_espanol(perfil: Perfil) -> bool:
    """Indica si el contenido del perfil se detecta claramente como español (sin avisos de duda)."""
    textos: list[str] = []
    for _, _, e in perfil.elementos():
        textos.append(e.nombre)
        textos.append(e.evidencia)
        textos.extend(getattr(e, "tareas", []))
        textos.append(getattr(e, "descripcion", ""))
    idioma, avisos = detectar_idioma(" ".join(textos))
    return idioma == "es" and not avisos


def _reparto(puestos: list[Experiencia], enfoque: Enfoque | None) -> tuple[list[Experiencia], list[Experiencia]]:
    """Reparte los puestos (ya ordenados) entre `experiencia` y `otras` (RF-84).

    Sin enfoque, por `otra` (D44). Con un enfoque sin `principales`, todos en Experiencia; con `principales`,
    van en Experiencia los que tienen alguna de esas etiquetas.
    """
    if enfoque is None:
        return [e for e in puestos if not e.otra], [e for e in puestos if e.otra]
    if not enfoque.principales:
        return list(puestos), []
    principales = {normalizar(t) for t in enfoque.principales}
    de_experiencia = [e for e in puestos if any(normalizar(t) in principales for t in e.etiquetas)]
    ids = {e.id for e in de_experiencia}
    return de_experiencia, [e for e in puestos if e.id not in ids]


def _ordenar_puestos(perfil: Perfil) -> list[Experiencia]:
    """Del más reciente al más antiguo (el puesto actual es el más reciente)."""
    return sorted(perfil.experiencia, key=lambda e: (e.hasta or "9999-99", e.desde), reverse=True)


def armar_cv(
    oferta: OfertaFase2,
    perfil: Perfil,
    limites: Config,
    hoy: date,
    idioma: Idioma = "es",
    enfoque: str | None = None,
    vocabulario: list[str] | None = None,
) -> CVArmado:
    """Elige y ordena los elementos del perfil para esta oferta (RF-52).

    `idioma` es el de la oferta: si es inglés y el perfil está en español, aviso `cv_sin_traducir` (RF-53).
    `enfoque` es el `id` del enfoque (RF-83); sin él y con enfoques en el perfil se detecta (RF-85). Un perfil
    sin enfoques arma el CV como en D44 (CP-194). `vocabulario` solo hace falta para detectar el enfoque.
    """
    ids = _ids_relevantes(oferta)
    relevantes = set(ids)
    obligatorios = _ids_obligatorios(oferta)
    fijos = perfil.textos is not None
    max_tareas = min(limites.cv_max_tareas, MAX_TAREAS_FIJAS) if fijos else limites.cv_max_tareas
    max_tecnologias = MAX_TECNOLOGIAS_FIJAS if fijos else limites.cv_max_tecnologias

    elegido: Enfoque | None = None
    detectado: str | None = None
    puntuacion: int | None = None
    if perfil.enfoques:
        detectado, puntuacion = detectar_enfoque(
            oferta, perfil, cargar_vocabulario() if vocabulario is None else vocabulario
        )
        elegido = enfoque_por_id(perfil, enfoque or detectado)
        if elegido is None:
            raise ValueError(f"No existe el enfoque «{enfoque}».")
    secciones = set(secciones_del_enfoque(elegido))

    # Experiencia y otras experiencias: del más reciente al más antiguo.
    ordenadas = _ordenar_puestos(perfil)
    principales, otras = _reparto(ordenadas, elegido)
    terminos = [
        normalizar(n)
        for _, _, e in perfil.elementos()
        if e.id in relevantes
        for n in [e.nombre, *e.alias]
    ]  # fmt: skip
    tareas: dict[str, list[int]] = {}
    compactos: list[str] = []
    for exp in principales:
        antiguo = exp.hasta is not None and _meses_desde(exp.hasta, hoy) > limites.cv_anios_compacto * 12
        if exp.id not in relevantes and antiguo:
            compactos.append(exp.id)
        else:
            tareas[exp.id] = _tareas_elegidas(exp, terminos, max_tareas)

    proyectos = sorted(perfil.proyectos, key=lambda p: (p.anio, p.mes or 0), reverse=True)
    # Certificaciones: solo las relevantes (D44).
    certificaciones = sorted(
        (c for c in perfil.certificaciones if c.id in relevantes), key=lambda c: c.anio, reverse=True
    )

    # Tecnologías: relevantes (obligatorias antes), después las demás por nivel y años (según el enfoque, RF-87).
    tecnologias = {t.id: t for t in perfil.tecnologias}
    rel_tec = [i for i in ids if i in tecnologias]
    rel_tec = [i for i in rel_tec if i in obligatorios] + [i for i in rel_tec if i not in obligatorios]
    if fijos:  # las que nombra la oferta también son relevantes
        nombradas = _nombradas(perfil, oferta.texto)
        rel_tec += [t.id for t in perfil.tecnologias if t.id in nombradas and t.id not in rel_tec]
    resto = sorted(
        (t for t in perfil.tecnologias if t.id not in relevantes),
        key=lambda t: (_ORDEN_NIVEL[t.nivel], -(t.anios or 0)),
    )
    resto = [t for t in resto if t.id not in rel_tec]
    modo_tec = elegido.tecnologias if elegido else "todas"
    if modo_tec == "todas":
        elegidas_tec = (rel_tec + [t.id for t in resto])[:max_tecnologias]
    elif modo_tec == "relevantes":
        elegidas_tec = rel_tec[:max_tecnologias]
    else:
        elegidas_tec = []
    # Competencias del perfil relevantes para la oferta; las sugeridas marcadas las añade el usuario (RF-87).
    competencias = {c.id for c in perfil.competencias}
    elegidas_comp = [i for i in ids if i in competencias][: limites.cv_max_competencias] if elegido else []

    avisos: list[Aviso] = []
    if not fijos and idioma == "en" and _perfil_en_espanol(perfil):
        avisos.append(
            Aviso(
                codigo="cv_sin_traducir",
                mensaje="La oferta está en inglés pero el contenido del perfil está en español: el CV no se traduce.",
            )
        )

    if fijos:
        elegidos_proy = [p.id for p in ordenar_proyectos(perfil, oferta)][:PROYECTOS_FIJOS]
    else:
        elegidos_proy = _primero_relevantes(proyectos, relevantes, limites.cv_max_proyectos)

    def si(clave: str, valor: list):
        """Una sección que el enfoque no incluye sale vacía (RF-83)."""
        return valor if clave in secciones else []

    armado = CVArmado(
        experiencia=si("experiencia", [e.id for e in principales]),
        otras=si("otras", [e.id for e in otras]),
        proyectos=si("proyectos", elegidos_proy),
        tecnologias=si("tecnologias", elegidas_tec),
        formacion=si("formacion", [f.id for f in sorted(perfil.formacion, key=lambda f: f.anio, reverse=True)]),
        certificaciones=si(
            "certificaciones", _primero_relevantes(certificaciones, relevantes, limites.cv_max_certificaciones)
        ),
        idiomas=si("idiomas", [i.id for i in perfil.idiomas]),
        tareas={k: v for k, v in tareas.items() if k in {e.id for e in principales} and "experiencia" in secciones},
        compactos=si("experiencia", compactos),
        avisos=avisos,
        enfoque=elegido.id if elegido else None,
        enfoque_detectado=detectado,
        puntuacion_enfoque=puntuacion,
        competencias=si("competencias", elegidas_comp),
    )
    if fijos:
        armado.avisos += avisos_de_textos(armado, perfil, idioma, oferta)
    return armado


def textos_cv(
    cv: CVArmado, perfil: Perfil, idioma: Idioma, resumen: str | None = None, oferta: OfertaFase2 | None = None
) -> list[tuple[str, list[str]]]:
    """Contenido del CV listo para exportar: `[(título de sección, líneas)]`, sin secciones vacías.

    La cabecera lleva título vacío. Las tareas y descripciones empiezan por «• »; las demás líneas
    separan sus campos con « | ». `resumen` (ya redactado y comprobado) va justo tras la cabecera.
    `oferta` sirve para las tecnologías relevantes de la línea de titular (RF-81).
    """
    return [(titulo, lineas) for _, titulo, lineas in secciones_cv(cv, perfil, idioma, resumen, oferta)]


def enfoque_del_cv(cv: CVArmado, perfil: Perfil) -> Enfoque | None:
    """El enfoque con el que se armó el CV; `None` si el perfil no tiene enfoques (camino de D44).

    Un CV guardado sin enfoque en un perfil que ya tiene enfoques se trata como `general`.
    """
    if not perfil.enfoques:
        return None
    return enfoque_por_id(perfil, cv.enfoque) or enfoque_por_id(perfil, ID_GENERAL)


def _titular(
    cv: CVArmado,
    perfil: Perfil,
    relevantes: set[str],
    obligatorios: set[str],
    enfoque: Enfoque | None = None,
    idioma: Idioma = "es",
) -> str | None:
    """Línea `titular | T1 · T2 · T3` con hasta 3 tecnologías relevantes del CV (RF-81); `None` sin titular.

    El titular editado por el usuario sustituye la línea entera, sin tecnologías (RF-86); `sin_titular` la quita.
    Con enfoques el titular es el del enfoque y las tecnologías solo salen si el enfoque lleva esa sección.
    """
    if cv.sin_titular:
        return None
    if cv.titular_editado and cv.titular_editado.strip():
        return cv.titular_editado.strip()
    if enfoque is not None:
        base = _tr(enfoque, "titular", idioma) if perfil.textos is not None else enfoque.titular
        con_tecnologias = "tecnologias" in secciones_del_enfoque(enfoque) and enfoque.tecnologias != "ninguna"
    else:
        contacto = perfil.contacto
        base = None
        if contacto is not None:
            base = _tr(contacto, "titular", idioma) if perfil.textos is not None else contacto.titular
        con_tecnologias = True
    if not base:
        return None
    nombres = {t.id: t.nombre for t in perfil.tecnologias}
    elegidas = [i for i in cv.tecnologias if i in relevantes and i in nombres] if con_tecnologias else []
    elegidas = [i for i in elegidas if i in obligatorios] + [i for i in elegidas if i not in obligatorios]
    tecnologias = [nombres[i] for i in elegidas[:MAX_TECNOLOGIAS_TITULAR]]
    return " | ".join([base, *([" · ".join(tecnologias)] if tecnologias else [])])


def _tecnologias_por_area(cv: CVArmado, perfil: Perfil) -> dict[str, list[Tecnologia]]:
    """Las tecnologías del CV agrupadas por área, en el orden de RF-80; dentro de cada área, el orden de `cv`."""
    por_area: dict[str, list[Tecnologia]] = {area: [] for area in AREAS["es"]}
    tecnologias = {t.id: t for t in perfil.tecnologias}
    for id_ in cv.tecnologias:
        por_area[tecnologias[id_].area or "otras"].append(tecnologias[id_])
    return {area: lista for area, lista in por_area.items() if lista}


def ids_tecnologias_en_pantalla(cv: CVArmado, perfil: Perfil) -> list[str]:
    """Los `id` de las tecnologías en el orden en que salen en las líneas del CV (por áreas)."""
    return [t.id for lista in _tecnologias_por_area(cv, perfil).values() for t in lista]


def _lineas_tecnologias(cv: CVArmado, perfil: Perfil, idioma: Idioma) -> list[str]:
    """Una línea «Área: A, B, C» por área, en el orden de RF-80 y sin nivel."""
    return [
        f"{AREAS[idioma][area]}: {', '.join(t.nombre for t in lista)}"
        for area, lista in _tecnologias_por_area(cv, perfil).items()
    ]


def secciones_cv(
    cv: CVArmado,
    perfil: Perfil,
    idioma: Idioma,
    resumen: str | None = None,
    oferta: OfertaFase2 | None = None,
    lineas_proyecto: bool = True,
    puntos: int = PUNTOS_FIJOS,
) -> list[tuple[str | None, str, list[str]]]:
    """Como `textos_cv`, pero con la clave de `CVArmado` de cada sección (`None` en cabecera y resumen).

    La vista previa de la web usa la clave y los `id` de `cv` para saber qué elemento produjo cada línea.
    Orden de RF-49: cabecera, resumen, formación, competencias técnicas, proyectos, experiencia, otras
    experiencias, certificaciones e idiomas.
    """
    titulos = TITULOS[idioma]
    fijos = perfil.textos is not None
    por_id = {e.id: e for _, _, e in perfil.elementos()}
    cv = sin_borrados(cv, perfil)

    def campo(elemento, nombre: str):
        return _tr(elemento, nombre, idioma) if fijos else getattr(elemento, nombre)

    def linea(*partes: object, fecha: object = "", negrita: str = "", url: str | None = None) -> str:
        """Los campos separados con « | »; con textos fijos, además, con los datos del diseño (RF-108)."""
        izquierda = [str(x) for x in partes]
        derecha = [str(fecha)] if fecha else []
        enlaces = (_enlace(url),) if url and fijos else ()
        final = [enlaces[0][0] if enlaces else url] if url else []
        texto = " | ".join([*izquierda, *derecha, *final])
        if not fijos:
            return texto
        resto = " | ".join([*izquierda, *final])
        return Linea(texto, izquierda=resto, fecha=str(fecha), negrita=negrita, enlaces=enlaces)
    secciones: list[tuple[str | None, str, list[str]]] = []
    enfoque = enfoque_del_cv(cv, perfil)

    if perfil.contacto is not None:
        c = perfil.contacto
        direcciones = [c.linkedin, c.github, c.web]
        enlaces = tuple(_enlace(u) for u in direcciones if u) if fijos else ()
        if fijos:
            direcciones = [_enlace(u)[0] if u else u for u in direcciones]
        datos = [campo(c, "ciudad") if c.ciudad else None, c.email, c.telefono, *direcciones]
        lineas = [c.nombre]
        relevantes = set(_ids_relevantes(oferta)) if oferta else set()
        titular = _titular(cv, perfil, relevantes, _ids_obligatorios(oferta) if oferta else set(), enfoque, idioma)
        if titular:
            lineas.append(titular)
        if any(datos):
            unidos = " | ".join(d for d in datos if d)
            lineas.append(Linea(unidos, enlaces=enlaces) if fijos else unidos)
        secciones.append((None, "", lineas))

    if resumen:
        secciones.append((None, titulos["resumen"], [resumen]))

    por_clave: dict[str, tuple[str, list[str]]] = {}
    def linea_formacion(f: Formacion) -> str:
        ciudad = campo(f, "ciudad") if f.ciudad else None
        partes = [p for p in (campo(f, "titulo"), f.centro, ciudad) if p]
        fecha = _fecha_formacion(f, idioma)
        texto = " | ".join([*partes, str(fecha)])
        if not fijos:
            return texto
        toda = ", ".join(partes)  # título y centro, en negrita (RF-110)
        return Linea(texto, izquierda=toda, fecha=str(fecha), negrita=toda)

    por_clave["formacion"] = (titulos["formacion"], [linea_formacion(por_id[i]) for i in cv.formacion])
    por_clave["tecnologias"] = (titulos["tecnologias"], _lineas_tecnologias(cv, perfil, idioma))
    # Competencias (RF-87): las del perfil y después las sugeridas marcadas, en una línea. Solo con enfoques.
    nombres_comp = [campo(por_id[i], "nombre") for i in cv.competencias if i in por_id] + cv.competencias_marcadas
    por_clave["competencias"] = (titulos["competencias"], [", ".join(nombres_comp)] if nombres_comp else [])

    lineas = []
    for id_ in cv.proyectos:
        p = por_id[id_]
        nombre = campo(p, "nombre")
        lineas.append(linea(nombre, fecha=_fecha_proyecto(p, idioma), negrita=nombre, url=p.url))
        if p.tecnologias and lineas_proyecto:
            usadas = ", ".join(por_id[t].nombre for t in p.tecnologias)
            lineas.append(Linea(usadas, cursiva=True) if fijos else usadas)
        propios = (getattr(p.cv, idioma, None) if fijos else None) or p.descripcion
        lineas.extend(f"• {x}" for x in ([propios] if isinstance(propios, str) else propios[:puntos]))
    por_clave["proyectos"] = (titulos["proyectos"], lineas)

    for clave in ("experiencia", "otras"):
        lineas = []
        for id_ in getattr(cv, clave):
            e = por_id[id_]
            fin = _fecha_mes(e.hasta, idioma) if e.hasta else ACTUAL[idioma]
            puesto, empresa = campo(e, "puesto"), campo(e, "empresa")
            lineas.append(linea(puesto, empresa, fecha=f"{_fecha_mes(e.desde, idioma)} – {fin}", negrita=puesto))
            if clave == "experiencia" and cv.tareas.get(id_):
                tareas = campo(e, "tareas")
                lineas.extend(f"• {tareas[i]}" for i in cv.tareas[id_])
        por_clave[clave] = (titulos[clave], lineas)

    por_clave["certificaciones"] = (
        titulos["certificaciones"],
        [linea(campo(por_id[i], "nombre"), por_id[i].emisor, fecha=por_id[i].anio) for i in cv.certificaciones],
    )
    idiomas = [f"{campo(por_id[i], 'nombre')} | {campo(por_id[i], 'nivel')}" for i in cv.idiomas]
    por_clave["idiomas"] = (titulos["idiomas"], idiomas)

    orden = secciones_del_enfoque(enfoque)
    if enfoque is None:
        orden = tuple(c for c in orden if c != "competencias")  # sin enfoques no hay sección Competencias (D44)
    for clave in orden:
        titulo, lineas = por_clave[clave]
        secciones.append((clave, titulo, lineas))

    return [(clave, titulo, lineas) for clave, titulo, lineas in secciones if lineas]


def versiones_cv(
    cv: CVArmado, perfil: Perfil, idioma: Idioma, resumen: str | None, oferta: OfertaFase2
) -> list[tuple[str, list[tuple[str, list[str]]]]]:
    """Versiones del CV de la más completa a la más corta (RF-107): `(qué quita a la anterior, contenido)`.

    La de `version_de_partida` es la de la vista previa. Los recortes se acumulan y siempre quedan 3 proyectos. El
    quinto proyecto solo se añade si el usuario no ha cambiado la lista que se armó sola.
    """
    relevantes = set(_ids_relevantes(oferta)) | _nombradas(perfil, oferta.texto)
    ampliado = cv.model_copy(update={"proyectos": _proyectos_posibles(cv, perfil, oferta) if cv.proyectos else []})
    sobran = len(cv.proyectos) - PROYECTOS_FIJOS
    quinto = f"{sobran} proyectos (del quinto en adelante)" if sobran > 1 else "el quinto proyecto"

    def contenido(c: CVArmado, puntos: int, lineas_proyecto: bool = True) -> list[tuple[str, list[str]]]:
        secciones = secciones_cv(c, perfil, idioma, resumen, oferta, lineas_proyecto, puntos)
        return [(titulo, lineas) for _, titulo, lineas in secciones]

    versiones = [
        ("", contenido(ampliado, MAX_PUNTOS_FIJOS)),
        ("el tercer punto de los proyectos", contenido(ampliado, PUNTOS_FIJOS)),
    ]
    cv = cv.model_copy(update={"proyectos": cv.proyectos[:PROYECTOS_FIJOS]})
    versiones.append((quinto, contenido(cv, PUNTOS_FIJOS)))
    versiones.append(("las tecnologías de cada proyecto", contenido(cv, PUNTOS_FIJOS, False)))
    cv = cv.model_copy(update={"tecnologias": [i for i in cv.tecnologias if i in relevantes]})
    versiones.append(("las tecnologías que no pide la oferta", contenido(cv, PUNTOS_FIJOS, False)))
    versiones.append(("el segundo punto de los proyectos", contenido(cv, 1, False)))
    cv = cv.model_copy(update={"tareas": {k: v[:1] for k, v in cv.tareas.items()}})
    versiones.append(("las tareas, a una por puesto", contenido(cv, 1, False)))
    cv = cv.model_copy(update={"proyectos": cv.proyectos[:MIN_PROYECTOS_FIJOS]})
    versiones.append(("el cuarto proyecto", contenido(cv, 1, False)))
    return versiones


def etiqueta_elemento(seccion: str, e) -> str:
    """Nombre legible de un elemento del perfil para elegirlo o nombrarlo en el historial."""
    if seccion == "experiencia":
        return f"{e.puesto} | {e.empresa}"
    if seccion == "formacion":
        return f"{e.titulo} | {e.centro}"
    return e.nombre


def elementos_de_seccion(perfil: Perfil, clave: str, enfoque: Enfoque | None = None) -> list[ElementoBase]:
    """Elementos del perfil que pueden ir en una sección del CV: cada puesto, en la suya (RF-79, RF-84).

    Con un enfoque, el reparto lo dan sus etiquetas y una sección que el enfoque no incluye no admite elementos.
    """
    if enfoque is not None and clave not in secciones_del_enfoque(enfoque):
        return []
    elementos = getattr(perfil, SECCIONES_CV[clave])
    if clave in ("experiencia", "otras"):
        principales, otras = _reparto(_ordenar_puestos(perfil), enfoque)
        ids = {e.id for e in (otras if clave == "otras" else principales)}
        return [e for e in elementos if e.id in ids]  # en el orden del perfil
    return elementos


def elementos_perfil(perfil: Perfil, enfoque: Enfoque | None = None) -> dict[str, list[dict[str, str]]]:
    """Por sección del CV, `id` y etiqueta de cada elemento: lo que se puede añadir al CV (RF-59). Sin evidencia."""
    return {
        clave: [
            {"id": e.id, "etiqueta": etiqueta_elemento(SECCIONES_CV[clave], e)}
            for e in elementos_de_seccion(perfil, clave, enfoque)
        ]
        for clave in SECCIONES_CV
    }
