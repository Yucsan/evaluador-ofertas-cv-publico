# Pipeline de desarrollo

> **Estado:** aprobado el 2026-12-13. Define cómo se ejecutan las tareas de [tareas.md](tareas.md) con Claude Code: dos subagentes, hooks de calidad y un orquestador.

## 1. Visión general

```
usuario: /tarea T03
   │
   ▼
orquestador (sesión principal)
   │  1. lee la tarea en tareas.md y comprueba que la anterior está confirmada
   │  2. lanza el implementador ──► tests (fallan) → código → pytest + ruff
   │  3. lanza el revisor ───────► informe: APROBADO o CAMBIOS
   │  4. si CAMBIOS: vuelve a 2 con el informe (máximo 2 rondas)
   │  5. presenta el resumen al usuario
   ▼
usuario confirma → commit (si existe git)
```

Los hooks se ejecutan siempre, pase lo que pase en los prompts: son la parte determinista del control de calidad.

El orquestador es la sesión principal, no un tercer subagente, porque en Claude Code un subagente no puede lanzar otros subagentes.

---

## 2. Subagentes (`.claude/agents/`)

### 2.1 `implementador.md`
- **Herramientas:** Read, Edit, Write, Glob, Grep, Bash.
- **Recibe:** el identificador de la tarea (por ejemplo `T03`) y, en rondas siguientes, el informe del revisor.
- **Hace, en este orden** (tareas.md, «Cómo se trabaja cada tarea»):
  1. Lee la tarea, las secciones de `diseno.md` y los RF y CP de `requisitos.md` que cita.
  2. Escribe los tests `test_cpXX_...` y comprueba que **fallan**.
  3. Implementa lo mínimo para que pasen.
  4. Ejecuta `pytest` y `ruff check` en todo el proyecto.
- **Devuelve:** archivos creados o cambiados, CP cubiertos, salida resumida de pytest y ruff, y dudas sobre la spec.
- **Límites:**
  - No modifica `specs/`. Si la spec es ambigua o contradictoria, para y lo devuelve como duda.
  - No sale del repo ni lee el repo privado de datos. Los datos de test son ficticios.
  - No hace commits ni `git init`.
  - No hace más de lo que pide la tarea.

### 2.2 `revisor.md`
- **Herramientas:** Read, Glob, Grep, Bash (solo para ejecutar pytest, ruff y búsquedas). No edita.
- **Comprueba:**
  1. Cada RF citado por la tarea está implementado como dice `diseno.md`.
  2. Cada CP citado tiene su test `test_cpXX_...` y comprueba lo que dice el CP, no algo parecido.
  3. `pytest` y `ruff check` pasan.
  4. Guardrails de D3: validación Pydantic, citas literales, nunca `cumple` sin un `id` real del perfil.
  5. Sin datos reales: nombres, correos, teléfonos, rutas del repo privado, empresas de las 20 ofertas reales.
  6. Sin código fuera del alcance de la tarea.
- **Devuelve:** `APROBADO` o `CAMBIOS`, con una lista numerada de problemas (archivo, línea, qué falla y qué RF o CP incumple). Las sugerencias de estilo van aparte y no bloquean.

### 2.3 Modelos
- Implementador: el mismo modelo que la sesión (`inherit`).
- Revisor: el mismo modelo. Un revisor más débil que el implementador deja pasar errores.

---

## 3. Hooks (`.claude/settings.json` + `.claude/hooks/`)

Scripts en Python, para que funcionen igual en Windows y en Linux (GitHub Actions). Usan el Python de `.venv` si existe.

| Hook | Cuándo | Qué hace | Si falla |
|---|---|---|---|
| `ruff_archivo.py` | PostToolUse en Edit y Write sobre `*.py` | `ruff check` del archivo editado | Devuelve los errores a Claude para que los corrija (no bloquea la edición) |
| `calidad.py` | Stop y SubagentStop | `pytest -q` y `ruff check` de todo el proyecto | Bloquea el final del turno y devuelve el error. Si ya se bloqueó una vez (`stop_hook_active`), deja terminar para no entrar en bucle |
| `guardia_commit.py` | PreToolUse en Bash | En `git commit`, rechaza mensajes con `Co-Authored-By` o «Claude» (D8) | Bloquea el comando |

- Mientras no exista `pyproject.toml` (antes de T01), `calidad.py` no hace nada.
- Los tests marcados `@pytest.mark.ollama` no se ejecutan en los hooks: son lentos y necesitan Ollama.

---

## 4. Orquestador: skill `/tarea`

`.claude/skills/tarea/SKILL.md`, invocable solo por el usuario (`/tarea T03`).

1. Lee `T03` en `tareas.md`. Si la tarea anterior no está marcada como hecha en `decisiones.md`, avisa y para.
2. Lanza el implementador. Si devuelve dudas sobre la spec, las presenta al usuario y para.
3. Lanza el revisor sobre el resultado.
4. Si `CAMBIOS`: lanza otra vez el implementador con el informe. Como máximo **2 rondas**; después, para y lo deja al usuario.
5. Presenta al usuario: qué se hizo, CP cubiertos, resultado de pytest y ruff, veredicto del revisor y, si hay hito 🏁, qué puede probar.
6. Tras la confirmación del usuario: actualiza el estado en `decisiones.md` y, si existe git, propone el commit (sin firmar como Claude).

---

## 5. Cómo se comprueba el pipeline

Antes de usarlo con T01:
- `calidad.py` sin `pyproject.toml`: no bloquea.
- `guardia_commit.py`: un mensaje con `Co-Authored-By` se rechaza y uno normal pasa (se prueba con el JSON de entrada simulado, sin git real).
- `ruff_archivo.py`: un `.py` con un import sin usar produce el aviso.

T01 es la primera prueba real del ciclo completo.
