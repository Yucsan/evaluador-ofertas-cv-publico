"""Cliente del LLM (diseño §4.3, idea de V2).

- `LLM`: protocolo que usan los bloques 2 y 3. El esquema JSON se pasa en cada
  llamada, porque hay dos esquemas distintos (extracción y comparación).
- `OllamaLLM`: llama a la API de Ollama con salida estructurada y temperatura configurable (0 por defecto).
- `LLMFalso`: respuestas preparadas o calculadas, para los tests.

Los errores de Ollama se convierten en `ErrorOllama`, con un mensaje en español
para el usuario (RF-10, CP-33).
"""

from collections.abc import Callable, Iterable
from typing import Any, Protocol, runtime_checkable

import httpx

# Tiempo máximo por llamada al modelo (diseño §4.3).
TIEMPO_MAXIMO_LLAMADA = 300.0
# Tiempo máximo para comprobar el servidor al arrancar: no hace falta esperar 300 s
# para saber que Ollama no responde.
TIEMPO_MAXIMO_COMPROBACION = 10.0

Esquema = dict[str, Any]


class ErrorOllama(Exception):
    """Ollama no responde, falta el modelo o la llamada ha fallado. El mensaje es para el usuario."""


@runtime_checkable
class LLM(Protocol):
    """Lo que necesitan los bloques 2 y 3 de un modelo de lenguaje."""

    nombre: str

    def completar(self, sistema: str, usuario: str, esquema: Esquema) -> str:
        """Devuelve el texto de la respuesta (JSON con la forma de `esquema`)."""
        ...


class OllamaLLM:
    """Modelo servido por Ollama (`POST /api/chat`)."""

    def __init__(
        self,
        modelo: str,
        url: str,
        num_ctx: int,
        num_predict: int,
        transporte: httpx.BaseTransport | None = None,
        temperatura: float = 0,
    ) -> None:
        self.nombre = modelo
        self.temperatura = temperatura
        self.url = url.rstrip("/")
        self.num_ctx = num_ctx
        self.num_predict = num_predict
        # `transporte` permite simular el servidor en los tests (httpx.MockTransport).
        self._cliente = httpx.Client(base_url=self.url, timeout=TIEMPO_MAXIMO_LLAMADA, transport=transporte)

    def comprobar(self) -> None:
        """Comprueba que Ollama responde y que el modelo está descargado (RF-10).

        Lanza `ErrorOllama` con un mensaje claro si no es así (CP-33).
        """
        try:
            respuesta = self._cliente.get("/api/tags", timeout=TIEMPO_MAXIMO_COMPROBACION)
            respuesta.raise_for_status()
            datos = respuesta.json()
        except httpx.HTTPStatusError as error:
            raise ErrorOllama(
                f"Ollama responde con un error en {self.url} (HTTP {error.response.status_code})."
            ) from None
        except httpx.HTTPError:
            raise ErrorOllama(
                f"Ollama no responde en {self.url}. Comprueba que está en marcha (`ollama serve`) "
                "o indica otra dirección con --ollama-url u OLLAMA_URL."
            ) from None
        except ValueError:
            raise ErrorOllama(
                f"la respuesta de {self.url}/api/tags no es JSON válido. ¿Es un servidor de Ollama?"
            ) from None

        modelos = datos.get("models", []) if isinstance(datos, dict) else []
        nombres = {m.get("name") for m in modelos if isinstance(m, dict)}
        nombres |= {m.get("model") for m in modelos if isinstance(m, dict)}
        # Ollama lista "modelo:latest" cuando se descarga "modelo" sin etiqueta.
        buscado = {self.nombre} if ":" in self.nombre else {self.nombre, f"{self.nombre}:latest"}
        if not nombres & buscado:
            raise ErrorOllama(
                f"el modelo '{self.nombre}' no está descargado en Ollama. Ejecuta `ollama pull {self.nombre}`."
            )

    def completar(self, sistema: str, usuario: str, esquema: Esquema) -> str:
        """Hace una llamada con salida estructurada y devuelve el contenido de la respuesta."""
        cuerpo = {
            "model": self.nombre,
            "messages": [
                {"role": "system", "content": sistema},
                {"role": "user", "content": usuario},
            ],
            "format": esquema,
            "stream": False,
            # Para los modelos que razonan antes de responder.
            "think": False,
            "options": {"temperature": self.temperatura, "num_ctx": self.num_ctx, "num_predict": self.num_predict},
        }
        try:
            respuesta = self._cliente.post("/api/chat", json=cuerpo)
            respuesta.raise_for_status()
            contenido = respuesta.json()["message"]["content"]
        except httpx.TimeoutException:
            raise ErrorOllama(
                f"tiempo agotado: el modelo '{self.nombre}' no respondió en {TIEMPO_MAXIMO_LLAMADA:.0f} s."
            ) from None
        except httpx.HTTPStatusError as error:
            raise ErrorOllama(
                f"Ollama respondió con un error (HTTP {error.response.status_code}): {error.response.text[:200]}"
            ) from None
        except httpx.HTTPError as error:
            raise ErrorOllama(f"no se pudo llamar a Ollama en {self.url}: {error}") from None
        except (ValueError, KeyError, TypeError):
            raise ErrorOllama("la respuesta de Ollama no tiene el formato esperado (falta message.content).") from None
        if not isinstance(contenido, str):
            raise ErrorOllama("la respuesta de Ollama no tiene el formato esperado (message.content no es texto).")
        return contenido


Calculo = Callable[[str, str, Esquema], str]


class LLMFalso:
    """LLM de prueba: devuelve respuestas preparadas o calculadas y cuenta las llamadas (V2).

    - Con una lista, devuelve sus elementos en orden. Si un elemento es una
      excepción, la lanza (por ejemplo, para simular un tiempo agotado).
    - Con una función `(sistema, usuario, esquema) -> str`, devuelve lo que calcule.
    """

    def __init__(self, respuestas: Iterable[str | BaseException] | Calculo, nombre: str = "falso") -> None:
        self.nombre = nombre
        self._calculo: Calculo | None = respuestas if callable(respuestas) else None
        self._pendientes: list[str | BaseException] = [] if callable(respuestas) else list(respuestas)
        self.llamadas = 0
        self.peticiones: list[tuple[str, str, Esquema]] = []

    def completar(self, sistema: str, usuario: str, esquema: Esquema) -> str:
        self.llamadas += 1
        self.peticiones.append((sistema, usuario, esquema))
        if self._calculo is not None:
            return self._calculo(sistema, usuario, esquema)
        assert self._pendientes, f"LLMFalso: no quedan respuestas preparadas (llamada {self.llamadas})."
        siguiente = self._pendientes.pop(0)
        if isinstance(siguiente, BaseException):
            raise siguiente
        return siguiente
