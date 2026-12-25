# Diseño — Fase 1

> **Estado:** aprobado el 2026-12-13. Desarrolla [requisitos.md](requisitos.md) (RF-01 a RF-31). Las ideas reutilizadas de V2 se indican con *(V2)*.

---

## 1. Herramientas y dependencias

- **Python ≥ 3.12.** En local hay 3.13.
- **Dependencias:** `pydantic>=2.9`, `httpx>=0.27` (cliente de Ollama) y `pyyaml>=6` (perfil y anotaciones).
- **Desarrollo:** `pytest>=8` y `ruff>=0.8`.
- **Configuración del proyecto:** un único `pyproject.toml` en la raíz, con ruff (`line-length = 120`, reglas `E F I B UP SIM`) y pytest (`testpaths = ["backend/tests"]`) *(V2)*.
- **FastAPI no entra en la fase 1.** Se añadirá con la web local (D6: primero la línea de comandos).

---

## 2. Estructura del código

```
backend/
├── evaluador/
│   ├── __init__.py
│   ├── __main__.py      punto de entrada: python -m evaluador
│   ├── cli.py           argumentos y orquestación de los 4 bloques
│   ├── config.py        valores por defecto y lectura de --config
│   ├── modelos.py       todos los modelos Pydantic (sección 3)
│   ├── texto.py         normalizar texto y URL, buscar citas
│   ├── separacion.py    bloque 1
│   ├── llm.py           LLM (Protocol), OllamaLLM y LLMFalso   (V2)
│   ├── prompts.py       prompts versionados (EXTRACCION_V1, COMPARACION_V1)
│   ├── extraccion.py    bloque 2
│   ├── perfil.py        cargar y validar perfil.yaml
│   ├── comparacion.py   bloque 3: candidatos, reglas de parcial y LLM
│   ├── semaforo.py      bloque 4: puntuación y color
│   ├── salida.py        tabla de terminal, JSON y Markdown
│   └── evaluacion.py    métricas de la extracción (RF-17)
├── scripts/
│   ├── plantilla_anotaciones.py   crea el YAML vacío para anotar
│   └── evaluar_extraccion.py      calcula las métricas
└── tests/
    ├── datos/           ofertas y perfiles ficticios para los CP
    └── test_*.py        un archivo por módulo
```

Cada bloque es una función pura que recibe el resultado del bloque anterior. Los bloques 2 y 3 reciben además el LLM como parámetro, de modo que los tests le pasan un `LLMFalso` *(V2)*.

```
texto ──separar()──► Separacion ──extraer()──► [OfertaExtraida] ──comparar()──► [OfertaComparada] ──evaluar()──► [OfertaEvaluada] ──► terminal / JSON / Markdown
                                     ▲ LLM                          ▲ perfil (+ LLM)
```

---

## 3. Modelos Pydantic (`modelos.py`)

Todos llevan `ConfigDict(extra="forbid")` *(V2)*. Se muestran los campos, no el código.

### Bloque 1
- `Aviso`: `codigo` (por ejemplo `cortada`, `empresa_no_encontrada`, `posible_duplicada`) y `mensaje`.
- `OfertaSeparada`: `numero`, `empresa`, `url | None`, `texto`, `avisos: list[Aviso]`.
- `Separacion`: `ofertas: list[OfertaSeparada]`, `descartadas: list[{numero, empresa, motivo}]`, `avisos_generales: list[Aviso]`.

### Bloque 2
- `RequisitoLLM`, lo que devuelve el modelo: `cita` (2 a 300 caracteres), `tipo: Literal["obligatorio", "deseable"]` y `categoria: Literal["tecnologia", "experiencia", "formacion", "idioma", "certificacion", "otro"]`.
- `RespuestaExtraccion`, el esquema que se pasa a Ollama: `puesto: str` y `requisitos: list[RequisitoLLM]` (como máximo 40).
- `OfertaExtraida`: `oferta: OfertaSeparada`, `estado: Literal["extraida", "no_evaluada"]`, `motivo | None`, `puesto`, `requisitos: list[RequisitoLLM]`, `avisos`, `modelo` e `intentos`.

**La comprobación de la cita literal no va en un validador de Pydantic**, a diferencia de V2. Se hace después, en `extraccion.py`, porque RF-13 pide descartar solo el requisito, no toda la respuesta.

### Perfil (bloque 3)
- `ElementoBase`: `id` (minúsculas, números y guiones), `nombre`, `alias: list[str] = []`, `evidencia` (obligatoria, no vacía).
- `Tecnologia(ElementoBase)`: `nivel: Literal["basico", "intermedio", "avanzado"]`, `anios: float | None`.
- `Experiencia(ElementoBase)`: `puesto`, `empresa`, `desde: "AAAA-MM"`, `hasta: "AAAA-MM" | None` y `tareas: list[str]`. Sus `anios` se calculan a partir de las fechas.
- `Formacion(ElementoBase)`: `titulo`, `centro` y `anio`.
- `Idioma(ElementoBase)`: `nivel: Literal["A1", "A2", "B1", "B2", "C1", "C2", "nativo"]`.
- `Certificacion(ElementoBase)`: `emisor` y `anio`.
- `Competencia(ElementoBase)`: no tiene campos propios.
- `Perfil`: las seis listas. Un validador comprueba que los `id` son únicos en todo el perfil.

### Bloque 3
- `ResultadoLLM`: `indice` (posición del requisito), `estado: Literal["cumple", "parcial", "hueco"]`, `ids: list[str]` y `justificacion` (como máximo 200 caracteres).
- `RespuestaComparacion`, el esquema que se pasa a Ollama: `resultados: list[ResultadoLLM]`.
- `RequisitoComparado`: `requisito: RequisitoLLM`, `estado`, `ids`, `justificacion`, `candidatos: list[str]` y `avisos`.
- `OfertaComparada`: `extraida: OfertaExtraida`, `estado: Literal["comparada", "no_evaluada"]`, `motivo | None`, `requisitos: list[RequisitoComparado]` y `modo: Literal["codigo", "llm"]`.

### Bloque 4
- `OfertaEvaluada`: `comparada: OfertaComparada`, `color: Literal["verde", "ambar", "rojo", "gris"]`, `puntuacion: int | None`, `puntuacion_deseables: int | None` y `eliminatorios: list[int]` (índices de los requisitos).
- `Ejecucion`, el contenido del JSON: `fecha`, `modelo`, `modo_comparacion`, `perfil` (solo el nombre del archivo), `config` (umbrales usados), `separacion` y `ofertas: list[OfertaEvaluada]`.

---

## 4. Decisiones de cada módulo

### 4.1 `texto.py`
- `normalizar(t)`: quita tildes (NFKD), pasa a minúsculas y deja un solo espacio entre palabras *(V2)*.
- `aparece(cita, texto)`: devuelve si `normalizar(cita)` está contenido en `normalizar(texto)`. Si `normalizar(cita)` queda vacío (cita vacía o de solo espacios), devuelve `False`: una cita vacía nunca cuenta como literal (D3). Lo usan RF-06, RF-12 y RF-21.
- `normalizar_url(u)` aplica RF-09. Los parámetros que se quitan están en una constante: `refId`, `trackingId`, `trk`, `eBP`, `currentJobId` y `utm_*`.

### 4.2 `separacion.py`
- Cabecera: la expresión regular `^\s*===\s*empresa\s*:\s*(.*?)\s*===\s*$`, sin distinguir mayúsculas y aplicada línea a línea.
- El archivo se lee con `encoding="utf-8-sig"`, que quita el BOM. Los `\r\n` se convierten en `\n`.
- No llama a ningún LLM y no tiene dependencias, salvo `texto.py` y `modelos.py`.

### 4.3 `llm.py` *(V2)*
- `LLM` es un `Protocol` con el atributo `nombre` y el método `completar(sistema, usuario, esquema) -> str`. A diferencia de V2, el esquema se pasa en cada llamada, porque hay dos esquemas distintos (extracción y comparación).
- `OllamaLLM` llama a `POST /api/chat` con `format=esquema`, `stream=false` y las opciones `temperature=0`, `num_ctx` y `num_predict`. Usa `think=false` para los modelos que razonan antes de responder. El tiempo máximo por llamada es de 300 s.
- `OllamaLLM.comprobar()` llama a `GET /api/tags` y verifica que el modelo está descargado (RF-10).
- `LLMFalso` devuelve respuestas preparadas o calculadas y cuenta las llamadas *(V2)*.

### 4.4 `extraccion.py`
1. Si `len(texto) > max_caracteres`, la oferta queda `no_evaluada` y no se llama al LLM (RF-14).
2. Se llama al LLM y la respuesta se valida con `RespuestaExtraccion.model_validate_json`. Si hay error de JSON o de validación, se reintenta hasta 2 veces en total (RF-13).
3. Las citas que no aparecen en el texto se descartan, con aviso. El `puesto` que no aparece se deja vacío, con aviso.
4. Se quitan las citas duplicadas (normalizadas).

### 4.5 `perfil.py`
- Lee el YAML con `yaml.safe_load` y lo valida con `Perfil.model_validate`. Los errores de Pydantic se traducen a mensajes del tipo "`tecnologias[2].evidencia`: falta la evidencia".

### 4.6 `comparacion.py`
- `candidatos(cita, perfil)`: devuelve los `id` de los elementos cuyo `nombre` o alguno de sus `alias` aparecen en la cita como palabras completas (`contiene_palabras`, con la misma normalización que `aparece()`). Así se evitan falsos positivos como "Java" en "JavaScript" o "Go" en "Google" (D26). Las variantes como "Python3" o "GitHub" se cubren con alias.
- **Modo `codigo`** (RF-21):
  - Sin candidatos, el requisito es `hueco`. Con candidatos, es `cumple`, salvo que una de estas reglas lo baje a `parcial`:
    - **Idioma**: si la cita contiene un nivel MCER (A1 a C2) y es superior al del perfil. Los textos como "fluido" o "nativo" sin nivel MCER no se interpretan.
    - **Años**: si la cita contiene "N años", "N+ años", "N-M años", "N o más años", "entre N y M años", "N years", "N to M years" o "N yrs" (N también con letras, de uno/one a diez/ten), se toma la N más baja. La edad ("mayor de 18 años", "over 18") no cuenta. Si los `anios` del mejor candidato son menores, el requisito es `parcial`. Si ningún candidato tiene años, queda `cumple` y la justificación lo indica (D26).
  - La justificación la genera el código, por ejemplo: "pide 3 años; el perfil tiene 1 (python)".
- **Modo `llm`**: hay una llamada por oferta. El mensaje incluye los requisitos numerados, los candidatos de cada uno y el perfil resumido (una línea por elemento con `id`, nombre, nivel o años; sin la evidencia, para ahorrar contexto). Los guardrails de RF-22 se aplican después de validar la respuesta.

### 4.7 `semaforo.py`
- Aplica las reglas de RF-25 y RF-26 con los valores de `config`.
- **Redondeo**: se redondea hacia arriba en los valores medios (37,5 → 38, como en CP-55). Se usa `Decimal` con `ROUND_HALF_UP`, porque `round()` de Python redondea 0,5 al número par.

### 4.8 `salida.py`
- **Terminal**: solo biblioteca estándar, con columnas alineadas y los colores como emoji (🟢🟡🔴⚪). No se usa `rich`.
- **Archivos**: `evaluacion_AAAAMMDD_HHMMSS.json` (`Ejecucion.model_dump_json(indent=2)`) y `evaluacion_AAAAMMDD_HHMMSS.md`.
- **Markdown**: una sección por oferta, en el mismo orden que la tabla, con:
  - el color y la puntuación,
  - los eliminatorios,
  - los huecos obligatorios,
  - los parciales,
  - lo que cumple, con el `id` y la evidencia del perfil (RF-30),
  - los huecos deseables y los avisos.

---

## 5. Línea de comandos

```
python -m evaluador separar  OFERTAS.txt
python -m evaluador evaluar  OFERTAS.txt --perfil PERFIL.yaml --salida CARPETA
                             [--modelo NOMBRE] [--ollama-url URL]
                             [--comparacion codigo|llm] [--config CONFIG.toml]
```

- `separar` solo ejecuta el bloque 1 y muestra el resumen de RF-07. Sirve para revisar el archivo de ofertas sin gastar tiempo en el LLM.
- `evaluar` ejecuta los cuatro bloques y muestra el progreso, por ejemplo: `[3/20] Empresa Ejemplo… extraída (12 requisitos)`.
- `--comparacion` sustituye a la opción `--sin-llm` que planteaba RF-21. Su valor por defecto es `codigo`.
- Las variables de entorno `OLLAMA_MODEL` y `OLLAMA_URL` se usan si no se pasa la opción correspondiente *(V2)*.
- Precedencia (D22): para el modelo, `--modelo` > `OLLAMA_MODEL` > `modelo` del TOML > valor por defecto; para la URL, `--ollama-url` > `OLLAMA_URL` > `http://localhost:11434`. La URL no va en el TOML. Una variable de entorno vacía cuenta como no definida.
- El TOML es estricto: una clave desconocida, un tipo incorrecto o un valor fuera de rango terminan con un mensaje claro, para que una errata no cambie el semáforo sin avisar (D22).

### Configuración (`config.py`)
Los valores por defecto están en el código. `--config` acepta un TOML opcional que sobrescribe solo lo que indique:

| Clave | Valor por defecto |
|---|---|
| `modelo` | `qwen3.5:9b` |
| `comparacion` | `codigo` |
| `num_ctx` | 8192 |
| `num_predict` | 3000 |
| `max_caracteres_oferta` | 16000 |
| `max_intentos` | 2 |
| `umbral_verde` / `umbral_ambar` | 80 / 50 |
| `valor_parcial` | 0.5 |
| `max_huecos_verde` | 1 |
| `categorias_eliminatorias` | `["idioma", "formacion"]` |
| `minimo_caracteres_oferta` | 300 |

`max_caracteres_oferta = 16000` es una cifra prudente: con unos 3,5 caracteres por token en español, deja sitio al prompt y a la respuesta dentro de 8192 tokens. Las 20 ofertas reales tienen como máximo unos 11.300 caracteres.

---

## 6. Conjunto de evaluación (RF-17)

### Archivos (repo privado)
```
<repo-privado-datos>/
├── ofertas/ofertas_evaluacion.txt     ya existe: 20 ofertas
├── ofertas/anotaciones.yaml           lo rellena el usuario
└── resultados/metricas/               salida de evaluar_extraccion.py
```

### Formato de `anotaciones.yaml`
```yaml
archivo_ofertas: ofertas_evaluacion.txt
ofertas:
  - numero: 1                   # el mismo número que da `separar`
    empresa: Empresa Ejemplo       # solo para orientarse; se comprueba que coincide
    puesto: "Técnico/a informático/a PREVENTA"
    requisitos:
      - cita: "Experiencia mínima: Al menos 1 año"
        tipo: obligatorio
        categoria: experiencia
      - cita: "Carnet de conducir"
        tipo: deseable
        categoria: otro
```
- Cada `cita` anotada tiene que aparecer en su oferta, con la misma regla que `aparece()`. El script lo comprueba antes de calcular nada, para detectar erratas al anotar.
- El `puesto` anotado, si no está vacío, también tiene que aparecer en su oferta con la regla de `aparece()` (D21). Un puesto vacío no es error, para poder anotar poco a poco.
- `plantilla_anotaciones.py` genera este archivo con `numero`, `empresa` y `puesto` vacío por cada oferta, y la lista `requisitos` vacía. No sugiere ningún requisito, para que la referencia sea solo del usuario.

### Métricas (`evaluacion.py` + `evaluar_extraccion.py`)
- **Emparejamiento** *(V2)*: cada requisito anotado se empareja con uno extraído, primero si sus citas normalizadas son iguales y después si una contiene a la otra. Cada extraído se usa una sola vez.
- **Por oferta y en total:**
  - precisión, cobertura y F1 de los requisitos,
  - acierto de `tipo` y de `categoria` en los pares emparejados,
  - acierto del `puesto`.
- **Además:**
  - el porcentaje de citas rechazadas por el guardrail,
  - el porcentaje de ofertas no evaluadas,
  - el tiempo medio por oferta.
- **Salida:** un JSON y una tabla Markdown con la fecha, el modelo y la versión del prompt. Así se pueden comparar varios modelos y prompts. Solo las cifras agregadas pueden ir al escaparate (D7).

---

## 7. Pruebas

- Cada CP de `requisitos.md` es al menos un test. Se nombran `test_cp05_umbral_cortada`, etc., para poder rastrearlos.
- Las ofertas y los perfiles de prueba son ficticios y van en `backend/tests/datos/`. `data/ejemplos/` tiene `perfil_ejemplo.yaml` y `ofertas_ejemplo.txt`, también ficticios, para la demo.
- Ningún test llama a Ollama: los bloques 2 y 3 usan `LLMFalso`. Habrá un test opcional, marcado `@pytest.mark.ollama`, que se salta si Ollama no está disponible.
- `pytest` y `ruff check` tienen que pasar antes de cada commit (CLAUDE.md).

---

## Decisiones del diseño (2026-12-13)
1. Modelo por defecto: `qwen3.5:9b`. `Qwen2.5-3B` se medirá con las métricas para compararlo. El equipo tiene una RTX 3060 Ti (8 GB de VRAM). Si el 9B resulta demasiado lento con `num_ctx = 8192`, se reconsidera con los tiempos medidos.
2. `--sin-llm` pasa a ser `--comparacion codigo|llm`, con `codigo` por defecto. RF-21 se ha actualizado.
3. La plantilla de anotaciones sale vacía; el usuario anota sin sugerencias de Claude.
4. La configuración va en un TOML opcional (`--config`).
