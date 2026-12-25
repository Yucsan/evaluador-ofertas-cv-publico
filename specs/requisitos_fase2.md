# Requisitos — Fase 2

> **Estado:** aprobado el 2026-12-14. Los seis bloques están cerrados (el bloque 1 se amplió a las ofertas ámbar ese mismo día).

Pipeline de la fase 2 (D37): **cargar las ofertas verdes y ámbar → redactar la carta ↔ guardián → armar el CV adaptado → aprobación humana en la web → exportar PDF y .docx**.

Convenciones (las mismas que en la fase 1):
- `RF-xx`: requisito funcional. `CP-xx`: caso de prueba. La numeración sigue la de la fase 1 (RF-32 y CP-70 en adelante).
- **Error**: la oferta no se procesa. **Aviso**: la oferta se procesa, pero se informa del problema.
- Todos los ejemplos son ficticios.

Bloques:
1. Entrada: ofertas verdes y ámbar del resultado de `evaluar`.
2. Carta: redactor, guardián y reintentos.
3. CV adaptado: selección, orden, plantilla, PDF y .docx idénticos.
4. Flujo y aprobación: grafo de LangGraph, pausa y estado guardado.
5. Web local: API con FastAPI y pantallas.
6. Evaluación de la fase 2.

---

## Bloque 1. Entrada: ofertas verdes y ámbar

La fase 2 no vuelve a extraer ni a comparar: parte del JSON que ya generó `evaluar` (RF-29). Así no se repiten llamadas al LLM y la carta se apoya en la misma comparación que vio el usuario.

### RF-32. Archivos de entrada
- Un **JSON de resultados** de `evaluar` (modelo `Ejecucion`) y el **perfil** (`perfil.yaml`).
- Se aceptan JSON de los dos modos de comparación (`codigo` y `llm`). El modo usado se guarda en la salida.
- Si el JSON no existe, no es UTF-8 válido o no valida contra `Ejecucion`, el programa termina con un mensaje claro y un código de salida distinto de 0.
- El perfil se carga con `cargar_perfil` (RF-18); sus errores se tratan igual que en la fase 1.
- Si el nombre del archivo de perfil no coincide con el que guarda el JSON (`Ejecucion.perfil`), **aviso**: la comparación se hizo con otro perfil.

### RF-33. Selección de ofertas
- Se seleccionan **todas las ofertas con color `verde` o `ambar`** (D37). Las rojas y grises no se procesan.
- Se procesan primero las verdes y después las ámbar; dentro de cada color, por puntuación de mayor a menor (el orden de RF-26).
- El color de la oferta viaja con ella hasta la web, para que el usuario sepa si está revisando una verde o una ámbar.
- Opción `--numeros 3,7` para procesar solo algunas de las seleccionadas, por su número de oferta. Un número que no existe o que es rojo o gris es un **error** con mensaje claro, antes de procesar nada.
- Si no hay ninguna oferta verde ni ámbar, se informa y el programa termina con código 0.

### RF-34. Comprobación contra el perfil actual
El perfil puede haber cambiado desde la evaluación. Para cada requisito `cumple` o `parcial`:
- Los `id` que ya no existen en el perfil se quitan, con **aviso** `id_inexistente`.
- Si un `cumple` o `parcial` se queda sin ningún `id`, pasa a `hueco`, con **aviso** `sin_respaldo` (igual que el guardrail de D28).
- El color de la oferta **no se recalcula**: la oferta sigue en la fase 2 aunque estos cambios la hubieran bajado de color. El aviso lo deja a la vista.

### RF-35. Ofertas repetidas
- Si dos ofertas seleccionadas tienen la misma URL normalizada (RF-09), o la misma empresa y el mismo texto, solo se procesa la primera. La segunda se salta, con **aviso** que indica de qué oferta es repetida.

### RF-36. Identificador de oferta
- Cada oferta recibe un **identificador estable**: un hash corto de la URL normalizada o, si no tiene URL, de la empresa y el texto normalizados.
- Sirve para no repetir trabajo: si la oferta ya tiene carta y CV **aprobados** en la carpeta de salida, no se vuelve a generar, salvo con la opción `--rehacer`. Si estaba pendiente de revisión, se retoma donde se quedó (detalle en el bloque 4).
- El número de oferta no sirve como identificador, porque se repite entre archivos de ofertas distintos.

### RF-37. Datos que pasan al resto de la fase 2
Para cada oferta seleccionada:
- identificador, número, empresa, URL, puesto y texto de la oferta,
- requisitos con su tipo, categoría, cita, estado (`cumple`, `parcial`, `hueco`) e `id` del perfil que los respaldan (ya revisados según RF-34),
- color, puntuación y avisos,
- el nombre del JSON de origen y el modo de comparación.

### RF-38. Carpeta de salida
- `--salida` es obligatoria y sigue la regla de D27: fuera de este repositorio, sin aviso; dentro de `<raíz>/resultados/`, con aviso (solo para la demo ficticia); en cualquier otro sitio del repo, **error** antes de contactar con Ollama.
- Cartas y CV son datos reales: van al repo privado (D34).

### RF-39. Resumen inicial
Antes de empezar a redactar se muestra:
- cuántas ofertas hay en el JSON y cuántas son verdes y ámbar,
- cuántas se van a procesar, cuántas se saltan por repetidas y cuántas ya estaban aprobadas,
- los avisos de RF-32 y RF-34.

### Casos de prueba del bloque 1

| CP | Entrada | Resultado esperado |
|---|---|---|
| CP-70 | JSON con 2 verdes, 1 ámbar, 1 roja y 1 gris | Se procesan las 2 verdes y después la ámbar |
| CP-71 | JSON solo con rojas y grises | Mensaje «no hay ofertas verdes ni ámbar»; código 0 |
| CP-72 | Archivo que no es JSON, o JSON que no valida contra `Ejecucion` | Error claro; código distinto de 0 |
| CP-73 | JSON que guarda `perfil_a.yaml` y se pasa `perfil_b.yaml` | Aviso de perfil distinto; se continúa |
| CP-74 | Requisito `cumple` con `ids: [python, java]` y el perfil ya no tiene `java` | Queda `ids: [python]`, aviso `id_inexistente` |
| CP-75 | Requisito `cumple` cuyo único `id` ya no existe | Pasa a `hueco`, aviso `sin_respaldo` |
| CP-76 | Tras CP-75 la puntuación quedaría por debajo de su umbral | La oferta se procesa igual; el aviso se muestra |
| CP-77 | `--numeros 2` y la oferta 2 es verde o ámbar | Solo se procesa la 2 |
| CP-78 | `--numeros 4` y la oferta 4 es roja, gris o no existe | Error antes de procesar nada |
| CP-79 | Dos seleccionadas con la misma URL tras normalizar | Se procesa la primera; aviso en la segunda |
| CP-80 | Dos seleccionadas sin URL, misma empresa y mismo texto | Se procesa la primera; aviso en la segunda |
| CP-81 | La misma oferta en dos JSON distintos (números distintos) | Mismo identificador |
| CP-82 | Oferta ya aprobada en la carpeta de salida | Se salta; con `--rehacer` se genera de nuevo |
| CP-83 | `--salida` dentro del repo, fuera de `resultados/` | Error antes de contactar con Ollama |

### Decisiones del bloque 1 (2026-12-14)
1. **¿Qué JSON usar, `codigo` o `llm`?** Se aceptan los dos. Se recomienda el de modo `llm`, que da más verdes y menos huecos falsos (D31: 10–12 verdes frente a 5).
2. **Verdes y ámbar.** El usuario amplió la selección a las ámbar para no perder opciones. En una ámbar hay más huecos: la carta nunca los presenta como cumplidos (bloque 2). Las rojas quedan fuera.
3. **Perfil cambiado:** se revisan los `id` (RF-34) pero no se recalcula el color, para no repetir la fase 1. Si el perfil cambia mucho, lo correcto es volver a ejecutar `evaluar`.

---

## Bloque 2. Carta de presentación

Un **redactor** (LLM) escribe la carta y un **guardián** (sobre todo código) la comprueba. Si el guardián encuentra errores, la carta vuelve al redactor con la lista concreta (D37).

### RF-40. Datos de contacto en el perfil
- `perfil.yaml` admite una sección opcional `contacto`: `nombre` (obligatorio si la sección existe), `email`, `telefono`, `ciudad`, `linkedin`, `github` y `web`.
- No es un dato «verificado» que haya que respaldar: es la cabecera de la carta y del CV (bloque 3).
- Si falta `contacto`, la carta se genera sin firma ni cabecera, con **aviso** `sin_contacto`.
- `data/ejemplos/perfil_ejemplo.yaml` lleva un contacto ficticio.

### RF-41. Idioma de la carta
- La carta se escribe en el **idioma de la oferta**: español o inglés.
- El idioma se detecta **con código**, sin librerías nuevas: se cuentan palabras frecuentes de cada idioma y señales del texto original (ñ, tildes, «¿» y «¡», terminaciones como -ción o -ing). Con textos cortos (menos de 40 palabras) bastan pocas apariciones (T35, D42).
- Una oferta en otro idioma (texto largo, con ni español ni inglés) se trata como inglés, con **aviso** `idioma_no_soportado`.
- **Si no se puede detectar** (texto demasiado corto o sin señales, o mezcla sin mayoría clara), la carta se escribe en **los dos idiomas**: una carta en español (la principal) y una **carta alternativa** en inglés, cada una con su guardián y su revisión, con el **aviso** `idioma_indeterminado`. El usuario aprueba las dos, o descarta la que no quiera (RF-59). El CV sale una sola vez, en el idioma de la carta principal (español).
- En español se trata a la empresa de usted.

### RF-42. Contenido y estructura
- Partes: saludo, de 3 a 4 párrafos y despedida, más la firma con el nombre de `contacto`.
- Longitud: entre **150 y 350 palabras**, sin contar saludo, despedida ni firma.
- Menciona el **puesto** y la **empresa** de la oferta al menos una vez.
- Destaca primero los requisitos **obligatorios** en `cumple`, después los `parcial` y por último los deseables en `cumple`.
- Un `parcial` se presenta con lo que el perfil sí respalda, sin exagerarlo (por ejemplo, «he trabajado con Docker en mis proyectos», no «domino Docker»).
- **Los `hueco` no se mencionan nunca.** Tampoco como «estoy aprendiendo»: solo si el perfil tiene un dato que lo respalde, y entonces ya no sería un hueco.
- Lo que se diga de la empresa solo puede salir del texto de la oferta.
- Tono profesional y cercano, sin frases hechas vacías («soy una persona proactiva y apasionada»), salvo que se apoyen en una competencia del perfil con evidencia.

### RF-43. Formato de la respuesta del redactor
- El redactor devuelve JSON con salida estructurada, validado con Pydantic: `saludo`, `parrafos` (lista de párrafos, cada uno una lista de **frases**) y `despedida`.
- Cada frase lleva `texto` e `ids`: los `id` del perfil que la respaldan.
- Una frase sin `ids` solo puede hablar de la empresa, del puesto o del interés del candidato, **sin afirmar nada sobre su experiencia, formación, conocimientos ni logros**.
- La firma la añade el código, no el LLM.
- Configuración del LLM como en la fase 1 (D22): `temperature` baja, tiempo máximo por llamada de 300 s. Modelo por defecto `qwen3.5:9b`, configurable.

### RF-44. Comprobaciones del guardián
**Bloqueantes** (si alguna falla, la carta vuelve al redactor):

| Código | Comprobación | Cómo |
|---|---|---|
| G1 `formato` | La respuesta valida contra el modelo Pydantic | Código |
| G2 `id_inexistente` | Todos los `id` de una frase existen en el perfil | Código |
| G3 `afirma_hueco` | Ninguna frase nombra un requisito en estado `hueco` | Código: se buscan en la frase las palabras clave de la cita del hueco que no estén en el perfil |
| G4 `sin_respaldo` | Toda tecnología, empresa, título o certificación nombrado en la frase pertenece a uno de sus `ids` | Código: nombres y alias del perfil, más un **vocabulario de tecnologías** del repositorio (`data/vocabulario_tecnologias.txt`) para detectar las que no están en el perfil |
| G5 `numero` | Todo número de la frase (años, fechas, cifras) coincide con los datos de sus `ids`: `anios`, años calculados con `desde` y `hasta`, `anio`, o aparece en su `evidencia` o `tareas` | Código. Años de experiencia: se admite el valor redondeado hacia abajo, nunca hacia arriba |
| G6 `nivel` | Las palabras de nivel alto («experto», «avanzado», «dominio», «expert», «advanced», «senior») solo acompañan a tecnologías o idiomas con nivel `avanzado` (o C1–C2) en el perfil | Código |
| G7 `afirmacion_sin_id` | Una frase sin `ids` no afirma nada sobre el candidato (RF-43) | LLM: una pregunta corta de sí o no por cada frase sin `ids` |
| G8 `longitud` | Entre 150 y 350 palabras | Código |

**Avisos** (no bloquean; se muestran en la revisión):
- `exagera`: el LLM juzga que una frase va más allá de la evidencia de sus `ids`.
- `sin_empresa` o `sin_puesto`: la carta no menciona la empresa o el puesto.
- `idioma_distinto`: la carta no parece estar en el idioma pedido (detección de RF-41).

### RF-45. Reintentos
- Como máximo **3 redacciones** por carta: la primera y hasta 2 correcciones.
- En cada corrección el redactor recibe su carta anterior y la lista de errores, con el número de frase y el motivo concreto. Por ejemplo: «frase 3 (`numero`): dice 5 años de Java; el perfil dice 3».
- Una respuesta que no valida (G1) cuenta como una redacción.
- Si Ollama falla o se agota el tiempo, no se reintenta (como D23): la carta queda en estado `fallida` con el motivo, y se sigue con la siguiente oferta.

### RF-46. Resultado tras la tercera redacción
- Si la tercera redacción sigue con errores bloqueantes, **se quitan las frases con errores** y la carta pasa a la revisión en estado `requiere_revision`, con un aviso por cada frase quitada que dice qué decía y por qué se quitó.
- Si después de quitarlas la carta baja de 150 palabras, o se queda sin ninguna frase con `ids`, el estado es `fallida`: el usuario puede escribirla a mano en la web (bloque 4) o pedir que se rehaga.
- Si el guardián aprueba en cualquiera de las 3 redacciones, el estado es `lista`, con los avisos no bloqueantes que tenga.

### RF-47. Salida de la carta
Para cada oferta se guarda (en la carpeta de salida, junto al estado del bloque 4):
- estado (`lista`, `requiere_revision`, `fallida`), idioma, las frases con sus `ids`, el texto final,
- las redacciones intentadas con los errores del guardián en cada una,
- avisos, modelo, versión del prompt y tiempo.

### RF-48. Pruebas sin Ollama
- Todo el bloque se prueba con `LLMFalso`, que devuelve respuestas preparadas (como RF-16).
- Un test real con Ollama, marcado para que no se ejecute por defecto.

### Casos de prueba del bloque 2

| CP | Entrada | Resultado esperado |
|---|---|---|
| CP-84 | Oferta en español | Carta en español |
| CP-85 | Oferta en inglés | Carta en inglés |
| CP-86 | Oferta con mezcla sin mayoría clara | Español, aviso `idioma_dudoso` |
| CP-87 | Perfil sin `contacto` | Carta sin firma, aviso `sin_contacto` |
| CP-88 | Frase con `ids: [kubernetes]` y el perfil no tiene ese `id` | G2 `id_inexistente` |
| CP-89 | La oferta pide Kubernetes (`hueco`) y una frase dice «he usado Kubernetes» | G3 `afirma_hueco` |
| CP-90 | Frase «trabajé con Python y Go», `ids: [python]`, Go está en el vocabulario y no en el perfil | G4 `sin_respaldo` (Go) |
| CP-91 | Frase «5 años de experiencia con Java» y el perfil dice `anios: 3` | G5 `numero` |
| CP-92 | Frase «3 años con Java» y el perfil dice `anios: 3.5` | Pasa |
| CP-93 | Frase «4 años con Java» y el perfil dice `anios: 3.5` | G5 `numero` (no se redondea hacia arriba) |
| CP-94 | «Dominio avanzado de React» y React tiene nivel `intermedio` | G6 `nivel` |
| CP-95 | Frase sin `ids`: «Tengo amplia experiencia liderando equipos» | G7 `afirmacion_sin_id` |
| CP-96 | Frase sin `ids`: «Me interesa su apuesta por la IA aplicada a la salud» | Pasa |
| CP-97 | Carta de 120 palabras | G8 `longitud` |
| CP-98 | 1.ª redacción con G5; 2.ª correcta | Estado `lista`, 2 redacciones guardadas |
| CP-99 | Las 3 redacciones con G4 en la misma frase | Se quita esa frase; `requiere_revision` con aviso |
| CP-100 | Tras quitar frases quedan 100 palabras | Estado `fallida` |
| CP-101 | La 2.ª corrección recibe la lista de errores con número de frase y motivo | El mensaje al redactor los contiene |
| CP-102 | Respuesta que no es JSON válido 3 veces | Estado `fallida` |
| CP-103 | Ollama no responde | `fallida` con el motivo; se sigue con la siguiente oferta |
| CP-104 | La firma lleva el nombre de `contacto`; el LLM no la escribe | Firma añadida por código |
| CP-105 | Carta correcta que no nombra la empresa | Estado `lista` con aviso `sin_empresa` |

### Decisiones del bloque 2 (2026-12-14)
1. **Vocabulario de tecnologías (G4).** Sin él, el guardián no detecta tecnologías que no están en el perfil («trabajé con Go»). Propuesta: un archivo de texto en el repo con unas 300 tecnologías comunes (es público y no tiene datos personales), ampliable.
2. **G7 con LLM.** Es la única comprobación bloqueante que no puede hacer el código: detectar que una frase sin `ids` afirma algo del candidato. Si el LLM se equivoca, como mucho provoca una corrección de más, y tras 3 redacciones la frase se quita con aviso.
3. **Longitud de 150 a 350 palabras.** Es lo habitual en una carta. Se puede cambiar en la configuración.
4. **Los huecos no se mencionan nunca.** Es lo más seguro. La alternativa sería permitir «estoy formándome en X», pero solo es veraz si hay un dato en el perfil que lo respalde.

---

## Bloque 3. CV adaptado y exportación

El CV lo arma **el código**: selecciona y ordena datos verificados del perfil según la oferta (D34). El LLM solo escribe un resumen corto, que pasa por el mismo guardián que la carta.

### RF-49. Secciones del CV
En este orden (cambiado por D44; detalle en RF-79 a RF-81):
1. **Cabecera**: nombre, titular (RF-81, opcional) y los datos de `contacto` (RF-40). Sin foto.
2. **Resumen profesional**: de 2 a 3 frases (RF-51). Puede faltar.
3. **Formación**.
4. **Competencias técnicas**, por áreas (RF-80).
5. **Proyectos** (si el perfil tiene la sección, RF-50).
6. **Experiencia** (RF-79).
7. **Otras experiencias** (RF-79).
8. **Certificaciones**.
9. **Idiomas**.

Las competencias blandas ya no salen en el CV (D44): siguen en el perfil y sirven para la comparación y la carta. Una sección sin elementos no aparece.

### RF-50. Sección opcional `proyectos` en el perfil
- `perfil.yaml` admite `proyectos`, con los campos comunes (`id`, `nombre`, `alias`, `evidencia`) más `descripcion`, `tecnologias` (lista de `id` de tecnologías del perfil), `url` (opcional), `anio` y `mes` (opcional, de 1 a 12; D43).
- Un `id` de `tecnologias` que no existe en el perfil es un error al cargar el perfil, con el campo (como RF-18).
- Los proyectos también cuentan como respaldo en la comparación y en la carta: son datos verificados con evidencia.
- **Mes del proyecto (D43):** `mes` es opcional; `anio` sigue siendo obligatorio, así que los perfiles existentes siguen siendo válidos. Un `mes` fuera de 1–12, o con valor no entero, es un error al cargar el perfil, con el campo. El proyecto más reciente va primero en el CV: se ordena por `anio` y, a igual año, por `mes` (sin `mes` cuenta como 0, es decir, después de los que lo tienen). Donde se muestra la fecha del proyecto (CV y texto que ve el LLM) sale `MM/AAAA` si hay mes (por ejemplo `11/2026`) y `AAAA` si no. El guardián G5 sigue aceptando el año como número del proyecto; el mes no se trata como número nuevo.

### RF-51. Resumen profesional
- Lo escribe el LLM, con las mismas reglas que la carta: frases con `ids`, sin huecos, mismo idioma (RF-41).
- Pasa por el guardián (G1 a G7) con 3 redacciones como máximo. Longitud: de 30 a 70 palabras (en lugar de G8).
- Si tras 3 redacciones sigue fallando, se quitan las frases con error. Si no queda ninguna, **el CV sale sin resumen**, con aviso `sin_resumen`. El CV nunca queda bloqueado por el resumen.

### RF-52. Selección y orden
Se llaman **relevantes** los elementos del perfil cuyo `id` respalda algún requisito `cumple` o `parcial` de la oferta.

- **Experiencia** y **Otras experiencias** (D44, RF-79): los puestos se reparten en dos secciones; en cada una, del más reciente al más antiguo; no se reordenan, para no esconder fechas. En cada puesto, primero las `tareas` que nombran una tecnología o un término de un requisito relevante, y como máximo **4 tareas**. Un puesto no relevante y terminado hace más de 10 años aparece solo con puesto, empresa y fechas.
- **Proyectos**: primero los relevantes; como máximo **4**.
- **Competencias técnicas** (antes «Tecnologías», D44, RF-80): primero las relevantes (antes las de requisitos obligatorios), después las demás por nivel y años; como máximo **30**, agrupadas por área y **sin mostrar el nivel**.
- **Formación** e **idiomas**: todos, la formación de la más reciente a la más antigua.
- **Certificaciones**: solo las relevantes (D44; antes salían también las no relevantes); como máximo **6**.
- **Competencias blandas**: no salen en el CV (D44).
- Los límites son configurables.
- Nunca se añade un texto que no esté en el perfil, salvo el resumen (RF-51).

### RF-53. Idioma del CV
- Los títulos de sección y las etiquetas fijas («Experiencia», «Experience»…) van en el idioma de la oferta (RF-41).
- El contenido sale tal como está en el perfil. Si la oferta está en inglés y el perfil en español, **aviso** `cv_sin_traducir`.

### RF-54. Plantilla
- Una sola plantilla, de **una columna**, sin tablas, imágenes ni cuadros de texto, para que la lean bien los programas de selección de candidatos (ATS).
- Tipografía estándar (Calibri o Arial), tamaño 10,5–11 para el texto, márgenes de 2 cm.
- Objetivo: **2 páginas como máximo**. Si el PDF pasa de 2 páginas, **aviso** `cv_largo` (no se recorta solo).

### RF-55. Exportación a .docx y PDF (CV y carta)
- Se genera el **.docx** con `python-docx` y el **PDF a partir de ese mismo .docx** con LibreOffice sin interfaz (`soffice --headless --convert-to pdf`). Así los dos tienen el mismo contenido y el mismo formato (D37).
- La carta se exporta igual: .docx y PDF.
- Si LibreOffice no está instalado o falla, se guarda el .docx y el PDF no, con **aviso** `sin_pdf` y el motivo. La ruta de `soffice` es configurable.
- Nombres de archivo: `cv_<empresa>_<identificador>.docx/.pdf` y `carta_<empresa>_<identificador>.docx/.pdf`, con la empresa en minúsculas, sin tildes ni espacios.
- Solo se exporta lo **aprobado** por el usuario (bloque 4), en la carpeta de salida (RF-38).

### RF-56. Salida del CV
Para cada oferta se guarda, junto al estado del bloque 4: los elementos elegidos por sección con su `id`, el resumen con sus frases e `ids`, las redacciones del resumen con los errores del guardián, y los avisos.

### Casos de prueba del bloque 3

| CP | Entrada | Resultado esperado |
|---|---|---|
| CP-106 | Oferta que pide Python (`cumple`) y perfil con 40 tecnologías | Python primera dentro de su área; 30 tecnologías como máximo (D44) |
| CP-107 | Puesto con 6 tareas, 2 nombran tecnologías relevantes | Esas 2 primero; 4 tareas en total |
| CP-108 | Puesto no relevante terminado hace 12 años | Solo puesto, empresa y fechas |
| CP-109 | Tres puestos | Del más reciente al más antiguo, aunque el más antiguo sea el más relevante |
| CP-110 | Competencia blanda, relevante o no | No aparece en el CV (D44) |
| CP-111 | Perfil sin `proyectos` | No hay sección de proyectos y no es un error |
| CP-112 | Proyecto con `tecnologias: [rust]` y el perfil no tiene `rust` | Error al cargar el perfil, con el campo |
| CP-113 | Resumen que falla G3 tres veces en todas sus frases | CV sin resumen, aviso `sin_resumen` |
| CP-114 | Oferta en inglés, perfil en español | Títulos en inglés, aviso `cv_sin_traducir` |
| CP-115 | CV generado | El texto extraído del .docx y del PDF coincide (normalizando espacios) |
| CP-116 | `soffice` no disponible | Se guarda el .docx, aviso `sin_pdf` |
| CP-117 | PDF de 3 páginas | Aviso `cv_largo` |
| CP-118 | Ningún texto del CV, salvo el resumen, falta en el perfil | Todo texto del CV (salvo títulos y resumen) aparece en el perfil |
| CP-119 | Empresa «Café & Co» | Archivo `cv_cafe_co_<id>.docx` |

### Decisiones del bloque 3 (2026-12-14)
1. **PDF con LibreOffice.** Está instalado en tu equipo; no tienes Word. Convertir el mismo .docx es la única forma sencilla de que los dos salgan idénticos. Si un día falta LibreOffice, se guarda solo el .docx con aviso.
2. **Sección `proyectos`.** Ahora tus proyectos (Mapgenda, DocuBot…) solo aparecen dentro de la `evidencia` de otros datos. Para un puesto de AI Engineer los proyectos pesan mucho, así que propongo añadirlos al perfil como datos verificados. Habría que completarlos en tu `perfil.yaml` (yo te preparo el borrador).
3. **CV en inglés.** Propuesta: títulos traducidos y contenido tal cual, con aviso. Traducir el contenido con el LLM es posible, pero es texto nuevo que habría que vigilar con el guardián. Alternativa más segura para más adelante: que el perfil tenga los textos también en inglés, escritos o revisados por ti.
4. **Experiencia sin reordenar.** Los reclutadores esperan orden cronológico inverso; lo que se adapta es qué tareas se muestran de cada puesto.
5. **Límites** (4 tareas por puesto, 15 tecnologías, 4 proyectos, 6 certificaciones, 5 competencias, 2 páginas): configurables. *(D44: ahora 30 tecnologías y sin competencias blandas en el CV.)*

---

## Bloque 4. Flujo y aprobación

El proceso de cada oferta es un **grafo de LangGraph** (D2) que se detiene en la revisión humana y guarda su estado en disco, para poder retomarlo otro día (D37).

### RF-57. Grafo de una oferta
Nodos, en orden:
1. `redactar_carta` ↔ `guardian_carta`: hasta 3 redacciones (RF-45, RF-46).
2. `redactar_resumen` ↔ `guardian_resumen`: hasta 3 redacciones (RF-51).
3. `armar_cv`: selección y orden por código (RF-52).
4. `revision_humana`: el grafo **se pausa** (`interrupt` de LangGraph) hasta que el usuario decide.
5. Según la decisión (RF-59): `exportar`, vuelta a la redacción, nueva comprobación de una edición, o fin.

Si la carta queda `fallida`, el grafo sigue igualmente hasta la revisión humana, para que el usuario pueda escribirla a mano o pedir que se rehaga.

### RF-58. Estados de una oferta

| Estado | Significado |
|---|---|
| `en_cola` | Seleccionada, todavía sin generar |
| `generando` | El grafo está redactando o comprobando |
| `en_revision` | Pausada, esperando la decisión del usuario |
| `aprobada` | Exportada (RF-55) |
| `descartada` | El usuario no la quiere |
| `error` | Fallo inesperado fuera del LLM (por ejemplo, el perfil no carga); lleva el motivo |

Un fallo de Ollama no es `error`: deja la carta `fallida` (RF-45) y la oferta llega a `en_revision`.

### RF-59. Decisiones del usuario en la revisión
- **Aprobar**: exporta carta y CV (.docx y PDF) y pasa a `aprobada`. No se puede aprobar con la carta `fallida`. Con la carta en `requiere_revision` sí, pero el usuario tiene que confirmarlo (bloque 5). **También exige confirmación** si la versión vigente de la carta, del resumen o de la carta alternativa tiene avisos del guardián (por ejemplo tras una edición, RF-60); sin avisos se aprueba directamente. Con carta alternativa (RF-41) se exportan las cartas no descartadas; el usuario puede descartar la alternativa (`descartar` con `destino: carta_alternativa`) o la principal.
- **Editar**: el usuario cambia el texto de la carta o del resumen, o quita y añade elementos del perfil en el CV (nunca texto libre en las demás secciones del CV). El guardián comprueba la edición y **solo avisa, no bloquea** (RF-60). Vuelve a `en_revision`.
- **Pedir cambios**: el usuario escribe un comentario («más corta», «destaca Python»), para la carta o para el resumen. El redactor lo recibe junto con su versión anterior, con otras 3 redacciones como máximo y el mismo guardián. Vuelve a `en_revision`. Se puede pedir cambios tantas veces como se quiera.
- **Descartar**: pasa a `descartada`, sin exportar nada.
- **Reabrir**: una `aprobada` o `descartada` vuelve a `en_revision`. Si se vuelve a aprobar, los archivos exportados se sobrescriben.

### RF-60. Guardián sobre las ediciones del usuario
- El texto editado no trae `ids`, así que el guardián lo comprueba contra **todo el perfil**: G3 (huecos), G4 (tecnologías, empresas o títulos que no están en el perfil), G5 (números que no aparecen en ningún dato del perfil), G6 (nivel) y G8 (longitud).
- Todo lo que encuentre son **avisos** visibles en la revisión. El usuario decide: el texto final es suyo.

### RF-61. Historial
- Cada versión de la carta y del resumen se guarda con su origen (`redactor` o `usuario`), la fecha, el comentario que la pidió (si lo hubo) y los resultados del guardián.
- La revisión muestra la versión actual y permite ver las anteriores.

### RF-62. Persistencia y reanudación
- El estado de los grafos se guarda con un *checkpointer* de LangGraph en SQLite, en la carpeta de salida (`estado_fase2.sqlite`). El hilo de cada oferta es su identificador (RF-36).
- Al volver a abrir la carpeta de salida, cada oferta conserva su estado. Una oferta que estaba `generando` cuando se cerró el programa se retoma desde el último nodo completado.
- Solo un proceso puede trabajar a la vez sobre una carpeta de salida. Si ya hay otro, **error** con mensaje claro (archivo de bloqueo).

### RF-63. Cola de generación
- Las ofertas se generan **de una en una**, en el orden de RF-33, porque Ollama y la GPU de 8 GB no admiten varias a la vez con soltura.
- El usuario puede revisar una oferta mientras se generan las siguientes.
- Una petición de cambios se pone en la cola delante de las ofertas que todavía no se han generado.

### RF-64. Línea de comandos
- Subcomando `generar`: `--resultados`, `--perfil`, `--salida`, `--numeros`, `--rehacer` (bloque 1). Genera las ofertas seleccionadas hasta dejarlas `en_revision` y muestra un resumen de estados al terminar.
- La revisión se hace en la web (bloque 5). No hay aprobación por línea de comandos.

### RF-65. Pruebas
- El grafo se prueba con `LLMFalso` y con un *checkpointer* en memoria, simulando las decisiones del usuario.
- Un test comprueba la reanudación con SQLite en una carpeta temporal.

### Casos de prueba del bloque 4

| CP | Entrada | Resultado esperado |
|---|---|---|
| CP-120 | Oferta nueva, carta y resumen correctos a la primera | Llega a `en_revision` con carta `lista` y CV armado |
| CP-121 | Aprobar | Exporta 4 archivos (carta y CV en .docx y PDF); estado `aprobada` |
| CP-122 | Aprobar con carta `fallida` | Rechazado con mensaje; sigue `en_revision` |
| CP-123 | Aprobar con carta `requiere_revision` sin confirmar | Rechazado; con confirmación, `aprobada` |
| CP-124 | Edición que añade «5 años de Go» (Go no está en el perfil) | Avisos `sin_respaldo` y `numero`; la edición se guarda |
| CP-125 | Pedir cambios «más corta» | El redactor recibe el comentario y la versión anterior; nueva versión con origen `redactor` |
| CP-126 | Pedir cambios cuyas 3 redacciones fallan | Se quitan las frases con error (RF-46); vuelve a `en_revision` |
| CP-127 | Descartar y después reabrir | `descartada` → `en_revision` |
| CP-128 | Reabrir una aprobada y volver a aprobar | Se sobrescriben los archivos |
| CP-129 | Se cierra el programa con una oferta en `en_revision` y se vuelve a abrir | Sigue `en_revision` con su carta y su historial |
| CP-130 | Se cierra durante `generando`, tras `guardian_carta` | Se retoma en `redactar_resumen` |
| CP-131 | Segundo proceso sobre la misma carpeta de salida | Error de bloqueo |
| CP-132 | Ollama caído durante la carta | Carta `fallida`; la oferta llega a `en_revision`, no a `error` |
| CP-133 | 3 ofertas en cola y una petición de cambios | La petición se atiende antes que las ofertas pendientes |
| CP-134 | Historial tras una edición y una petición de cambios | 3 versiones: `redactor`, `usuario`, `redactor` |

### Decisiones del bloque 4 (2026-12-14)
1. **Revisión solo en la web.** La línea de comandos genera; aprobar, editar y pedir cambios se hace en la web, que es donde se ve la evidencia de cada frase. Evita construir dos interfaces de revisión.
2. **Ediciones del usuario: el guardián solo avisa.** El texto final es tuyo. Si escribes algo que no está en el perfil, lo verás marcado antes de aprobar.
3. **Peticiones de cambios sin límite**, cada una con 3 redacciones como máximo.
4. **Generar de una en una.** Con tu GPU, varias a la vez irían más lentas en total. Mientras tanto puedes ir revisando las que ya estén listas.
5. **Reabrir** aprobadas y descartadas, por si cambias de opinión.

---

## Bloque 5. Web local

Una web que solo funciona en tu equipo: **FastAPI** sirve la API y la propia web, hecha con **React + TypeScript + Vite** (D5). Sin servicios externos.

### RF-66. Arranque
- Subcomando `web`: `--salida` (obligatoria, RF-38), `--perfil` y `--resultados` (opcionales; si no se dan, se eligen en la web). Abre el navegador en la dirección local.
- Escucha **solo en `127.0.0.1`** (puerto 8000 por defecto, configurable). Sin usuarios ni contraseñas: no es accesible desde otros equipos.
- Sirve la web ya compilada (`web/dist`). En desarrollo, Vite (puerto 5173) reenvía `/api` a FastAPI.
- Sin CDN ni recursos de internet: tipografías, iconos y librerías van incluidos, para que funcione sin conexión y no se filtre nada.

### RF-67. Pantalla 1: Resultados de la evaluación
- Lista **todas** las ofertas del JSON de `evaluar`: número, empresa, puesto, color, puntuación, huecos obligatorios y estado de la fase 2.
- Filtros por color y por estado de la fase 2; orden por puntuación.
- Las rojas y grises se pueden abrir para ver su detalle de la fase 1 (requisitos, estados, evidencia), pero no tienen carta ni CV.
- Botón **Generar**: pone en cola las verdes y ámbar que falten (equivale a `generar`). Se puede limitar a las ofertas marcadas.
- Indicador de la cola: qué oferta se está generando y cuántas faltan. Se actualiza consultando la API cada 2 segundos.

### RF-68. Pantalla 2: Revisión de una oferta
Tres zonas:
- **Oferta**: el texto de la oferta, con las citas de los requisitos resaltadas según su estado (`cumple` verde, `parcial` ámbar, `hueco` rojo).
- **Documento**, con dos pestañas:
  - *Carta*: el texto por frases. Al pasar el ratón o pulsar una frase se ven los datos del perfil que la respaldan, con su evidencia. Las frases con aviso van subrayadas.
  - *CV*: vista previa por secciones. Cada elemento se puede quitar, y los elementos del perfil que no se eligieron se pueden añadir (RF-59). El resumen se puede editar.
- **Panel lateral**: estado de la carta (`lista`, `requiere_revision`, `fallida`), avisos del guardián, frases quitadas (RF-46) e historial de versiones (RF-61).

Botones: **Aprobar**, **Editar**, **Pedir cambios** (con un cuadro para el comentario y la elección carta o resumen), **Descartar** y **Reabrir**.
- Aprobar con la carta en `requiere_revision` muestra una confirmación con los avisos pendientes.
- Aprobar con la carta `fallida` está desactivado, con el motivo a la vista.
- Al editar, los avisos del guardián (RF-60) aparecen al guardar.

### RF-69. Pantalla 3: Documentos exportados
- Lista de las ofertas aprobadas con enlaces para descargar la carta y el CV en .docx y PDF, y la fecha de aprobación.
- Los archivos se sirven desde la carpeta de salida, solo por su nombre: no se admiten rutas (`..`, `/`, `\`).

### RF-70. API
- Rutas bajo `/api`: listar ofertas, ver una oferta, generar, estado de la cola, y una ruta por decisión (aprobar, editar, pedir cambios, descartar, reabrir), además de la descarga de archivos.
- Entradas y salidas validadas con Pydantic; los tipos de TypeScript se escriben a mano a partir de esos modelos (o se generan del esquema OpenAPI; se decide en el diseño).
- Errores con código HTTP 4xx y un mensaje en español que la web muestra tal cual. Por ejemplo, aprobar una carta `fallida` devuelve 409.
- La API usa las mismas funciones que la línea de comandos: no hay lógica duplicada.
- `POST /api/generar` **comprueba Ollama antes de encolar**: si no responde, 503 con «Ollama no responde: arráncalo y vuelve a pulsar Generar» y no se encola nada (T35).

### RF-71. Aspecto
- En español. Diseño sobrio y legible, con los colores del semáforo y su texto («Verde», «Ámbar»…), no solo el color.
- Se puede usar con teclado y funciona bien en pantallas de 1280 px o más (es una herramienta de escritorio).

### RF-72. Calidad y pruebas
- API: tests con el `TestClient` de FastAPI, `LLMFalso` y una carpeta temporal.
- Web: tests con Vitest y Testing Library de los componentes principales (lista, revisión, botones y confirmaciones), con la API simulada.
- Antes de cada commit, además de `pytest` y `ruff`: `tsc --noEmit` y `vitest run` en `web/`. Se añaden a los hooks del pipeline y a `CLAUDE.md`.

### Casos de prueba del bloque 5

| CP | Entrada | Resultado esperado |
|---|---|---|
| CP-135 | `web` arrancada | Escucha en `127.0.0.1`, no en `0.0.0.0` |
| CP-136 | JSON con 2 verdes, 1 ámbar y 2 rojas | La pantalla 1 muestra las 5; solo 3 se pueden generar |
| CP-137 | Filtro «Ámbar» | Solo la ámbar |
| CP-138 | Pulsar Generar | Las 3 pasan a `en_cola` y el indicador avanza |
| CP-139 | Frase con `ids: [python]` | Al pulsarla se ve el dato Python del perfil con su evidencia |
| CP-140 | Requisito `hueco` en la oferta | Su cita aparece resaltada en rojo |
| CP-141 | Aprobar con `requiere_revision` | Aparece la confirmación; al cancelar no se aprueba |
| CP-142 | Carta `fallida` | Botón Aprobar desactivado, con el motivo |
| CP-143 | `POST` de aprobar sobre una carta `fallida` | 409 con mensaje en español |
| CP-144 | Quitar una tecnología del CV y guardar | Desaparece del CV; queda en el historial |
| CP-145 | Descarga con nombre `../perfil.yaml` | 400; no se sirve nada fuera de la carpeta de salida |
| CP-146 | Página cargada sin conexión a internet | Funciona; ninguna petición sale del equipo |
| CP-154 | Oferta en español de 94 caracteres | Idioma `es`, sin aviso; la carta sale en español |
| CP-155 | Texto sin señales de idioma (p. ej. «Oferta 1234 XYZ») | Idioma indeterminado: se redactan carta `es` y carta alternativa `en`, con aviso `idioma_indeterminado` |
| CP-156 | Texto largo en francés | Se trata como inglés con aviso `idioma_no_soportado` (una sola carta) |
| CP-157 | Texto con ñ, tildes o «¿» de solo 10 palabras | Detectado como español |
| CP-158 | Carta alternativa: el guardián, G8 y `idioma_distinto` se aplican a cada carta con su idioma | Cada carta se comprueba por separado |
| CP-159 | Aprobar con carta principal y alternativa | Se exportan las dos; si se descartó una, solo la otra |
| CP-160 | Editar la carta de modo que el guardián dé un aviso y aprobar sin `confirmar` | 409; con `confirmar=True` se aprueba |
| CP-161 | Editar sin avisos y aprobar | Se aprueba directamente |
| CP-162 | La web aprueba tras editar con avisos | Muestra el diálogo de avisos de `requiere_revision` |
| CP-163 | Aprobar una oferta | `segundos_exportacion` queda guardado; `generar`, la revisión y `evaluar_fase2` muestran carta, resumen, exportación y total |
| CP-164 | `POST /api/generar` con Ollama apagado | 503 con el mensaje claro y la cola vacía |
| CP-165 | `generar` por CLI con Ollama apagado | Falla antes de encolar, con el mismo mensaje |

### Decisiones del bloque 5 (2026-12-14)
1. **La pantalla 1 muestra también la fase 1 completa.** Así, por fin, ves los resultados de `evaluar` en la web, incluidas las rojas, y no solo en Markdown.
2. **`evaluar` sigue en la línea de comandos.** Lanzarlo desde la web (subir el `.txt` de ofertas) es posible, pero alarga la fase 2. Propuesta: dejarlo para después, como mejora.
3. **Actualización consultando cada 2 segundos** en lugar de conexiones en tiempo real: más sencillo y suficiente en local.
4. **Sin usuarios ni contraseñas**, porque solo escucha en tu equipo.
5. **La demo para GitHub Pages queda fuera de la fase 2** (D6: va después de la web local). La web se diseña para que más adelante pueda leer datos ficticios ya calculados sin backend.

---

## Bloque 6. Evaluación de la fase 2

Se mide si las cartas y los CV son **veraces** (lo más importante) y **útiles**. Hay métricas automáticas, que salen de lo que ya guarda el guardián, y un juicio de Claude, etiquetado «evaluado por Claude» (D33, D37).

### RF-73. Conjuntos
- Los mismos que en la fase 1 (D36): `ofertas1.txt` es el conjunto de **desarrollo**, donde se afinan los prompts, y `ofertas_evaluacion.txt` el de **prueba**, que se mide solo al final. Solo las cifras del conjunto de prueba son publicables.
- Se usan los JSON de `evaluar` en modo `llm` y el perfil real. Se procesan todas las verdes y ámbar (bloque 1).
- Todo lo generado y evaluado se queda en el repo privado.

### RF-74. Métricas automáticas
Las calcula un script a partir de la carpeta de salida de la fase 2:
- **Estado final de la carta**: porcentaje de `lista` a la primera redacción, `lista` tras correcciones, `requiere_revision` y `fallida`.
- **Redacciones** medias por carta y por resumen.
- **Errores del guardián** por código (G1 a G8): cuántas veces aparece cada uno.
- **Frases quitadas** (RF-46) en total y por carta.
- **Cobertura de la carta**: proporción de requisitos obligatorios en `cumple` que la carta respalda con algún `id`.
- **CV**: proporción sin resumen, proporción de más de 2 páginas, proporción de elementos relevantes (RF-52) que entran en el CV.
- **Tiempo** medio por oferta, separado en carta, resumen y exportación (la exportación se mide con `perf_counter` en el nodo `exportar`, T35). Los tiempos por oferta (carta, resumen, exportación y total) se muestran en el resumen de `generar`, en el panel de la revisión y en el informe de `evaluar_fase2`.

### RF-75. Evaluación por Claude
Claude (Opus), en una sesión de Claude Code (sin API de pago, D1), revisa cada carta y cada resumen frente al perfil y a la oferta, y escribe sus juicios en `evaluacion_fase2_<conjunto>.yaml` en el repo privado. Por cada oferta:
- **Veracidad**, frase a frase:
  - `afirmaciones_sin_respaldo`: frases que dicen algo que el perfil no respalda y que **llegaron al usuario sin aviso**, es decir, fallos del guardián. Con el texto de la frase y el motivo.
  - `bloqueos_injustos`: errores bloqueantes del guardián que no lo eran (falsos positivos). Con el código y el motivo.
- **Calidad** de la carta, de 1 a 5 en cada criterio: relevancia para la oferta, claridad y naturalidad, tono, personalización (habla de esta empresa y de este puesto), corrección del idioma.
- **CV**, de 1 a 5: si la selección y el orden encajan con la oferta.
- Un comentario libre corto.

El formato se valida con Pydantic, como las anotaciones (T05).

### RF-76. Informe
- Un script (`scripts/evaluar_fase2.py`) junta las métricas automáticas y los juicios de Claude, y genera un JSON y un Markdown, como el de la extracción (T08).
- Cabecera del informe: fecha, conjunto, modelo, versión de los prompts y la etiqueta «evaluado por Claude».
- Un juicio que no corresponde a ninguna oferta generada, o una oferta generada sin juicio, aparece en el informe como aviso y no cuenta en las medias.

### RF-77. Objetivos
| Métrica | Objetivo |
|---|---|
| Afirmaciones sin respaldo que llegan sin aviso | **0** (imprescindible) |
| Cartas `fallida` | ≤ 10 % |
| Cartas `lista` (a la primera o tras correcciones) | ≥ 70 % |
| Calidad media de la carta | ≥ 4 sobre 5 |
| Bloqueos injustos | ≤ 1 por carta de media |

Si una afirmación sin respaldo llega sin aviso, se corrige el guardián (no solo el prompt) y se añade un caso de prueba con ese ejemplo, ficticio.

### RF-78. Revisión del usuario
- El usuario revisa una **muestra de 5 cartas** del conjunto de prueba y anota si está de acuerdo con el juicio de Claude. El acuerdo se apunta en el informe.
- Motivo: quien juzga es un único modelo (Claude) y puede tener sus propios sesgos; conviene contrastarlo con una persona (como D33).

### Casos de prueba del bloque 6

| CP | Entrada | Resultado esperado |
|---|---|---|
| CP-147 | 4 cartas: 2 `lista` a la primera, 1 tras una corrección y 1 `fallida` | 50 % / 25 % / 0 % / 25 % |
| CP-148 | Errores del guardián: G4 ×3, G5 ×1 | Recuento por código correcto |
| CP-149 | 3 obligatorios en `cumple` y la carta respalda 2 | Cobertura 66,7 % |
| CP-150 | Juicio de Claude con una calidad de 6 | Error de validación, con el campo |
| CP-151 | Juicio para una oferta que no se generó | Aviso; no cuenta en las medias |
| CP-152 | Una afirmación sin respaldo en el conjunto | El informe marca el objetivo «0» como no cumplido |
| CP-153 | Informe generado | La cabecera lleva «evaluado por Claude», el conjunto y la versión de los prompts |

### Decisiones del bloque 6 (2026-12-14)
1. **Lo más importante es la veracidad.** El objetivo de 0 afirmaciones sin respaldo es imprescindible; los demás se pueden ajustar al ver los primeros resultados.
2. **Claude evalúa dentro de una sesión de Claude Code**, no por API, para mantener el coste cero.
3. **Muestra de 5 cartas para ti.** Pocas, para que no te cueste, pero suficientes para ver si mi criterio coincide con el tuyo.
4. **Los objetivos** (≤ 10 % fallidas, ≥ 70 % listas, calidad ≥ 4) son una primera propuesta: no hay datos todavía para fijarlos mejor.

### Casos de prueba de D43 (mes en los proyectos)
| CP | Situación | Resultado esperado |
|---|---|---|
| CP-166 | Proyecto con `anio: 2026` y `mes: 11` | El perfil carga; `mes` vale 11 |
| CP-167 | Proyecto con `mes: 13` (o 0, o 4.5) | Error al cargar el perfil, con el campo `proyectos[i].mes` |
| CP-168 | Proyectos de 2026 (mes 11), 2026 (sin mes) y 2026 (mes 3) | Orden en el CV: mes 11, mes 3, sin mes |
| CP-169 | El CV con un proyecto con mes 11 y año 2026 | La línea del proyecto lleva `11/2026`; sin mes, `2026` |
| CP-170 | Perfil de la fase 1 sin `mes` en ningún proyecto | Sigue cargando y el CV muestra solo el año |

---

## Bloque 7. Ajustes del CV y barra de progreso (D44, 2026-12-15)

Pedidos por el usuario tras probar la web (Hito F): un CV centrado en desarrollo y más parecido al CV de referencia, y una barra de progreso al generar y al exportar. Mantienen D34: el CV lo arma el código con datos verificados del perfil; no se añade ningún texto que no esté en el perfil, salvo el resumen (RF-51).

### RF-79. Experiencia en dos secciones
- `Experiencia` admite el campo `otra` (booleano, por defecto `false`). Los perfiles sin el campo se comportan como hasta ahora: todos los puestos van en **Experiencia**.
- **Experiencia**: los puestos con `otra: false`, del más reciente al más antiguo, con las tareas y los límites de RF-52 (4 tareas, puesto antiguo no relevante en forma compacta).
- **Otras experiencias**: los puestos con `otra: true`, del más reciente al más antiguo, **en una sola línea** cada uno (puesto, empresa y fechas) y sin tareas.
- Es fijo para todas las ofertas. Elegir qué puestos son «otra» según el tipo de oferta (por ejemplo, para ofertas de logística) queda fuera de este alcance.
- En la revisión (RF-59), quitar y añadir puestos funciona como hasta ahora; cada puesto vuelve a su sección.
- Perfil real (lo hace Claude después, con aprobación del usuario): quedan como principales los tres puestos de desarrollo y pasan a `otra: true` los de otros sectores (atención al cliente y electricidad) y el de diseño gráfico de 2017.

### RF-80. Competencias técnicas por áreas
- `Tecnologia` admite el campo `area` (opcional) con uno de estos valores: `programacion`, `web`, `bases_de_datos`, `datos`, `despliegue`, `ia`, `diseno`, `otras`. Sin `area` cuenta como `otras`. Un valor distinto es un error al cargar el perfil, con el campo (`tecnologias[i].area`).
- Sección **Competencias técnicas** (en inglés, *Technical skills*): una línea por área, con el formato «Área: A, B, C», en este orden fijo y con estos títulos:

| `area` | Español | Inglés |
|---|---|---|
| `programacion` | Programación | Programming |
| `web` | Desarrollo web | Web development |
| `bases_de_datos` | Bases de datos | Databases |
| `datos` | Datos | Data |
| `despliegue` | Despliegue y herramientas | Deployment and tools |
| `ia` | Inteligencia artificial | Artificial intelligence |
| `diseno` | Diseño y multimedia | Design and multimedia |
| `otras` | Otras herramientas | Other tools |

- Dentro de cada área: primero las relevantes (antes las de requisitos obligatorios) y después las demás por nivel y años (RF-52). Un área sin elementos no aparece.
- **No se muestra el nivel** (D44: casi todo está en «avanzado» o «intermedio» y no aporta).
- Límite total: `cv_max_tecnologias`, ahora **30** por defecto. En el recorte entran antes las relevantes.
- Solo salen tecnologías del perfil: lo que no esté (por ejemplo NumPy o Pydantic) no se inventa. Si el usuario lo domina, se añade al perfil con su evidencia.
- Quitar y añadir tecnologías en la revisión sigue siendo por `id` (RF-59).

### RF-81. Cabecera, proyectos y fechas
- **Titular**: `contacto` admite `titular` (opcional, texto libre del usuario, por ejemplo «Desarrollador de software e IA»). La cabecera lleva el nombre, después la línea de titular y después los datos de contacto. La línea de titular es `titular | T1 · T2 · T3`, con hasta 3 tecnologías relevantes (las de requisitos obligatorios antes). Sin tecnologías relevantes, solo el titular. Sin `titular`, no hay línea.
- **Proyectos**: bajo el nombre y la fecha, una línea con los nombres de sus `tecnologias` separados por comas, y después la descripción.
- **Fechas** con el mes en letras abreviadas, en el idioma del CV: `nov 2026` y `actualidad` en español; `Nov 2026` y `Present` en inglés. Se aplica a la experiencia y a los proyectos con `mes`; un proyecto sin `mes` muestra solo el año. Sustituye al formato `MM/AAAA` de D43 **solo en el CV**; el texto que ve el LLM no cambia.
- **Resumen** (RF-51): mismos límites. El prompt pide el estilo del CV de referencia: quién es (formación y rol), qué hace y qué le importa, solo con datos del perfil y con `ids`.

### RF-82. Barra de progreso
- **Al generar**: en la pantalla Resultados, junto al indicador de cola (RF-67), una barra con porcentaje y una línea de texto con la oferta, el paso en lenguaje claro y el tiempo transcurrido de esa oferta.
- **Porcentaje de la tanda** = (ofertas terminadas + fracción de la oferta en curso) / ofertas de la tanda. La fracción de una oferta es el número de pasos terminados / 5. Pasos: 1 redactar la carta, 2 comprobar la carta, 3 redactar el resumen, 4 comprobar el resumen, 5 armar el CV.
- Las repeticiones de redacción (RF-45) **no añaden pasos**: el texto dice «redacción 2 de 3» y la barra no retrocede.
- La barra mide **pasos hechos, no tiempo restante**: no se muestra una estimación de tiempo. Mientras un paso con el modelo está en marcha, el texto añade «puede tardar unos minutos» y el tiempo sigue contando, para que no parezca colgado.
- **Al exportar** (Aprobar, RF-59): barra con los pasos carta .docx, CV .docx, carta PDF y CV PDF (6 pasos si hay carta alternativa, RF-41). Se muestra en la pantalla de revisión y los botones de decisión quedan desactivados mientras dure.
- **Aprobar sigue siendo una sola petición** que termina cuando acaba la exportación: no hay estado nuevo (RF-58). El progreso se consulta aparte, cada segundo durante la exportación y cada 2 s durante la generación (RF-67).
- El porcentaje va de 0 a 100, **nunca retrocede** dentro de una tanda o de una exportación y llega a 100 solo cuando termina. Si algo falla, la barra se detiene y se muestra el error (RF-70); un fallo de LibreOffice sigue siendo el aviso `sin_pdf` (RF-55) y la exportación termina con el .docx.
- Sin nada en marcha, la barra no se muestra.
- Accesible (RF-71): `role="progressbar"` con `aria-valuenow`, y el texto del paso también para lectores de pantalla.
- La línea de comandos no cambia: ya muestra `[2/9]` (RF-64).

### Casos de prueba de D44

| CP | Situación | Resultado esperado |
|---|---|---|
| CP-171 | Puesto con `otra: true`; otro sin el campo | El perfil carga; el segundo vale `otra: false` |
| CP-172 | 3 puestos principales y 3 `otra` | Experiencia con 3 (con tareas) y Otras experiencias con 3, una línea cada uno y sin tareas; cada sección del más reciente al más antiguo |
| CP-173 | Perfil sin puestos `otra` | No hay sección «Otras experiencias»; todo va en Experiencia |
| CP-174 | Tecnología con `area: frontend` | Error al cargar el perfil, con el campo `tecnologias[i].area` |
| CP-175 | Tecnologías de tres áreas | Una línea «Área: A, B, C» por área, en el orden de RF-80, sin nivel |
| CP-176 | Tecnología sin `area` | Sale en «Otras herramientas» |
| CP-177 | Oferta que pide Python (`cumple`) | Python primero dentro de su área; las áreas vacías no salen |
| CP-178 | Perfil con 40 tecnologías | Como máximo 30, y las relevantes entran antes que las demás |
| CP-179 | Competencia blanda relevante en una oferta | El CV no tiene sección de competencias blandas |
| CP-180 | `titular` y 4 tecnologías relevantes | Línea «titular \| T1 · T2 · T3» con 3; sin `titular`, sin línea |
| CP-181 | Proyecto con `tecnologias` | Bajo la fecha, una línea con sus nombres separados por comas, y después la descripción |
| CP-182 | Puesto desde `2026-11` sin `hasta` | «nov 2026 – actualidad»; en inglés, «Nov 2026 – Present» |
| CP-183 | Proyecto con `anio: 2026` y `mes: 11`; otro sin `mes` | «nov 2026» y «2026» |
| CP-184 | Tres certificaciones, una relevante; y otro caso sin ninguna relevante | Solo la relevante; sin relevantes, no hay sección |
| CP-185 | CV completo | Secciones en el orden de RF-49 |
| CP-186 | CV completo | Todo texto del CV (salvo títulos, titular y resumen) aparece en el perfil (CP-118 sigue vigente) |
| CP-187 | Tanda de 2 ofertas: la 1.ª terminada y la 2.ª con 2 pasos hechos | 70 % |
| CP-188 | Oferta en la 2.ª redacción de la carta | El porcentaje no baja y el texto dice «redacción 2 de 3» |
| CP-189 | Cola vacía | La API no devuelve progreso y la barra no se muestra |
| CP-190 | Exportación sin carta alternativa, con 2 pasos hechos | 4 pasos en total y 50 % |
| CP-191 | Exportación con carta alternativa | 6 pasos en total |
| CP-192 | `soffice` no disponible | La barra termina, aviso `sin_pdf` y se guarda el .docx |
| CP-193 | La barra en la web | Tiene `role="progressbar"` con `aria-valuenow` y el texto del paso |

### Decisiones del bloque 7 (2026-12-15)
1. **Dos secciones de experiencia por un campo `otra`** en cada puesto, fijo para todas las ofertas: es lo más sencillo y lo que pidió el usuario. Si más adelante hay ofertas de otro sector, se puede decidir por oferta.
2. **Competencias técnicas por áreas, sin niveles**, como el CV de referencia. Las competencias blandas salen del CV porque, filtradas por la oferta, quedaban solas.
3. **Barra por pasos, no por tiempo.** Una barra por tiempo exigiría adivinar cuánto tarda el modelo, y se equivocaría. La barra va a saltos, pero dice la verdad, y el tiempo transcurrido evita que parezca colgada.
4. **Añadidos por Claude, para confirmar al aprobar la especificación:** (a) solo se muestran las certificaciones relevantes, para que las de PRL no aparezcan en un CV de desarrollo; (b) fechas con el mes en letras también en los proyectos, para que todo el CV sea coherente; (c) tope de 30 tecnologías, porque con áreas caben más que en una lista plana de 15.

## Bloque 8. Enfoques del CV por oferta (D46, 2026-12-15)

Un mismo perfil sirve para ofertas de sectores distintos. El **enfoque** decide el titular, qué puestos van primero, qué secciones salen y en qué orden, y qué competencias se proponen. Se mantiene D34: el CV lo arma el código con datos del perfil. La única excepción son las competencias sugeridas que el usuario marca (RF-87).

### RF-83. Enfoques en el perfil
- `perfil.yaml` admite `enfoques` (opcional): una lista con estos campos.

| Campo | Obligatorio | Valor | Por defecto |
|---|---|---|---|
| `id` | sí | texto sin espacios, único entre los enfoques | — |
| `nombre` | sí | texto para el desplegable | — |
| `titular` | no | texto de la línea bajo el nombre | sin titular |
| `palabras_clave` | no | lista de textos | `[]` |
| `contar_tecnologias` | no | booleano (RF-85) | `false` |
| `principales` | no | lista de etiquetas de puestos (RF-84) | `[]`: todos los puestos juntos |
| `secciones` | no | lista ordenada de claves de sección | el orden de RF-49 |
| `tecnologias` | no | `todas`, `relevantes` o `ninguna` | `todas` |
| `competencias_sugeridas` | no | lista de textos (RF-87) | `[]` |

- Claves de sección válidas: `formacion`, `tecnologias`, `competencias`, `proyectos`, `experiencia`, `otras`, `certificaciones` e `idiomas`. La cabecera y el resumen van siempre primero y no se listan. Una sección que no está en `secciones` no sale.
- **Errores al cargar el perfil** (con el campo, como RF-18): `id` repetido, clave de sección desconocida o repetida, valor de `tecnologias` distinto de los tres y campo desconocido.
- **Enfoque `general`**: si el perfil no define un enfoque con `id: general`, la app añade uno con nombre «General», sin titular, sin `principales` (todos los puestos juntos), `secciones` `experiencia, competencias, formacion, tecnologias, certificaciones, idiomas`, `tecnologias: relevantes` y estas competencias sugeridas: trabajo en equipo, puntualidad, organización, responsabilidad, capacidad de aprendizaje y comunicación. Si el perfil define `general`, se usa el suyo.
- **Perfil sin `enfoques`** (compatibilidad): el CV sale exactamente como en D44 (`otra`, `contacto.titular`, orden de RF-49), sin desplegable de enfoque ni competencias sugeridas. El titular sigue siendo editable (RF-86).
- Con `enfoques`, el campo `otra` de los puestos y `contacto.titular` no se usan (aviso de RF-88).
- Ejemplo:

```yaml
enfoques:
  - id: desarrollo
    nombre: Desarrollo de software
    titular: Desarrollador de software
    palabras_clave: [desarrollador, programador, software, frontend, backend]
    contar_tecnologias: true
    principales: [desarrollo]
    secciones: [formacion, tecnologias, proyectos, experiencia, otras, certificaciones, idiomas]
  - id: operario
    nombre: Operario y logística
    palabras_clave: [almacén, mozo, picking, packing, carretilla, logística, operario]
    principales: [operario, electricidad]
    secciones: [experiencia, otras, competencias, formacion, certificaciones, idiomas]
    tecnologias: ninguna
    competencias_sugeridas: [Trabajo en equipo, Puntualidad, Seguir procedimientos de seguridad]
```

### RF-84. Etiquetas en los puestos
- `Experiencia` admite `etiquetas` (lista de textos, por defecto vacía).
- Con un enfoque que tiene `principales`: los puestos con alguna de esas etiquetas van en **Experiencia** (con tareas, RF-52) y los demás en **Otras experiencias** (una línea, RF-79).
- Con un enfoque sin `principales`: todos los puestos van en **Experiencia**, del más reciente al más antiguo, con tareas y la regla del puesto antiguo compacto (RF-52). No hay «Otras experiencias».
- Si la sección `otras` no está en `secciones` del enfoque, los puestos que irían ahí no salen.
- En la revisión, quitar y añadir puestos sigue funcionando (RF-59); cada puesto vuelve a la sección que le toca según el enfoque.

### RF-85. Detección del enfoque
- Para cada enfoque definido (no el `general` añadido por la app) se calcula una **puntuación**:
  - **3 puntos** si alguna palabra clave aparece en el `puesto` de la oferta.
  - **1 punto por cada requisito** de la oferta (en cualquier estado) cuyo texto contiene alguna palabra clave.
  - Con `contar_tecnologias: true`, **1 punto por cada requisito** que está respaldado por una tecnología del perfil o cuyo texto aparece en `data/vocabulario_tecnologias.txt`. Un requisito que ya sumó por palabra clave no suma dos veces.
- Las palabras se comparan normalizadas (sin tildes ni mayúsculas) y como palabras completas (D26).
- Gana la puntuación más alta. Si hay empate, gana el que va antes en el perfil. Si todos tienen 0, se usa `general`.
- El enfoque detectado y su puntuación se guardan con el CV (RF-56). La detección es una función pura y no llama al LLM.

### RF-86. Elegir enfoque y titular en la revisión
- En la pestaña CV, un desplegable **Enfoque** con todos los enfoques (incluido `general`). El detectado aparece marcado como «(detectado)».
- **Cambiar el enfoque vuelve a armar el CV** con las reglas de ese enfoque, sin llamar al LLM. Se pierden los elementos quitados o añadidos a mano (se pide confirmación si los hay). El resumen se mantiene; para rehacerlo con el nuevo enfoque están «Pedir cambios» y «Regenerar» (D45). Pasa a `en_revision`.
- «Regenerar» mantiene el enfoque elegido por el usuario. Si nunca se cambió, vuelve a detectarlo.
- **Titular**: un campo de texto con el titular del enfoque y una casilla **«Sin titular»**. El texto escrito por el usuario sustituye la línea entera, sin añadir tecnologías. Sin cambios, la línea se arma como en RF-81, y solo se añaden tecnologías si la sección `tecnologias` está en el enfoque y no es `ninguna`.
- El titular editado es texto del usuario: el guardián no lo comprueba (como el resto de ediciones, el texto final es suyo, RF-60).
- La carta y el resumen se redactan con el nombre del enfoque como orientación en el prompt («candidatura orientada a: Operario y logística»), sin cambiar sus reglas ni el guardián.

### RF-87. Sección «Competencias» y competencias sugeridas
- Vuelve la sección **Competencias** (en inglés *Skills*), pero solo cuando el enfoque la incluye en `secciones`. Lleva primero las competencias del perfil relevantes para la oferta y después las sugeridas que el usuario marque, como máximo `cv_max_competencias` (por defecto **8**), en una línea separada por comas.
- **Competencias sugeridas**: en la revisión se muestran las del enfoque, con casillas **sin marcar**. Solo las marcadas salen en el CV. No se marcan solas porque son afirmaciones sobre el usuario que el perfil no respalda.
- Se guardan con el CV de esa oferta (no en el perfil) y no son respaldo para la carta ni para el resumen: el guardián no las acepta como `ids`.
- Se omite la que ya está en el perfil con el mismo nombre o alias (normalizado).
- Si el enfoque no tiene `competencias` en `secciones`, no se muestran sugeridas.
- Sin enfoques en el perfil (RF-83, compatibilidad), no hay sección Competencias, como en D44.
- **Tecnologías según el enfoque**: `todas` (RF-80), `relevantes` (solo las que respaldan algún requisito `cumple` o `parcial`; sin ninguna, la sección no sale) o `ninguna` (la sección no sale aunque esté en `secciones`).

### RF-88. Comprobaciones de los enfoques al cargar el perfil
Son **avisos**, no errores: el perfil carga y la app funciona. Se muestran al arrancar `web` y `generar` y en la pantalla de Resultados.
- `etiqueta_sin_enfoque`: una etiqueta de un puesto que no está en los `principales` de ningún enfoque.
- `principal_sin_puestos`: una etiqueta de `principales` que no tiene ningún puesto.
- `enfoque_no_detectable`: un enfoque sin `palabras_clave` y sin `contar_tecnologias` (solo se puede elegir a mano). No aplica a `general`.
- `otra_ignorado` / `titular_ignorado`: hay `enfoques` y algún puesto tiene `otra: true`, o `contacto` tiene `titular`.
- `puesto_sin_etiquetas`: hay `enfoques` y un puesto sin etiquetas (en los enfoques con `principales` irá siempre a «Otras experiencias»).

### RF-89. Ejemplo para otros usuarios
- `data/ejemplos/perfil_ejemplo.yaml` (ficticio) gana `enfoques` con `desarrollo`, `operario`, `atencion_cliente`, `diseno_grafico` y `general`, y etiquetas en sus puestos.
- El README explica en pocas líneas cómo crear un enfoque propio.

### Cambios en requisitos anteriores
- **RF-49** (orden de secciones): con enfoques, el orden lo da `secciones` del enfoque.
- **RF-52**: se añade la regla de las competencias (RF-87); los demás límites no cambian.
- **RF-56** (salida del CV): se guardan también el enfoque detectado, su puntuación, el enfoque elegido, el titular editado (o «sin titular») y las competencias sugeridas marcadas.
- **RF-79**: «Elegir qué puestos son "otra" según el tipo de oferta queda fuera de este alcance» deja de valer: ahora lo hace el enfoque.
- **CP-186** (todo el texto del CV está en el perfil): pasa a «salvo títulos, titular editado, resumen y competencias sugeridas marcadas».

### Casos de prueba de D46

| CP | Situación | Resultado esperado |
|---|---|---|
| CP-194 | Perfil sin `enfoques` | El CV sale igual que con D44 (mismos ids, secciones y textos que antes del cambio) |
| CP-195 | Dos enfoques con el mismo `id` | Error al cargar, con el campo `enfoques[i].id` |
| CP-196 | Enfoque con `secciones: [experiencia, fotos]` | Error al cargar, con el campo `enfoques[i].secciones` |
| CP-197 | Enfoque con `tecnologias: algunas` | Error al cargar, con el campo |
| CP-198 | Perfil con enfoques y sin `general` | La lista de enfoques incluye «General» con los valores de RF-83 |
| CP-199 | Perfil que define su propio `general` | Se usa el del perfil |
| CP-200 | Oferta «Mozo/a de almacén» con requisitos almacén, picking, PDA | Detectado `operario` |
| CP-201 | Oferta de desarrollador con requisitos Python y React | Detectado `desarrollo` (puesto + tecnologías) |
| CP-202 | Oferta que no coincide con ninguna palabra clave | Detectado `general` |
| CP-203 | Empate entre dos enfoques | Gana el que va antes en el perfil |
| CP-204 | Palabra clave «almacén» y requisito «ALMACEN» | Coincide (normalizado) |
| CP-205 | Palabra clave «pda» y requisito «pdas avanzadas» | No coincide (palabra completa) |
| CP-206 | Enfoque `operario` con `principales: [operario, electricidad]` | Electricista en Experiencia con tareas; los puestos `desarrollo` en Otras experiencias, en una línea |
| CP-207 | Enfoque sin `principales` | Todos los puestos en Experiencia, del más reciente al más antiguo; sin Otras experiencias |
| CP-208 | Enfoque sin `proyectos` en `secciones` | El CV no tiene Proyectos |
| CP-209 | Enfoque con `secciones` en otro orden | Las secciones salen en ese orden, tras cabecera y resumen |
| CP-210 | `tecnologias: relevantes` y oferta sin tecnologías relevantes | Sin sección Competencias técnicas |
| CP-211 | `tecnologias: ninguna` con `tecnologias` en `secciones` | Sin sección Competencias técnicas |
| CP-212 | Enfoque sin titular | Sin línea de titular |
| CP-213 | Titular editado «Mozo de almacén» | La línea es exactamente ese texto, sin tecnologías; se mantiene al aprobar y exportar |
| CP-214 | Casilla «Sin titular» | No hay línea de titular en la vista previa ni en el .docx |
| CP-215 | Cambiar el enfoque de `desarrollo` a `operario` en la revisión | CV rearmado con las reglas de `operario`; el resumen no cambia; no se llama al LLM; estado `en_revision` |
| CP-216 | Cambiar el enfoque con un elemento quitado a mano | Pide confirmación; tras confirmar, la selección manual se pierde |
| CP-217 | Competencias sugeridas sin marcar | No salen en el CV |
| CP-218 | Dos sugeridas marcadas y una competencia relevante del perfil | Sección Competencias con la del perfil primero y las dos marcadas; como máximo 8 |
| CP-219 | Sugerida «Trabajo en equipo» y competencia del perfil con alias «trabajo en equipo» | No se repite en las sugeridas |
| CP-220 | Frase de la carta con el id de una sugerida marcada | El guardián la rechaza (id inexistente, G1) |
| CP-221 | Perfil con un puesto con etiqueta `cocina` que ningún enfoque usa, `otra: true` y enfoque sin palabras clave | Carga con avisos `etiqueta_sin_enfoque`, `otra_ignorado` y `enfoque_no_detectable` |

### Decisiones del bloque 8 (2026-12-15)
1. **Enfoques en el perfil, no en el código ni en la configuración**: son datos de cada persona, como sus puestos. Así cualquiera configura los suyos sin tocar nada más.
2. **Detección por palabras clave**: es rápida, se puede probar y se entiende por qué eligió un enfoque. Si falla, el desplegable lo corrige en un clic.
3. **Competencias sugeridas sin marcar por defecto**: la app no afirma nada sobre el usuario que él no confirme (D3, D34).
4. **Añadidos por Claude, para confirmar al aprobar la especificación:** (a) la carta y el resumen reciben el nombre del enfoque como orientación; (b) cambiar el enfoque no rehace el resumen solo (para no llamar al LLM sin pedirlo); (c) el `general` por defecto con `tecnologias: relevantes` y sin proyectos; (d) la sección Competencias vuelve, pero solo en los enfoques que la piden.

---

## Bloque 9. Ajuste del guardián tras la pasada de prueba (D48, T42)

Origen: la pasada única de T33 incumplió los cinco objetivos de RF-77 (19 afirmaciones sin respaldo sin aviso, 87,5 % de cartas `fallida`, calidad 2,96, 3,44 bloqueos injustos por carta). Dos fallos opuestos: el guardián **bloquea frases correctas** (G4 por alias, G5 por cifras de la oferta) y **deja pasar frases inventadas** (experiencia o formación que no está en el perfil). Los CP usan datos ficticios (RF-72).

### RF-90. Alias débiles en G4
- Los elementos del perfil admiten `alias_debil: [...]` (opcional, lista de textos). Un **alias débil** es una palabra o expresión genérica que además es el nombre de otra cosa (por ejemplo «plataforma», «datos», «IA», «SQL»).
- G4 solo bloquea con el **nombre** y los `alias` normales. Un alias débil que aparece en una frase cuyo elemento no está en los `ids` **no bloquea**: da el aviso `alias_dudoso` (no bloqueante) con el elemento y la palabra.
- Si el término que coincide es también nombre o alias de un elemento que **sí** está en los `ids` (o en las tecnologías de un proyecto citado), no hay error ni aviso: la frase ya lo respalda.
- Un `alias_debil` repetido en dos elementos, o igual a un `alias` normal, es un error del perfil al cargarlo. Los perfiles sin `alias_debil` funcionan igual que antes, salvo por la regla del punto anterior.
- Ejemplo para otros usuarios en `data/ejemplos/perfil_ejemplo.yaml`.

### RF-91. Cifras de la oferta en G5
- Un número que **no** va seguido de «años» o «years» (cifras de empresa, porcentajes, fechas) se admite si aparece en el texto de la oferta. Los números que no estén ni en los datos de los `ids` ni en la oferta siguen bloqueando.
- Los **años de experiencia** no cambian: se comparan con los datos del perfil, redondeando hacia abajo (RF-44). Que la oferta pida «2 años» no permite afirmar 2 años si los `ids` citados no los alcanzan.
- G5 reconoce «un año», «una año» y «un par de años» como número (hoy no los detecta, y una frase «más de un año de experiencia en X» pasa sin comprobar).

### RF-92. Experiencia, formación y titulación sin dato (G9 y G10)
- **G9 `afirmacion_sin_dato`** (bloqueante, código). Si una frase contiene «experiencia», «formación», «formado», «titulado», «título», «estudios» o «conocimientos» (y sus equivalentes en inglés) seguidos de «en», «con», «de» o «sobre» y un grupo de palabras, las palabras de contenido de ese grupo deben aparecer en los datos de algún `id` de la frase (nombre, alias, evidencia, tareas, descripción), o en el vocabulario de tecnologías si es una tecnología del perfil. Si no, error: «afirma experiencia o formación en X sin dato en los ids».
- **G10 `titulacion`** (bloqueante, código). Las palabras de nivel de titulación («grado medio», «grado superior», «FP», «ciclo», «bachillerato», «grado», «máster», «licenciatura», «doctorado» y equivalentes en inglés) deben aparecer en los datos de algún `id` de la frase. «Grado medio» no se acepta si el perfil dice grado superior.
- **Tipo del id.** «Formado en X» o «titulado en X» exige que al menos un `id` sea una formación; un id de experiencia laboral no respalda una formación (el título de un puesto no es un título académico).
- Los dominios no tecnológicos que hoy no están en el vocabulario («logística», «ciberseguridad», «ciencia de datos», «ERP»…) los cubre G9 sin ampliar el vocabulario.
- Cada caso de la pasada de prueba que llegó sin aviso se convierte en un CP ficticio (CP-228 a CP-233).

### RF-93. Cartas cortas tras quitar frases
- Si tras quitar frases (RF-46) la carta queda entre 100 y 149 palabras, el estado es `requiere_revision` con el aviso `corta`, en lugar de `fallida`: el usuario decide en la web. Por debajo de 100 palabras, o sin ninguna frase con `ids`, sigue siendo `fallida`.
- Las otras reglas de RF-46 no cambian.

### RF-94. Empresa desconocida y respuestas sin formato válido
- Si la empresa de la oferta es «Desconocida» (sin nombre), ni la carta ni el resumen reciben ese nombre. El prompt le indica que no la nombre («su empresa», «el equipo»), y no aparece el aviso `sin_empresa`.
- Si el LLM devuelve tres veces seguidas un JSON que no valida, el aviso incluye la causa de cada intento (respuesta vacía, JSON cortado, campo ausente). En T42 se reproduce con la oferta de la prueba y, si Ollama admite salida estructurada con esquema, se usa; si no, se anota la causa en `specs/revision_fase2.md`.

### RF-95. Cómo se mide el ajuste
- Se ajusta **solo con el conjunto de desarrollo** (RF-73): `generar` sobre él, juicio de Claude (RF-75) y repetir hasta cumplir RF-77 o hasta que la mejora se estanque.
- Después se hace **una sola pasada** sobre el conjunto de prueba. Esa prueba **ya no es limpia**: los fallos que motivan este bloque salieron de ella, así que el informe lo dice (como con la extracción en D37, 2.ª).
- Los objetivos de RF-77 no cambian. Si algún objetivo no se alcanza, el informe lo dice y propone qué hacer; no se modifican los objetivos para que salgan.

### RF-96. Sin identificadores internos en el texto
- Los `id` del perfil nunca aparecen en el texto de la carta ni del resumen. El código quita los paréntesis o corchetes que solo contienen `id` del perfil antes de guardar la frase, y el guardián bloquea (G1 `formato`) una frase que siga conteniendo un `id` con guion o guion bajo que no sea una palabra normal.

### Casos de prueba del bloque 9
| N.º | Caso | Resultado esperado |
|---|---|---|
| CP-222 | Frase con `ids: [python]` que dice «plataforma web» y el perfil tiene `alias_debil: [plataforma]` en otra tecnología | Sin error; aviso `alias_dudoso` |
| CP-223 | Igual, pero con el **nombre** de esa otra tecnología en la frase | G4 `sin_respaldo` |
| CP-224 | Alias débil que también es alias de un elemento citado en `ids` | Sin error y sin aviso |
| CP-225 | Perfil con el mismo `alias_debil` en dos elementos | Error al cargar el perfil |
| CP-226 | Frase «La empresa factura 400 millones», `ids` sin esa cifra, y la oferta contiene «400 millones» | Sin error de G5 |
| CP-227 | Frase «Tengo 2 años de experiencia en X»; la oferta pide 2 años y los `ids` dan 1 | G5 `numero` |
| CP-228 | «Tengo más de un año de experiencia en X» y los `ids` no tienen años | G5 `numero` (reconoce «un año») |
| CP-229 | «Tengo experiencia en logística» y los `ids` no hablan de logística | G9 `afirmacion_sin_dato` |
| CP-230 | «Tengo experiencia en logística» y un `id` tiene «logística» en sus tareas | Sin error de G9 |
| CP-231 | «Titulado en grado medio» y el perfil dice grado superior | G10 `titulacion` |
| CP-232 | «Formado en cartonaje» con el id de un puesto de trabajo con ese nombre | G9 por tipo: no hay `id` de formación |
| CP-233 | Resumen de CV con una frase que cita un puesto como si fuera una formación | G9 por tipo; la frase se quita con aviso |
| CP-234 | Carta de 120 palabras tras quitar una frase | `requiere_revision` con aviso `corta` |
| CP-235 | Carta de 80 palabras tras quitar frases | `fallida` |
| CP-236 | Oferta con empresa «Desconocida» | El prompt no recibe el nombre; sin aviso `sin_empresa` |
| CP-237 | Frase «… customer-facing roles (atencion-cliente).» y `atencion-cliente` es un `id` | La frase se guarda sin el paréntesis |

### Decisiones del bloque 9 (2026-12-15, a confirmar por el usuario)
1. **Alias débiles en el perfil** y no una lista fija en el código: lo que es ambiguo depende de cada perfil. Contrapartida: el usuario revisa su `perfil.yaml` (Hito K).
2. **Los años de experiencia siguen estrictos**: es el dato más fácil de inflar y el más dañino.
3. **G9 y G10 como código**, no como LLM: son deterministas y se pueden probar. Pueden dar falsos positivos con paráfrasis; si los dan, la frase se corrige en la redacción siguiente o se quita con aviso.
4. **Carta corta no es fallida** entre 100 y 149 palabras: mejor una carta corta y veraz para revisar que ninguna.

---

## Bloque 10. Entrada de ofertas sin cabecera y desde la web (D49, T43 y T44)

Motivo: escribir `=== EMPRESA: … ===` delante de cada oferta es demasiado trabajo. Amplía RF-02 y RF-05 (`requisitos.md`).

### RF-97. Ofertas separadas con una línea de guiones
- Si el texto **no tiene ninguna** cabecera `=== EMPRESA: … ===`, cada línea formada solo por **5 guiones o más** (con o sin espacios alrededor) separa una oferta de la siguiente. Los bloques vacíos se ignoran. Las ofertas se numeran desde 1.
- Sin cabeceras y sin líneas de guiones, todo el texto es **una sola oferta**.
- Si hay alguna cabecera, se usa el formato de siempre y las líneas de guiones son texto normal.
- La línea `URL:` (RF-03) y las validaciones de RF-06 se aplican igual a cada bloque.

### RF-98. Nombre de la empresa sin cabecera
- Al separar, la empresa queda como «Desconocida».
- Al evaluar, el LLM recibe una pregunta corta aparte (no cambia el prompt de extracción): cuál es la empresa que ofrece el puesto. La respuesta solo se acepta si **aparece literalmente en el texto** de la oferta; si no, se queda «Desconocida».
- El usuario puede corregir el nombre en la web antes de generar la carta. «Desconocida» nunca se escribe en la carta (RF-94).

### RF-99. Pantalla «Nuevas ofertas»
- Un área de texto donde pegar una o varias ofertas, separadas con líneas de guiones (RF-97).
- Botón **Separar**: muestra cuántas ofertas hay y, de cada una, su primera línea, el número de caracteres y sus avisos. No usa el LLM.
- Botón **Evaluar**: evalúa en segundo plano con el perfil de la sesión y el modo de comparación de la configuración, con barra de progreso (RF-82). Guarda el `evaluacion_*.json` y `.md` en la carpeta de `--salida`, como `evaluar`, y al terminar abre esa sesión en la pantalla de Resultados.
- Antes de empezar se comprueba Ollama (RF-70). Sin perfil, sin texto o con otra evaluación o generación en marcha, no se puede evaluar y se explica por qué.
- El texto pegado solo se guarda en la carpeta de `--salida`, en el equipo del usuario. No sale a ningún servicio (D3).
- API: `POST /api/separar` y `POST /api/evaluar`; el progreso va por `GET /api/cola`.

### Casos de prueba del bloque 10
| N.º | Caso | Resultado esperado |
|---|---|---|
| CP-238 | Texto sin cabeceras con 2 líneas de guiones y 3 bloques | 3 ofertas, números 1 a 3, empresa «Desconocida» |
| CP-239 | Líneas de guiones seguidas o al final del texto | No crean ofertas vacías |
| CP-240 | Texto sin cabeceras ni guiones | Una sola oferta |
| CP-241 | Texto con cabeceras y una línea de guiones dentro de una oferta | Formato de siempre; la línea es parte del texto |
| CP-242 | Línea de 4 guiones o línea «----- texto» | No separa |
| CP-243 | El LLM responde una empresa que aparece en el texto | Se usa |
| CP-244 | El LLM responde una empresa que no aparece, o falla | «Desconocida», sin detener la evaluación |
| CP-245 | `POST /api/separar` con 3 ofertas | Lista de 3 sin llamar al LLM |
| CP-246 | `POST /api/evaluar` correcto | Progreso, JSON y Markdown en la carpeta y sesión nueva abierta |
| CP-247 | Evaluar sin perfil, con texto vacío, con Ollama caído o con otra tarea en marcha | Error claro y no se encola nada |
| CP-248 | Corregir el nombre de la empresa en la web | La carta usa el nombre corregido |


## Bloque 11: textos fijos y CV en 1 página (D50)

- **RF-100** El perfil admite `textos` (`saludo`, `saludo_sin_empresa`, `apertura`, `cierre`, `despedida`, cada uno con `es` y `en`; `presentacion` y `resumen`, por id de enfoque, con `es` y `en`) y, en cada proyecto, `cv` y `carta` opcionales con `es` y `en`. Sin `textos`, el comportamiento es el anterior.
- **RF-101** Con `textos`, la carta es: saludo, apertura, presentación del enfoque (si no hay, la de `desarrollo`), hasta 2 proyectos con `carta` (solo si el enfoque lleva proyectos) y cierre, más despedida. `{puesto}` y `{empresa}` se sustituyen; con empresa vacía o «Desconocida» se usa `saludo_sin_empresa`. Idioma: `en` si la oferta está en inglés; si no, `es`. No se llama a Ollama, no pasa el guardián, no hay mínimo de palabras ni carta alternativa y queda `lista`. Se puede editar, aprobar, descartar y reabrir; «Pedir cambios» no está disponible y se explica por qué. El resumen del CV sale de `resumen` (sin texto para ese enfoque, no hay resumen).
- **RF-102** Puntos de un proyecto: por cada tecnología suya que respalde un requisito `cumple` o `parcial`, o cuyo `nombre` aparezca como palabra en el texto de la oferta (distinguiendo mayúsculas), 1 punto; 2 si respalda un requisito obligatorio. Orden: más puntos; a igualdad, más reciente. Vale para la carta y el CV.
- **RF-103** Con `textos`, el CV lleva 3 proyectos con la descripción `cv` del idioma (si falta, `descripcion` y un aviso), como máximo 2 tareas por puesto y 18 tecnologías (las relevantes primero).
- **RF-104** Con `textos`, el CV exportado cabe en 1 página: maquetación compacta y, si el PDF aún tiene más de una, se recorta en este orden hasta que quepa: líneas de tecnologías de los proyectos, tecnologías no relevantes, tareas a 1 por puesto, tercer proyecto. Si ni así cabe, se avisa. Sin LibreOffice no se puede comprobar y se avisa como hasta ahora.

| CP | Comprobación |
|---|---|
| CP-249 | Un perfil sin `textos` genera igual que antes. |
| CP-250 | Con `textos`, generar una carta no llama al modelo y queda `lista`, sin alternativa. |
| CP-251 | Oferta en inglés usa los textos `en`; sustituye `{puesto}` y `{empresa}`. |
| CP-252 | Empresa «Desconocida»: saludo sin empresa y la palabra no aparece en la carta. |
| CP-253 | Enfoque sin proyectos: carta sin proyectos, con su presentación. |
| CP-254 | El proyecto con más tecnologías de la oferta sale primero; una obligatoria vale doble; empate por fecha. |
| CP-255 | «to express my interest» en la oferta no cuenta como la tecnología Express. |
| CP-256 | CV con 3 proyectos y sus descripciones cortas; aviso si falta una. |
| CP-257 | CV demasiado largo: se recorta en el orden de RF-104 hasta 1 página; aviso si no cabe. |
| CP-258 | «Pedir cambios» en modo textos fijos se rechaza con un mensaje claro y la web no lo ofrece. |
| CP-259 | Cambiar el enfoque rehace carta, resumen y CV con sus textos. |
| CP-260 | Una clave desconocida en `textos`, `cv` o `carta` es un error de perfil con su ubicación. |

## Bloque 12: CV más completo, con color y en inglés (D51)

Solo con `textos`. Sustituye a RF-103 y RF-104 donde se contradigan.

- **RF-105** `proyectos[].cv.es` y `.en` admiten un texto o una lista de puntos.
- **RF-106** Campo opcional `en` para los CV en inglés: `proyectos[].en.nombre`; `experiencia[].en.{puesto, tareas, empresa}` (tareas en el mismo orden y número que en español); `formacion[].en.titulo`; `certificaciones[].en.nombre`; `idiomas[].en.{nombre, nivel}`; `competencias[].en.nombre`; `enfoques[].en.titular`; `contacto.en.{titular, ciudad}`. En una oferta en inglés se usan; si falta alguno de lo que sale en el CV, va en español y un aviso dice cuáles.
- **RF-107** El CV usa la versión más completa que quepa en 1 página. De partida: 4 proyectos con 2 puntos, 3 tareas por puesto y 24 tecnologías. Si sobra sitio se añade, en orden: tercer punto de los proyectos y un quinto proyecto. Si no cabe se recorta, en orden: tercer punto, quinto proyecto, líneas de tecnologías de los proyectos, tecnologías no relevantes, segundo punto, tareas a 1, cuarto proyecto. Siempre quedan al menos 3 proyectos; si ni así cabe, se avisa.
- **RF-108** Diseño en color apto para ATS (una columna, texto real, sin tablas, imágenes ni cuadros de texto): nombre grande y títulos de sección en azul, nombre de proyecto y puesto en negrita, tecnologías en cursiva, fechas alineadas a la derecha, enlaces en azul y sin `https://`.

| CP | Comprobación |
|---|---|
| CP-261 | `cv` como texto y como lista salen bien; la lista, en puntos. |
| CP-262 | Oferta en inglés: puesto, tareas, formación, idiomas y titular en inglés. |
| CP-263 | Falta una traducción: sale en español y el aviso la nombra. `tareas` en `en` con otro número es un error de perfil. |
| CP-264 | Con sitio de sobra salen 5 proyectos con 3 puntos; con poco, se recorta en orden hasta 1 página. |
| CP-265 | El DOCX tiene los estilos de RF-108 y ninguna tabla ni imagen; los enlaces no llevan `https://`. |
| CP-266 | Sin `textos`, el CV es como antes. |

- **RF-109** (D52) `proyectos[].destacado: true` (opcional, solo con `textos`): el proyecto sale siempre en el CV de los enfoques con proyectos. Manda la tecnología (RF-102): a igualdad de puntos va antes el destacado, y si otros puntúan más, el destacado baja como mucho al tercer puesto. En la carta sigue el mismo orden, así que solo aparece si queda entre los primeros. Con más de 3 destacados entran los primeros según RF-102.
- **RF-110** (D53) Formación: `desde`, `hasta` (`AAAA` o `AAAA-MM`) y `ciudad` opcionales (`en.ciudad` para inglés). Con `desde` la fecha sale como «inicio – fin»; sin él, `anio`. Con `textos`, título, centro y ciudad van en negrita.

| CP | Comprobación |
|---|---|
| CP-267 | Destacado sin tecnologías en común: segundo si solo otro coincide; tercero si coinciden dos o más. |
| CP-268 | Formación con `desde`, `hasta` y `ciudad`: rango con o sin mes y línea en negrita; sin `desde`, el año. |

## Bloque 13. «Mis proyectos» y arranque sencillo (D54, T46 y T44)

Estado: **aprobado por el usuario (2026-12-17)**. Sirve para mantener los proyectos sin editar `perfil.yaml` y para usar la app sin comandos largos.

### RF-111. Pantalla «Mis proyectos»
- Lista los proyectos del perfil de la sesión (nombre, mes y año, destacado) y permite añadir, editar y borrar. Borrar pide confirmación.

### RF-112. Campos de un proyecto
- Nombre (y en inglés), año, mes (opcional), enlace (opcional), descripción, puntos del CV en español e inglés (uno por línea), párrafo de la carta en español e inglés, tecnologías y casilla «destacado».
- El `id` lo pone la app y no se muestra.

### RF-113. Tecnología nueva
- Las tecnologías se marcan de la lista del perfil. Se puede añadir una nueva indicando nombre, nivel y área; queda con la evidencia «Declarada por el usuario en la web» y la fecha.

### RF-114. Guardar sin estropear el perfil
- Solo cambia lo editado: el resto del fichero, incluidos los comentarios, queda igual.
- Antes de guardar se valida el perfil completo; si falla, no se escribe nada y se dice qué campo está mal.
- Se deja una copia del perfil anterior junto al original.
- Si el fichero cambió en disco desde que se cargó, no se guarda y se pide recargar.
- No se puede borrar un proyecto citado en un documento pendiente de aprobar.

### RF-115. Efecto de los cambios
- Lo que se genere después usa el perfil nuevo. Los documentos ya generados no cambian ni se regeneran solos.

### RF-116. Abrir la web sin evaluación previa
- `web` puede arrancar sin `--resultados`: abre la pantalla «Nuevas ofertas» (RF-99).

### RF-117. Abrir con doble clic
- Un fichero `abrir.bat` arranca la web y abre el navegador. Las rutas del perfil y de la carpeta de salida salen de un fichero local que no se sube al repositorio; el README explica cómo crearlo.

### Casos de prueba del bloque 13
| CP | Caso | Esperado |
|---|---|---|
| CP-269 | Añadir un proyecto | Aparece en la lista y en el perfil; el resto del fichero no cambia |
| CP-270 | Editar y borrar un proyecto | Solo cambia ese bloque; queda copia del anterior |
| CP-271 | Datos inválidos (sin nombre, mes 13, enlace a tecnología inexistente) | Error con el campo y el fichero intacto |
| CP-272 | El fichero cambió en disco | No se guarda; pide recargar |
| CP-273 | Borrar un proyecto de un documento pendiente | Se rechaza |
| CP-274 | Tecnología nueva | Se añade con su evidencia y queda marcada en el proyecto |
| CP-275 | `web` sin `--resultados` | Arranca en «Nuevas ofertas» |

## Bloque 14. Eliminar documentos exportados (D55, T48). Aprobado el 2026-12-18

### RF-118. Eliminar un exportado
- Cada oferta de «Documentos exportados» tiene un botón **Eliminar**, que pide confirmación y avisa de que se pierden los retoques hechos a mano en los archivos.
- Al confirmar se borran sus archivos (carta y CV, .docx y PDF) de la carpeta de salida y la oferta **vuelve a «en revisión»**, con su evaluación y su carta; al aprobarla se generan de nuevo.
- Si un archivo no se puede borrar (por ejemplo, abierto en Word), se responde 409 con su nombre, la oferta sigue aprobada y se puede reintentar.

| Caso | Entrada | Resultado |
|---|---|---|
| CP-276 | Eliminar una aprobada | Sin archivos, fuera de la lista, en revisión; se puede volver a aprobar |
| CP-277 | Eliminar una no aprobada o desconocida | 409 o 404, sin tocar nada |
| CP-278 | Un archivo no se puede borrar | 409 y la oferta sigue aprobada |
| CP-279 | Cancelar la confirmación | No se llama al servidor |
