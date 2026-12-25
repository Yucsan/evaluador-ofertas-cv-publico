# Requisitos — Fase 1

> **Estado:** aprobado el 2026-12-13. Los cuatro bloques de la fase 1 están cerrados: entrada y separación, extracción, perfil y comparación, y semáforo y salida.

Pipeline de la fase 1: **separar ofertas → extraer requisitos → comparar con el perfil → semáforo**.

Convenciones:
- `RF-xx`: requisito funcional. `CP-xx`: caso de prueba.
- **Error**: la oferta se descarta. **Aviso**: la oferta se procesa, pero se informa del problema.
- Todos los ejemplos son ficticios.

---

## Bloque 1. Entrada y separación de ofertas

La separación se hace con código, sin IA (D4).

### RF-01. Archivo de entrada
- Es un único `.txt` en UTF-8. Se acepta que lleve BOM.
- Se acepta cualquier salto de línea (`\n` o `\r\n`).
- Si el archivo no existe, no se puede leer o no es UTF-8 válido, el programa termina con un mensaje claro y un código de salida distinto de 0.

### RF-02. Cabecera de oferta
- Cada oferta empieza con una línea de cabecera: `=== EMPRESA: <nombre> ===`.
- La cabecera admite mayúsculas o minúsculas en `EMPRESA` y espacios de más alrededor de los `===`, de los `:` y del nombre.
- El nombre de la empresa se guarda sin los espacios de los extremos.
- Una cabecera con el nombre vacío (`=== EMPRESA: ===`) es un **error**: esa oferta se descarta.

- **Desde D49 (2026-12-17):** un archivo sin ninguna cabecera ya no da cero ofertas; se separa con líneas de guiones (RF-97 de `requisitos_fase2.md`). CP-10 queda actualizado.

### RF-03. Línea URL (opcional)
- Si la primera línea no vacía después de la cabecera empieza por `URL:`, su valor es la URL de la oferta y no forma parte del texto. La etiqueta se reconoce sin distinguir mayúsculas: `URL:`, `url:` o `Url:` (decidido el 2026-12-13, D19).
- Si `URL:` aparece en otra posición, se trata como texto normal.
- La URL tiene que empezar por `http://` o `https://`. Si no, se genera un **aviso** y la oferta se queda sin URL.

### RF-04. Texto de la oferta
- El texto de la oferta va desde después de la cabecera (y de la línea URL, si la hay) hasta la siguiente cabecera o el final del archivo.
- Se quitan las líneas vacías del principio y del final. El resto del texto se conserva tal cual. Esto es necesario para el guardrail D3: cada requisito tiene que aparecer literalmente en el texto.

### RF-05. Texto antes de la primera cabecera
- Si hay texto no vacío antes de la primera cabecera, se ignora y se genera un **aviso** que indica cuántas líneas se han ignorado.

### RF-06. Validaciones por oferta
| Situación | Tipo | Regla |
|---|---|---|
| Oferta vacía (sin texto después de la cabecera) | Error | Se descarta |
| Oferta posiblemente cortada | Aviso | Texto de menos de **300 caracteres**. Es un mínimo: no hay límite máximo de longitud |
| La empresa no aparece en el texto | Aviso | La búsqueda ignora mayúsculas y tildes |
| URL duplicada (tras normalizarla, RF-09) | Error | Se conserva la primera oferta y se descartan las siguientes |
| Misma empresa y texto idéntico, aunque no tengan URL | Aviso | Se conservan las dos; la segunda lleva un aviso que indica el número de la primera |

Para comparar empresas y textos se ignoran las mayúsculas, las tildes y las diferencias de espacios: los de los extremos y también los espacios, tabuladores y saltos de línea de en medio, que cuentan como un solo espacio (`normalizar`, diseño §4.1). Así se detecta la misma oferta pegada dos veces aunque cambien los saltos de línea (aclarado el 2026-12-13, D19).

### RF-07. Resumen final
Al terminar, el programa muestra:
- el número de ofertas válidas y el de descartadas,
- una línea por oferta, con su número de orden, la empresa, si tiene URL y sus avisos,
- los avisos generales del archivo, como los de RF-05.

Si no queda ninguna oferta válida, el programa termina con un código de salida distinto de 0.

### RF-08. Salida de la separación
Cada oferta válida pasa a la siguiente etapa como un objeto validado con Pydantic (D3), con estos campos: `numero` (orden en el archivo, empezando en 1), `empresa`, `url` (opcional, tal como se escribió), `texto` y `avisos`.

El archivo de entrada no lleva línea `PUESTO:`. El puesto se obtiene en la extracción (bloque 2).

### RF-09. Normalización de URL para detectar duplicados
La URL normalizada solo se usa para comparar; la oferta conserva la URL original. Para normalizarla:
- el esquema y el dominio se pasan a minúsculas,
- se quita el fragmento (`#...`),
- se quitan los parámetros de seguimiento: `refId`, `trackingId`, `trk`, `eBP`, `currentJobId` y cualquier `utm_*`,
- se conservan los demás parámetros, porque en algunos portales identifican la oferta (por ejemplo, `gh_jid` en Greenhouse),
- se quita la `/` final de la ruta.

---

### Casos de prueba del bloque 1

| ID | Entrada (resumen) | Resultado esperado |
|---|---|---|
| CP-01 | 2 ofertas correctas, con URL | 2 válidas, sin avisos |
| CP-02 | 1 oferta sin línea `URL:` | 1 válida, `url` vacía, sin avisos |
| CP-03 | Cabecera `===  empresa:  Acme  ===` | Se reconoce; la empresa es `Acme` |
| CP-04 | Cabecera seguida de otra cabecera, sin texto | La primera oferta se descarta (vacía) |
| CP-05 | Oferta con 299 caracteres; otra con 300 | La 1.ª es válida con aviso de "posiblemente cortada"; la 2.ª no tiene aviso |
| CP-06 | Empresa `Acmé`; el texto dice `ACME` | No hay aviso (se ignoran mayúsculas y tildes) |
| CP-07 | Empresa `Acme`; el texto no la menciona | Válida, con aviso de "empresa no encontrada" |
| CP-08 | Dos ofertas con la misma URL | La 1.ª es válida; la 2.ª se descarta por duplicada |
| CP-09 | Texto antes de la primera cabecera | Aviso general; las ofertas se separan bien |
| CP-10 | Archivo sin ninguna cabecera | 0 ofertas; código de salida distinto de 0 |
| CP-11 | Archivo con BOM y saltos `\r\n` | Mismo resultado que sin BOM y con `\n` |
| CP-12 | `URL: www.acme.com` (sin `http`) | Válida, sin URL, con aviso de URL no válida |
| CP-13 | `URL:` en mitad del texto | Se trata como texto normal |
| CP-14 | Cabecera `=== EMPRESA: ===` | Error; la oferta se descarta |
| CP-15 | Archivo vacío o inexistente | Mensaje claro; código de salida distinto de 0 |
| CP-16 | Misma oferta de LinkedIn con `/jobs/view/123/?refId=abc` y `/jobs/view/123?trackingId=xyz` | Duplicada: la 2.ª se descarta |
| CP-17 | Greenhouse con `?gh_jid=111` y `?gh_jid=222` | No son duplicadas: las 2 son válidas |
| CP-18 | Dos ofertas sin URL, con la misma empresa y el mismo texto | Las 2 son válidas; la 2.ª lleva aviso de "posible duplicada de la oferta 1" |
| CP-19 | Oferta de 6.000 caracteres | Válida, sin avisos (no hay límite máximo) |
| CP-68 | Primera línea `url: https://...` (en minúsculas) | Se reconoce como URL de la oferta y no forma parte del texto |
| CP-69 | Dos ofertas sin URL, misma empresa; el mismo texto, pero la 2.ª con dobles espacios y saltos de línea distintos | Las 2 son válidas; la 2.ª lleva aviso de "posible duplicada de la oferta 1" |

Los archivos de estos casos irán en `backend/tests/` cuando se escriba el código.

---

### Decisiones del bloque 1 (2026-12-13)
1. Umbral de oferta cortada: 300 caracteres como mínimo, sin máximo.
2. URL duplicada: se descarta la segunda oferta, comparando las URL normalizadas (RF-09).
3. Misma empresa y texto idéntico sin URL: aviso, sin descartar.
4. No hay campo `PUESTO:`; el puesto se extrae en el bloque 2.

Lo que quedaba pendiente para el bloque 2 (ofertas que superen el tamaño de texto del modelo) se resolvió en RF-14.

---

## Bloque 2. Extracción de requisitos

> **Estado:** aprobado el 2026-12-13.

Cada oferta válida del bloque 1 se envía a un LLM local mediante Ollama, que devuelve sus requisitos en un formato estructurado. El código valida esa respuesta antes de usarla (D3).

### RF-10. Llamada al modelo
- Una llamada por oferta. El modelo y la URL de Ollama se pueden configurar (parámetros `--modelo` y `--ollama-url`, o variables de entorno). El modelo por defecto se decide en el diseño.
- Se usa salida estructurada: a Ollama se le pasa el JSON Schema del modelo Pydantic para que la respuesta tenga esa forma.
- `temperature = 0`, para que la misma oferta dé el mismo resultado.
- Antes de procesar nada, se comprueba que Ollama responde y que el modelo está descargado. Si no, el programa termina con un mensaje claro (por ejemplo, "ejecuta `ollama pull <modelo>`") y un código de salida distinto de 0.

### RF-11. Qué se extrae
Por cada oferta:
- `puesto`: el nombre del puesto, copiado del texto. Si no aparece, va vacío.
- `requisitos`: una lista. Cada requisito tiene:
  - `cita`: el fragmento del texto de la oferta que expresa el requisito, copiado literalmente (por ejemplo, "3+ años de experiencia con Python"),
  - `tipo`: `obligatorio` o `deseable`. Si la oferta no lo distingue, es `obligatorio`,
  - `categoria`: `tecnologia`, `experiencia`, `formacion`, `idioma`, `certificacion` u `otro`.

Las citas se conservan en el idioma de la oferta (español o inglés). La traducción o el emparejamiento con el perfil se hace en el bloque 3.

### RF-12. Guardrails sobre la respuesta
1. **Formato**: la respuesta tiene que ser JSON válido y cumplir el modelo Pydantic: sin campos extra, valores de `tipo` y `categoria` dentro de la lista permitida, y `cita` de entre 2 y 300 caracteres.
2. **Cita literal**: cada `cita`, y el `puesto` si no va vacío, tiene que aparecer en el texto de la oferta. Para comprobarlo se ignoran mayúsculas, tildes y diferencias de espacios (ver duda 1).
3. **Límite**: como máximo 40 requisitos por oferta.
4. **Duplicados**: si dos requisitos tienen la misma cita (normalizada), se queda uno: el primero, salvo que otro sea obligatorio y el primero deseable (D23).

### RF-13. Reintentos y fallos
- Si la respuesta no es JSON válido o no cumple el formato (guardrail 1), se reintenta. Como máximo hay **2 intentos** por oferta.
- Si una cita no aparece en el texto (guardrail 2), ese requisito se descarta y se genera un **aviso** con la cita rechazada. El resto de requisitos de la oferta se conservan (ver duda 2).
- Si tras los intentos no hay una respuesta válida, o si Ollama falla durante la llamada (error o tiempo agotado), la oferta queda como **no evaluada**, con el motivo. Las demás ofertas se siguen procesando.
- Si una oferta se queda sin ningún requisito, se genera un **aviso** de "sin requisitos detectados".

### RF-14. Ofertas demasiado largas
- Se define un tamaño máximo de texto por oferta, que se puede configurar y que depende del contexto del modelo (`num_ctx`). El valor por defecto se fija en el diseño.
- Una oferta que lo supere queda como **no evaluada**, con el aviso "oferta demasiado larga para el modelo". Nunca se recorta en silencio, porque se perderían requisitos (ver duda 3).

### RF-15. Salida de la extracción
Por cada oferta pasa al bloque 3 un objeto validado con Pydantic, con: los datos del bloque 1, `estado` (`extraida` o `no_evaluada`), `motivo` (si no se evaluó), `puesto`, `requisitos`, `avisos`, el modelo usado y el número de intentos.

### RF-16. Pruebas sin Ollama
Los tests automáticos no llaman a Ollama: usan un LLM falso que devuelve respuestas preparadas. Así se pueden pasar en GitHub Actions, sin GPU (idea reutilizada de V1 y V2).

---

### Casos de prueba del bloque 2

Todos usan el LLM falso, salvo que se indique lo contrario.

| ID | Situación | Resultado esperado |
|---|---|---|
| CP-20 | Respuesta válida con 3 requisitos cuyas citas están en el texto | `extraida`, 3 requisitos, sin avisos |
| CP-21 | Cita con mayúsculas, tildes o espacios distintos a los del texto | Se acepta |
| CP-22 | Una de 3 citas no aparece en el texto | `extraida`, 2 requisitos, aviso con la cita rechazada |
| CP-23 | 1.er intento con JSON roto; 2.º válido | `extraida`, 2 intentos |
| CP-24 | 2 intentos con JSON roto | `no_evaluada`, motivo "respuesta no válida" |
| CP-25 | Respuesta con `categoria` no permitida | Cuenta como respuesta no válida y se reintenta |
| CP-26 | Respuesta con campos extra | Cuenta como respuesta no válida y se reintenta |
| CP-27 | Respuesta con 41 requisitos | Cuenta como respuesta no válida y se reintenta |
| CP-28 | Dos requisitos con la misma cita | Se queda uno |
| CP-29 | Respuesta válida sin requisitos | `extraida`, aviso de "sin requisitos detectados" |
| CP-30 | `puesto` que no aparece en el texto | El puesto queda vacío, con aviso; los requisitos se conservan |
| CP-31 | Oferta que supera el tamaño máximo | `no_evaluada`, sin llamar al LLM |
| CP-32 | El LLM lanza un error de tiempo agotado en la 2.ª de 3 ofertas | La 2.ª queda `no_evaluada`; la 1.ª y la 3.ª se procesan |
| CP-33 | Ollama no responde al arrancar | Mensaje claro; código de salida distinto de 0; no se procesa nada |
| CP-34 | Oferta en inglés | Las citas se conservan en inglés |

---

### RF-17. Evaluación de la extracción
- Hay un **conjunto de evaluación con ofertas reales** (de LinkedIn y de los portales que se van a usar), no inventadas, con los requisitos de cada una anotados a mano por el usuario. Es la referencia de verdad.
- Ese conjunto vive en el **repo privado de datos** (D6), nunca en este repositorio.
- Un script compara la extracción con las anotaciones y calcula, por lo menos:
  - **precisión**: de los requisitos extraídos, cuántos son correctos,
  - **cobertura**: de los requisitos anotados, cuántos se han extraído,
  - el porcentaje de citas rechazadas por el guardrail y de ofertas no evaluadas.
- En el escaparate (D7) solo se publican los números agregados, nunca los textos de las ofertas.
- Para los tests y la demo, este repositorio solo lleva ofertas ficticias.

### Decisiones del bloque 2 (2026-12-13)
1. La cita literal se compara ignorando mayúsculas, tildes y espacios.
2. Si una cita no aparece en el texto, se descarta solo ese requisito, con aviso.
3. Las ofertas demasiado largas se marcan como no evaluadas. Se dividirán en trozos solo si el problema aparece en la práctica.
4. No se extraen campos aparte para modalidad, ubicación ni años de experiencia.
5. La evaluación usa ofertas reales anotadas por el usuario, guardadas en el repo privado (RF-17).
## Bloque 3. Perfil y comparación

> **Estado:** aprobado el 2026-12-13.

El perfil es la **fuente de verdad** sobre el usuario (D6). La comparación decide, para cada requisito extraído en el bloque 2, si el perfil lo cubre. Regla de oro (D3): **nunca se afirma que el usuario cumple algo que no esté respaldado por un elemento del perfil**.

### RF-18. Archivo de perfil
- Es un YAML en UTF-8 que se pasa con `--perfil <ruta>` (D6). No hay perfil por defecto: sin `--perfil`, el programa termina con un mensaje claro.
- El perfil real vive en el repo privado. Este repositorio solo lleva `data/ejemplos/perfil_ejemplo.yaml`, que es ficticio.
- Se valida con Pydantic al cargarlo. Si algo no es válido, el programa termina indicando el campo y el motivo, sin procesar ofertas.

### RF-19. Estructura del perfil
Cada elemento del perfil tiene:
- `id`: un identificador único en todo el perfil (por ejemplo, `python`, `fp-dam`, `ingles`),
- `nombre`: cómo se llama (por ejemplo, "Python"),
- `alias` (opcional): otras formas de nombrarlo (por ejemplo, `python3`, `Py`),
- `evidencia`: **obligatoria y no vacía**. Indica de dónde sale el dato: un título, un proyecto, un puesto, un certificado o un enlace. Un elemento sin evidencia hace que el perfil no sea válido.

Los elementos se agrupan en secciones, que coinciden con las categorías del bloque 2:

| Sección | Campos propios, además de los comunes |
|---|---|
| `tecnologias` | `nivel` (`basico`, `intermedio` o `avanzado`), `anios` (opcional) |
| `experiencia` | `puesto`, `empresa`, `desde`, `hasta` (vacío si es el actual), `tareas` (lista) |
| `formacion` | `titulo`, `centro`, `anio` |
| `idiomas` | `nivel` (escala MCER: A1 a C2, o `nativo`) |
| `certificaciones` | `emisor`, `anio` |
| `competencias` | Nada más: habilidades blandas, carné de conducir, vehículo propio, etc. |

Los proyectos personales no son una sección aparte: se citan como `evidencia` de las tecnologías o competencias que demuestran. El perfil solo recoge lo que el usuario tiene; no se apunta lo que le falta.

Todo lo que está en el perfil se considera verificado, porque lleva su evidencia. Lo que no está en el perfil no se puede usar para afirmar que se cumple un requisito.

### RF-20. Estados de cada requisito
Cada requisito de una oferta acaba en uno de estos estados:
- `cumple`: hay al menos un elemento del perfil que lo cubre por completo,
- `parcial`: hay elementos relacionados, pero no lo cubren del todo. Por ejemplo, la oferta pide 3 años y el perfil tiene 1, o pide inglés B2 y el perfil tiene B1,
- `hueco`: ningún elemento del perfil lo respalda.

Los estados `cumple` y `parcial` llevan la lista de `id` del perfil que los respaldan y una justificación breve. Un `hueco` no lleva `id`.

### RF-21. Cómo se decide
Se hace en dos pasos:
1. **Coincidencia por código.** Para cada requisito, se buscan los elementos del perfil cuyo `nombre` o alguno de sus `alias` aparece en la cita, ignorando mayúsculas, tildes y espacios. Estos son los **candidatos**.
2. **Decisión del LLM.** Se hace una llamada por oferta. El LLM recibe las citas, los candidatos de cada una y el perfil completo, y devuelve el estado de cada requisito con los `id` que lo respaldan. Así puede relacionar cosas que el código no ve, como "Machine Learning" con "scikit-learn", y valorar años y niveles.

Se usa la misma configuración que en el bloque 2: salida estructurada, `temperature = 0`, como máximo 2 intentos y respuesta validada con Pydantic.

**Orden de construcción.** El paso 1 se construye primero y funciona solo, como **modo solo código** (opción `--comparacion codigo`, que es la opción por defecto; `--comparacion llm` activa el paso 2. Antes se llamaba `--sin-llm`; se cambió en el diseño porque la extracción usa siempre el LLM):
- un requisito con candidato es `cumple`,
- un requisito sin candidato es `hueco`,
- `parcial` sale por dos reglas fijas:
  - **idiomas**: el nivel del perfil es inferior al que pide la cita (por ejemplo, la cita pide B2 y el perfil tiene B1),
  - **años**: la cita pide N años y el campo `anios` del perfil es menor que N.

Después se añade el paso 2 y se comparan los dos modos con las métricas. Si el modo solo código se queda corto, se puede mejorar con alias antes de recurrir al LLM.

### RF-22. Guardrails sobre la comparación
1. **Formato**: la respuesta tiene un resultado por cada requisito de la oferta, ni más ni menos, y los estados son los permitidos. Si no, la respuesta no es válida y se reintenta.
2. **Respaldo real**: cada `id` citado tiene que existir en el perfil. Un `cumple` o un `parcial` sin ningún `id` válido **se convierte en `hueco`**, con un aviso. Así se garantiza D3 por código, aunque el LLM se equivoque.
3. **Coherencia con los candidatos**: si el código encontró un candidato y el LLM devuelve `hueco`, se mantiene `hueco` pero se genera un **aviso** para revisarlo. Nunca se sube un estado por código; solo se baja (ver duda 2).

### RF-23. Fallos
- Las ofertas `no_evaluada` del bloque 2 no se comparan.
- Las ofertas sin requisitos no se comparan; se marcan con el aviso "sin requisitos que comparar".
- Si el LLM no da una respuesta válida tras los intentos, o si Ollama falla, la oferta queda como **no evaluada**, con el motivo. Las demás siguen.

### RF-24. Salida de la comparación
Por cada oferta pasa al bloque 4 un objeto validado con Pydantic, con: los datos de los bloques 1 y 2 y, por cada requisito, su `estado`, los `id` del perfil que lo respaldan, la `justificacion` y sus `avisos`.

---

### Casos de prueba del bloque 3

Todos usan el LLM falso y un perfil ficticio.

| ID | Situación | Resultado esperado |
|---|---|---|
| CP-35 | Perfil válido | Se carga sin errores |
| CP-36 | Perfil con un elemento sin `evidencia` | Perfil no válido; mensaje con el campo; código de salida distinto de 0 |
| CP-37 | Dos elementos con el mismo `id` | Perfil no válido |
| CP-38 | Idioma con nivel `B3` | Perfil no válido |
| CP-39 | Sin `--perfil` | Mensaje claro; código de salida distinto de 0 |
| CP-40 | Cita "Experiencia con Python"; el perfil tiene `python` | El código lo marca como candidato |
| CP-41 | Cita "Py"; `python` tiene el alias `Py` | El código lo marca como candidato |
| CP-42 | El LLM devuelve `cumple` con un `id` que existe | `cumple`, con ese `id` |
| CP-43 | El LLM devuelve `cumple` con un `id` que no existe | Se convierte en `hueco`, con aviso |
| CP-44 | El LLM devuelve `parcial` sin ningún `id` | Se convierte en `hueco`, con aviso |
| CP-45 | El LLM devuelve `hueco` para un requisito con candidato | `hueco`, con aviso de revisión |
| CP-46 | El LLM devuelve 2 resultados para 3 requisitos | Respuesta no válida; se reintenta |
| CP-47 | Oferta `no_evaluada` en el bloque 2 | No se compara; no se llama al LLM |
| CP-48 | Oferta sin requisitos | No se compara; aviso "sin requisitos que comparar" |
| CP-49 | 2 intentos con respuesta no válida | La oferta queda `no_evaluada` |

---

### Decisiones del bloque 3 (2026-12-13)
1. Tres estados: `cumple`, `parcial` y `hueco`.
2. Sistema mixto (RF-21), construido por partes: primero el modo solo código; después el LLM, comparando los dos con métricas. El usuario dudaba y delegó la elección.
3. Secciones del perfil según RF-19. La sección de habilidades blandas se llama `competencias`; el nombre se puede cambiar más adelante. Los proyectos son evidencia, no sección.
4. No se apunta en el perfil lo que el usuario no tiene; sale como `hueco`.
5. Claude prepara el borrador del `perfil.yaml` real a partir de los CV del usuario, cuando las specs estén aprobadas. El usuario lo revisa.
6. La comparación se medirá cuando la extracción funcione.
## Bloque 4. Semáforo y salida

> **Estado:** aprobado el 2026-12-13.

El color de cada oferta lo calcula el **código con reglas fijas**, nunca el LLM. Así, la misma comparación da siempre el mismo color y se puede explicar.

### RF-25. Puntuación de una oferta
- Se calcula sobre los requisitos **obligatorios**: `cumple` vale 1, `parcial` vale 0,5 y `hueco` vale 0.
- **Puntuación** = suma de valores / número de obligatorios × 100, redondeada a entero.
- Si la oferta no tiene requisitos obligatorios, se calcula igual con los deseables.
- La **puntuación de deseables** se calcula aparte, con las mismas reglas. No cambia el color, pero se muestra y sirve para desempatar al ordenar (ver duda 2).

### RF-26. Color
| Color | Regla |
|---|---|
| 🟢 Verde | Puntuación ≥ 80 **y** como máximo 1 `hueco` obligatorio **y** ningún eliminatorio |
| 🟡 Ámbar | Puntuación ≥ 50, no es verde y ningún eliminatorio |
| 🔴 Rojo | Puntuación < 50 **o** al menos un eliminatorio |
| ⚪ Gris | Oferta no evaluada o sin requisitos: no hay datos para dar un color |

**Eliminatorio**: un requisito **obligatorio** de categoría `idioma` o `formacion` en estado `hueco`. Pone la oferta en rojo sea cual sea la puntuación, y el informe lo señala como motivo del rojo. Un `parcial` no es eliminatorio. Por ejemplo, si la oferta pide inglés B2 y el perfil tiene B1, no cuenta como eliminatorio.

Los umbrales (80 y 50), el valor de `parcial` (0,5) y las categorías eliminatorias son configurables. Los de la tabla son los valores por defecto.

### RF-27. Huecos detectados
Cada oferta evaluada lista sus **huecos**: primero los obligatorios y después los deseables. Cada hueco muestra la **cita literal** de la oferta. Los `parcial` también se listan, con su justificación, por ejemplo "pide 3 años; el perfil tiene 1".

### RF-28. Salida por terminal
Al terminar se muestra:
1. el resumen de la separación (RF-07),
2. una tabla con una fila por oferta, ordenada por color (verde, ámbar, rojo y gris) y, dentro de cada color, por puntuación de mayor a menor, y después por puntuación de deseables. Las columnas son: n.º, empresa, puesto, color, puntuación, número de huecos obligatorios y avisos,
3. el número de ofertas de cada color.

### RF-29. Archivos de resultados
- En cada ejecución se guardan dos archivos en la carpeta `--salida`:
  - un **JSON** con todo el detalle (bloques 1 a 4), validado con Pydantic. Lo usará la web más adelante,
  - un **informe Markdown** legible, con una sección por oferta: color, puntuación, requisitos que cumple con su evidencia, parciales y huecos.
- Los nombres llevan la fecha y la hora de la ejecución, para no sobrescribir resultados anteriores.
- Cada archivo guarda también: la fecha, el modelo usado o `sin-llm`, los umbrales aplicados y el nombre del archivo de perfil (sin la ruta completa).
- `--salida` es obligatorio. Los resultados reales se guardan en el repo privado, por ejemplo en `<repo-privado-datos>\resultados\`. Como red de seguridad, `resultados/` está en el `.gitignore` de este repositorio.
- No hay salida HTML en la fase 1: la web leerá el JSON.

### RF-30. Veracidad en la salida (D3)
- El informe solo dice que el usuario cumple un requisito si su estado es `cumple` o `parcial`, y siempre muestra el `id` y la evidencia del perfil que lo respalda.
- No se generan textos nuevos sobre el usuario. La redacción de cartas es de la fase 2.

### RF-31. Código de salida
- `0` si al menos una oferta tiene color verde, ámbar o rojo.
- Distinto de `0` si no se pudo evaluar ninguna oferta, además de los casos de error de los bloques anteriores.

---

### Casos de prueba del bloque 4

Todos usan comparaciones preparadas a mano, sin LLM.

| ID | Situación | Resultado esperado |
|---|---|---|
| CP-50 | 5 obligatorios: 5 `cumple` | Puntuación 100, verde |
| CP-51 | 5 obligatorios: 4 `cumple` y 1 `hueco` | 80, verde (solo 1 hueco) |
| CP-52 | 10 obligatorios: 8 `cumple` y 2 `hueco` | 80, ámbar (2 huecos obligatorios) |
| CP-53 | 4 obligatorios: 2 `cumple` y 2 `parcial` | 75, ámbar |
| CP-54 | 4 obligatorios: 2 `cumple` y 2 `hueco` | 50, ámbar (límite exacto) |
| CP-55 | 4 obligatorios: 1 `cumple`, 1 `parcial` y 2 `hueco` | 38, rojo |
| CP-56 | Sin obligatorios; 2 deseables, 1 `cumple` | Se usan los deseables: 50, ámbar |
| CP-57 | Oferta `no_evaluada` | Gris; no se calcula puntuación |
| CP-58 | Dos ofertas verdes de 90 con distinta puntuación de deseables | Va primero la de más puntuación de deseables |
| CP-59 | Umbrales cambiados por configuración (verde ≥ 70) | El color usa el nuevo umbral |
| CP-60 | Ejecución completa | Se crean el JSON y el Markdown en `--salida`, con fecha y hora en el nombre |
| CP-61 | El JSON generado | Se vuelve a cargar con Pydantic sin errores |
| CP-62 | Todas las ofertas grises | Código de salida distinto de 0 |
| CP-63 | Un requisito `cumple` en el informe | Aparece con su `id` y su evidencia del perfil |
| CP-64 | Puntuación 90, pero un idioma obligatorio en `hueco` | Rojo; el informe indica el eliminatorio como motivo |
| CP-65 | Titulación obligatoria en `parcial` | No es eliminatorio; el color sale de la puntuación |
| CP-66 | Idioma **deseable** en `hueco` | No es eliminatorio |
| CP-67 | Tecnología obligatoria en `hueco` | No es eliminatorio; solo resta puntuación |

---

### Decisiones del bloque 4 (2026-12-13)
1. Umbrales por defecto: verde ≥ 80, ámbar ≥ 50; `parcial` vale 0,5. Se ajustarán con las ofertas reales.
2. Los deseables no cambian el color; solo se muestran y sirven para desempatar.
3. Se incluye la regla de eliminatorios: un `hueco` obligatorio de `idioma` o `formacion` da rojo.
4. Los resultados reales se guardan en el repo privado, con `--salida`.
5. Formatos: terminal, JSON y Markdown. Sin HTML en la fase 1.
