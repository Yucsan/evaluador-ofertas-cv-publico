"""Almacén de la fase 2: índice de ofertas y cola en SQLite, `sesion.json` y bloqueo (RF-62, RF-63; diseño §4.8).

El mismo archivo `estado_fase2.sqlite` lo usa LangGraph para sus *checkpoints* (con otra conexión). Las
tablas propias son un **índice** para listar rápido: la fuente de verdad de cada oferta es el estado de su
grafo. Todo se guarda en la carpeta de salida.
"""

import json
import os
import sqlite3
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from evaluador.fase2.modelos import EstadoOferta
from evaluador.modelos import Aviso

NOMBRE_SQLITE = "estado_fase2.sqlite"
NOMBRE_SESION = "sesion.json"
NOMBRE_BLOQUEO = "fase2.lock"

TipoCola = Literal["generar", "cambios"]
PRIORIDAD = {"cambios": 0, "generar": 1}  # una petición de cambios va delante de las ofertas sin generar (RF-63)


class FilaOferta(BaseModel):
    """Fila del índice de ofertas. `actualizado` lo pone el almacén. `motivo` solo lo lleva el estado `error`."""

    model_config = ConfigDict(extra="forbid")

    identificador: str
    numero: int
    empresa: str
    puesto: str
    color: str
    puntuacion: int | None = None
    estado: EstadoOferta
    motivo: str | None = None
    actualizado: str = ""


@dataclass(frozen=True)
class ItemCola:
    """Elemento de la cola. `datos` es un JSON: la `OfertaFase2` (generar) o la decisión (cambios)."""

    identificador: str
    tipo: TipoCola
    prioridad: int
    creado: str
    datos: str


def _ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Almacen:
    """Índice de ofertas y cola de generación en `estado_fase2.sqlite`."""

    def __init__(self, carpeta: str | Path):
        self.carpeta = Path(carpeta)
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self.ruta = self.carpeta / NOMBRE_SQLITE
        self._cerrado = False
        self._candado = threading.RLock()
        # Autocommit (`isolation_level=None`): cada sentencia es una transacción. `timeout` alto porque
        # LangGraph escribe en el mismo archivo con otra conexión.
        self._con = sqlite3.connect(self.ruta, timeout=30, check_same_thread=False, isolation_level=None)
        self._con.row_factory = sqlite3.Row
        with self._candado:
            self._con.execute("PRAGMA journal_mode=WAL")
            self._con.execute(
                """CREATE TABLE IF NOT EXISTS ofertas (
                    identificador TEXT PRIMARY KEY,
                    numero INTEGER NOT NULL,
                    empresa TEXT NOT NULL,
                    puesto TEXT NOT NULL,
                    color TEXT NOT NULL,
                    puntuacion INTEGER,
                    estado TEXT NOT NULL,
                    motivo TEXT,
                    actualizado TEXT NOT NULL
                )"""
            )
            self._con.execute(
                """CREATE TABLE IF NOT EXISTS cola (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    identificador TEXT NOT NULL UNIQUE,
                    tipo TEXT NOT NULL,
                    prioridad INTEGER NOT NULL,
                    creado TEXT NOT NULL,
                    datos TEXT NOT NULL DEFAULT '{}'
                )"""
            )

    def cerrar(self) -> None:
        with self._candado:
            if not self._cerrado:
                self._cerrado = True
                self._con.close()

    # -- índice de ofertas -------------------------------------------------------------------------

    def guardar_oferta(self, fila: FilaOferta) -> None:
        """Inserta o sustituye la fila de una oferta."""
        with self._candado:
            self._con.execute(
                "INSERT OR REPLACE INTO ofertas VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    fila.identificador,
                    fila.numero,
                    fila.empresa,
                    fila.puesto,
                    fila.color,
                    fila.puntuacion,
                    fila.estado,
                    fila.motivo,
                    _ahora(),
                ),
            )

    def actualizar_estado(self, identificador: str, estado: str, motivo: str | None = None) -> None:
        with self._candado:
            self._con.execute(
                "UPDATE ofertas SET estado = ?, motivo = ?, actualizado = ? WHERE identificador = ?",
                (estado, motivo, _ahora(), identificador),
            )

    def obtener(self, identificador: str) -> FilaOferta | None:
        with self._candado:
            fila = self._con.execute("SELECT * FROM ofertas WHERE identificador = ?", (identificador,)).fetchone()
        return FilaOferta(**dict(fila)) if fila else None

    def listar(self) -> list[FilaOferta]:
        with self._candado:
            filas = self._con.execute("SELECT * FROM ofertas ORDER BY numero, identificador").fetchall()
        return [FilaOferta(**dict(f)) for f in filas]

    def aprobadas(self) -> set[str]:
        """Identificadores de las ofertas aprobadas (RF-36: no se repite lo aprobado)."""
        with self._candado:
            filas = self._con.execute("SELECT identificador FROM ofertas WHERE estado = 'aprobada'").fetchall()
        return {f["identificador"] for f in filas}

    # -- cola --------------------------------------------------------------------------------------

    def encolar(self, identificador: str, tipo: TipoCola, datos: str = "{}") -> None:
        """Pone una oferta en la cola. Una oferta solo puede estar una vez: si ya está, no hace nada."""
        with self._candado:
            self._con.execute(
                "INSERT OR IGNORE INTO cola (identificador, tipo, prioridad, creado, datos) VALUES (?, ?, ?, ?, ?)",
                (identificador, tipo, PRIORIDAD[tipo], _ahora(), datos),
            )

    def siguiente(self) -> ItemCola | None:
        """El próximo elemento (por prioridad y orden de llegada). No lo saca: se quita con `quitar`."""
        pendientes = self.pendientes()
        return pendientes[0] if pendientes else None

    def pendientes(self) -> list[ItemCola]:
        """Toda la cola, en el orden en que se atiende."""
        with self._candado:
            filas = self._con.execute("SELECT * FROM cola ORDER BY prioridad, id").fetchall()
        return [ItemCola(f["identificador"], f["tipo"], f["prioridad"], f["creado"], f["datos"]) for f in filas]

    def quitar(self, identificador: str) -> None:
        with self._candado:
            self._con.execute("DELETE FROM cola WHERE identificador = ?", (identificador,))


# --- sesion.json -------------------------------------------------------------------------------------


def leer_sesion(carpeta: str | Path) -> dict[str, str | None]:
    """Rutas del JSON de resultados y del perfil de la última sesión (`None` si no hay o no se pueden leer)."""
    vacia: dict[str, str | None] = {"resultados": None, "perfil": None}
    try:
        datos = json.loads((Path(carpeta) / NOMBRE_SESION).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return vacia
    if not isinstance(datos, dict):
        return vacia
    return {clave: datos[clave] if isinstance(datos.get(clave), str) else None for clave in vacia}


def guardar_sesion(carpeta: str | Path, resultados: str | Path | None, perfil: str | Path | None) -> None:
    """Guarda las rutas de la sesión. Una ruta `None` conserva la que hubiera. Escribe y renombra."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    actual = leer_sesion(carpeta)
    if resultados is not None:
        actual["resultados"] = str(resultados)
    if perfil is not None:
        actual["perfil"] = str(perfil)
    descriptor, temporal = tempfile.mkstemp(dir=carpeta, prefix=".tmp_sesion_", suffix=".json")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as f:
            json.dump(actual, f, ensure_ascii=False, indent=2)
        os.replace(temporal, carpeta / NOMBRE_SESION)
    finally:
        Path(temporal).unlink(missing_ok=True)


# --- Bloqueo (RF-62) ---------------------------------------------------------------------------------


class ErrorBloqueo(Exception):
    """Otro proceso ya trabaja sobre la carpeta de salida. El mensaje es para el usuario."""


def _proceso_vivo(pid: int) -> bool:
    """¿Sigue existiendo el proceso `pid`? En Windows no se usa `os.kill`: con una señal 0 mataría el proceso."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        manejador = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not manejador:
            return ctypes.get_last_error() == 5  # acceso denegado: existe, pero es de otro usuario
        try:
            codigo = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(manejador, ctypes.byref(codigo)):
                return True
            return codigo.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(manejador)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class Bloqueo:
    """Archivo `fase2.lock` con el PID: solo un proceso a la vez sobre una carpeta de salida (RF-62)."""

    def __init__(self, carpeta: str | Path):
        self.carpeta = Path(carpeta)
        self.ruta = self.carpeta / NOMBRE_BLOQUEO
        self._mio = False

    def _pid_guardado(self) -> int | None:
        try:
            return int(self.ruta.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return None

    def adquirir(self) -> Aviso | None:
        """Crea el bloqueo. Con un proceso vivo que ya lo tiene: `ErrorBloqueo`. Si el dueño ya no existe, lo
        sustituye y devuelve el aviso `bloqueo_obsoleto`."""
        self.carpeta.mkdir(parents=True, exist_ok=True)
        aviso = None
        for _ in range(3):
            try:
                descriptor = os.open(self.ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                pid = self._pid_guardado()
                if pid is not None and _proceso_vivo(pid):
                    raise ErrorBloqueo(
                        f"otro proceso (PID {pid}) ya está trabajando sobre la carpeta de salida "
                        f"'{self.carpeta}'. Ciérralo antes de abrirla de nuevo."
                    ) from None
                detalle = f"el proceso {pid} ya no existe" if pid is not None else "el archivo no se podía leer"
                aviso = Aviso(
                    codigo="bloqueo_obsoleto",
                    mensaje=f"Se sustituyó un bloqueo anterior de la carpeta de salida ({detalle}).",
                )
                self.ruta.unlink(missing_ok=True)
                continue
            with os.fdopen(descriptor, "w", encoding="utf-8") as f:
                f.write(str(os.getpid()))
            self._mio = True
            return aviso
        raise ErrorBloqueo(f"no se pudo crear el bloqueo '{self.ruta}'.")

    def liberar(self) -> None:
        if self._mio:
            self._mio = False
            self.ruta.unlink(missing_ok=True)
