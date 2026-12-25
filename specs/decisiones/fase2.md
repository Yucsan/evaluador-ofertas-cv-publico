### D37. Alcance y diseño general de la fase 2 (decidido el 2026-12-14)
- **Alcance:** carta de presentación, CV adaptado (D34) y **web local** (FastAPI + React + TS + Vite).
- **Entrada:** se genera carta y CV para **todas las ofertas en verde y en ámbar** del resultado de `evaluar` (el usuario amplió a las ámbar el 2026-12-14 para no perder opciones).
- **Guardián de veracidad**, con código siempre que se pueda: el redactor acompaña cada frase con los `id` del perfil que la respaldan, y el guardián comprueba que los `id` existen, que toda tecnología, empresa o título nombrado está en el perfil, que los números (años, fechas) coinciden y que no se presenta como cumplido ningún `hueco` de la fase 1.
  - Si falla, vuelve al redactor con la lista concreta de errores, **3 intentos como máximo**.
  - Si tras 3 intentos sigue fallando, se quitan las frases que fallan y la salida llega a la revisión marcada «requiere revisión». Nunca llega una afirmación sin respaldo sin un aviso visible.
  - El CV adaptado lo arma el código (seleccionar y reordenar datos del perfil); el LLM interviene lo mínimo.
- **Aprobación humana en la web:** se ve la carta y el CV de cada oferta, con el dato del perfil que respalda cada frase y los avisos del guardián. Acciones: Aprobar (genera PDF y .docx en el repo privado), Editar (el guardián avisa pero no bloquea), Pedir cambios (comentario → redactor → guardián) y Descartar. LangGraph pausa el flujo hasta la decisión y guarda el estado en disco para retomarlo después.
- **Modelo:** `qwen3.5:9b` local (RTX 3060 Ti de 8 GB: el mayor que cabe bien). Se mantiene el coste cero (D1) y los datos no salen del equipo. Configurable para poder cambiarlo. La fiabilidad la da el guardián, no el modelo.
- **CV:** el PDF y el .docx tienen que salir **idénticos**.
- **Evaluación:** con los CV y ofertas reales del repo privado; de momento evalúa Claude (Opus) las salidas, etiquetadas «evaluado por Claude» (como D33).
- **Título superior cubre inferior:** no hace falta una regla nueva; ya está resuelto con los alias de `fp-dam` (D31). Se mantiene el riesgo de D31 (FP de otra rama en modo `codigo`).
- Siguiente: escribir `specs/requisitos_fase2.md` por bloques, después diseño y tareas.

### D38. Requisitos de la fase 2, bloques 1 a 6 (decidido el 2026-12-14)
- Bloque 1 (RF-32 a RF-39, CP-70 a CP-83): la fase 2 parte del JSON de `evaluar`; ofertas verdes y ámbar (primero las verdes); se revisan los `id` contra el perfil actual sin recalcular el color; identificador estable por oferta para no repetir trabajo.
- Bloque 2 (RF-40 a RF-48, CP-84 a CP-105): sección opcional `contacto` en el perfil; carta en el idioma de la oferta (español o inglés, detectado con código); 150–350 palabras; frases con `ids`; guardián G1–G8 (solo G7 usa el LLM); 3 redacciones como máximo; los huecos no se mencionan nunca; vocabulario de tecnologías en `data/vocabulario_tecnologias.txt`.
- Bloque 3 (RF-49 a RF-56, CP-106 a CP-119): el CV lo arma el código; el LLM solo escribe un resumen de 2–3 frases con el guardián (si falla, CV sin resumen); nueva sección opcional `proyectos` en el perfil (Claude prepara el borrador del perfil real); experiencia en orden cronológico inverso, con las tareas relevantes primero; plantilla de una columna apta para ATS, 2 páginas como máximo; títulos en el idioma de la oferta y contenido sin traducir, con aviso; .docx con `python-docx` y PDF desde ese .docx con LibreOffice (también la carta); solo se exporta lo aprobado.
- Bloque 4 (RF-57 a RF-65, CP-120 a CP-134): grafo de LangGraph por oferta (carta ↔ guardián, resumen ↔ guardián, CV, pausa en la revisión humana); estados `en_cola`, `generando`, `en_revision`, `aprobada`, `descartada`, `error`; decisiones Aprobar, Editar (el guardián solo avisa), Pedir cambios (sin límite, 3 redacciones cada vez), Descartar y Reabrir; historial de versiones; estado en SQLite en la carpeta de salida, con reanudación y bloqueo de un solo proceso; generación de una en una; subcomando `generar`; la revisión solo en la web.
- Bloque 5 (RF-66 a RF-72, CP-135 a CP-146): subcomando `web`, solo en `127.0.0.1`, sin usuarios y sin recursos de internet; pantalla 1 con todos los resultados de `evaluar` (también rojas y grises) y botón Generar con indicador de cola (consulta cada 2 s); pantalla 2 de revisión (oferta resaltada, carta y CV con la evidencia de cada frase, avisos e historial); pantalla 3 de documentos exportados; la API reutiliza las funciones de la CLI; `tsc --noEmit` y `vitest run` se añaden a los hooks y a `CLAUDE.md`. `evaluar` sigue en la CLI y la demo de GitHub Pages queda fuera de la fase 2.
- Bloque 6 (RF-73 a RF-78, CP-147 a CP-153): mismos conjuntos que D36 (desarrollo y prueba); métricas automáticas a partir del guardián; juicio de Claude (Opus) en una sesión de Claude Code, sin API, etiquetado «evaluado por Claude», con veracidad frase a frase y calidad de 1 a 5; script `scripts/evaluar_fase2.py`; objetivos: 0 afirmaciones sin respaldo sin aviso (imprescindible), ≤ 10 % fallidas, ≥ 70 % listas, calidad ≥ 4; el usuario revisa una muestra de 5 cartas.

### D37. Anotaciones InfoJobs, alias y prompts V3 y V4 (decidido el 2026-12-14)
- **Anotaciones:** el bloque «Estudios mínimos» de InfoJobs es un requisito de formación (también «Sin estudios»). Añadido a las ofertas 1, 9, 14, 15 y 16 del conjunto de prueba (190 requisitos). «Experiencia mínima: No Requerida» no se anota.
- **Alias** en `perfil.yaml` real (solo variantes de lo que el usuario ya tiene, sin añadir habilidades): «Sin estudios» y variantes en `fp-dam`; Git/GitHub, agentes y LLM, competencias (adaptabilidad, proactividad, organización, comunicación, resolución de problemas, capacidad analítica, trabajo en equipo), `carne-b` y `vehiculo-propio`. Copia anterior fuera del repo. El perfil carga sin errores.
- **V3** (arregla el tipo, el stack «no hace falta dominarlo», el «bonus» en la misma línea, comillas curvas y «Estudios mínimos»): prueba F1 96,5 %, pero desarrollo F1 88,2 %: en las dos ofertas repetidas pasó de 5 a 13 extraídos (beneficios y stack como requisitos).
- **V4** (V3 más: sin sección de requisitos solo se devuelve lo concreto; una cita no une líneas; sin valor propio no se extrae «Estudios mínimos»): en uso desde hoy.
- Comparación (F1 desarrollo / prueba, con las anotaciones corregidas): V2 92,5 % / 93,0 %; V3 88,2 % / 96,5 %; V4 90,7 % / 95,6 %. V4: precisión 92,4 % / 100 %, cobertura 89,0 % / 91,6 %, tipo 99,3 % / 98,3 %, puesto 78,9 % / 100 %, citas rechazadas 0 % / 3,9 %. Frente a V2, V4 gana en precisión y tipo y pierde cobertura (menos requisitos blandos) y algo de acierto del puesto en desarrollo.
- V3 y V4 se derivaron en parte de los fallos del conjunto de prueba (D36): sus cifras de prueba ya no son una medida limpia; hace falta un tercer conjunto de ofertas nuevas.

### D39. Diseño de la fase 2 (decidido el 2026-12-14)
- `specs/diseno_fase2.md` aprobado con sus seis decisiones: subpaquete `evaluador/fase2/`; los huecos no se pasan al redactor; temperatura 0,4 para redactar y 0 para el guardián; tipos de TypeScript a mano; web sin librería de componentes ni de rutas; el grafo vuelve siempre a la revisión (para poder reabrir).
- El usuario preguntó por el tiempo por oferta (estimado en 1–4 minutos con `qwen3.5:9b`: unas 6 llamadas al modelo local si todo sale bien). Se propuso juntar G7 y `exagera` en una sola llamada para bajar a unos 40–60 s; **el usuario prefiere probar primero con las llamadas separadas**. Se revisará con los tiempos medidos en la evaluación (bloque 6).

### D40. Tareas de la fase 2 y modo autónomo (decidido el 2026-12-14)
- `specs/tareas_fase2.md` aprobado: T16 a T34, con todos los CP de CP-70 a CP-153 cubiertos. T31 (perfil real ampliado) y T33 (evaluación real) las hace Claude en el chat principal, porque usan datos del repo privado.
- Pipeline adaptado: `/tarea` acepta T16–T34 y se niega con las tareas «(chat principal)»; implementador y revisor leen `requisitos_fase2.md`, `diseno_fase2.md` y `tareas_fase2.md`; tests en `backend/tests/fase2/`; desde que exista `web/package.json`, también `tsc --noEmit` y `vitest run`.
- **Modo autónomo (como D25):** el usuario autoriza a Claude a ejecutar T16 a T30, T32 y T34 en orden sin confirmar cada tarea. Solo se para si una tarea sigue en `CAMBIOS` tras 2 rondas de corrección o si el implementador plantea una duda sobre la spec que cambie el comportamiento. Las dudas menores se resuelven con el criterio más sencillo coherente con las specs y se anotan en `specs/revision_fase2.md` para revisarlas juntos al terminar. Los commits siguen necesitando la aprobación del usuario.
- Numeración: hay dos «D37» (alcance de la fase 2 y «Anotaciones InfoJobs, alias y prompts V3 y V4»), escritas a la vez desde dos chats. Antes de añadir una decisión, mirar el último número.



### D41. Ahorro de tokens en el pipeline (decidido el 2026-12-14)
- A petición del usuario, tras agotar el límite de uso: el revisor pasa de `opus` a `sonnet` (D32 queda modificada); los subagentes leen solo los RF, CP y la sección de diseño de su tarea (no los documentos enteros) y de `revision_fase2.md` solo las secciones relevantes; el implementador ejecuta `pytest` solo sobre sus archivos mientras desarrolla y la suite completa una vez; **una sola ronda de corrección** en lugar de dos (si sigue en CAMBIOS, se para).
- Para T30 y T34 se valorará omitir el revisor y comprobar con pytest, ruff, tsc y vitest.

### D42. Ajustes tras la demo real: T35 (decidido el 2026-12-14)
- **Idioma:** la carta va siempre en el idioma de la oferta. Mejor detección con textos cortos (ñ, tildes, «¿¡», -ción/-ing, más vocabulario; sin librerías). Si no se puede detectar, **dos cartas** (español principal e inglés alternativa, cada una con su guardián y su revisión; el usuario aprueba las dos o descarta una; el CV sale una vez en español). Las ofertas largas en otro idioma siguen como inglés con aviso `idioma_no_soportado`.
- **Confirmar al aprobar tras editar:** si la versión vigente (carta, resumen o alternativa) tiene avisos del guardián, Aprobar exige `confirmar=True` (409 sin ella) y la web muestra el diálogo de avisos.
- **Tiempos:** se mide también la exportación y se muestran los tiempos por oferta (carta, resumen, exportación, total) en `generar`, en la revisión y en `evaluar_fase2`.
- **Ollama antes de encolar:** `POST /api/generar` responde 503 sin encolar nada si Ollama no responde.

### D43. Mes en los proyectos (decidido el 2026-12-14)
- A petición del usuario (por Vetta, «nov 2026»): `Proyecto` admite un `mes` opcional (1–12) además de `anio`, que sigue siendo obligatorio. Se prefirió a cambiar `anio` por «AAAA-MM» porque no rompe perfiles existentes ni la regla G5. Orden por año y mes; formato `MM/AAAA`. Tarea T36 (RF-50, CP-166 a CP-170). Formación y certificaciones no cambian.

### D44. CV centrado en desarrollo y barra de progreso (decidido el 2026-12-15)
- Tras probar la web (Hito F), el usuario pidió: (1) que los puestos de otros sectores (atención al cliente y electricidad) y el diseño gráfico de 2017 pasen a **Otras experiencias**, y que Experiencia quede con los puestos de desarrollo (proyectos independientes, prácticas y desarrollo web); (2) quitar la sección de competencias blandas, que quedaba con un solo elemento, y mostrar **Competencias técnicas por áreas** como en el CV de referencia, sin niveles; (3) acercarse a ese CV (titular, perfil de 3 líneas, tecnologías por proyecto, fechas «nov 2026»); (4) una **barra de progreso con porcentaje** al generar y al exportar.
- Se hace con campos opcionales (`Experiencia.otra`, `Tecnologia.area`, `Contacto.titular`), así que los perfiles existentes siguen valiendo. La barra mide pasos hechos y no tiempo restante (generar 5 pasos, exportar 4 o 6); `aprobar` sigue siendo una sola petición. Detalle en el bloque 7 de `requisitos_fase2.md` (RF-79 a RF-82, CP-171 a CP-193) y en `diseno_fase2.md`.
- Añadidos por Claude y aprobados por el usuario el 2026-12-15: solo certificaciones relevantes, fechas con mes en letras también en proyectos (solo en el CV; D43 sigue valiendo para el texto del LLM) y tope de 30 tecnologías.
- Tareas T37 (CV) y T38 (barra), después de T36 y antes de las cartas de T33. Después de T37, Claude ajusta el perfil real (Hito I: el usuario lo revisa).

## D45. Ajustes tras probar T37 (2026-12-15)

Pedidos directamente por el usuario al probar la web, sin especificación previa (él lo autorizó):
- **`idioma_forzado`** en la configuración (`"es"` o `"en"`; sin valor, se detecta como siempre). Con él, la carta, el resumen y el CV salen en ese idioma y no se genera carta alternativa. Uso temporal: el usuario quiere leer las cartas en español. Se activa con `idioma_forzado = "es"` en el TOML de `--config`.
- **Vista previa del CV**: una línea por área («Área: A, B, C»), como el exportado; el servidor devuelve también `nombres` junto a `ids`.
- **Botón «Regenerar»** en la pantalla de revisión (junto al estado): rehace carta, resumen y CV de esa oferta desde cero y borra sus versiones.
- **Texto de la oferta** que se parte dentro de su columna, y enlaces markdown acortados al texto solo en pantalla.
- **Ofertas sin puesto** (pegadas sin cabecera): el enlace muestra «(sin título) · oferta N». La extracción no se toca.
- Pendiente (aparte de T38): las cartas fallan a menudo porque el guardián quita frases sin respaldo y queda por debajo del mínimo de palabras (por ejemplo 70 de 150); se estudia en T33.

## D46. Enfoques del CV por oferta (aprobado por el usuario el 2026-12-15, con los cuatro añadidos de Claude)

- Al probar una oferta de mozo de almacén, el CV salía con el titular de desarrollo y con Electricista y atención al cliente en «Otras experiencias». D44 fijó ese reparto para todas las ofertas; ahora el usuario pide que dependa de la oferta.
- **Enfoques configurables en el perfil** (`enfoques` en `perfil.yaml`). Cada enfoque tiene un titular, palabras clave para detectarlo, las etiquetas de los puestos que van primero, qué secciones salen y en qué orden, cuántas tecnologías se muestran y unas competencias sugeridas. La app no trae ningún enfoque fijo salvo `general`, que se usa cuando ninguno encaja. Cada persona define los suyos (desarrollo, operario, atención al cliente, diseño gráfico…) y hay un archivo de ejemplo con varios ya rellenos.
- **Etiquetas en los puestos** (`Experiencia.etiquetas`) en lugar de `otra`. Los puestos con alguna etiqueta principal del enfoque van en Experiencia y el resto en «Otras experiencias»; un enfoque sin etiquetas principales pone todos juntos.
- **Detección con código, sin LLM**, por palabras clave en el puesto y en los requisitos de la oferta. En la revisión, un desplegable permite cambiar el enfoque, y el CV se vuelve a armar sin llamar al modelo.
- **Titular** editable en la revisión, con una casilla «Sin titular».
- **Competencias sugeridas**: la app las propone con casillas y solo salen las que marca el usuario. Es la única excepción a «solo datos del perfil» (D34), y la decide el usuario en cada CV.
- **Compatibilidad**: un perfil sin `enfoques` sigue funcionando exactamente como en D44.
- Al cargar el perfil, la app avisa de lo que está mal configurado (etiquetas que no usa nadie, enfoques que nunca se detectarán…).
- Detalle en el bloque 8 de `requisitos_fase2.md` (RF-83 a RF-89, CP-194 a CP-221) y en `diseno_fase2.md`. Tareas T39 a T41.

## D47. Modo autónomo para D46 y T38 (decidido el 2026-12-15)
- El usuario autoriza a Claude a desarrollar sin confirmar cada paso lo que falta de D46 y la barra de progreso, en este orden: **T39 → T40 → T41 → T38**. Excepción expresa a «confirmando cada paso» de `CLAUDE.md`, como D25 y D40.
- Pipeline de siempre (implementador → revisor, con D41: revisor `sonnet` y una ronda de corrección). Claude para solo si una tarea sigue en `CAMBIOS` tras la corrección o si surge una duda que cambie el comportamiento aprobado. Las dudas menores se resuelven con el criterio más sencillo coherente con las specs y se anotan en `specs/revision_fase2.md`.
- **Commits locales** al cerrar cada tarea, tras `pytest`, `ruff`, `tsc` y `vitest` limpios y el grep de datos sensibles, sin `Co-Authored-By` ni menciones a Claude. **No se sube nada** a GitHub sin que el usuario lo pida.
- T41 la hace Claude en el chat principal (perfil real en el repo privado); el Hito J (revisar el perfil) queda para el usuario. T33 no entra: necesita la revisión de cartas del usuario.

## D48. Ajuste del guardián tras la pasada de prueba (2026-12-15; aprobada por el usuario ese mismo día, de forma provisional: aún no ha podido leerla y puede pedir cambios después)
- La pasada única de T33 incumplió los cinco objetivos de RF-77. Causas: alias demasiado amplios que bloquean frases correctas, cifras de la oferta bloqueadas por G5, y afirmaciones de experiencia o formación sin dato que llegan sin aviso.
- Se añade el bloque 9 de `requisitos_fase2.md` (RF-90 a RF-95, CP-222 a CP-236) y la tarea **T42**. Se ajusta con el conjunto de desarrollo y se vuelve a pasar el de prueba **una vez**, sabiendo que ya no es limpio.
- Los objetivos de RF-77 no se tocan.
- Pendiente del usuario: aprobar el bloque 9 y, después de T42, el **Hito K** (revisar los alias débiles de su perfil).

## D49. Ofertas sin cabecera y pantalla para pegarlas (2026-12-17; orden pedido por el usuario)
- Las ofertas se pueden separar solo con líneas de guiones (RF-97) y pegar en la web (RF-99). El formato con cabeceras sigue valiendo.
- Orden: **T43 → T44 → T42**.
- La empresa se pregunta aparte al LLM y solo se acepta si está en el texto, para no cambiar el prompt de extracción ya medido.
- Pendiente del usuario: aprobar el bloque 10 de `requisitos_fase2.md`.


## D50 — Cartas con textos fijos y CV en 1 página (2026-12-17)

Aprobada por el usuario en el chat (textos, orden y diseño); el detalle está en el bloque 11 de requisitos_fase2.md y puede revisarse.

- **Motivo:** con `ofertas2.txt`, 8 de 9 cartas salieron `fallida` (el modelo local exagera, el guardián quita frases y no se llega al mínimo), y el CV ocupaba 2 páginas.
- **Cartas y resumen del CV:** si el perfil tiene `textos`, se montan con textos escritos y aprobados por el usuario; el modelo no redacta. Sin `textos`, todo funciona como antes.
- **Ollama** sigue extrayendo requisitos, comparando y buscando el nombre de la empresa.
- **Proyectos:** se eligen por las tecnologías de la oferta.
- **Orden:** T45 (esto) → T46 pantalla «Mis proyectos» → T44 pantalla para pegar ofertas. T42 queda aparcada: solo afecta al modo sin `textos`.

## D51 — CV más completo, con color y en inglés (2026-12-17)

Elegido por el usuario entre varias opciones, tras revisar los PDF de T45: relleno automático hasta 1 página, diseño sobrio en color (como sus CV anteriores) y CV en inglés sin partes en español. La variante con banda y foto queda para más adelante. Todo se aplica solo si el perfil tiene `textos`. Detalle en el bloque 12 de requisitos_fase2.md; los textos ampliados los revisa el usuario en el PDF.

## D52 — Proyectos destacados (2026-12-17)

Pedido por el usuario: que un proyecto pueda salir siempre, y que cada persona que use la app elija los suyos. Marca `destacado` en el perfil; el código no nombra ningún proyecto.

Corrección del mismo día: el destacado no va por delante de un proyecto que encaja mejor por tecnología. Se ordena por puntos (el destacado solo desempata) y, si hace falta, sube al tercer puesto para no quedar fuera del CV.

## D53 — Formación con fechas y ciudad (2026-12-17)

Pedido por el usuario: formación en negrita, con inicio y fin (mes si se sabe) y ciudad. Campos opcionales en el perfil; sin ellos, como antes. Los meses y ciudades son datos del usuario: no se inventan.

## D54 — Cierre del proyecto (2026-12-17)

El usuario quiere dejar el proyecto cerrado con lo que hay: T46 («Mis proyectos») y T44 (pegar ofertas), más el arranque sencillo (bloque 13). El CV con banda y foto queda fuera. Después: repaso final antes de hacerlo público. T42 (guardián) queda sin hacer salvo que se pida: no afecta al modo de textos fijos. Aprobado (2026-12-17): bloque 13, no hacer T42 ni su medición, y dar por cerradas las revisiones de `revision_fase1.md`, `revision_fase2.md` y `REVISAR_PERFIL.md`.

## D55 — Eliminar exportados (2026-12-18)

Pedido y aprobado por el usuario: borrar los archivos de una oferta aprobada y devolverla a «en revisión». La oferta no se elimina (RF-118).
