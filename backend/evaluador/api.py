"""API local de la fase 2 y servidor de la web (diseño §4.11; RF-66, RF-69, RF-70).

- Las rutas solo llaman a `servicio.py`: no hay lógica duplicada con la línea de comandos (RF-70).
- `ErrorServicio(codigo_http, mensaje)` se convierte en `{"detalle": mensaje}` con ese código.
- `web/dist` se sirve como estáticos en `/`; si no existe, `/` explica cómo compilar la web.
- El servidor escucha **solo** en 127.0.0.1: el host no es configurable (CP-135).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from evaluador.fase2.modelos import Decision
from evaluador.fase2.proyectos import FormularioProyecto
from evaluador.fase2.servicio import ErrorServicio, Servicio
from evaluador.llm import ErrorOllama

HOST = "127.0.0.1"  # fijo a propósito: sin usuarios ni contraseñas, la web no es accesible desde otros equipos
DIST = Path(__file__).resolve().parents[2] / "web" / "dist"

MENSAJE_SIN_WEB = (
    "<!doctype html><html lang='es'><meta charset='utf-8'><title>Evaluador</title>"
    "<body style='font-family:system-ui,\"Segoe UI\",sans-serif;max-width:40rem;margin:3rem auto'>"
    "<h1>La web todavía no está compilada</h1>"
    "<p>La API funciona (<code>/api/sesion</code>), pero falta la interfaz. Compílala una vez con:</p>"
    "<pre>cd web\nnpm install\nnpm run build</pre>"
    "<p>y vuelve a arrancar <code>python -m evaluador web --salida CARPETA</code>.</p></body></html>"
)


class PeticionSesion(BaseModel):
    """Cuerpo de `POST /api/sesion`: alguna de las dos rutas, o las dos."""

    model_config = ConfigDict(extra="forbid")

    resultados: str | None = None
    perfil: str | None = None


class PeticionGenerar(BaseModel):
    """Cuerpo de `POST /api/generar`: números concretos (opcional) y si se rehace lo aprobado."""

    model_config = ConfigDict(extra="forbid")

    numeros: list[int] | None = None
    rehacer: bool = False


class PeticionTexto(BaseModel):
    """Cuerpo de `POST /api/separar` y `POST /api/evaluar`: el texto pegado (RF-99)."""

    model_config = ConfigDict(extra="forbid")

    texto: str


class PeticionEmpresa(BaseModel):
    """Cuerpo de `POST /api/ofertas/{ident}/empresa` (RF-98)."""

    model_config = ConfigDict(extra="forbid")

    empresa: str


def _respuesta_error(codigo: int, mensaje: str) -> JSONResponse:
    return JSONResponse(status_code=codigo, content={"detalle": mensaje})


def crear_app(servicio: Servicio, dist: Path | None = None, trabajador: bool = True) -> FastAPI:
    """Crea la aplicación FastAPI sobre un servicio ya abierto.

    Con `trabajador`, el hilo que atiende la cola arranca con el servidor y se detiene al cerrarlo.
    `app.state.avisos` lleva los avisos de arranque (por ejemplo, Ollama caído).
    """
    dist = DIST if dist is None else Path(dist)

    @asynccontextmanager
    async def ciclo(_app: FastAPI) -> AsyncIterator[None]:
        if trabajador:
            servicio.iniciar_trabajador()
        try:
            yield
        finally:
            servicio.detener_trabajador()

    app = FastAPI(title="Evaluador de ofertas contra el CV", lifespan=ciclo, docs_url=None, redoc_url=None)
    app.state.servicio = servicio
    app.state.avisos = []

    @app.exception_handler(ErrorServicio)
    async def _error_servicio(_: Request, error: ErrorServicio) -> JSONResponse:
        return _respuesta_error(error.codigo_http, error.mensaje)

    @app.exception_handler(ErrorOllama)
    async def _error_ollama(_: Request, error: ErrorOllama) -> JSONResponse:
        return _respuesta_error(503, str(error))

    @app.exception_handler(RequestValidationError)
    async def _error_validacion(_: Request, error: RequestValidationError) -> JSONResponse:
        partes = []
        for fallo in error.errors():
            donde = ".".join(str(p) for p in fallo.get("loc", ()) if p != "body")
            partes.append(f"{donde}: {fallo.get('msg', 'valor no válido')}" if donde else str(fallo.get("msg")))
        return _respuesta_error(422, "Petición mal formada. " + "; ".join(partes))

    # Las rutas son síncronas a propósito: FastAPI las ejecuta en su grupo de hilos y el servicio ya
    # protege cada oferta con su candado.

    @app.get("/api/sesion")
    def ver_sesion() -> dict[str, Any]:
        return {**servicio.sesion(), "avisos": list(app.state.avisos), "avisos_perfil": servicio.avisos_perfil()}

    @app.post("/api/sesion")
    def elegir_sesion(cuerpo: PeticionSesion) -> dict[str, Any]:
        servicio.elegir_sesion(cuerpo.resultados, cuerpo.perfil)
        return {**servicio.sesion(), "avisos": list(app.state.avisos), "avisos_perfil": servicio.avisos_perfil()}

    @app.get("/api/ofertas")
    def listar() -> list[dict[str, Any]]:
        return servicio.listar()

    @app.get("/api/ofertas/{ident}")
    def ver(ident: str) -> dict[str, Any]:
        return servicio.ver(ident)

    @app.post("/api/generar")
    def generar(cuerpo: PeticionGenerar | None = None) -> dict[str, Any]:
        cuerpo = cuerpo or PeticionGenerar()
        resultado = servicio.generar(cuerpo.numeros, cuerpo.rehacer)  # comprueba Ollama antes de encolar (503)
        return {
            "resumen": resultado.preparacion.model_dump(mode="json", exclude={"ofertas"}),
            "encoladas": resultado.encoladas,
            "retomadas": resultado.retomadas,
            "omitidas": resultado.omitidas,
        }

    @app.post("/api/separar")
    def separar(cuerpo: PeticionTexto) -> dict[str, Any]:
        return servicio.separar_ofertas(cuerpo.texto)

    @app.post("/api/evaluar")
    def evaluar(cuerpo: PeticionTexto) -> dict[str, Any]:
        return servicio.evaluar(cuerpo.texto)

    @app.post("/api/ofertas/{ident}/empresa")
    def corregir_empresa(ident: str, cuerpo: PeticionEmpresa) -> dict[str, Any]:
        return servicio.corregir_empresa(ident, cuerpo.empresa)

    @app.get("/api/cola")
    def cola() -> dict[str, Any]:
        return servicio.estado_cola()

    @app.get("/api/ofertas/{ident}/exportacion")
    def exportacion(ident: str) -> dict[str, Any] | None:
        return servicio.exportacion(ident)

    @app.post("/api/ofertas/{ident}/decision")
    def decidir(ident: str, decision: Decision) -> dict[str, Any]:
        return servicio.decidir(ident, decision)

    @app.get("/api/exportados")
    def exportados() -> list[dict[str, Any]]:
        return servicio.exportados()

    @app.delete("/api/exportados/{ident}")
    def eliminar_exportado(ident: str) -> list[dict[str, Any]]:
        return servicio.eliminar_exportado(ident)

    @app.get("/api/archivos/{nombre}")
    def descargar(nombre: str) -> FileResponse:
        return FileResponse(servicio.ruta_exportado(nombre), filename=nombre)

    @app.get("/api/proyectos")
    def ver_proyectos() -> dict[str, Any]:
        return servicio.proyectos()

    @app.post("/api/proyectos")
    def anadir_proyecto(formulario: FormularioProyecto) -> dict[str, Any]:
        return servicio.guardar_proyecto(None, formulario)

    @app.post("/api/proyectos/recargar")
    def recargar_perfil() -> dict[str, Any]:
        return servicio.recargar_perfil()

    @app.put("/api/proyectos/{ident}")
    def editar_proyecto(ident: str, formulario: FormularioProyecto) -> dict[str, Any]:
        return servicio.guardar_proyecto(ident, formulario)

    @app.delete("/api/proyectos/{ident}")
    def borrar_proyecto(ident: str) -> dict[str, Any]:
        return servicio.borrar_proyecto(ident)

    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    else:

        @app.get("/", response_class=HTMLResponse)
        def sin_web() -> str:
            return MENSAJE_SIN_WEB

    return app


def servir(app: FastAPI, puerto: int) -> None:
    """Arranca uvicorn en 127.0.0.1 (CP-135). El host no se puede cambiar."""
    uvicorn.run(app, host=HOST, port=puerto, log_level="warning")

