# Tareas — Fase 1

> **Estado:** aprobado el 2026-12-13. Desarrolla [diseno.md](diseno.md). Cada tarea cita los requisitos (RF) y casos de prueba (CP) de [requisitos.md](requisitos.md) que cubre.

## Cómo se trabaja cada tarea

1. **Tests primero:** se escriben los tests de sus CP (`test_cpXX_...`) y se comprueba que fallan.
2. **Implementación** mínima hasta que pasen.
3. **`pytest` y `ruff check`** sin errores en todo el proyecto, no solo en la tarea.
4. **Revisión:** se comprueba que el código cumple los RF citados y que no hay datos reales en el repo.
5. **Confirmación del usuario** antes de pasar a la siguiente tarea (CLAUDE.md).
6. **Commit**, si ya existe el repositorio git (`git init` solo si el usuario lo pide). Sin `Co-Authored-By` ni menciones a Claude.

Los **hitos** (🏁) son puntos en los que el usuario puede usar algo real.

---

## Bloque A — Base y separación

### T01. Base del proyecto
- **Qué:** `pyproject.toml` con dependencias, ruff y pytest (diseño §1); paquete `backend/evaluador/` vacío con `__init__.py` y `__main__.py`; `backend/tests/` con un test trivial.
- **Hecho cuando:** `pip install -e .[dev]` funciona, `pytest` pasa y `ruff check` no da errores.

### T02. Utilidades de texto (`texto.py`)
- **Qué:** `normalizar`, `aparece` y `normalizar_url` (diseño §4.1).
- **Cubre:** RF-09. Base de CP-06, CP-16, CP-17 y CP-21.
- **Hecho cuando:** hay tests unitarios propios, incluidos tildes, mayúsculas, espacios múltiples, `refId`, `utm_*`, `gh_jid` y `/` final.

### T03. Separación de ofertas (`modelos.py` bloque 1 + `separacion.py`)
- **Qué:** `Aviso`, `OfertaSeparada`, `Separacion` y la función `separar(texto)`.
- **Cubre:** RF-02 a RF-06, RF-08 y RF-09. CP-01 a CP-09, CP-11 a CP-14, CP-16 a CP-19, CP-68 y CP-69.
- **Datos:** un archivo ficticio por CP en `backend/tests/datos/separacion/`.

### T04. Comando `separar` 🏁
- **Qué:** `cli.py` con el subcomando `separar` y el resumen de RF-07; lectura del archivo y errores de RF-01. `data/ejemplos/ofertas_ejemplo.txt` ficticio.
- **Cubre:** RF-01 y RF-07. CP-10 y CP-15.
- **🏁 Hito A:** el usuario ejecuta `python -m evaluador separar` sobre sus 20 ofertas reales y revisa los avisos.

### T05. Plantilla y validación de anotaciones 🏁
- **Qué:** `scripts/plantilla_anotaciones.py`, que genera `anotaciones.yaml` vacío (diseño §6), y la validación de un archivo de anotaciones: números y empresas coinciden, y cada cita aparece en su oferta.
- **Hecho cuando:** hay tests con anotaciones ficticias: una válida, una con cita inexistente y una con número equivocado.
- **🏁 Hito B:** el usuario genera la plantilla en el repo privado y empieza a anotar sus 20 ofertas, en paralelo con las tareas siguientes.

---

## Bloque B — Extracción y métricas

### T06. Configuración y cliente LLM (`config.py` + `llm.py`)
- **Qué:** valores por defecto y lectura del TOML (diseño §5); `LLM`, `OllamaLLM` (con `comprobar()`) y `LLMFalso` (diseño §4.3).
- **Cubre:** RF-10. CP-33 (con un servidor simulado, sin Ollama real) y la parte de configuración de CP-59.
- **Además:** un test marcado `@pytest.mark.ollama` que hace una llamada real y se salta si Ollama no está.

### T07. Extracción (`extraccion.py` + `prompts.EXTRACCION_V1`)
- **Qué:** modelos del bloque 2 y la función `extraer(oferta, llm, config)` (diseño §4.4).
- **Cubre:** RF-11 a RF-16. CP-20 a CP-32 y CP-34.

### T08. Métricas de extracción (`evaluacion.py` + `scripts/evaluar_extraccion.py`) 🏁
- **Qué:** emparejamiento, métricas y salida JSON y Markdown (diseño §6).
- **Cubre:** RF-17.
- **Hecho cuando:** hay tests con casos calculados a mano (precisión, cobertura y F1 conocidas).
- **🏁 Hito C:** con las anotaciones del usuario, primeras métricas reales de `qwen3.5:9b` frente a `Qwen2.5-3B`, con tiempos por oferta. Se decide el modelo definitivo.

---

## Bloque C — Perfil, comparación y semáforo

### T09. Perfil (`modelos.py` perfil + `perfil.py`)
- **Qué:** modelos del perfil, carga del YAML y mensajes de error legibles (diseño §4.5). `data/ejemplos/perfil_ejemplo.yaml`, ficticio.
- **Cubre:** RF-18 y RF-19. CP-35 a CP-38.

### T10. Comparación por código (`comparacion.py`, modo `codigo`)
- **Qué:** `candidatos()`, reglas de `parcial` para idiomas y años, y la función `comparar()` en modo `codigo` (diseño §4.6).
- **Cubre:** RF-20, RF-21 (paso 1), RF-23 y RF-24. CP-40, CP-41, CP-47 y CP-48.
- **Además:** tests propios de las reglas: B1 frente a B2, "3+ años", "1-2 años", "3 years" y nombres cortos como "Go".

### T11. Semáforo (`semaforo.py`)
- **Qué:** puntuación, color, eliminatorios y redondeo (diseño §4.7).
- **Cubre:** RF-25 a RF-27. CP-50 a CP-59 y CP-64 a CP-67.

### T12. Salida y comando `evaluar` 🏁
- **Qué:** `salida.py` (terminal, JSON y Markdown) y el subcomando `evaluar` completo, con progreso (diseño §4.8 y §5).
- **Cubre:** RF-28 a RF-31. CP-39, CP-60 a CP-63, y la parte de línea de comandos de CP-33.
- **🏁 Hito D:** primera evaluación completa de punta a punta con el perfil ficticio y las ofertas de ejemplo.

### T13. Borrador del perfil real (fuera del repo) 🏁
- **Qué:** Claude prepara `perfil.yaml` a partir de los CV del usuario, **con permiso previo para leerlos**, y lo guarda en el repo privado. El usuario lo revisa, y sobre todo las evidencias.
- **Hecho cuando:** el perfil carga sin errores con `perfil.py` y el usuario lo da por bueno.
- **🏁 Hito E:** primera evaluación real de las 20 ofertas con el perfil real. Se revisan los umbrales del semáforo (D15).

---

## Bloque D — Comparación con LLM

### T14. Comparación con LLM (`comparacion.py`, modo `llm` + `prompts.COMPARACION_V1`)
- **Qué:** el paso 2 de RF-21 y los guardrails de RF-22 (diseño §4.6).
- **Cubre:** RF-21 (paso 2) y RF-22. CP-42 a CP-46 y CP-49.

### T15. Documentación de la fase 1
- **Qué:** README con instalación, uso de los dos comandos, ejemplo con los datos ficticios y las métricas agregadas. Actualizar `decisiones.md`.
- **Hecho cuando:** alguien que clone el repo puede ejecutar el ejemplo siguiendo solo el README.

---

## Cobertura de casos de prueba

| CP | Tarea |
|---|---|
| CP-01 a CP-09, CP-11 a CP-14, CP-16 a CP-19, CP-68, CP-69 | T03 |
| CP-10, CP-15 | T04 |
| CP-20 a CP-32, CP-34 | T07 |
| CP-33 | T06 y T12 |
| CP-35 a CP-38 | T09 |
| CP-39 | T12 |
| CP-40, CP-41, CP-47, CP-48 | T10 |
| CP-42 a CP-46, CP-49 | T14 |
| CP-50 a CP-59, CP-64 a CP-67 | T11 (CP-59 también en T06) |
| CP-60 a CP-63 | T12 |
