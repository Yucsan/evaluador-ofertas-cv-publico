# Revisión de la fase 2

Dudas menores resueltas durante el modo autónomo (D40), para revisarlas con el usuario al terminar. Una sección por tarea: qué se decidió, por qué y qué alternativa se descartó.

---

## T16 — Base: perfil ampliado y configuración

- Límites de configuración inventados por el implementador (la spec solo da valores por defecto): `puerto` 1–65535, `temperatura_redaccion` ≤ 2, `cv_max_*` ≥ 0 o 1, y mínimo de palabras ≤ máximo. Alternativa descartada: no validar rangos.
- `Proyecto.tecnologias` vale `[]` por defecto: un proyecto sin tecnologías es válido (el diseño §3 no lo marca obligatorio).
- `url` y los campos de `Contacto` son texto libre, sin validar formato.
- Test de fase 1 `errores_varios.yaml`: la «sección desconocida» pasó de `proyectos` a `aficiones`, porque `proyectos` ya es válida.
- Pendiente de decidir (del revisor): en modo `llm`, `comparacion.mensaje_comparacion` solo envía id, nombre y alias de los proyectos, sin `descripcion` ni `tecnologias`; puede quitar respaldo. No lo pide T16.
- Detalle menor: `perfil.py` solo valida `proyectos[].tecnologias` si Pydantic no dio errores antes, así que RF-18 (todos los errores juntos) no se cumple si hay errores de ambos tipos.
- El implementador escribió la implementación antes que los tests (el revisor comprobó a mano que los tests de CP-111/CP-112 habrían fallado sin ella).
- Recordatorio: instalar las dependencias nuevas (`pip install -e .`) antes de T22/T24.

## T17 — Entrada de la fase 2

- `preparar` lleva un argumento opcional `origen` (nombre del JSON); `--rehacer` equivale a pasar `aprobadas` vacío.
- `identificador` recibe un `OfertaSeparada`; una URL vacía o de espacios cuenta como sin URL.
- Repetidas (RF-35): por identificador (URL normalizada) o por empresa + texto normalizados; sobrevive la mejor puntuada. El aviso `oferta_repetida` va en `avisos_generales` (la saltada no se devuelve) y en `Preparacion.repetidas`. **Confirmar con el usuario** esta lectura de «aviso en la segunda» (CP-79, CP-80).
- Códigos de aviso nuevos: `perfil_distinto` (compara solo el nombre de archivo) y `oferta_repetida`.
- Una repetida de una oferta ya aprobada se salta como repetida, no como `ya_aprobadas`.
- `id_inexistente` y `sin_respaldo` van en `OfertaFase2.avisos`, no dentro de cada requisito.
- `total`, `verdes` y `ambar` cuentan todo el JSON, no la selección. El mensaje «no hay ofertas verdes ni ámbar» y el código 0 son de T26.
- Sugerencias del revisor sin aplicar: CP-74 usa `kotlin` en vez de `java`; el `assert` de `entrada.py` (~l.171) daría `AssertionError` ante una oferta verde sin puntuación en un JSON editado a mano; falta un test explícito de que la revisión no sube estados.

## T18 — Idioma y vocabulario

- Funciones: `detectar_idioma(texto)` y `cargar_vocabulario(ruta=None)`; términos guardados normalizados (sin tildes, minúsculas). Unas 40 palabras frecuentes por idioma, sin las comunes a ambos; umbrales del diseño (10 apariciones, ventaja 1,5).
- **Vocabulario con términos ambiguos** que pueden dar falsos `sin_respaldo` en G3/G4 (T19): `go`, `less`, `rest`, `safe`, `solid`, `lean`, `express`, `spring`, `chef`, `lambda`, `dynamics`, `sketch`, `unity`, `apache`, `oracle`, `c`, `r`. Se trata en T19.
- Sugerencia sin aplicar: renombrar dos tests de `test_idioma.py` sin prefijo `cp84`/`cp86` (no prueban ese CP). `ruff format` marca 2 archivos (no es requisito).

## T19 — Guardián por código

- Términos ambiguos del vocabulario (`vocabulario.AMBIGUOS`): solo cuentan como tecnología con mayúscula inicial como palabra completa («Go», «REST»). Un ambiguo en minúscula dentro de la cita de un hueco no genera clave de G3 (limitación aceptada).
- **G4 se aparta algo del diseño §4.4** («un término que no es nombre ni alias de nada del perfil es error»): además acepta un término contenido en el nombre o alias de un id **citado** o de las tecnologías de sus proyectos (p. ej. «Spring» citando `spring-boot`). Sigue respaldado por un id citado, así que respeta D3. Conviene ajustar §4.4 o anotarlo en decisiones.
- G3 es conservador: con un hueco «AWS» y la certificación «AWS Cloud Practitioner» en el perfil, una frase que cite `aws-cp` y diga AWS da `afirma_hueco`. Seguro frente a D3, pero puede bloquear de más; vigilar en la evaluación (T33).
- Modo edición: todos los ids cuentan como permitidos, así que lo que exagere un curso solo lo detectan G7 y `exagera` (T20/T25).
- G5: números escritos del 2 al 10 (se excluyen «un/una/uno/one»); los números también valen si salen en nombre, alias, puesto, empresa, título, centro o emisor de los ids citados; «N años» sin dato de años es error `numero`; de las fechas solo cuenta el año; «2.000» = dos mil.
- G6: palabras de nivel alto: experto/a, avanzado/a, dominio, «domino», expert, advanced, senior; un error por frase. `ErrorGuardian.frase` cuenta desde 1 (None en G8).
- `idioma_distinto` solo salta si `detectar_idioma` decide con claridad. `sin_puesto` puede salir con variantes («Ingeniero» / «Ingeniera»): es solo aviso.
- `ContextoGuardian` es un dataclass; `empresa`, `puesto` y `hoy` son opcionales (sin ellos no hay avisos de empresa/puesto).
- `RespuestaCarta` (3–4 párrafos) y `RespuestaResumen` (2–3 frases) se añadieron a `fase2/modelos.py` porque G1 los necesita.
- Un id inexistente como único id da `id_inexistente` y además `sin_respaldo` (redundante, correcto).

## T20 — Guardián con LLM

- Respuesta del LLM inválida, `ErrorOllama` o con veredictos que faltan: aviso `guardian_llm_no_disponible` (con el número de las frases que faltan), sin bloquear y sin reintento. Si fallan las dos llamadas, salen dos avisos. Se descartó tratar las frases sin veredicto como «sí».
- G7 es conservador: el prompt dice «si dudas, responde "si"» (más bloqueos antes que una afirmación sin respaldo). Vigilar bloqueos injustos en T33.
- Orden fijo: código, G7, `exagera`. Con errores de G7 se descarta el aviso `exagera` y se recalcula en la siguiente redacción.
- Veredicto repetido: vale el primero. `motivo` de más de 300 caracteres se recorta.
- `comprobar_edicion` no usa el LLM; integrar G7 y `exagera` en la edición queda para T25.
- Los prompts `AFIRMACIONES_V1` y `EXAGERA_V1` solo se han probado con `LLMFalso`; se validan con el test `ollama` de T21. El guardián debe crearse con temperatura 0 (§4.5), lo decide quien crea el LLM (T21/T24).

## T21 — Redacción

- **El texto completo de la oferta va al redactor**, y puede incluir la mención de un hueco (p. ej. «se valora conocer Kubernetes»). Debilita la decisión 2 del diseño («el modelo no puede mencionar lo que no ve»). Se mantiene porque RF-42 exige que lo dicho de la empresa salga de la oferta; el prompt prohíbe mencionar lo que no esté en los requisitos recibidos ni en el perfil, y G3/G7/`exagera` lo vigilan. Vigilar en T33; alternativa: quitar del texto las citas de los huecos.
- El perfil que ve el redactor es compacto (`id | nombre | sección | nivel | años | evidencia`), **sin `tareas` ni `descripcion`**; G5 sí acepta números que solo estén ahí, pero el redactor no los ve.
- `quitar_frases` usa `model_construct` y puede dejar menos de 3 párrafos o menos de 2 frases; T24 decide `fallida` o `sin_resumen`. G8 y `formato` no quitan nada. Motivo de una frase quitada = `codigo: mensaje` unidos con «; ».
- Corrección: la carta anterior va numerada globalmente (`Frase N [ids]: texto`) y los errores como `frase N (codigo): mensaje`.
- Idioma en el mensaje de usuario («español (trata a la empresa de usted)» / «English»); el prompt de sistema es el mismo. Límites de palabras (150/350 y 30/70) son argumentos; el grafo (T24) debe pasar los de `Config`.
- `crear_llms` no llama a `comprobar()`; lo hace quien arranque la sesión (T24/T26). El guardián debe usar temperatura 0.
- Test `ollama`: ejecutado con Qwen2.5-3B; G8 bloqueó la carta (137 palabras); G7 y `exagera` devolvieron formato válido. Repetir con `qwen3.5:9b` y evaluar la calidad en T33.
- Sugerencia sin aplicar: CP-84/CP-85 podrían pasar `detectar_idioma(texto_ingles)`.

## T22 — CV adaptado

- Firmas distintas del diseño §4.6: `armar_cv(oferta, perfil, limites, hoy, idioma="es")` (el `idioma` hace falta para el aviso `cv_sin_traducir`) y `textos_cv(cv, perfil, idioma, resumen=None)` (el resumen se pasa ya redactado). **T24 debe pasar siempre el idioma**: con el valor por defecto `es`, el aviso desaparecería sin avisar. Conviene anotar las dos firmas en §4.6.
- `cv_sin_traducir` solo salta si el idioma es `en` y el perfil se detecta claramente en español (≥ 10 apariciones); un perfil corto o mezclado no avisa. Alternativa más prudente: avisar salvo que se detecte inglés claro.
- Formato de `textos_cv` (T23 debe interpretarlo): cabecera con título vacío (nombre; en otra línea ciudad, email, teléfono, linkedin, github y web unidos con « | »); tareas y descripciones de proyecto empiezan por «• »; el resto de campos separados por « | » («Puesto | Empresa | 2022-01 – actualidad», «Python | Avanzado», «Grado | Centro | año»); niveles de tecnología traducidos, los de idioma tal cual; secciones vacías omitidas; sin `contacto` no hay cabecera.
- Experiencia: todos los puestos por fecha de fin descendente (el actual primero). Puesto compacto: no relevante y terminado hace más de `cv_anios_compacto × 12` meses, sin tareas; un relevante nunca es compacto.
- Relevante = el `id` está en un requisito `cumple` o `parcial`. Una tecnología citada solo en un proyecto no hace relevante al proyecto (RF-52). Tareas relevantes: nombran por palabras completas el nombre o un alias de cualquier elemento relevante (también puestos o competencias); puede subir tareas por nombres genéricos de competencias, vigilar en T33.
- Tecnologías: relevantes primero (obligatorias antes), luego por nivel y años, máx. 15. Proyectos y certificaciones: relevantes primero, luego por año. Competencias: solo las relevantes.
- Sugerencias sin aplicar: CP-111 usa `model_copy` (mejor cargar un YAML sin `proyectos`); CP-118 solo en español.

## T23 — Exportación

- `nombre_archivo` lleva un cuarto parámetro `extension` (por defecto `docx`); si la empresa queda vacía tras normalizar, se omite ese tramo.
- La carta se recibe como texto final (`redaccion.texto_carta`, con firma) y se divide en párrafos por línea en blanco. Estilos propios: `Nombre CV`, `Titulo CV`, `Texto CV`, `Vineta CV`, `Carta` (A4, márgenes de 2 cm, Calibri 11, títulos 13 negrita; viñetas como texto «• »).
- `a_pdf` convierte con el `--outdir` dentro de la carpeta de destino (`.tmp_pdf_*`) y el perfil de usuario de LibreOffice en el temporal del sistema; cualquier fallo → aviso `sin_pdf` con el motivo; el .docx siempre se conserva. Al agotarse el tiempo se mata el árbol de procesos (`taskkill /F /T`); sin test.
- **Código de aviso nuevo, no especificado: `paginas_desconocidas`** (PDF ilegible para `pypdf`; `paginas=None`). Fácil de renombrar. `cv_largo` usa `Config.cv_max_paginas`.
- Sugerencias sin aplicar: `communicate()` final sin timeout en Windows (posible bloqueo raro); fuera de Windows `kill()` no mata `soffice.bin`; tras un timeout puede quedar alguna carpeta `.tmp_pdf_*`; si falla el movimiento del PDF puede quedar un PDF antiguo que no corresponde al .docx nuevo (decirlo en el mensaje); sobra un `monkeypatch` en `test_exportar.py` ~l.211.
- Limitación: no se probó un cambio de unidad real (ambos temporales están en C:).

## T24 — Grafo de generación

- **Prueba de LangGraph (riesgo 4):** langgraph 1.3.3, langgraph-checkpoint-sqlite 3.2.0. `interrupt()` pausa, `invoke(Command(resume=...))` reanuda, `SqliteSaver` conserva el estado entre conexiones, y `invoke(None, cfg)` retoma tras un fallo. pyproject: `langgraph>=1.3` y `langgraph-checkpoint-sqlite>=3.2`. **Al reanudar, el nodo con `interrupt` se ejecuta otra vez desde el principio: `revision_humana` no puede tener efectos antes de `interrupt` (T25 debe respetarlo).**
- El estado del grafo guarda dicts JSON (`model_dump(mode="json")`), no modelos Pydantic, porque el serializador del checkpointer los devuelve como dicts en campos con unión. Se aparta del «modelos dentro» de §3. `documento(estado, "carta"|"resumen")` devuelve el `Documento`.
- `Version.contenido` admite `None` (respuesta que no validó, G1) y usa `CartaGuardada`/`ResumenGuardado` (subclases relajadas, sin los mínimos). Conviene anotar en §3 que `RespuestaCarta` y `RespuestaResumen` son solo el esquema del redactor.
- Tras la 3.ª redacción fallida se añade una **versión nueva con el texto limpio**, con `quitadas` y un aviso `frase_quitada` por frase (código nuevo, no especificado); la 3.ª redacción conserva su contenido y errores. `redacciones` = 3 y `versiones` = 4.
- En `quitar`: tras `quitar_frases` por errores de código se ejecutan G7 y `exagera` sobre lo que queda (también si el único error es G8). Las frases que G7 marca **se quitan** (no solo se avisa), por D3. Si el único error era `afirmacion_sin_id`, no se repiten las llamadas: se reutilizan los avisos renumerados.
- Carta `fallida` si tras quitar no queda ninguna frase con `ids` o quedan menos de `carta_min_palabras` palabras (RF-46); con menos de 3 párrafos pero palabras suficientes, `requiere_revision`. Resumen con 0 frases = `fallida` y `armar_cv` pone `sin_resumen`; con ≥ 1 frase, `requiere_revision` sin exigir mínimos (RF-51), con aviso `longitud` si queda fuera de rango.
- Si Ollama falla en la carta se intenta igualmente el resumen (otro timeout posible de 300 s); alternativa: saltarlo. Un `ErrorGuardian` de formato en la 3.ª redacción deja la carta `fallida` sin llamar al guardián.
- `idioma_dudoso` e `idioma_no_soportado` van en `oferta.avisos` del estado; `sin_contacto` en los avisos de cada versión de la carta. `Documento` provisional mientras se genera: `estado="fallida"`, `motivo="en generación"`. `Version.fecha` es un `str` ISO sin zona. Dos contadores extra `ronda_carta`/`ronda_resumen`: T25 debe ponerlos a 0 en «pedir cambios» y pasar el comentario a las redacciones.
- `Decision` solo se define, no se usa (T25).
- Sugerencias sin aplicar: una aserción débil en `test_con_error_de_codigo_se_hace_una_g7_y_una_exagera_sobre_el_texto_final` (~l.530); falta un test de renumeración con dos frases quitadas no consecutivas.

## T25 — Decisiones, almacén y servicio

- **Para hablar con el usuario:** tras editar, la carta pasa a `lista` y se puede aprobar sin `confirmar` aunque la edición tenga avisos `sin_respaldo` o `numero` (cumple RF-59/60 al pie de la letra; los avisos se ven). Sería más prudente según D3 pedir confirmación si la versión del usuario tiene avisos.
- **Para hablar con el usuario:** `generar(rehacer=True)` también reinicia ofertas `en_revision` y borra el hilo con sus ediciones e historial; RF-36 solo habla de `--rehacer` para las aprobadas.
- G7 y `exagera` no se integran en la edición (RF-60 solo pide G3–G6 y G8 por código; las frases del usuario no llevan `ids`, G7 las marcaría todas).
- Tras editar, el documento pasa a `lista`; el texto editado es el completo (con saludo y firma si el usuario los deja), así que G8 puede avisar de longitud de más. Pedir cambios tras una edición usa el texto del usuario troceado, sin `ids`.
- Un fallo de Ollama (o 3 respuestas sin formato) al pedir cambios no estropea la versión buena: queda como estaba, con `ver()["nota"]`.
- Cola: la oferta no sale hasta terminar; `generar` retoma `en_cola`, `generando` y `en_revision`; las `descartada` se omiten salvo `--rehacer`; las `error` se regeneran desde cero. Tabla `ofertas` con columna `motivo`; tabla `cola` con `id` y `datos`; una oferta una sola vez en la cola; el índice se actualiza al empezar y terminar cada trabajo (no en cada nodo, como dice §4.8).
- Token de decisión (`{"decision","token"}`) para no aplicar dos veces una petición de cambios tras un cierre; `revision_humana` acepta también la decisión sin envoltorio.
- Archivos exportados directamente en la carpeta de salida; orden: CV .docx, CV PDF, carta .docx, carta PDF. `ruta_exportado` solo entrega archivos de ofertas aprobadas (lista blanca) y rechaza `..`, `/`, `\`, `:` y vacío con 400; nombre desconocido 404.
- `ver()` devuelve claves extra: `nota`, `avisos_exportacion`, `textos_cv`, `evidencia`, `avisos` (agrupados). Códigos HTTP: 409 (estado incompatible, aprobar con carta `fallida` o `requiere_revision` sin confirmar, bloqueo), 422 (decisión mal formada o CV con ids ajenos), 400, 404.
- `abrir` sin perfil o resultados se abre igualmente (`sesion()["falta"]`; `generar` da 409); el trabajador espera a que se elija la sesión. Aviso nuevo `bloqueo_obsoleto`.
- Pendiente para T26/T27: RF-38 (carpeta de salida dentro del repo); la CLI imprime el progreso con el callback `progreso(identificador)` de `trabajar_cola`.
- Sugerencias del revisor sin aplicar: carrera poco probable en el bloqueo obsoleto (`almacen.py` ~267-283); `recuperar()` solo se ejecuta en `abrir` (conviene también en `elegir_sesion`); un `error` tras una petición de cambios deja la oferta atascada y la única salida (`generar`) borra el historial; `detener_trabajador(espera=30)` es corto frente a una redacción de hasta 300 s (T27); `errores_cv` no rechaza ids repetidos en una sección.

## T26 — Comando `generar`

- El progreso es `[i/total] Empresa… estado`, sin el detalle del ejemplo del diseño («carta lista (2 redacciones), CV armado»); añadirlo exigiría leer cada oferta con `servicio.ver()`.
- El resumen de RF-39 imprime también los avisos de cada oferta preparada (incluidos los de fase 1), puede ser verboso; alternativa: agruparlos o limitarlos.
- `detener_trabajador` queda en 330 s fijos: con Ctrl+C o el cierre de la web puede parecer colgado hasta 5,5 min. Convendría un mensaje «esperando a que termine la oferta en curso…» o hacerlo configurable (T27).
- `generar` acepta además `--modelo`, `--ollama-url` y `--config` (no los pide el RF). Si Ollama falla tras encolar, la siguiente ejecución retoma las ofertas sin duplicar. Sin ofertas verdes ni ámbar: mensaje y código 0 antes de contactar con Ollama; código 1 si alguna oferta acaba en `error`.
- Aviso aplicado a T27: `recuperar()` en `elegir_sesion` crea el grafo desde el hilo que llama; si la web cambia de sesión mientras el trabajador procesa, vigilar la concurrencia de SQLite (merece un test en T27).
- Sugerencias sin aplicar: test de `--salida` dentro de `<raíz>/resultados/` (continúa con aviso); `next(...)` recorre toda la lista en cada oferta del progreso.

## T27 — API y comando `web`

- `POST /api/generar` devuelve `{resumen, encoladas, retomadas, omitidas}` y, **después de encolar**, comprueba Ollama: si está caído responde 503 con el mensaje, pero las ofertas ya quedaron en la cola (la spec no define el caso). **La web (T28) debe interpretar el 503 como «encoladas, pero Ollama no responde»**. Alternativa: quitar esa comprobación.
- `GET` y `POST /api/sesion` añaden `avisos` (p. ej. Ollama no disponible al arrancar; la web abre igualmente). `POST /api/sesion` acepta `{resultados?, perfil?}` como rutas en texto. Errores: `{"detalle": msg}`; validación → 422 en español. Conviene documentarlo en diseño §4.11.
- `HOST` es la constante `127.0.0.1`; `--host` no existe. `web` captura `OSError` (puerto ocupado) → error, código 1; Ctrl+C → 0. `servir` usa `log_level="warning"`.
- Sin `web/dist` la ruta `/` muestra un HTML que explica `npm install` y `npm run build`.
- Sugerencias del revisor sin aplicar: en CP-145 separar los casos que llegan al servicio (`..\`, unidad, `a..b.docx`, 400 estricto) de los que enruta Starlette (`..%2F`, `a%2Fb`, `..`, 404 y no se sirve nada); añadir `x..y`; un assert de `test_generar_con_numeros_y_cuerpo_mal_formado` acepta `(200, 400, 404, 409)` y no comprueba nada.
- El implementador escribió `api.py` antes de ver fallar los tests (desviación de proceso, sin efecto en el resultado).
- Aviso para T28: el trabajador se arranca con el servidor; `detener_trabajador()` espera hasta 330 s al cerrar.

## T28 — Base de la web y pantalla de resultados

- `servicio.listar()` (backend) no devolvía `huecos_obligatorios`, que exige RF-67; se añadió en la ronda de corrección (cuenta `hueco` + `obligatorio`, como `salida.huecos_obligatorios`).
- Versiones de npm resueltas sin fijar a mano: TypeScript 7, Vite 8, Vitest 5, `@vitejs/plugin-react` 6, React 19.3; funcionan y hay `package-lock.json`. Dependencia sobrante: `@testing-library/user-event` (sin uso todavía).
- El hook `calidad.py` **falla** si hay `web/package.json` y no hay `node_modules` (deliberado, para que el aviso sea visible); busca `npx` también en `C:\Program Files\nodejs`.
- Navegación por hash: `#/`, `#/oferta/<id>`, `#/exportados` (las dos últimas son marcadores hasta T29/T30). Las rojas y grises enlazan a `#/oferta/<id>`: T29 debe abrirlas en modo solo lectura (detalle de fase 1, sin botones de carta ni CV) y probarlo.
- No hay selector de resultados ni de perfil en la web; con `falta` solo se muestra el aviso «Falta elegir: …» (se elige con `--resultados` y `--perfil` en `web`).
- El implementador no hizo la ronda de tests rojos (escribió la pantalla antes que los tests). Sugerencias sin aplicar: `aria-label` en «Generar» con marcadas; test de contrato JSON backend ↔ `tipos.ts` (hoy a mano).

## T29 — Pantalla de revisión

- **Para hablar con el usuario (de T25, sigue abierto):** tras editar la carta, el documento queda en `lista` y se puede aprobar sin confirmación aunque haya avisos `sin_respaldo` o `numero`; los avisos solo se ven en el panel lateral y junto a Aprobar. Convendría pedir confirmación si hay avisos vigentes (D3).
- El implementador planteó dos huecos que **no cambian la spec** y se cerraron antes de la revisión: RF-68 pedía añadir al CV los elementos no elegidos (`ver()` ahora devuelve `elementos_perfil`: solo `id` y etiqueta, sin evidencia) y CP-144 pedía que la edición del CV quedara en el historial (`historial_cv` persistente en el estado del grafo, con quitados y añadidos).
- `textos_cv` sigue con el mismo formato para `exportar.py`; `ver()` añade `clave` e `ids` a cada sección, así que la web ya no infiere la correspondencia línea ↔ id (`secciones_cv()` en `cv.py`).
- Un elemento de experiencia añadido llega al CV **sin tareas** (la API no ofrece las tareas para elegir); falta una nota en la web o en el diseño.
- El subrayado de la frase con aviso se detecta por el prefijo «Frase N:» del mensaje; sería más robusto un campo numérico en `Aviso` (cambia el diseño).
- Si «Guardar cambios» envía dos decisiones (carta y resumen o CV) y la segunda falla, reintentar reenvía la carta y crea una versión duplicada.
- El historial lista las versiones de carta y resumen y después las entradas del CV, sin ordenar por fecha. Estado `error`: solo se muestra el motivo, sin botones.
- El revisor no abrió la interfaz en un navegador ni leyó cada componente de `revision/` línea a línea. Conviene verla en T30/T34 con datos ficticios.
- `ruff format --check` marca 4 archivos (no es requisito).

## T30 — Documentos exportados y uso sin conexión

- T30 se cerró **sin revisor** (D41): lo comprobé con pytest (642), ruff, `tsc`, vitest (37) y una búsqueda de `dangerouslySetInnerHTML` y URLs `http(s)` en `src/` e `index.html` (sin resultados).
- El escaneo de `web/dist` permite, con lista blanca explícita (`PERMITIDAS_EN_BUNDLE`), cadenas de React que parecen URLs: espacios de nombres de SVG/MathML/xlink y `https://react.dev/errors/` (texto de errores, no peticiones). En `index.html` y `src` no se permite ninguna URL absoluta.
- `sin_conexion.test.ts` lee los archivos con `import.meta.glob(..., ?raw)` porque no hay `@types/node`; `web/dist` es opcional (si no existe, el escaneo de dist queda vacío).
- `Exportados.tsx` deduce carta o CV y el formato por el prefijo (`carta_`, `cv_`) y la extensión (convención de `nombre_archivo()`); sin PDF → «no disponible», sin enlace; avisos idénticos de carta y CV se muestran una vez; fecha `dd/mm/aaaa hh:mm` a mano, o «fecha desconocida».
- **Pendiente:** no se ha comprobado todavía en un navegador real que la web (Resultados, Revisión y Exportados) no pide nada fuera de 127.0.0.1; se hará con el navegador integrado y datos ficticios al preparar las capturas de T34.

## T32 — Métricas de la fase 2

- **Para T33 / hablar con el usuario:** el tiempo de exportación (RF-74) **no se guarda** en ningún sitio: `segundos_exportacion` sale `None` («—»). Cambio mínimo si se quiere medir: en `exportar` de `grafo.py` medir con `time.perf_counter()` y devolver `segundos_exportacion` en el estado, y pasarlo en `cargar_resultados`; o anotar en decisiones que queda fuera de la medición. No bloqueó la aprobación (el diseño no dice dónde se guarda y ningún objetivo de RF-77 depende de él).
- Los scripts están en `backend/scripts/` (la tarea decía `scripts/`), como los de la fase 1. El acuerdo del usuario (RF-78) entra con `--acuerdo N/M` y sale como `acuerdo_usuario: {de_acuerdo, revisadas}` (el `JuiciosFase2` del diseño no tiene campo para él); alternativa: campo opcional en el YAML.
- Objetivos de juicio (sin respaldo, calidad, bloqueos) con cero juicios emparejados: `cumplido = None` («—»), no `True`. El script devuelve código 0 aunque un objetivo no se cumpla (como en la fase 1).
- «Lista a la primera» = `lista` y `redacciones <= 1`. Errores del guardián y frases quitadas se cuentan sobre todas las versiones de carta y resumen. Cobertura = suma de cubiertos / suma de obligatorios (global). «CV sin resumen» incluye los resúmenes `fallida`.
- Avisos extra: `juicio_repetido` (cuenta el primero), `juicio_sin_oferta`, `oferta_sin_juicio`. La plantilla deja las puntuaciones en `null` y no valida hasta que se rellenan.
- Sugerencias sin aplicar: abrir `estado_fase2.sqlite` en solo lectura (`file:...?mode=ro`) o copiarlo, porque `SqliteSaver` podría ejecutar `CREATE TABLE IF NOT EXISTS`; `_ids_relevantes` de `cv.py` es privada y se importa desde fuera; el comportamiento con un PDF real y `paginas()` no está probado (los tests inyectan `paginas_cv`).

## T34 — Documentación de la fase 2

- T34 se cerró **sin revisor** (D41). Comprobación: clon limpio (copia sin `.venv`, `node_modules` ni `dist`): `pip install -e ".[dev]"`, 674 tests, ruff, `npm install`, `npm run build`, `tsc` y 37 tests de vitest, todo correcto.
- **Prueba de punta a punta (datos ficticios de `data/ejemplos`, `qwen3.5:9b`, carpeta fuera del repo):** `evaluar --comparacion llm` → web → Generar de las 2 verdes (unos 3 min en total, 1–2 min por oferta con el guardián completo, dentro de la estimación de D39) → aprobar con confirmación → 4 archivos exportados (.docx y PDF con LibreOffice) → descarga 200; `..\perfil.yaml` da 400 y `sesion.json` 404. Todas las peticiones del navegador fueron a `127.0.0.1` (CP-146 comprobado en un navegador real).
- Las capturas (`docs/capturas/*.png`) se hicieron con Edge en modo headless contra la web local; datos ficticios. La de revisión usa la oferta de Tecnorrío (la de Quelvia es de 94 caracteres).
- **Hallazgos de la demo, para T33:**
  - Una oferta muy corta (94 caracteres) no permite detectar el idioma: aviso `idioma_no_soportado`, «se trata como inglés», y la carta sale en inglés para una oferta en español. Conviene tratar un texto corto como español o preguntar, y revisar el umbral de `detectar_idioma`.
  - Con `qwen3.5:9b` y el perfil de ejemplo, una carta quedó `fallida` (120 palabras, quitó 3 frases por `sin_respaldo`/`nivel`) y la otra `requiere_revision`: el guardián quita frases por usar «domino» o por nombrar el título completo del ciclo (G4). Vigilar si bloquea de más (ya anotado en T19 y T20).
  - El aviso «Encoladas: 2. Ya retomadas: 0.» de Generar permanece en pantalla al navegar por hash.
  - La carta de una oferta `requiere_revision` con 17 palabras en el resumen (de 30 a 70) se puede aprobar con confirmación; los avisos se muestran en el diálogo.
- Dudas menores del README: el ejemplo de `--acuerdo 4/5` y la ruta de LibreOffice (`D:\Programas\...`) son ilustrativos.

## T35 — Ajustes tras la demo

- El implementador escribió el código del backend antes que los tests (en la web sí fallaron antes). El revisor comprobó que cada CP-154 a CP-165 tiene un test real.
- Dudas menores resueltas: `PALABRAS_OTROS` (francés, etc.) solo para textos largos; «texto largo» = 40 palabras o más y un texto corto en otro idioma sale indeterminado (dos cartas); `idioma_dudoso` desaparece (mezcla sin mayoría = indeterminado); descartar una carta exige que la otra siga activa; se añadió `reabrir` con `destino` para recuperar una carta descartada (no estaba en la spec); la alternativa se exporta como `carta_alternativa_<empresa>_<id>`; los avisos del CV no exigen confirmación; con la alternativa `fallida` hay que descartarla antes de aprobar; «total» de tiempos = carta + alternativa + resumen + exportación, y la exportación es «–» hasta aprobar.
- Sugerencia del revisor sin aplicar: si se descarta la carta principal (es), el CV sigue saliendo en español aunque quede solo la alternativa en inglés (`grafo.py` ~línea 650).
- Avisos: el mensaje 503 de la CLI dice «pulsar Generar» aunque no haya botón; con Ollama apagado `generar` no comprueba nada si no hay ofertas que encolar; los tests nuevos de `Revision.test.tsx` quedaron dentro del último `describe`. El revisor no pudo comprobar con git que `specs/` solo cambió lo indicado (no hay commits).

## T39 (D46, modo autónomo D47): dudas menores resueltas por el implementador
1. Enfoque inexistente o competencia marcada que no es sugerida → 400; elementos ajenos al perfil siguen en 422.
2. Más de `cv_max_competencias` (8): se recortan en silencio (primero las del perfil, luego las marcadas), sin error.
3. Cambiar el enfoque reinicia titular editado, «Sin titular» y competencias marcadas, igual que la selección manual, y no deja entrada en el historial del CV.
4. `enfoque`, `enfoque_detectado` y `puntuacion_enfoque` solo cambian con la acción `enfoque`; una edición no puede tocarlos.
5. «Regenerar» conserva el enfoque solo si el usuario eligió uno distinto del detectado (`OfertaFase2.enfoque_elegido`); si no, se vuelve a detectar.
6. Sin enfoques en el perfil nunca sale «Competencias», aunque un CV antiguo las lleve (CP-194).
7. Un enfoque sin `secciones` usa el orden de RF-49, que no incluye `competencias`, así que no ofrece sugeridas.
8. Los tests se escribieron después del código; CP-194 compara con un CV de referencia generado con el código de D44 antes del cambio.

## T40 (D46, modo autónomo D47): dudas menores y pendientes
1. El desplegable de enfoque funciona en `en_revision`, también durante la edición; pide confirmación si hay `historial_cv` o un borrador distinto de lo guardado. Al confirmar se sale de la edición.
2. Titular, «Sin titular» y competencias sugeridas solo se cambian en modo edición y se guardan con «Guardar cambios». Un titular igual al del enfoque se guarda como `null` (armado automático con tecnologías).
3. Titular **vacío**: se guarda `""` y el servidor lo trata como «sin editar», así que vuelve el titular del enfoque. Para quitarlo, la casilla «Sin titular». Mejorable si molesta al probarlo.
4. La sección «Competencias» de la vista previa es solo texto (sin «Quitar») y no se actualiza en vivo al marcar casillas: cambia al guardar.
5. Avisos del perfil en Resultados en un bloque plegable cerrado.
6. Pendiente del usuario: comprobar en una oferta real que enfoque, titular y competencias salen en el .docx exportado («Hecho cuando» de T40).

## T38 (D44, modo autónomo D47): dudas menores
1. El aviso de paso lleva el identificador de la oferta (`progreso(identificador, paso, total, texto)`), no solo `(paso, texto)` como dice el diseño: la exportación corre fuera del trabajador.
2. El porcentaje guardado es el máximo alcanzado, así que una repetición de redacción no lo baja; «redacción N de 3» desde la segunda.
3. La carta alternativa usa los pasos 1 y 2 («Redactando la carta alternativa»), sin paso extra.
4. Orden real de la exportación: primero el CV (.docx y PDF) y después las cartas; el total sigue siendo 4 o 6.
5. Al vaciarse la cola la tanda se reinicia y la barra desaparece (no se ve el 100 % final).
6. «Puede tardar unos minutos» sale en los pasos 1 a 4 (los que usan el modelo).
7. Pendiente del usuario: ver la barra en una generación real (Hito F).

## T33 (2026-12-15): evaluación del conjunto de desarrollo con el perfil real
1. Corrida con `qwen3.5:9b` y comparación con LLM sobre las 19 ofertas del conjunto de desarrollo: 10 verdes, 4 ámbar, 5 rojas, ninguna sin evaluar (la oferta larga de la corrida anterior ya se evalúa).
2. Frente a la corrida anterior con el mismo modelo, 12 de las 19 ofertas cambian de color o de puntuación (cuatro cambian de color). Los totales casi no se mueven, pero oferta a oferta el LLM no es estable. Pendiente de decidir si se usa `--acuerdo N/M` también aquí o se da la puntuación como orientativa.
3. Aún no medido contra las anotaciones; la pasada única sobre el conjunto de prueba y las cartas (RF-78) quedan para después de T41.

## T33 (2026-12-15): pasada única sobre el conjunto de prueba y cartas
1. Evaluación de 20 ofertas (`qwen3.5:9b`, comparación con LLM): 13 verdes, 3 ámbar, 3 rojas y 1 gris (una oferta no se pudo evaluar).
2. `generar` sobre las 16 verdes y ámbar: las 16 quedan en `en_revision`, sin fallos. Tiempos de 50 a 82 s por oferta (carta ~50 s, resumen del CV ~22 s); la oferta en inglés fue la más rápida (38 s). Total ~18 min.
3. El guardián emitió 13 avisos: 7 citas descartadas por no aparecer en la oferta (en 3 ofertas), 3 «empresa no aparece en el texto» (ofertas sin nombre de empresa) y 3 huecos marcados por el LLM que el código desmiente. El guardián atrapa invenciones del modelo.
4. Pendiente del usuario (RF-78): revisar 5 cartas (una con 4 citas descartadas, una en inglés, una con hueco desmentido, una sin empresa con 2 huecos desmentidos y una ámbar sin avisos como control) y decir si suenan a él, si hay algo inventado o que sobre.
5. Pendiente: informe del Hito H (RF-77) y medir el acierto del conjunto de desarrollo contra sus anotaciones.

## T33 / Hito H (2026-12-15): resultados de la pasada de prueba (juicio de Claude, RF-75)
Informe completo en el repo privado de datos. Resumen, sin datos personales:

| Métrica (RF-77) | Objetivo | Valor | Resultado |
|---|---|---|---|
| Afirmaciones sin respaldo que llegan sin aviso | 0 | 19 | no cumplido |
| Cartas `fallida` | ≤ 10 % | 87,5 % (14 de 16) | no cumplido |
| Cartas `lista` | ≥ 70 % | 0 % | no cumplido |
| Calidad media de la carta | ≥ 4 | 2,96 | no cumplido |
| Bloqueos injustos por carta | ≤ 1 | 3,44 (55 en total) | no cumplido |

Calidad por criterio: idioma 3,81, tono 3,06, claridad 2,88, relevancia 2,62, personalización 2,44; CV 3,69.

Extracción sobre el conjunto de desarrollo (19 ofertas, V4): precisión 92,4 %, cobertura 89,0 %, F1 90,7 %, tipo 99,3 %, categoría 96,6 %, puesto 78,9 %, 0 citas rechazadas, 0 ofertas no evaluadas, 8,6 s de media por oferta.

Causas principales (a verificar antes de tocar código):
1. **Falsos positivos del guardián por alias demasiado amplios**: términos genéricos (plataforma, IA, datos, SQL, palabras comunes que coinciden con el nombre de una tecnología) disparan tecnologías que el texto no afirma. Es la causa de casi todos los bloqueos injustos y de que muchas cartas queden `fallida` al quitarse frases correctas.
2. **Cifras de la oferta bloqueadas** por G5 (años, porcentajes, fechas que pertenecen a la oferta, no al candidato).
3. **Afirmaciones sin respaldo que llegan sin aviso (19)**, incluidas experiencia o formación que no están en el perfil, un título de nivel inferior al real y resúmenes de CV que toman un puesto de trabajo como si fuese una formación. Según RF-77 esto obliga a corregir el guardián (no solo el prompt) y a añadir casos de prueba ficticios.
4. **Una carta sin generar** (tres respuestas con JSON inválido).
5. **Nombre de empresa «Desconocida»** usado como si fuese real en tres cartas, y CV de enfoque «general» poco adecuado en dos ofertas.

Criterios del juicio: no se contó como bloqueo injusto una frase veraz bloqueada solo por faltarle identificadores; sí las bloqueadas por alias o por cifras de la oferta. Las frases con aviso del guardián no se contaron como sin respaldo.

Pendiente: revisión de 5 cartas por el usuario (RF-78, acuerdo N/M con `--acuerdo`), y decidir con él cómo atacar las causas 1 a 3 (nueva tarea de la fase 2: ajuste del guardián y de los alias).

## T33 (2026-12-17): revisión del usuario de 5 cartas (RF-78)
1. Título de nivel inferior al real: confirmado por el usuario; al regenerar la carta desapareció.
2. «Más de un año de experiencia» en un área apoyada solo en un proyecto propio: el usuario duda si vale; recomendación de Claude: no vale (un proyecto no acredita esos años). Cubierto por RF-91.
3. Carta `fallida` por quedar en 53 palabras tras quitar frases (con RF-93 seguiría fallida).
4. Carta en inglés correcta en general, pero con **identificadores internos del perfil escritos en el texto** entre paréntesis (fallo nuevo, RF-96).
5. Carta `fallida` por quedar en 96 palabras tras quitar un bloque (con RF-93 seguiría fallida, por debajo de 100: revisar el umbral al medir).
6. Petición del usuario, aún sin especificar: en el CV, 3 o 4 proyectos elegidos según las tecnologías de la oferta y el PDF en una sola hoja.

