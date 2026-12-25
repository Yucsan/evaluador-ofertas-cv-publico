## Decisiones

### D1. Objetivo
Proyecto de portafolio para optar a puestos de AI Engineer: la app evalúa ofertas de empleo contra el CV del usuario. Coste cero, sin servicios de pago, con un LLM local mediante Ollama.

### D2. Fases
- **Fase 1:** separar las ofertas → extraer requisitos → comparar con el perfil → semáforo (verde / ámbar / rojo) con los huecos detectados. Python normal, sin frameworks de agentes.
- **Fase 2 (más adelante):** redactor de cartas de presentación, con un bucle redactor ↔ guardián de veracidad y aprobación humana. Aquí se introduce LangGraph. Ver D34.

### D3. Guardrails desde la fase 1
- Pydantic valida el formato de todas las salidas.
- Cada requisito extraído tiene que aparecer literalmente en el texto de la oferta.
- Nunca se afirma que el usuario cumple algo que no figure en su lista de datos verificados.

### D4. Formato de entrada
Un `.txt` con varias ofertas copiadas de LinkedIn. Cada oferta empieza con la cabecera `=== EMPRESA: X ===` y puede llevar una línea `URL:`.

La separación se hace con código, no con IA, y avisa de:
- ofertas vacías o cortadas,
- empresas que no aparecen en el texto de su oferta,
- duplicados (misma URL).

Al terminar muestra un resumen de las ofertas encontradas.

Posibles fuentes automáticas más adelante:
- APIs públicas de Greenhouse, Lever y Ashby (texto completo).
- Adzuna (texto recortado).

InfoJobs y SAE no tienen API. Nada de scraping de LinkedIn.

### D5. Stack
- **Backend:** Python, con FastAPI y línea de comandos.
- **Web:** React + TypeScript + Vite.
- **Calidad:** `pytest` y `ruff` antes de cada commit.
- **Licencia:** MIT.

### D6. Código y datos en repositorios separados (decidido el 2026-12-12)
- **Repo de código** (esta carpeta): specs, backend y web.
  - Nunca contiene datos reales, solo ejemplos ficticios (`data/ejemplos/perfil_ejemplo.yaml`).
  - Puede empezar privado y hacerse público sin limpiar el historial, para que se vea el proceso de creación.
- **Repo privado de datos**, aparte (por ejemplo `<repo-privado-datos>`) y fuera de esta carpeta. Contiene:
  - los CV originales,
  - `perfil.yaml`: la fuente de verdad, con los datos verificados y su evidencia,
  - las ofertas reales y los resultados.

  Nunca se hace público.
- La app recibe el perfil por parámetro (`--perfil ruta`). El modo real y el escaparate son la misma app; solo cambia el perfil que se le pasa.
- Orden de trabajo: primero la versión real (CLI con el perfil real), después la web local y por último la demo para GitHub Pages.

### D7. Escaparate
GitHub Pages solo sirve de escaparate, con:
- una demo con un perfil ficticio y ofertas de ejemplo ya calculadas,
- las especificaciones,
- el diagrama del pipeline,
- las métricas.

El uso real es en local, con Ollama.

### D8. Privacidad y autoría
- Antes de cada subida, se buscan datos sensibles con grep.
- Claude nunca firma ni aparece como contribuidor: sin `Co-Authored-By` ni "Generated with Claude" en commits, PR o textos. Hay que revisar `git log --grep=claude -i` antes de subir.
- Sí puede verse que se usa Claude Code como herramienta (`.claude/agents/`, hooks).

### D9. Referencias
- V1 y V2 (proyectos propios) ya usan guardrails con Pydantic, evaluación con CSV, GitHub Actions y Pages. Se pueden reutilizar sus ideas.
- LuzVerde (github.com/albertocll/LuzVerde) sirve solo como inspiración: no tiene licencia, así que no se copia código.

### D10. Estructura del repositorio (decidido el 2026-12-13)
- Se confirma la estructura de abajo. Las carpetas sin contenido llevan `.gitkeep`.
- `.gitignore` ampliado como red de seguridad contra datos personales: además de `perfil.yaml` y `.env`, ignora `*.pdf`, `*.docx`, `data/privado/` y `.claude/settings.local.json`.
- Licencia MIT con titular "2026 Yucsan".

### D11. Acceso a otros proyectos (decidido el 2026-12-13)
- `.claude/settings.json` añade V1, V2 y `<proyecto-referencia-3>` como `additionalDirectories`, con reglas deny `Edit(...)` para que sean de solo lectura. En Claude Code, las reglas `Edit(ruta)` cubren todas las herramientas que escriben archivos (Edit, Write, NotebookEdit); una regla `Write(ruta)` no se aplicaría.
- `<carpeta-privada>` tiene deny de `Read` y `Edit`. Se comprobó que la lectura queda bloqueada.
- Las rutas usan el formato `//f/...`, que es como Claude Code normaliza las rutas de Windows.
- Límite conocido: estas reglas afectan a las herramientas de archivos, no a comandos de shell. Por eso, Claude no debe usar Bash ni PowerShell para leer o escribir en esas carpetas.

### D12. Separación de ofertas (decidido el 2026-12-13)
Detalle completo en `specs/requisitos.md`, bloque 1.
- Una oferta de menos de 300 caracteres genera el aviso "posiblemente cortada". No hay límite máximo.
- URL duplicada: la segunda oferta se descarta. Las URL se comparan normalizadas: se quitan los parámetros de seguimiento (`refId`, `trackingId`, `utm_*`...), pero se conservan los que identifican la oferta (por ejemplo, `gh_jid`).
- Misma empresa y texto idéntico sin URL: aviso, sin descartar.
- No hay campo `PUESTO:` en la entrada; el puesto se extrae en el bloque 2.
- Pendiente para el bloque 2: qué hacer con las ofertas que superen el tamaño de texto que admite el modelo local. Resuelto en D13.

### D13. Extracción de requisitos (decidido el 2026-12-13)
Detalle completo en `specs/requisitos.md`, bloque 2.
- Una llamada a Ollama por oferta, con salida estructurada (JSON Schema de Pydantic) y `temperature = 0`.
- Se extrae el puesto y una lista de requisitos. Cada requisito lleva la cita literal, el tipo (`obligatorio` o `deseable`) y la categoría.
- La cita se compara con el texto de la oferta ignorando mayúsculas, tildes y espacios. Si no aparece, se descarta solo ese requisito, con aviso.
- Como máximo, 2 intentos por oferta. Si falla, la oferta queda "no evaluada" y las demás siguen.
- Las ofertas demasiado largas no se recortan: se marcan como no evaluadas. Se dividirán en trozos solo si el problema aparece en la práctica.
- No hay campos aparte para modalidad, ubicación ni años de experiencia.
- **Evaluación con ofertas reales**, no inventadas: el usuario no se fía de ofertas propuestas por Claude. Las ofertas y sus anotaciones van en el repo privado; en público solo se publican las métricas agregadas.

### D14. Perfil y comparación (decidido el 2026-12-13)
Detalle completo en `specs/requisitos.md`, bloque 3.
- `perfil.yaml` tiene 6 secciones: `tecnologias`, `experiencia`, `formacion`, `idiomas`, `certificaciones` y `competencias`. Cada elemento lleva un `id` y una `evidencia` obligatoria. Los proyectos son evidencia, no sección. No se apunta lo que falta.
- Cada requisito acaba en uno de tres estados: `cumple`, `parcial` o `hueco`.
- Sistema mixto: el código busca candidatos por nombre y alias, y el LLM decide el estado. El código solo puede bajar estados, nunca subirlos: un `cumple` sin un `id` real del perfil pasa a `hueco` (garantía de D3).
- Se construye por partes: primero el modo solo código (`--sin-llm`), con reglas fijas de idiomas y años para `parcial`, y después el LLM, comparando los dos modos con métricas. El usuario dudaba entre solo código y mixto, y delegó la elección.
- Claude prepara el borrador del `perfil.yaml` real a partir de los CV; el usuario lo revisa.

### D15. Semáforo y salida (decidido el 2026-12-13)
Detalle completo en `specs/requisitos.md`, bloque 4.
- El color lo calcula el código con reglas fijas, nunca el LLM.
- La puntuación se calcula sobre los obligatorios: `cumple` = 1, `parcial` = 0,5, `hueco` = 0.
- Colores: verde ≥ 80 con como máximo 1 hueco obligatorio; ámbar ≥ 50; rojo < 50; gris si la oferta no se pudo evaluar. Todo es configurable.
- **Eliminatorio**: un `hueco` obligatorio de `idioma` o `formacion` da rojo, sea cual sea la puntuación.
- Los deseables no cambian el color; solo sirven para desempatar.
- Salida: terminal, JSON y Markdown, con la fecha en el nombre. Sin HTML en la fase 1. `--salida` es obligatorio y los resultados reales van al repo privado. `resultados/` está en el `.gitignore`.

### D16. Diseño de la fase 1 (decidido el 2026-12-13)
Detalle completo en `specs/diseno.md`.
- Python ≥ 3.12, con pydantic, httpx y pyyaml. FastAPI se añadirá con la web.
- Paquete `backend/evaluador/` con un módulo por bloque. Los bloques 2 y 3 reciben el LLM como parámetro, para poder probarlos con `LLMFalso`.
- Modelo por defecto: `qwen3.5:9b`. `Qwen2.5-3B` se compara con las métricas. El equipo tiene una **RTX 3060 Ti (8 GB de VRAM)**. El 9B (6,6 GB) cabe, pero con `num_ctx = 8192` puede pasar parte a la CPU y ser más lento; se verá con los tiempos del hito C.
- `--sin-llm` pasa a ser `--comparacion codigo|llm`, con `codigo` por defecto (RF-21 actualizado).
- La configuración va en un TOML opcional (`--config`).
- La plantilla de anotaciones sale vacía: el usuario anota sin sugerencias de Claude, para no sesgar las métricas.

### D17. Pipeline de desarrollo (decidido el 2026-12-13)
Detalle completo en `specs/pipeline.md`.
- Subagentes en `.claude/agents/`: `implementador` (tests primero, no toca `specs/` ni el repo privado, no hace commits) y `revisor` (no edita; devuelve `APROBADO` o `CAMBIOS`). Ambos con el modelo de la sesión.
- Orquestador: la skill `/tarea Txx` (`.claude/skills/tarea/`), que solo invoca el usuario. La lleva la sesión principal porque un subagente no puede lanzar otros. Máximo 2 rondas de corrección.
- Hooks en Python (`.claude/hooks/`), registrados en `.claude/settings.json`:
  - `ruff_archivo.py` (PostToolUse en Edit y Write): ruff del `.py` editado.
  - `calidad.py` (Stop y SubagentStop): pytest sin los tests `ollama` y ruff de todo el proyecto. No hace nada sin `pyproject.toml`; respeta `stop_hook_active` para no entrar en bucle.
  - `guardia_commit.py` (PreToolUse en Bash y PowerShell): rechaza commits cuyo mensaje lleve `Co-Authored-By`, "Generated with", `anthropic.com` o la palabra «Claude». Permite las rutas `.claude/` y "Claude Code" como herramienta (D8). Revisa también los mensajes pasados por archivo (`-F`). Solo reconoce el commit al inicio de un comando, para no bloquear textos que lo mencionan.
- Los hooks usan el Python de `.venv`. Hasta T01 no hay ruff ni pytest instalados, así que no hacen nada.
- Probados con 17 casos simulados (entradas JSON y un proyecto de prueba con ruff y pytest), fuera del repo.

### D18. Cita vacía en `aparece` (decidido el 2026-12-13)
- El revisor de T02 detectó que `aparece("", texto)` y `aparece("   ", texto)` devolvían `True`. Una cita de solo espacios cumpliría la longitud mínima y pasaría la comprobación de cita literal.
- Ahora `aparece` devuelve `False` si la cita normalizada queda vacía. Está recogido en el diseño §4.1 y tiene su test.
- No se cambia RF-09: los parámetros de seguimiento siguen distinguiendo mayúsculas. Se revisará si en las ofertas reales aparecen variantes como `refid`.

### D19. Etiqueta URL y espacios al comparar (decidido el 2026-12-13, durante T03)
- **Etiqueta URL:** se reconoce sin distinguir mayúsculas (`URL:`, `url:`, `Url:`). Cambia RF-03; nuevo CP-68. Los parámetros de seguimiento de RF-09 siguen distinguiendo mayúsculas (D18).
- **Espacios:** para detectar «posible duplicada» se ignoran todas las diferencias de espacios, tabuladores y saltos de línea, no solo las de los extremos. Así se detecta la misma oferta pegada dos veces aunque LinkedIn cambie los saltos de línea. Aclara RF-06; nuevo CP-69. El usuario descartó comparar por parecido (por ejemplo, 95 %).
- Tras la revisión de T03 también se añadió un test de CP-18 con texto literalmente idéntico, y `.gitattributes` para que git no cambie los `\r\n` del archivo de CP-11.

### D20. Ofertas de LinkedIn sin URL (decidido el 2026-12-13)
- Las ofertas de LinkedIn se pegan **sin línea `URL:`**: el usuario las copia desde el buscador y sacar la URL directa de cada una no es práctico. Las identifica por empresa y puesto, y las guarda en el job tracker de LinkedIn.
- Las ofertas de otras webs pueden llevar `URL:` si la tienen; si no, van sin ella (`url` vacía, CP-02).
- No cambia ninguna especificación: la URL ya era opcional, el puesto se extrae en el bloque 2 y el informe muestra empresa y puesto.
- Limitación conocida: las URL del buscador de LinkedIn (`/jobs/search-results/?currentJobId=...`) quedan iguales al normalizarlas, porque RF-09 quita `currentJobId`. Si se pegaran, ofertas distintas de la misma búsqueda se descartarían como «URL duplicada». Por eso no se pegan.

### D21. Validación de las anotaciones (decidido el 2026-12-13, durante T05)
- El `puesto` anotado, si no está vacío, tiene que aparecer en su oferta con la regla de `aparece()`. Así una errata al anotar no falsea el acierto del puesto en T08. Diseño §6 actualizado.
- No son errores: una oferta válida sin anotar ni un `puesto` vacío o `requisitos: []`, para poder anotar poco a poco. T08 decidirá cómo cuentan en las métricas.
- La empresa anotada se compara con `normalizar`. La cita anotada solo exige que no esté vacía; el límite de 2 a 300 caracteres es para el LLM, no para el usuario.
- La plantilla nunca sobrescribe un archivo existente salvo con `--forzar`.
- **Forma de trabajar con el puesto:** a veces el título del puesto solo sale en la cabecera de la página de LinkedIn y no en el cuerpo de la oferta. Como el puesto se copia del texto (RF-12, CP-30), al pegar cada oferta se empieza la selección **desde el título**, que queda como primera línea del texto. Así el LLM puede extraerlo y el informe lo muestra. No cambia ninguna especificación; se descartó añadir una línea `PUESTO:`. Si aun así una oferta no tiene el título en el texto, se anota `puesto: ''`, que es lo que debe devolver el LLM.

### D22. Configuración y Ollama (decidido el 2026-12-13, durante T06)
- Precedencia del modelo: `--modelo` > `OLLAMA_MODEL` > `modelo` del TOML > `qwen3.5:9b`. De la URL: `--ollama-url` > `OLLAMA_URL` > `http://localhost:11434`. La URL no está en el TOML. Diseño §5 actualizado.
- El TOML es estricto (clave desconocida, tipo incorrecto o fuera de rango → error claro), y `umbral_ambar` no puede superar a `umbral_verde`.
- `comprobar()` espera como máximo 10 s; cada llamada al modelo, 300 s.
- Las ofertas reales que el usuario recolecta (por ejemplo `ofertas1.txt`, 14 ofertas, todas con el título como primera línea) están en el repo privado. `ofertas_test/` está en `.gitignore` como red de seguridad.

### D23. Criterios de la extracción (decidido el 2026-12-13, durante T07)
- Solo se reintenta una respuesta mal formada (RF-13). Si Ollama falla o se agota el tiempo, no se reintenta: la oferta queda `no_evaluada` con el motivo «error del LLM: …» y las demás siguen.
- Duplicados (RF-12.4): se queda el primero, salvo que uno posterior sea `obligatorio` y el conservado `deseable`; entonces se queda el obligatorio, en la misma posición. Así no se infla el encaje. Sin aviso.
- Códigos de aviso: `cita_no_encontrada`, `puesto_no_encontrado`, `sin_requisitos` y `demasiado_larga`. Una oferta demasiado larga lleva el motivo y el aviso, con `intentos = 0`.
- Un `puesto` de solo espacios cuenta como vacío, sin aviso.
- `OfertaExtraida.avisos` solo lleva los avisos de la extracción; la salida (T13) tendrá que juntarlos con los del bloque 1.

### D24. Métricas de extracción (decidido el 2026-12-13, durante T08)
- Emparejamiento (§6): primero citas normalizadas iguales; después contención por **palabras completas** (no subcadenas). `+` y `#` cuentan como parte de la palabra: «C» no casa con «C++», «Java» no casa con «JavaScript», «.NET» no casa con «ASP.NET».
- Una oferta está **anotada** si tiene `puesto` no vacío o algún requisito. Las demás no se envían al LLM y se cuentan en `ofertas_sin_anotar`.
- Si un denominador es 0, la métrica es `None` («—» en Markdown). F1 es `None` si falta P o C, y 0 si ambas son 0.
- Ofertas no evaluadas: sus requisitos anotados cuentan como no cubiertos, su precisión es `None` y su puesto anotado cuenta como fallo.
- El puesto solo se mide si el anotado no está vacío, comparando con `normalizar`.
- Citas rechazadas = rechazadas / (rechazadas + conservadas). Los duplicados no cuentan.
- Totales micro. Dos medias de tiempo: todas las ofertas evaluadas y solo las extraídas.
- La versión del prompt vive en `prompts.py` (`VERSION_EXTRACCION`), con un test de coherencia.
- `evaluar_extraccion.py` lee el archivo de ofertas de `archivo_ofertas` del YAML, comprueba la carpeta de salida antes de extraer y se niega a escribir dentro de este repositorio, porque el JSON lleva citas y empresas reales. El Markdown solo lleva cifras (D7).

### D25. Avance autónomo hasta el final de la fase 1 (decidido el 2026-12-13)
- El usuario pide que Claude termine sola las tareas T09–T15, revisando y avanzando sin confirmar cada paso. Excepción expresa a la regla de CLAUDE.md «confirmando cada paso», solo para esta fase.
- Se mantiene el pipeline (implementador → revisor → pytest y ruff) y el resto de reglas: sin datos reales en este repo, sin commits ni `git init` sin pedirlo, `<carpeta-privada>` sin acceso.
- Las dudas se resuelven con la opción más sencilla coherente con las specs y se apuntan en `specs/revision_fase1.md`.
- Permiso para leer los CV del usuario y preparar `perfil.yaml` en el repo privado (T13).

### D26. Coincidencia por palabras completas en la comparación (decidido el 2026-12-13, durante T10)
- `candidatos()` busca el nombre y los alias de cada elemento del perfil en la cita con `contiene_palabras` (texto.py), es decir, por palabras completas y para todos los nombres, en lugar de `aparece()` con subcadena (diseño §4.6). Motivo: con subcadena, «Java» casaba con «JavaScript» y daba un `cumple` falso, contra D3. Las variantes («Python3», «GitHub», «ReactJS») se cubren con alias.
- Regla de años ampliada: «N o más», «entre N y M», «N to M», «yrs» y números con letras hasta diez; la edad no cuenta; si el perfil no tiene años, `cumple` con nota en la justificación. Diseño §4.6 actualizado.

### D27. Carpeta de salida de `evaluar` (decidido el 2026-12-13, durante T12)
- Fuera de este repositorio, sin aviso. Dentro de `<raíz>/resultados/` (en `.gitignore`), se permite con un aviso, para la demo con datos ficticios. En cualquier otro sitio del repo, error antes de contactar con Ollama.
- El «sin-llm» de RF-29 ya no aplica: la extracción siempre usa el LLM. El JSON guarda el modelo y `modo_comparacion` por separado.

### D28. Comparación con LLM (decidido el 2026-12-13, durante T14)
- Los requisitos se numeran desde 1. La respuesta solo es válida con exactamente un resultado por índice de 1 a N, sin repetidos; si no, se reintenta (RF-22.1). Los resultados se asignan por índice, no por orden.
- Las reglas fijas de idiomas y años del modo código se aplican **como tope** después del LLM: solo bajan un `cumple` a `parcial`, mirando los `id` válidos que dio el LLM, y añaden el motivo a la justificación. Nunca suben un estado.
- Guardrails: los `id` inexistentes se descartan con el aviso `id_inexistente`; un `cumple` o `parcial` sin ningún `id` válido pasa a `hueco` con el aviso `sin_respaldo`; un `hueco` del LLM con candidatos lleva el aviso `revisar_hueco` (CP-45). Un fallo de Ollama no se reintenta (como D23).
- El perfil que recibe el LLM se amplía respecto al diseño §4.6: además de `id`, nombre y nivel o años, lleva alias, puesto, empresa, fechas, años calculados y tareas de cada experiencia, título y año de la formación, y emisor y año de las certificaciones. La evidencia nunca se envía. Así el LLM puede respaldar «Experiencia mínima de dos años» con un `id` de `experiencia` (la limitación de T12), sin romper D3.
- `VERSION_COMPARACION` existe en `prompts.py`, pero no se guarda en el JSON de salida, porque el diseño §3 no tiene ese campo. Conviene añadirla cuando se midan los dos modos.

### D29. Cierre de la fase 1 (decidido el 2026-12-13, durante T13 y T15)
- `evaluar` aplica `minimo_caracteres_oferta` del TOML (fallo de T12); `separar` usa siempre 300 porque no tiene `--config`.
- Los umbrales del semáforo (80 / 50) no se cambian tras el Hito E. Con el modo `codigo` el verde casi no sale y con el modo `llm` sale demasiado, así que el problema está en la comparación. Se revisará con las métricas del Hito C.
- El modo por defecto sigue siendo `codigo`, hasta comparar los dos modos con anotaciones.

### D30. Perfil revisado (decidido el 2026-12-13)
- El usuario revisó `perfil.yaml` y respondió a `REVISAR_PERFIL.md`: DAM de septiembre 2023 a septiembre 2025 (`anio` sigue siendo 2025, la fecha va en la evidencia); inglés C1, sin cambios; fechas del empleo anterior y de la experiencia independiente, correctas.
- `anios = 3` para Python, Java y React (desde 2023). Nivel `avanzado` para Python, Java, React, PHP, JavaScript y TypeScript.
- Comprobado: `cargar_perfil` lo carga (48 tecnologías, 6 experiencias, 3 formaciones, 2 idiomas, 3 certificaciones, 9 competencias); 321 tests y ruff, correctos.
- Hito E repetido (resultados en `resultados2/`, repo privado; verde/ámbar/rojo/gris):
  - `codigo`: ofertas_evaluacion 0/4/15/1 (igual que antes); ofertas1 3/5/9/1 (igual).
  - `llm`: ofertas_evaluacion 8/4/7/1 (antes 7/5/7/1); ofertas1 8/3/6/1 (antes 6/3/6/3).
- Siguen pendientes los hallazgos de `REVISAR_PERFIL.md` que no dependen del perfil revisado (falso eliminatorio de formación, generosidad del LLM con competencias, alias propuestos). Los umbrales no cambian (D29).

### D31. Alias completos en el perfil (decidido el 2026-12-13)
- El usuario pidió ampliar los alias del perfil, incluido lo aprendido en el ciclo DAM y en la especialización de IA y Big Data, para que las ofertas se relacionen con su perfil.
- `perfil.yaml` real (repo privado): unos 400 alias; tecnologías nuevas `formatos-datos` (CSV, JSON, XML) e `ia-para-programar` (Claude Code, Cursor, Copilot…, solo se usa si la oferta las pide); siete competencias nuevas con evidencia (resolución de problemas, comunicación, organización, atención al detalle, proactividad, adaptabilidad, capacidad analítica), que el usuario afirma dominar.
- `fp-dam` lleva alias «Formación Profesional», «Ciclo Formativo», «Grado Medio/Superior» y «ESO» (un Grado Superior contiene al Medio y a la ESO), así que ya no hay falso eliminatorio de formación.
- Riesgo conocido: en modo `codigo`, el alias «Formación Profesional» puede dar un `cumple` falso si la oferta pide una FP de otra rama (p. ej. electricidad). El modo `llm` lo distingue mejor. Vigilar en las anotaciones del Hito C.
- Hito E repetido (`resultados3/`, verde/ámbar/rojo/gris): `codigo` ofertas_evaluacion 5/7/7/1 y ofertas1 5/4/8/1; `llm` ofertas_evaluacion 12/4/3/1 y ofertas1 10/2/5/1. Sigue habiendo un gris por archivo (una oferta sin requisitos y otra demasiado larga). Los umbrales no cambian (D29).

### D32. Modelo por subagente (decidido el 2026-12-14)
- Para gastar menos tokens, `implementador` usa `model: sonnet` y `revisor` usa `model: opus` (antes ambos `inherit`, D17). El implementador sigue una spec cerrada y es lo que más tokens consume; el revisor es el control de calidad y conviene que sea el modelo más fuerte.
- Se evaluará con las primeras tareas si Sonnet implementa sin rondas de corrección de más; si no, se vuelve a `inherit`.

### D33. Anotaciones de `ofertas1.txt` hechas por Claude (decidido el 2026-12-14)
- El usuario pidió a Claude anotar las ofertas del Hito C, excepción a D16 (anotar sin sugerencias de Claude). Riesgo: sesgo, porque anota la misma familia de modelos que luego se mide. Las métricas salen etiquetadas «anotado por Claude» y conviene que el usuario revise una muestra.
- Archivo: `<repo-privado-datos>/ofertas/anotaciones_ofertas1.yaml` (19 ofertas, 164 requisitos; `--validar` correcto). Criterio: un requisito por línea de las secciones de requisitos y de condiciones duras (idioma, residencia); se ignoran responsabilidades y beneficios.
- En `ofertas1.txt` la cabecera de una oferta no llevaba `EMPRESA:`, así que `separar` la pegaba dentro de la anterior (18 ofertas). Corregida: ahora son 19 y los números desde la 15 cambian respecto a `resultados3/`.
- La oferta repetida (n.º 9 y 14) se anota igual en las dos.

### D34. CV adaptado a cada oferta, en la fase 2 (decidido el 2026-12-14)
- Además de la carta de presentación, la fase 2 generará un **CV adaptado a cada oferta**.
- Solo selecciona y reordena datos verificados de `perfil.yaml` (con su `id` y evidencia); no inventa nada. Pasa por el mismo guardián de veracidad (D3) y por aprobación humana.
- Se apoya en los requisitos extraídos y en la comparación de la fase 1: destaca lo que la oferta pide y el perfil cumple.
- Formato de salida: **PDF y .docx** (el .docx para poder editarlo). Es viable: el .docx se genera con `python-docx` y el PDF se obtiene del mismo contenido (conversión con Word o LibreOffice si están instalados, o generación directa con una librería de PDF). Hay que elegir el método al escribir la spec, de modo que ambos salgan idénticos.
- Sin spec todavía: antes de implementarlo hay que escribir sus requisitos (plantilla y método de generación del PDF).
- Los CV y cartas generados son datos reales: van al repo privado, nunca a este.

### D35. Prompt de extracción V2 (decidido el 2026-12-14)
- `EXTRACCION_V2` en `prompts.py` (V1 se conserva) y pasa a ser el prompt en uso. Distingue requisitos de tareas y beneficios, incluye actitudes y condiciones (residencia, exclusividad) como `otro`, prefiere la línea de la lista al párrafo de introducción, y pide el puesto completo.
- Medición con `ofertas1.txt` (19 ofertas, anotadas por Claude, `qwen3.5:9b`), V1 → V2: precisión 83,5 → 90,6 %; cobertura 89,6 → 94,5 %; F1 86,5 → 92,5 %; tipo 93,9 → 92,9 %; categoría 90,5 → 95,5 %; puesto 68,4 → 84,2 %; tiempo medio 9,5 → 8,7 s. Citas rechazadas: 0 %.
- Pendiente: la oferta 11 tiene precisión 76,5 % y acierto de tipo 61,5 %; el puesto sigue fallando en 3 ofertas. Los tests usan `PROMPT_EXTRACCION`, no una versión fija. Sin comparar aún con `Qwen2.5-3B`.

### D36. Conjunto de desarrollo y conjunto de prueba (decidido el 2026-12-14)
- Para no sobreajustar el prompt a los ejemplos: `ofertas1.txt` (19 ofertas) es el conjunto de **desarrollo**, donde se afina; `ofertas_evaluacion.txt` (20 ofertas) es el de **prueba**, que no se usa para afinar y se mide solo al final. Solo la cifra del conjunto de prueba es publicable.
- `anotaciones_evaluacion.yaml` (repo privado) anotado por Claude el 2026-12-14: 20 ofertas, 185 requisitos, `--validar` correcto. Mismo criterio que D33. El puesto solo se anota cuando hay una línea de título (D21); en 14 ofertas va vacío porque el título no está en el texto.
- La oferta 3 no tiene sección de requisitos: queda sin anotar y no cuenta en las métricas.
- Medición única de `EXTRACCION_V2` con `qwen3.5:9b` sobre el conjunto de prueba (2026-12-14, `resultados/metricas_prueba/`): precisión 90,2 %, cobertura 94,1 %, F1 92,1 %, tipo 89,1 %, categoría 94,3 %, puesto 100 % (6/6), citas rechazadas 3,5 % (7/200), 0 ofertas no evaluadas, 9,8 s por oferta. Es casi igual que en desarrollo (F1 92,5 %), así que V2 no está sobreajustado. Puntos débiles: ofertas 9, 14 y 19 (precisión 61-64 %), y tipo en la 15 (16,7 %). Esta cifra ya se ha visto: si se vuelve a afinar, habrá que anotar un conjunto de prueba nuevo.

