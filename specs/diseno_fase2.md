# Diseño — Fase 2

> **Estado:** aprobado el 2026-12-14. Desarrolla [requisitos_fase2.md](requisitos_fase2.md) (RF-32 a RF-78). Se apoya en el [diseño de la fase 1](diseno.md), que sigue vigente.

---

## 1. Herramientas y dependencias

- **Backend**, nuevas dependencias en `pyproject.toml`:
  - `langgraph` y `langgraph-checkpoint-sqlite` (grafo, pausa y estado en SQLite, RF-57 y RF-62),
  - `fastapi` y `uvicorn` (web local, RF-66),
  - `python-docx` (CV y carta en .docx, RF-55),
  - `pypdf` (contar páginas del PDF y extraer su texto para comparar con el .docx, RF-54 y CP-115).
- **LibreOffice** no es una dependencia de Python: se llama a `soffice` como programa externo. Ruta configurable (`soffice`).
- **Web**, en `web/` *(V2)*: React 19, TypeScript, Vite, Vitest, Testing Library y jsdom. **Sin librería de componentes ni de rutas**: CSS propio y navegación por `#` (hash), para tener pocas dependencias y nada que cargar de internet (RF-66).
- **Calidad:** `pytest` y `ruff` como en la fase 1; en `web/`, `tsc --noEmit` y `vitest run` (RF-72).

---

## 2. Estructura del código

La fase 2 va en un subpaquete propio, `evaluador/fase2/`, para no mezclarla con la fase 1. La fase 1 solo cambia en el perfil (sección 4.1).

```
backend/
├── evaluador/
│   ├── (módulos de la fase 1)
│   ├── modelos.py        + Contacto, Proyecto; Perfil con contacto y proyectos
│   ├── perfil.py         + validación de proyectos.tecnologias
│   ├── prompts.py        + CARTA_V1, RESUMEN_V1, AFIRMACIONES_V1, EXAGERA_V1
│   ├── config.py         + claves de la fase 2 (sección 6)
│   ├── llm.py            + temperatura configurable por instancia
│   ├── cli.py            + subcomandos generar y web
│   ├── api.py            FastAPI: rutas de RF-70 y web compilada
│   └── fase2/
│       ├── modelos.py    modelos Pydantic de la fase 2 (sección 3)
│       ├── entrada.py    bloque 1: cargar JSON, seleccionar, revisar ids, identificador
│       ├── idioma.py     detección de idioma (RF-41)
│       ├── vocabulario.py  carga de data/vocabulario_tecnologias.txt
│       ├── guardian.py   G1–G8 y avisos (RF-44, RF-60)
│       ├── redaccion.py  mensajes al LLM y una redacción de carta o resumen
│       ├── cv.py         selección y orden del CV (RF-52)
│       ├── exportar.py   .docx, PDF con soffice, nombres de archivo (RF-55)
│       ├── almacen.py    SQLite: cola, índice de ofertas, bloqueo (RF-62, RF-63)
│       ├── grafo.py      grafo de LangGraph (RF-57 a RF-59)
│       ├── servicio.py   operaciones comunes de la CLI y la API
│       └── evaluacion.py métricas del bloque 6
├── scripts/
│   ├── plantilla_evaluacion_fase2.py   YAML vacío para el juicio de Claude
│   └── evaluar_fase2.py                informe JSON + Markdown (RF-76)
└── tests/
    └── fase2/            un test_*.py por módulo, con datos ficticios
data/
└── vocabulario_tecnologias.txt         unas 300 tecnologías, una por línea
web/
├── index.html, vite.config.ts, tsconfig.json, package.json
└── src/
    ├── main.tsx, App.tsx      navegación por hash: #/, #/oferta/<id>, #/exportados
    ├── api.ts                 llamadas a /api y consulta cada 2 s
    ├── tipos.ts               tipos de las respuestas de la API
    ├── estilos.css
    ├── pantallas/Resultados.tsx, Revision.tsx, Exportados.tsx
    └── componentes/           TextoOferta, Carta, VistaCV, PanelAvisos, Historial, Confirmacion…
```

**Regla de capas:** `servicio.py` es la única puerta a la fase 2. La CLI y la API solo llaman a `servicio.py`, así no hay lógica duplicada (RF-70). Los módulos de `fase2/` salvo `grafo.py`, `almacen.py` y `servicio.py` son funciones puras y se prueban sin LangGraph ni SQLite.

```
JSON evaluar ─entrada.preparar()─► [OfertaFase2] ─servicio.generar()─► cola (almacen)
                                                                         │ trabajador (1 a la vez)
                                                                         ▼
       grafo: redactar_carta ⇄ guardian_carta → redactar_resumen ⇄ guardian_resumen → armar_cv
              → revision_humana (interrupt) ─decisión─► exportar / redactar de nuevo / editar / descartar
```

---

## 3. Modelos Pydantic (`fase2/modelos.py`)

Todos con `ConfigDict(extra="forbid")`, como en la fase 1.

### Perfil (cambios en `modelos.py`)
- `Contacto`: `nombre` (obligatorio), `email`, `telefono`, `ciudad`, `linkedin`, `github`, `web` (todos opcionales).
- `Proyecto(ElementoBase)`: `descripcion`, `tecnologias: list[str]` (ids), `url: str | None`, `anio: int`, `mes: int | None = Field(default=None, ge=1, le=12)` (D43). Orden y formato: `cv.py` ordena por `(anio, mes or 0)` descendente y muestra `MM/AAAA` o `AAAA`; `comparacion.py` usa el mismo formato si muestra la fecha del proyecto.
- `Perfil`: + `contacto: Contacto | None = None` y `proyectos: list[Proyecto] = []`. `proyectos` se añade a `SECCIONES_PERFIL`, así cuenta en la unicidad de ids y en la comparación (RF-50).

### Bloque 1
- `OfertaFase2`: `identificador`, `numero`, `empresa`, `url`, `puesto`, `texto`, `color`, `puntuacion`, `requisitos: list[RequisitoComparado]` (ya revisados, RF-34), `avisos`, `origen` (nombre del JSON) y `modo_comparacion`.
- `Preparacion`: `ofertas: list[OfertaFase2]`, `repetidas: list[{numero, de_numero}]`, `ya_aprobadas: list[str]`, `total`, `verdes`, `ambar`, `avisos_generales`.

### Bloque 2 y resumen
- `FraseLLM`: `texto` (1–600 caracteres) e `ids: list[str]`.
- `RespuestaCarta`, el esquema que se pasa a Ollama: `saludo`, `parrafos: list[list[FraseLLM]]` (3–4), `despedida`.
- `RespuestaResumen`: `frases: list[FraseLLM]` (2–3).
- `ErrorGuardian`: `codigo` (G1…G8 por nombre: `formato`, `id_inexistente`, `afirma_hueco`, `sin_respaldo`, `numero`, `nivel`, `afirmacion_sin_id`, `longitud`), `frase: int | None` (posición global de la frase), `mensaje`.
- `Version`: `numero`, `origen: Literal["redactor", "usuario"]`, `fecha`, `comentario: str | None`, `contenido` (`RespuestaCarta` o `RespuestaResumen`, o texto libre si es del usuario), `errores: list[ErrorGuardian]`, `avisos: list[Aviso]`, `quitadas: list[{texto, motivo}]`.
- `Documento`: `tipo: Literal["carta", "resumen"]`, `estado: Literal["lista", "requiere_revision", "fallida"]`, `motivo: str | None`, `idioma: Literal["es", "en"]`, `versiones: list[Version]`, `redacciones: int`, `modelo`, `prompt`, `segundos`.

### Bloque 3
- `CVArmado`: listas de ids por sección (`experiencia`, `otras` (D44), `proyectos`, `tecnologias`, `formacion`, `certificaciones`, `idiomas`), `tareas: dict[id_experiencia, list[int]]` (índices de tareas elegidas), `compactos: list[id]` (puestos solo con cabecera), `avisos`. Sin `competencias` (D44: las competencias blandas ya no salen en el CV).
- Cambios en `Perfil` (D44, T37): `Experiencia.otra: bool = False`; `Tecnologia.area: Literal["programacion", "web", "bases_de_datos", "datos", "despliegue", "ia", "diseno", "otras"] | None = None` (sin área = `otras`); `Contacto.titular: str | None = None`. Compatibles hacia atrás: un perfil sin estos campos carga igual.
- Si el servicio ya guardó un `CVArmado` con `competencias` (estado de una sesión anterior), al leerlo se ignora ese campo (`extra="ignore"` o migración al cargar); no puede romper la retoma de una carpeta de salida existente (RF-62).

### Bloque 4
- `EstadoOferta = Literal["en_cola", "generando", "en_revision", "aprobada", "descartada", "error"]`.
- `Decision`: `accion: Literal["aprobar", "editar", "cambios", "descartar", "reabrir"]`, `confirmar: bool = False`, `destino: Literal["carta", "resumen"] | None`, `texto: str | None` (edición), `comentario: str | None` (cambios), `cv: CVArmado | None` (edición del CV).
- `EstadoGrafo` (estado de LangGraph, TypedDict con modelos dentro): `oferta`, `carta`, `resumen`, `cv`, `estado`, `decision_pendiente`, `exportados: list[str]`, `fecha_aprobacion`.

### Bloque 6
- `JuicioOferta`: `identificador`, `empresa`, `afirmaciones_sin_respaldo: list[{frase, motivo}]`, `bloqueos_injustos: list[{codigo, motivo}]`, `calidad: {relevancia, claridad, tono, personalizacion, idioma}` (enteros 1–5), `cv: int` (1–5), `comentario`.
- `JuiciosFase2`: `conjunto`, `evaluador = "claude"`, `ofertas: list[JuicioOferta]`.
- `InformeFase2`: cabecera (fecha, conjunto, modelo, prompts, etiqueta) + métricas de RF-74 + medias del juicio + objetivos cumplidos o no (RF-77) + acuerdo del usuario (RF-78).

---

## 4. Decisiones de cada módulo

### 4.1 Perfil (`modelos.py`, `perfil.py`)
- `perfil.py` comprueba que cada id de `proyectos[].tecnologias` existe y es de una tecnología; si no, error con el campo (`proyectos[2].tecnologias[0]`), como RF-18.
- `comparacion.candidatos()` ya recorre `SECCIONES_PERFIL`, así que los proyectos entran sin más cambios. Hay que comprobar que los tests de la fase 1 siguen pasando.
- `data/ejemplos/perfil_ejemplo.yaml` gana `contacto` y dos proyectos ficticios.

### 4.2 `entrada.py` (bloque 1)
- `cargar_ejecucion(ruta) -> Ejecucion` con `Ejecucion.model_validate_json`.
- `preparar(ejecucion, perfil, nombre_perfil, numeros, aprobadas) -> Preparacion`: filtra verde/ámbar, ordena (verdes antes, puntuación descendente), revisa ids (RF-34, avisos `id_inexistente` y `sin_respaldo`), quita repetidas (RF-35) y calcula el identificador.
- `identificador(oferta)`: los 12 primeros caracteres hexadecimales del SHA-256 de `normalizar_url(url)` o, sin URL, de `normalizar(empresa) + "\n" + normalizar(texto)`.

### 4.3 `idioma.py`
- Dos listas de unas 40 palabras frecuentes (es/en). Se cuentan apariciones por palabras completas en el texto normalizado.
- Se cuentan palabras (vocabulario ampliado) y señales del texto original (ñ, tildes, «¿¡», -ción/-ing). Textos largos: un idioma gana con 1,5 veces las del otro y 10 como mínimo. Textos cortos (menos de 40 palabras): bastan 3 con la misma ventaja. Texto largo sin es ni en: `en` con aviso `idioma_no_soportado`. Sin señales suficientes o sin mayoría: **indeterminado** → se redactan **dos cartas** (`es` principal y `en` alternativa), aviso `idioma_indeterminado`. El estado de la oferta lleva `carta_alternativa: Documento | None`; guardián, edición, cambios y exportación tratan cada carta con su idioma; `Decision.destino` admite `carta_alternativa`. El CV va una vez, con el idioma de la carta principal.
- Confirmación al aprobar (T35): `servicio` exige `confirmar` si la carta, el resumen o la alternativa vigentes tienen avisos. Tiempos (T35): el nodo `exportar` guarda `segundos_exportacion`. API (T35): `generar` comprueba Ollama antes de encolar.

### 4.4 `guardian.py`
Funciones puras. `comprobar(frases, contexto) -> (errores, avisos)`, donde `contexto` lleva el perfil, los requisitos de la oferta, el vocabulario, el idioma y los límites de longitud. Dos modos:
- **Con ids** (redactor): cada frase se comprueba contra sus `ids`.
- **Contra todo el perfil** (ediciones del usuario, RF-60): se trocea el texto en frases por puntuación y los «ids» de cada frase son todos los del perfil; todo lo que se encuentre se devuelve como aviso.

Detalle:
- **G2**: ids que no existen.
- **G4**: se buscan en la frase, con `contiene_palabras`, los nombres y alias de **todos** los elementos del perfil y los términos del vocabulario. Un elemento del perfil encontrado tiene que estar entre los ids de la frase o ser tecnología de un proyecto citado. Un término del vocabulario que no es nombre ni alias de nada del perfil es error.
- **G3**: para cada requisito `hueco`, sus **claves** son los términos del vocabulario que aparecen en la cita y que no están en el perfil. Si una clave aparece en la frase, error. Si la cita no tiene ninguna clave, G3 no puede decidir: lo cubren G7 y `exagera`. Es una limitación conocida.
- **G5**: se extraen los números (cifras y los números escritos del 1 al 10 en es/en). Para «N años»/«N years»: N ≤ ⌊máximo de `anios` de los ids citados⌋ (en experiencias, `anios()` calculado). Cualquier otro número tiene que aparecer en `anio`, en las fechas `desde`/`hasta` o en el texto (`evidencia`, `tareas`, `descripcion`) de los ids citados.
- **G6**: lista de palabras de nivel alto (es/en). Si aparece, todas las tecnologías de la frase tienen que ser `avanzado` y los idiomas C1, C2 o nativo.
- **G7 y `exagera`**: una sola llamada al LLM por redacción para G7 (todas las frases sin ids a la vez) y otra para `exagera` (todas las frases con ids y su evidencia). Esquema con una lista de `{frase, si_no, motivo}`. Si la llamada falla, se añade un aviso `guardian_llm_no_disponible` y no se bloquea.
- **G8**: palabras con la expresión regular `\w+`, sin saludo, despedida ni firma.
- Orden: primero las comprobaciones de código (G1–G6, G8) y solo si pasan, las de LLM, para no gastar llamadas.

### 4.5 `redaccion.py`
- `mensaje_carta(oferta, perfil, idioma, anterior, errores, comentario) -> (sistema, usuario)`: el perfil va en un formato compacto (id, nombre, nivel, años, evidencia) y la oferta con sus requisitos `cumple`/`parcial` ordenados según RF-42. Los `hueco` **no se pasan** al redactor: así no puede mencionarlos por error.
- `redactar(llm, mensaje, esquema) -> RespuestaCarta | ErrorGuardian(formato)`: una sola llamada; el bucle de reintentos lo lleva el grafo.
- `quitar_frases(respuesta, errores)`: aplica RF-46 y devuelve la respuesta limpia y la lista de frases quitadas.
- Prompts versionados en `prompts.py`: `CARTA_V1`, `RESUMEN_V1`, `AFIRMACIONES_V1` (G7) y `EXAGERA_V1`, con una versión en uso por tipo, como `EXTRACCION_V2`.
- Temperatura de redacción **0,4** (configurable): con 0 las cartas salen muy rígidas y las correcciones repiten el mismo error. El guardián usa 0.

### 4.6 `cv.py`
- `armar_cv(oferta, perfil, limites, hoy) -> CVArmado`: función pura con las reglas de RF-52. «Relevante» = id en algún requisito `cumple`/`parcial`. Una tarea es relevante si contiene (por palabras) el nombre o un alias de un elemento relevante.
- `textos_cv(cv, perfil, idioma) -> list[(seccion, lineas)]`: el contenido listo para exportar. Lo usan el .docx y la vista previa de la web, para que sean iguales.
- **D44 (T37)**: `armar_cv` reparte los puestos entre `experiencia` (`otra=False`) y `otras` (`otra=True`); las `otras` no llevan entrada en `tareas` y se muestran en una línea. `secciones_cv` devuelve las claves en este orden: `formacion`, `tecnologias`, `proyectos`, `experiencia`, `otras`, `certificaciones`, `idiomas` (más cabecera y resumen sin clave). Las tecnologías elegidas se agrupan por `area` en el orden de RF-80, con una línea por área y sin nivel; los títulos de área van en `TITULOS` por idioma. Una función pura `_titular(cv, perfil, relevantes, obligatorios)` arma la línea de titular. `_fecha_mes(aaaa_mm, idioma)` da `nov 2026` / `Nov 2026`; la usan experiencia y proyectos. Las certificaciones son solo las relevantes. El prompt del resumen (`prompts.py`) pide el estilo de RF-81, sin cambiar sus límites.

### 4.7 `exportar.py`
- `docx_cv(...)` y `docx_carta(...)` con `python-docx`: márgenes de 2 cm, Calibri 11 (títulos 13), estilos de párrafo propios, sin tablas ni imágenes.
- `a_pdf(ruta_docx, soffice, timeout=120)`: `soffice --headless --convert-to pdf --outdir <carpeta> <docx>` con un perfil de usuario temporal (`-env:UserInstallation=file:///…`) para que no choque con un LibreOffice abierto. Error o tiempo agotado → aviso `sin_pdf`.
- `paginas(pdf)` con `pypdf` (aviso `cv_largo` si > 2).
- `nombre_archivo(tipo, empresa, identificador)`: `normalizar` + caracteres no alfanuméricos a `_`, sin `_` repetidos (CP-119).
- Se escribe primero en un archivo temporal y después se renombra, para no dejar archivos a medias.

### 4.8 `almacen.py`
- Un SQLite en la carpeta de salida, `estado_fase2.sqlite`. LangGraph guarda ahí sus *checkpoints* (`SqliteSaver`) y `almacen.py` añade dos tablas propias:
  - `ofertas`: `identificador`, `numero`, `empresa`, `puesto`, `color`, `puntuacion`, `estado`, `actualizado`. Es un **índice** para listar rápido; la fuente de verdad es el estado del grafo, y el índice se actualiza en cada nodo.
  - `cola`: `identificador`, `tipo` (`generar` o `cambios`), `prioridad` (0 para cambios, 1 para generar), `creado`.
- `sesion.json` en la carpeta de salida guarda las rutas del JSON de resultados y del perfil, para que `web` sin opciones retome la última sesión.
- **Bloqueo** (RF-62): archivo `fase2.lock` con el PID. Si existe y ese proceso sigue vivo → error. Si el proceso ya no existe → se sustituye, con aviso.

### 4.9 `grafo.py`
- `StateGraph(EstadoGrafo)` con los nodos de RF-57. Aristas condicionales tras cada guardián: sin errores → siguiente; con errores y menos de 3 redacciones → redactar otra vez; con errores tras 3 → `quitar_frases` → siguiente.
- `revision_humana` llama a `interrupt()` y recibe una `Decision`. Las decisiones se aplican en nodos (`aplicar_edicion`, `exportar`, `descartar`, `reabrir`) que **vuelven a `revision_humana`**: el grafo no termina nunca, así se puede reabrir (RF-59). En `aprobada` o `descartada` solo se acepta `reabrir`.
- Una decisión no válida para el estado actual (aprobar una `fallida`, aprobar `requiere_revision` sin `confirmar`, cualquier cosa salvo `reabrir` en `aprobada`) la rechaza `servicio.py` **antes** de reanudar el grafo, con un error que la API convierte en 409.
- `thread_id` = identificador de la oferta. La reanudación tras un cierre (RF-62, CP-130) la da el *checkpointer*: se vuelve a invocar el hilo con `None` y continúa desde el último nodo guardado.

### 4.10 `servicio.py`
- `abrir(salida, perfil, resultados)`: bloqueo, carga y `sesion.json`.
- `generar(numeros, rehacer)`: `entrada.preparar` + encolar.
- `trabajar_cola(parar)`: bucle que saca de la cola por prioridad y ejecuta el grafo hasta la pausa. En la CLI corre hasta vaciar la cola; en la web, en un hilo aparte.
- `listar()`, `ver(identificador)`, `decidir(identificador, decision)`, `estado_cola()`, `ruta_exportado(nombre)` (rechaza `..`, `/`, `\`).
- Un único `threading.Lock` por hilo de oferta evita que el trabajador y una petición de la web toquen la misma oferta a la vez. Una decisión sobre una oferta `generando` → 409.

### 4.11 `api.py`
| Método | Ruta | Uso |
|---|---|---|
| GET | `/api/sesion` | Rutas actuales y si falta elegir alguna |
| POST | `/api/sesion` | Elegir JSON de resultados y perfil |
| GET | `/api/ofertas` | Todas las ofertas del JSON, con estado de la fase 2 (RF-67) |
| GET | `/api/ofertas/{id}` | Detalle: oferta, carta, resumen, CV, avisos, historial y textos del perfil citados |
| POST | `/api/generar` | Encolar (opcional: lista de números) |
| GET | `/api/cola` | Oferta en curso y pendientes; con progreso de la tanda (D44, RF-82) |
| GET | `/api/ofertas/{id}/exportacion` | Progreso de la exportación en curso de esa oferta, o `null` (D44, RF-82) |
| POST | `/api/ofertas/{id}/decision` | Cuerpo `Decision` |
| GET | `/api/exportados` | Lista de aprobadas con sus archivos |
| GET | `/api/archivos/{nombre}` | Descarga |

- Las ofertas rojas y grises tienen como identificador el mismo hash; su detalle solo trae la fase 1.
- Errores: `ErrorServicio(codigo_http, mensaje)` → `HTTPException` con `{"detalle": mensaje}`.
- Monta `web/dist` como estáticos en `/`. Si no existe, `/` muestra un mensaje que explica cómo compilar la web.
- `uvicorn.run(app, host="127.0.0.1", port=puerto)`; el host **no** es configurable (CP-135).

### 4.12 `web/`
- `tipos.ts` se escribe a mano a partir de los modelos de la sección 3: son pocos y así no hace falta un generador.
- `api.ts`: `fetch` con manejo de errores que muestra `detalle`. Consulta `/api/cola` cada 2 s solo mientras haya algo en cola o generando.
- **Progreso (D44, T38).** Modelo `Progreso`: `paso: str` (texto claro, por ejemplo «Redactando la carta (redacción 2 de 3)»), `paso_numero: int`, `pasos_total: int`, `segundos: float`, `porcentaje: int` (0–100). `/api/cola` añade `hechas`, `total` y `progreso` de la tanda (con el `Progreso` de la oferta en curso dentro de `en_curso`); sin cola, `progreso` es `null`. El grafo avisa de cada paso con un `ctx.progreso(paso_numero, texto)`, igual que `trabajar_cola` ya avisa de la oferta con `progreso(identificador)`; el servicio lo guarda en memoria (no en SQLite: es un dato efímero) con su propio `threading.Lock`, distinto del bloqueo de la carpeta, para que consultarlo nunca espere a la generación. El porcentaje no retrocede: se guarda el máximo ya mostrado. La exportación (`exportar.py`) avisa tras cada archivo con el mismo mecanismo; como `POST decision` con `aprobar` es una petición que bloquea hasta terminar, `GET /api/ofertas/{id}/exportacion` se atiende en otro hilo (FastAPI ejecuta las rutas síncronas en un grupo de hilos) y lee ese dato en memoria. Los pasos son: generar, 5 (RF-82); exportar, 4 o 6.
- Componente `BarraProgreso.tsx` (`<progress>` o `div` con `role="progressbar"`, `aria-valuenow`, `aria-valuemin`, `aria-valuemax` y texto visible). Lo usan la pantalla Resultados (generación) y la de Revisión (exportación, con los botones de decisión desactivados). Sin animaciones que dependan del tiempo, para que las pruebas con jsdom sean deterministas; el tiempo transcurrido sale del dato `segundos` de la API.
- La vista previa del CV (`web/src/pantallas/revision`) pasa a las claves de sección de D44: `otras` nuevo, `competencias` fuera.
- La vista previa del CV usa los textos de `textos_cv` que devuelve la API, no los recalcula.
- Fuentes del sistema (`system-ui, "Segoe UI", sans-serif`): nada se descarga.

---

## 5. Línea de comandos

```
python -m evaluador generar --resultados EVALUACION.json --perfil PERFIL.yaml --salida CARPETA
                            [--numeros 3,7] [--rehacer] [--modelo NOMBRE] [--ollama-url URL] [--config CONFIG.toml]
python -m evaluador web     --salida CARPETA [--resultados EVALUACION.json] [--perfil PERFIL.yaml]
                            [--puerto 8000] [--modelo NOMBRE] [--ollama-url URL] [--config CONFIG.toml]
```

- `generar` muestra el resumen de RF-39, después el progreso (`[2/9] Empresa Ejemplo… carta lista (2 redacciones), CV armado`) y al final los estados.
- `web` comprueba Ollama al arrancar; si no está, la web abre igual (se puede revisar y aprobar) y avisa de que no se podrá generar.

---

## 6. Configuración

Claves nuevas del TOML (mismas reglas estrictas que D22):

| Clave | Valor por defecto |
|---|---|
| `temperatura_redaccion` | 0.4 |
| `max_redacciones` | 3 |
| `carta_min_palabras` / `carta_max_palabras` | 150 / 350 |
| `resumen_min_palabras` / `resumen_max_palabras` | 30 / 70 |
| `cv_max_tareas` / `cv_max_tecnologias` / `cv_max_proyectos` | 4 / 30 / 4 (D44: tecnologías de 15 a 30) |
| `cv_max_certificaciones` | 6 (`cv_max_competencias` se elimina en D44; un TOML que la traiga sigue siendo válido y se ignora) |
| `cv_max_paginas` | 2 |
| `cv_anios_compacto` | 10 |
| `soffice` | `soffice` (o la ruta habitual de Windows si existe) |
| `puerto` | 8000 |

---

## 7. Pruebas

- Cada CP de `requisitos_fase2.md` es al menos un test (`test_cp88_id_inexistente`…). En la web, `cp136`… en el nombre del test.
- Datos ficticios en `backend/tests/fase2/datos/`: un JSON de `evaluar` pequeño (2 verdes, 1 ámbar, 1 roja, 1 gris), un perfil con contacto y proyectos, y respuestas preparadas del LLM.
- Sin Ollama: `LLMFalso` en redacción y guardián. Un test `@pytest.mark.ollama` genera una carta real con el perfil de ejemplo.
- Sin LibreOffice: los tests de PDF llevan `@pytest.mark.libreoffice` y se saltan si `soffice` no está. Los hooks sí los ejecutan si está instalado.
- Grafo: `MemorySaver` en los tests normales; un test con `SqliteSaver` en una carpeta temporal para la reanudación (CP-129, CP-130).
- API: `TestClient` con un `servicio` sobre carpeta temporal.
- Web: Vitest + Testing Library con `fetch` simulado.
- **Hooks** (`.claude/hooks/calidad.py`): si existe `web/package.json`, añade `npx tsc --noEmit` y `npx vitest run` en `web/`. `CLAUDE.md` se actualiza con la misma regla.

---

## 8. Riesgos conocidos

1. **G3 depende del vocabulario.** Un hueco sin términos del vocabulario (por ejemplo, «experiencia en el sector sanitario») no lo detecta el código. Mitigación: los huecos no se pasan al redactor, y G7/`exagera` revisan con el LLM. La evaluación del bloque 6 lo medirá.
2. **Tiempo.** Con `qwen3.5:9b` se esperan unos 20–40 s por redacción y unos 5–10 s por llamada del guardián: de 1 a 4 minutos por oferta. Para unas 15 ofertas, entre 15 minutos y una hora, de fondo.
3. **LibreOffice** puede tardar en arrancar la primera vez (unos 10 s) y fallar si hay una ventana suya abierta con el mismo perfil: por eso se usa un perfil temporal.
4. **API de LangGraph.** `interrupt` y `SqliteSaver` cambian entre versiones; se fija una versión mínima en `pyproject.toml` y la tarea correspondiente empieza con una prueba pequeña de pausa y reanudación.

---

## Decisiones del diseño (2026-12-14)
1. **Subpaquete `fase2/`** en lugar de más módulos sueltos: la fase 1 queda intacta salvo el perfil.
2. **Los huecos no se pasan al redactor.** Es la protección más fuerte contra G3: el modelo no puede mencionar lo que no ve.
3. **Temperatura 0,4 para redactar** y 0 para el guardián.
4. **Tipos de TypeScript a mano**, sin generador.
5. **Sin librería de componentes ni de rutas** en la web.
6. **El grafo nunca termina**: vuelve siempre a la revisión, así reabrir es sencillo.

---

## Diseño de D46: enfoques del CV (bloque 8, RF-83 a RF-89)

### Modelos (`modelos.py`)
- `Enfoque(BaseModel, extra="forbid")`: `id`, `nombre`, `titular: str | None`, `palabras_clave: list[str]`, `contar_tecnologias: bool`, `principales: list[str]`, `secciones: list[SeccionCV] | None` (sin repetidos), `tecnologias: Literal["todas", "relevantes", "ninguna"]`, `competencias_sugeridas: list[str]`. `SeccionCV` es un `Literal` con las 8 claves de RF-83.
- `Experiencia.etiquetas: list[str] = []`. `otra` se mantiene para los perfiles sin enfoques.
- `Perfil.enfoques: list[Enfoque] = []`, con un validador de `id` únicos. Los enfoques no son elementos del perfil: no tienen `evidencia` y sus `id` no cuentan como `ids` de respaldo.

### Nuevo módulo `fase2/enfoques.py` (funciones puras)
- `ENFOQUE_GENERAL: Enfoque`: el de RF-83.
- `enfoques_de(perfil) -> list[Enfoque]`: los del perfil más `general` si falta; `[]` si el perfil no tiene enfoques.
- `detectar_enfoque(oferta, perfil, vocabulario) -> tuple[str, int]`: puntuación de RF-85 con `normalizar` y `contiene_palabras` de `texto.py`, que ya usa la comparación.
- `avisos_enfoques(perfil) -> list[Aviso]`: los avisos de RF-88.
- `competencias_sugeridas(enfoque, perfil) -> list[str]`: las del enfoque sin las que ya están en el perfil (RF-87).

### `fase2/cv.py`
- `armar_cv(oferta, perfil, limites, hoy, idioma, enfoque: str | None = None)`. Con `enfoque=None` y un perfil con enfoques, usa `detectar_enfoque`. Sin enfoques en el perfil, el camino de D44 no cambia (CP-194).
- El reparto entre `experiencia` y `otras` pasa a una función `_reparto(puestos, enfoque)`: `principales` vacío pone todo en `experiencia` con tareas; si no, por etiquetas.
- Tecnologías según `enfoque.tecnologias`; nueva lista `competencias` (relevantes del perfil, por `id`).
- `secciones_cv` toma el orden de `enfoque.secciones` (o el de RF-49) y añade la clave `competencias` con los nombres del perfil más `cv.competencias_marcadas`.
- `_titular` respeta `cv.titular_editado` y `cv.sin_titular` (RF-86).
- `TITULOS` gana `competencias`: «Competencias» / «Skills».

### `CVArmado` (`fase2/modelos.py`)
Campos nuevos, todos opcionales para que los CV ya guardados sigan valiendo: `enfoque: str | None`, `enfoque_detectado: str | None`, `puntuacion_enfoque: int | None`, `titular_editado: str | None`, `sin_titular: bool = False`, `competencias: list[str] = []` (ids del perfil), `competencias_marcadas: list[str] = []` (textos de sugeridas). El validador que hoy ignora `competencias` (D44) se cambia para aceptarlas.

### Servicio, grafo y API
- `Decision.accion` gana `"enfoque"` con el campo `enfoque: str`. El servicio vuelve a llamar a `armar_cv` con ese enfoque, conserva el resumen y guarda el CV (pasa a `en_revision`). Un enfoque que no existe da error 400.
- Titular y competencias marcadas viajan dentro de `CVArmado` en la decisión `editar` que ya existe (RF-59). El servidor comprueba que cada competencia marcada esté entre las sugeridas del enfoque (400 si no).
- `GET /api/ofertas/{id}` añade `enfoques: [{id, nombre}]`, `competencias_sugeridas: [str]` y el titular base del enfoque.
- `GET /api/sesion` (o la respuesta de Resultados) añade `avisos_perfil` con RF-88; la CLI los imprime al arrancar `web` y `generar`.
- El prompt de la carta y del resumen (`prompts.py`) recibe `enfoque_nombre` y añade una línea de orientación (RF-86); el guardián no cambia.
- «Regenerar» pasa el enfoque elegido si existe.

### Web
- `VistaCV.tsx`: arriba, un desplegable «Enfoque» (con «(detectado)»), un campo «Titular» con la casilla «Sin titular» y, si hay sugeridas, una lista de casillas «Competencias sugeridas». El desplegable manda `accion: "enfoque"` (con confirmación si hay cambios manuales). Titular y casillas se guardan con «Guardar» de la edición actual.
- `tipos.ts`: los campos nuevos de `CVArmado` y del detalle.
- Resultados: los `avisos_perfil`, si los hay, en un bloque plegable.

### Exportación
`exportar.py` usa `secciones_cv`, así que el .docx y el PDF siguen coincidiendo con la vista previa sin cambios propios (CP-115).
