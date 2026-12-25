"""«Mis proyectos»: cambiar proyectos de `perfil.yaml` sin reescribir el fichero (RF-111 a RF-115).

Se localiza cada nodo con `yaml.compose` y se sustituye como texto solo lo que cambia: comentarios, finales
de línea y campos que la pantalla no edita quedan igual. Antes de reemplazar el fichero se comprueba que el
resultado se lee como se esperaba y que pasa `cargar_perfil`.
"""

import copy
import hashlib
import os
import re
import tempfile
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from evaluador.modelos import AreaTecnologia, Perfil
from evaluador.perfil import ErrorPerfil, cargar_perfil, cargar_perfil_con_huella

EVIDENCIA = "Declarada por el usuario en la web"


class TecnologiaNueva(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str
    nivel: str
    area: AreaTecnologia


class FormularioProyecto(BaseModel):
    """Lo que edita la pantalla (RF-112). El contenido lo valida el perfil completo al guardar."""

    model_config = ConfigDict(extra="forbid")

    nombre: str
    nombre_en: str = ""
    anio: int | None = None
    mes: int | None = None
    url: str = ""
    descripcion: str
    cv_es: list[str] = []
    cv_en: list[str] = []
    carta_es: str = ""
    carta_en: str = ""
    tecnologias: list[str] = []
    destacado: bool = False
    tecnologias_nuevas: list[TecnologiaNueva] = []


class ErrorGuardado(Exception):
    """No se ha escrito nada. `codigo` es el HTTP que le corresponde."""

    def __init__(self, codigo: int, mensaje: str):
        super().__init__(mensaje)
        self.codigo, self.mensaje = codigo, mensaje


def vista(perfil: Perfil) -> dict[str, Any]:
    """Proyectos y tecnologías del perfil, con la forma del formulario."""

    def puntos(valor: str | list[str] | None) -> list[str]:
        return [_limpio(v) for v in _como_lista(valor)]  # un punto por línea en la pantalla

    return {
        "proyectos": [
            {
                "id": p.id,
                "nombre": p.nombre,
                "nombre_en": (p.en.nombre if p.en else None) or "",
                "anio": p.anio,
                "mes": p.mes,
                "url": p.url or "",
                "descripcion": " ".join(p.descripcion.split()),
                "cv_es": puntos(p.cv.es if p.cv else None),
                "cv_en": puntos(p.cv.en if p.cv else None),
                "carta_es": " ".join(((p.carta.es if p.carta else None) or "").split()),
                "carta_en": " ".join(((p.carta.en if p.carta else None) or "").split()),
                "tecnologias": list(p.tecnologias),
                "destacado": p.destacado,
            }
            for p in perfil.proyectos
        ],
        "tecnologias": [{"id": t.id, "nombre": t.nombre} for t in perfil.tecnologias],
    }


# --- Del formulario a los datos del YAML --------------------------------------------------------------


def _limpio(valor: Any) -> Any:
    """Para comparar y escribir: textos en una línea y sin espacios de más."""
    if isinstance(valor, str):
        return " ".join(valor.split())
    if isinstance(valor, list):
        return [_limpio(v) for v in valor]
    return valor


def _como_lista(valor: Any) -> list:
    return [valor] if isinstance(valor, str) else list(valor or [])


def _poner(destino: dict, clave: str, valor: Any, quitar: bool) -> None:
    if quitar:
        if destino.get(clave) not in (None, "", [], {}):  # una clave vacía escrita a mano se queda
            destino.pop(clave, None)
    elif clave not in destino or _limpio(destino[clave]) != valor:
        destino[clave] = valor


def _por_idiomas(actual: Any, es: Any, en: Any, lista: bool) -> dict:
    """`cv` y `carta`: solo cambia el idioma cuyo contenido es distinto."""
    nuevo = dict(actual or {})
    for idioma, valor in (("es", es), ("en", en)):
        if not valor:
            if nuevo.get(idioma):
                nuevo.pop(idioma)
            continue
        anterior = nuevo.get(idioma)
        if lista and _limpio(_como_lista(anterior)) == valor:
            continue
        if not lista and _limpio(anterior) == valor:
            continue
        nuevo[idioma] = valor[0] if lista and len(valor) == 1 else valor
    return nuevo


def _aplicar(proyecto: dict, f: FormularioProyecto, tecnologias: list[str]) -> dict:
    """El mapa del proyecto con lo del formulario; lo que no se edita se conserva."""
    nuevo = copy.deepcopy(proyecto)
    _poner(nuevo, "nombre", _limpio(f.nombre), False)
    _poner(nuevo, "descripcion", _limpio(f.descripcion), False)
    _poner(nuevo, "tecnologias", tecnologias, not tecnologias and not nuevo.get("tecnologias"))
    _poner(nuevo, "url", _limpio(f.url), not f.url.strip())
    _poner(nuevo, "anio", f.anio, f.anio is None)
    _poner(nuevo, "mes", f.mes, f.mes is None)
    en = dict(nuevo.get("en") or {})
    _poner(en, "nombre", _limpio(f.nombre_en), not f.nombre_en.strip())
    cv = _por_idiomas(
        nuevo.get("cv"),
        [p for p in _limpio(f.cv_es) if p],
        [p for p in _limpio(f.cv_en) if p],
        lista=True,
    )
    carta = _por_idiomas(nuevo.get("carta"), _limpio(f.carta_es), _limpio(f.carta_en), lista=False)
    for clave, mapa in (("en", en), ("cv", cv), ("carta", carta)):
        if mapa != (nuevo.get(clave) or {}):
            _poner(nuevo, clave, mapa, not mapa)
    _poner(nuevo, "destacado", f.destacado, not f.destacado and "destacado" not in nuevo)
    return nuevo


def _id_libre(base: str, usados: set[str]) -> str:
    sin_tildes = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", sin_tildes.lower()).strip("-") or "elemento"
    ident, n = slug, 2
    while ident in usados:
        ident, n = f"{slug}-{n}", n + 1
    return ident


# --- Edición del texto --------------------------------------------------------------------------------


class _Sangrado(yaml.SafeDumper):
    """Listas en bloque sangradas bajo su clave, como se escriben a mano."""

    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


def _volcar(dato: Any, flujo: bool) -> str:
    return yaml.dump(
        dato, Dumper=_Sangrado, default_flow_style=flujo, allow_unicode=True, sort_keys=False, width=10**9
    ).rstrip("\n")


class _Editor:
    """Sustituciones `(inicio, fin, texto)` sobre el fichero original."""

    def __init__(self, texto: str):
        self.nl = "\r\n" if "\r\n" in texto else "\n"
        self.texto = texto if texto.endswith("\n") else texto + self.nl
        self.raiz = yaml.compose(self.texto, Loader=yaml.SafeLoader)
        self.cambios: list[tuple[int, int, str]] = []

    def resultado(self) -> str:
        texto = self.texto
        # De atrás adelante; con el mismo inicio, primero el último apuntado (así el anidado queda delante).
        for _, (inicio, fin, nuevo) in sorted(enumerate(self.cambios), key=lambda c: (c[1][0], c[0]), reverse=True):
            texto = texto[:inicio] + nuevo + texto[fin:]
        return texto

    def fin(self, nodo: Node) -> int:
        """Final del contenido de un nodo, sin los comentarios ni las líneas en blanco que le sigan."""
        if isinstance(nodo, MappingNode) and not nodo.flow_style:
            return max(self.fin_entrada(k, v) for k, v in nodo.value)
        if isinstance(nodo, SequenceNode) and not nodo.flow_style:
            return max(self.fin(v) for v in nodo.value)
        return len(self.texto[: nodo.end_mark.index].rstrip())

    def fin_entrada(self, clave: Node, valor: Node) -> int:
        if isinstance(valor, ScalarNode) and valor.value == "" and valor.style is None:  # `hasta:` sin valor
            return self.texto.index(":", clave.end_mark.index) + 1
        return self.fin(valor)

    def inicio_linea(self, posicion: int) -> int:
        return self.texto.rfind("\n", 0, posicion) + 1

    def linea_siguiente(self, posicion: int) -> int:
        return self.texto.index("\n", posicion - 1) + 1

    def bloque(self, dato: Any, columna: int) -> str:
        return _volcar(dato, False).replace("\n", self.nl + " " * columna)

    def entrada(self, clave: str, valor: Any, columna: int, en_bloque: bool) -> str:
        if en_bloque and isinstance(valor, (dict, list)) and valor:
            return self.bloque({clave: valor}, columna)
        return _volcar({clave: valor}, True)[1:-1]

    def mapa(self, nodo: MappingNode, antes: dict, despues: dict) -> None:
        """Cambia en un mapa solo las claves distintas."""
        if antes == despues:
            return
        if nodo.flow_style or not despues:
            self.cambios.append((nodo.start_mark.index, self.fin(nodo), _volcar(despues, True)))
            return
        entradas = {k.value: (k, v) for k, v in nodo.value}
        columna = nodo.value[0][0].start_mark.column
        for clave, (k, v) in entradas.items():
            inicio, fin = k.start_mark.index, self.fin_entrada(k, v)
            if clave not in despues:
                linea = self.inicio_linea(inicio)
                if self.texto[linea:inicio].strip():  # va detrás del guion: se junta con la siguiente
                    siguiente = next(x.start_mark.index for x, _ in nodo.value if x.start_mark.index > inicio)
                    self.cambios.append((inicio, siguiente, ""))
                else:
                    self.cambios.append((linea, self.linea_siguiente(fin), ""))
            elif antes[clave] != despues[clave]:
                if isinstance(v, MappingNode) and not v.flow_style and isinstance(despues[clave], dict):
                    self.mapa(v, antes[clave], despues[clave])
                else:
                    en_bloque = isinstance(v, (MappingNode, SequenceNode)) and not v.flow_style
                    self.cambios.append((inicio, fin, self.entrada(clave, despues[clave], columna, en_bloque)))
        nuevas = [c for c in despues if c not in entradas]
        if nuevas:
            posicion = self.linea_siguiente(self.fin(nodo))
            lineas = "".join(
                " " * columna + self.entrada(c, despues[c], columna, c in ("cv", "carta")) + self.nl for c in nuevas
            )
            self.cambios.append((posicion, posicion, lineas))

    def seccion(self, nombre: str) -> tuple[ScalarNode, Node] | None:
        return next(((k, v) for k, v in self.raiz.value if k.value == nombre), None)

    def anadir(self, nombre: str, elementos: list[dict]) -> None:
        """Añade elementos al final de una sección (o la crea)."""
        if not elementos:
            return
        entrada = self.seccion(nombre)
        if entrada is not None and isinstance(entrada[1], SequenceNode) and not entrada[1].flow_style:
            secuencia = entrada[1]
            primero = secuencia.value[0]
            guion = self.texto.rfind("-", 0, primero.start_mark.index)
            columna = guion - self.inicio_linea(guion)
            posicion = self.linea_siguiente(self.fin(secuencia))
            nuevo = " " * columna + self.bloque(elementos, columna) + self.nl
            self.cambios.append((posicion, posicion, nuevo))
            return
        if entrada is None:
            posicion = len(self.texto)
            self.cambios.append((posicion, posicion, self.bloque({nombre: elementos}, 0) + self.nl))
            return
        clave, valor = entrada  # `[]`, lista en línea o sección vacía
        actuales = yaml.safe_load(self.texto)[nombre] or []
        nuevo = self.bloque({nombre: [*actuales, *elementos]}, 0)
        self.cambios.append((clave.start_mark.index, self.fin_entrada(clave, valor), nuevo))

    def borrar(self, nombre: str, indice: int) -> None:
        clave, secuencia = self.seccion(nombre)  # type: ignore[misc]
        if secuencia.flow_style:
            quedan = yaml.safe_load(self.texto)[nombre]
            del quedan[indice]
            self.cambios.append((secuencia.start_mark.index, self.fin(secuencia), _volcar(quedan, True)))
            return
        elemento = secuencia.value[indice]
        guion = self.texto.rfind("-", 0, elemento.start_mark.index)
        self.cambios.append((self.inicio_linea(guion), self.linea_siguiente(self.fin(elemento)), ""))
        if len(secuencia.value) == 1:
            posicion = self.texto.index(":", clave.end_mark.index) + 1
            self.cambios.append((posicion, posicion, " []"))


# --- Guardado ------------------------------------------------------------------------------------------


def guardar(
    ruta: Path,
    huella_cargada: str,
    ident: str | None,
    formulario: FormularioProyecto | None,
    hoy: date | None = None,
) -> tuple[Perfil, str]:
    """Añade (`ident` None), edita o borra (`formulario` None) un proyecto.

    Devuelve el perfil guardado y la huella de su fichero.
    """
    try:
        original = ruta.read_bytes()
    except OSError:
        raise ErrorGuardado(409, "No se puede leer el perfil: recarga antes de guardar.") from None
    if hashlib.sha256(original).hexdigest() != huella_cargada:
        raise ErrorGuardado(409, "El perfil cambió en disco desde que se cargó: recarga antes de guardar.")
    bom = "﻿" if original.startswith(b"\xef\xbb\xbf") else ""
    editor = _Editor(original.decode("utf-8-sig"))
    antes = yaml.safe_load(editor.texto)
    esperado = copy.deepcopy(antes)
    proyectos = esperado.get("proyectos") or []
    indice = next((i for i, p in enumerate(proyectos) if p["id"] == ident), None)
    if ident is not None and indice is None:
        raise ErrorGuardado(404, f"No existe el proyecto «{ident}».")

    if formulario is None:
        editor.borrar("proyectos", indice)  # type: ignore[arg-type]
        del proyectos[indice]  # type: ignore[arg-type]
        esperado["proyectos"] = proyectos
    else:
        usados = {e["id"] for valor in antes.values() if isinstance(valor, list) for e in valor}
        declarada = f"{EVIDENCIA} ({(hoy or date.today()):%d/%m/%Y})"
        nombres = {
            str(n).casefold()
            for t in antes.get("tecnologias") or []
            for n in (t["nombre"], *(t.get("alias") or []))
        }
        nuevas = []
        for t in formulario.tecnologias_nuevas:
            nombre = _limpio(t.nombre)
            if nombre.casefold() in nombres:
                raise ErrorGuardado(422, f"No se guardó: la tecnología «{nombre}» ya está en el perfil.")
            nombres.add(nombre.casefold())
            nueva = {"id": _id_libre(nombre, usados), "nombre": nombre, "evidencia": declarada}
            nuevas.append(nueva | {"nivel": t.nivel, "area": t.area})
            usados.add(nueva["id"])
        if nuevas:
            editor.anadir("tecnologias", nuevas)
            esperado["tecnologias"] = [*(esperado.get("tecnologias") or []), *nuevas]
        tecnologias = [*formulario.tecnologias, *(t["id"] for t in nuevas)]
        if indice is None:
            base = {
                "id": _id_libre("proy-" + formulario.nombre, usados),
                "nombre": "",
                "evidencia": declarada,
                "descripcion": "",
            }
            proyecto = _aplicar(base, formulario, tecnologias)
            editor.anadir("proyectos", [proyecto])
            esperado["proyectos"] = [*proyectos, proyecto]
        else:
            proyecto = _aplicar(proyectos[indice], formulario, tecnologias)
            editor.mapa(editor.seccion("proyectos")[1].value[indice], proyectos[indice], proyecto)  # type: ignore[index]
            proyectos[indice] = proyecto

    texto = editor.resultado()
    if not editor.cambios:
        return cargar_perfil_con_huella(ruta)
    try:
        leido = yaml.safe_load(texto)
    except yaml.YAMLError:
        leido = None
    if leido != esperado:  # red de seguridad: formatos de YAML que la edición por texto no cubre
        raise ErrorGuardado(422, "No se guardó: no sé cambiar este perfil sin estropearlo. Edítalo a mano.")
    return _reemplazar(ruta, original, (bom + texto).encode("utf-8"))


def _reemplazar(ruta: Path, original: bytes, nuevo: bytes) -> tuple[Perfil, str]:
    """Valida en un temporal, deja la copia del anterior y sustituye el perfil."""
    try:
        return _escribir(ruta, original, nuevo)
    except OSError as error:
        motivo = error.strerror or type(error).__name__
        raise ErrorGuardado(
            409, f"No se pudo escribir el perfil ({motivo}). Cierra el programa que lo tenga abierto y reinténtalo."
        ) from None


def _escribir(ruta: Path, original: bytes, nuevo: bytes) -> tuple[Perfil, str]:
    descriptor, nombre = tempfile.mkstemp(dir=ruta.parent, prefix=".tmp_perfil_", suffix=".yaml")
    temporal = Path(nombre)
    try:
        with os.fdopen(descriptor, "wb") as f:
            f.write(nuevo)
        try:
            perfil = cargar_perfil(temporal)
        except ErrorPerfil as error:
            raise ErrorGuardado(422, "No se guardó. " + "; ".join(error.errores)) from None
        ruta.with_name(f"{ruta.stem}.anterior{ruta.suffix}").write_bytes(original)
        os.replace(temporal, ruta)
        return perfil, hashlib.sha256(nuevo).hexdigest()
    finally:
        temporal.unlink(missing_ok=True)
