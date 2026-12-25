# Evaluador de ofertas contra el CV

Evalúa ofertas de empleo contra un perfil profesional y muestra un semáforo (verde / ámbar / rojo / gris) con los huecos detectados. Funciona en local, con un LLM a través de [Ollama](https://ollama.com) y sin servicios de pago.

> **Estado:** fase 1 terminada. El programa separa las ofertas de un archivo de texto, extrae sus requisitos con el LLM, los compara con el perfil (modo `codigo` o `llm`) y calcula el semáforo. La salida va a la terminal y a dos archivos, JSON y Markdown.

## Pruébalo sin instalar nada

- **[Ver la demo](https://yucsan.github.io/evaluador-ofertas-cv-publico/):** la interfaz web con datos ficticios y respuestas grabadas del modelo.
- **[Pruébalo con tu oferta](https://github.com/Yucsan/evaluador-ofertas-cv-publico/issues/new?template=probar-oferta.yml):** abre una issue con el texto de una oferta y GitHub Actions la evalúa con el modelo real contra el perfil inventado (unos 3 minutos; lo que pegues es público).

Cómo están hechas: [`specs/demo.md`](specs/demo.md).

![Demo: ofertas evaluadas con su semáforo y puntuación](docs/capturas/demo-resultados.jpg)

*Ofertas evaluadas, con su semáforo. Datos ficticios.*

![Demo: oferta con los requisitos resaltados, la carta generada y los avisos del guardián](docs/capturas/demo-revision.jpg)

*Revisión: requisitos resaltados en la oferta, carta generada y avisos del guardián de veracidad. Datos ficticios.*

## Qué hace

1. **Separar.** Lee un `.txt` con varias ofertas y las separa por su cabecera, sin IA. Descarta las vacías y las duplicadas, y avisa de las que parecen cortadas.
2. **Extraer.** Envía cada oferta al LLM, que devuelve el puesto y los requisitos. Cada requisito lleva su cita literal, su tipo (`obligatorio` o `deseable`) y su categoría. El código comprueba que cada cita aparece de verdad en la oferta.
3. **Comparar.** Decide si el perfil cubre cada requisito: `cumple`, `parcial` o `hueco`. Nunca da un `cumple` sin un `id` real del perfil que lo respalde.
4. **Semáforo.** El código calcula la puntuación y el color con reglas fijas. El LLM nunca decide el color.

## Fases

- **Fase 1 (terminada):** separar, extraer, comparar y semáforo, desde la línea de comandos.
- **Fase 2:** redactar carta y resumen de CV con un guardián de veracidad y aprobación humana, desde la línea de comandos (`generar`) y una web local (`web`). Véase [Fase 2](#fase-2-cartas-y-cv-adaptados).

## Requisitos

- **Python 3.12 o superior.**
- **Ollama**, con el modelo `qwen3.5:9b` (unos 6,6 GB). Con una GPU de 8 GB funciona bien.
- Solo para separar ofertas (`separar`) no hace falta Ollama.

## Instalación en Windows (PowerShell 5.1)

Desde la carpeta del repositorio:

```powershell
# 1. Crear el entorno virtual (usa "python" si no tienes el lanzador "py")
py -m venv .venv

# 2. Activarlo
.\.venv\Scripts\Activate.ps1

# 3. Instalar el evaluador. [dev] añade pytest y ruff, para los tests
python -m pip install -e ".[dev]"
```

Si no vas a ejecutar los tests, basta con `python -m pip install -e .`.

**Si `Activate.ps1` da error** («la ejecución de scripts está deshabilitada en este sistema»), es la política de ejecución de PowerShell. Tienes dos opciones:

- Permitir los scripts locales solo para tu usuario:
  ```powershell
  Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
  ```
- O no activar el entorno y llamar siempre a su Python directamente:
  ```powershell
  .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
  .\.venv\Scripts\python.exe -m evaluador --help
  ```

En el resto del README, `python` es el Python del entorno: el de `.venv` activado o `.\.venv\Scripts\python.exe`.

**Ollama.** Instálalo desde [ollama.com](https://ollama.com) y descarga el modelo:

```powershell
ollama pull qwen3.5:9b
```

Ollama tiene que estar en marcha al ejecutar `evaluar`. Si no responde o falta el modelo, el programa lo dice y termina sin procesar nada.

### Linux y macOS

Es igual, cambiando los comandos del entorno:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
ollama pull qwen3.5:9b
```

## Uso

Hay dos comandos (la fase 2 añade `generar` y `web`, más abajo):

```
python -m evaluador separar OFERTAS.txt
python -m evaluador evaluar OFERTAS.txt --perfil PERFIL.yaml --salida CARPETA [opciones]
```

Con `--help` se ven todas las opciones: `python -m evaluador evaluar --help`.

### `separar`

Separa el archivo de ofertas y muestra un resumen. No usa el LLM. Sirve para comprobar el archivo antes de evaluarlo. No admite `--config`: el aviso de «posiblemente cortada» usa siempre el mínimo de 300 caracteres. `evaluar` sí aplica `minimo_caracteres_oferta` del TOML.

El resumen muestra cuántas ofertas son válidas y cuántas se descartan, una línea por oferta con sus avisos y los avisos generales del archivo. Termina con error si no queda ninguna oferta válida.

### `evaluar`

Hace los cuatro pasos y guarda los resultados.

| Opción | Obligatoria | Qué hace |
|---|---|---|
| `OFERTAS.txt` | Sí | Archivo de ofertas en UTF-8 |
| `--perfil PERFIL.yaml` | Sí | Perfil con el que se comparan las ofertas. No hay perfil por defecto |
| `--salida CARPETA` | Sí | Carpeta donde se guardan el JSON y el Markdown. Se crea si no existe |
| `--comparacion codigo\|llm` | No | Modo de comparación. Por defecto, la clave `comparacion` del TOML o `codigo` |
| `--modelo MODELO` | No | Modelo de Ollama. Por defecto, `qwen3.5:9b` |
| `--ollama-url URL` | No | URL de Ollama. Por defecto, `http://localhost:11434` |
| `--config CONFIG.toml` | No | Archivo de configuración opcional |

**Modos de comparación:**

- `codigo` (por defecto): el código busca en cada cita el nombre o los alias de los elementos del perfil, por palabras completas. Si encuentra alguno, el requisito es `cumple`; si no, `hueco`. Da `parcial` con dos reglas fijas: el nivel de idioma del perfil es menor que el que pide la oferta, o los años del perfil son menos que los que pide.
- `llm`: el LLM decide el estado de cada requisito con el perfil completo. Puede relacionar cosas que el código no ve. El código lo vigila: descarta los `id` que no existen, pasa a `hueco` un `cumple` o `parcial` sin respaldo y aplica las reglas de idiomas y años como tope. Hace una llamada más por oferta.

**Modelo y URL de Ollama.** Se eligen con esta precedencia (de más a menos):

- Modelo: `--modelo` > variable `OLLAMA_MODEL` > clave `modelo` del TOML > `qwen3.5:9b`.
- URL: `--ollama-url` > variable `OLLAMA_URL` > `http://localhost:11434`. La URL no se puede poner en el TOML.

En PowerShell, una variable se define así para la sesión actual: `$env:OLLAMA_MODEL = "qwen3.5:9b"`.

**Archivo `--config`.** Es un TOML opcional. Solo hace falta poner las claves que quieras cambiar:

```toml
modelo = "qwen3.5:9b"            # modelo de Ollama
comparacion = "codigo"           # "codigo" o "llm"
num_ctx = 8192                   # contexto del modelo, en tokens
num_predict = 3000               # tokens máximos de cada respuesta
max_caracteres_oferta = 16000    # una oferta más larga queda sin evaluar
max_intentos = 2                 # intentos por oferta si la respuesta no es válida
umbral_verde = 80
umbral_ambar = 50
valor_parcial = 0.5
max_huecos_verde = 1             # huecos obligatorios que admite el verde
categorias_eliminatorias = ["idioma", "formacion"]
minimo_caracteres_oferta = 300     # por debajo, aviso de «posiblemente cortada»
```

Los valores de arriba son los de por defecto. El TOML es estricto: una clave desconocida (por ejemplo, una errata como `umbral_verdee`), un tipo incorrecto o un valor fuera de rango dan error. `umbral_ambar` no puede ser mayor que `umbral_verde`.

### Archivo de ofertas

Es un `.txt` en UTF-8. En el formato habitual, cada oferta empieza con una cabecera y, si se quiere, una línea `URL:` justo debajo:

```
=== EMPRESA: Lumivex Analítica ===
URL: https://empleo.lumivex.example/ofertas/1450

Texto de la oferta, copiado tal cual...

=== EMPRESA: Tecnorrío Sistemas ===
Texto de otra oferta, sin URL...
```

- La línea `URL:` es opcional. Si está, tiene que empezar por `http://` o `https://`.
- El texto que haya antes de la primera cabecera se ignora, con un aviso.
- Conviene empezar cada oferta por el título del puesto, para que el LLM pueda extraerlo.
- Dos ofertas con la misma URL (sin contar los parámetros de seguimiento) son duplicadas: la segunda se descarta.

Hay un ejemplo en [`data/ejemplos/ofertas_ejemplo.txt`](data/ejemplos/ofertas_ejemplo.txt).

#### Sin cabeceras: ofertas separadas con guiones

Si el archivo no tiene **ninguna** cabecera `=== EMPRESA: … ===`, cada línea formada solo por 5 guiones o más separa una oferta de la siguiente. Sin líneas de guiones, todo el archivo es una sola oferta.

```
Texto de la primera oferta...
--------------
URL: https://empleo.lumivex.example/ofertas/1450
Texto de la segunda oferta...
```

- La línea `URL:` sigue siendo opcional y va al principio de su oferta.
- `separar` muestra la empresa como «Desconocida». `evaluar` hace al LLM una pregunta aparte y solo acepta el nombre si aparece literalmente en el texto de la oferta; si no, se queda «Desconocida».
- Si hay alguna cabecera, se usa el formato de siempre y las líneas de guiones son texto normal.

Hay un ejemplo en [`data/ejemplos/ofertas_guiones_ejemplo.txt`](data/ejemplos/ofertas_guiones_ejemplo.txt).

### Archivo de perfil

Es un YAML en UTF-8. Hay un ejemplo completo en [`data/ejemplos/perfil_ejemplo.yaml`](data/ejemplos/perfil_ejemplo.yaml). Tiene seis secciones:

| Sección | Campos propios |
|---|---|
| `tecnologias` | `nivel` (`basico`, `intermedio` o `avanzado`) y `anios` (opcional) |
| `experiencia` | `puesto`, `empresa`, `desde`, `hasta` (vacío si es el puesto actual) y `tareas` |
| `formacion` | `titulo`, `centro` y `anio` |
| `idiomas` | `nivel`: de `A1` a `C2`, o `nativo` |
| `certificaciones` | `emisor` y `anio` |
| `competencias` | Ninguno: habilidades blandas, carné de conducir, etc. |

Todos los elementos llevan además:

- `id`: identificador único en todo el perfil. Es lo que cita el informe como respaldo.
- `nombre`: cómo se llama.
- `alias` (opcional): otras formas de nombrarlo, por ejemplo `[python3]`. Ayudan al modo `codigo`, que busca por palabras completas.
- `evidencia`: **obligatoria**. De dónde sale el dato: un título, un puesto, un proyecto, un certificado o un enlace.

Solo se apunta lo que se tiene. Lo que falta sale como `hueco`. Si el perfil no es válido, el programa dice qué campo falla y termina sin procesar ofertas.

#### Enfoques del CV (opcional)

Un mismo perfil puede servir para ofertas de sectores distintos. Un **enfoque** decide el titular del CV, qué puestos van como experiencia principal, qué secciones salen y en qué orden, y qué competencias se proponen. Sin `enfoques`, el CV sale como siempre.

Para crear uno propio:

1. Añade `etiquetas` a tus puestos de `experiencia`, por ejemplo `etiquetas: [operario]`.
2. Añade a `enfoques` un elemento con `id` (sin espacios, único) y `nombre`, y rellena lo que necesites: `titular`, `palabras_clave` (si aparecen en el puesto o en los requisitos de la oferta, el enfoque se elige solo), `principales` (los puestos con esas etiquetas van en Experiencia con sus tareas y los demás en una línea, en «Otras experiencias»), `secciones` (las que salen, en orden), `tecnologias` (`todas`, `relevantes` o `ninguna`) y `competencias_sugeridas`.
3. Cada oferta se arma con el enfoque que mejor encaja, y en la revisión se puede cambiar. Si ninguno encaja se usa `general`, que la app añade si no defines el tuyo.

Las competencias sugeridas nunca salen solas: solo las que marques en la revisión. Al arrancar `web` o `generar`, la app avisa de las etiquetas sin enfoque, de los enfoques que no se pueden detectar, etc. El ejemplo completo está en [`data/ejemplos/perfil_ejemplo.yaml`](data/ejemplos/perfil_ejemplo.yaml).

### Textos fijos y CV en 1 página (opcional)

Si el perfil tiene `textos`, la carta y el resumen del CV se montan con textos que escribes tú: el modelo no redacta, no pasa el guardián y «Pedir cambios» no está disponible (se puede editar a mano). Ollama sigue haciendo la evaluación de las ofertas. Ejemplo con datos ficticios:

```yaml
textos:
  saludo: {es: "Hola, equipo de {empresa}:", en: "Dear {empresa} team,"}
  saludo_sin_empresa: {es: "Hola:", en: "Hello,"}
  apertura: {es: "Me presento al puesto de {puesto}.", en: "I am applying for the {puesto} role."}
  cierre: {es: "Quedo a la espera.", en: "I look forward to hearing from you."}
  despedida: {es: "Un saludo,", en: "Kind regards,"}
  presentacion:            # por id de enfoque; si falta, se usa la de `desarrollo`
    desarrollo: {es: "Soy desarrolladora ficticia.", en: "I am a fictional developer."}
  resumen:                 # por id de enfoque; si falta, el CV sale sin resumen
    desarrollo: {es: "Resumen ficticio.", en: "Fictional summary."}

proyectos:
  - id: proy-panel
    nombre: panel-ficticio
    evidencia: Repositorio ficticio
    descripcion: Descripción larga del panel.
    tecnologias: [react]   # ids de `tecnologias`
    anio: 2024
    cv: {es: "Panel corto.", en: "Short panel."}                          # descripción del CV (opcional)
    carta: {es: "Hice un panel ficticio.", en: "I built a fictional dashboard."}  # párrafo de la carta (opcional)
    destacado: true                                                      # sale siempre en el CV, como mucho tercero (opcional)
```

- En los textos con `{` hay que usar comillas. La carta añade la firma con `contacto.nombre`.
- El idioma es `en` si la oferta está en inglés y `es` en el resto de casos. Sin nombre de empresa (o «Desconocida») se usa `saludo_sin_empresa`.
- Los proyectos se ordenan por las tecnologías de la oferta (las obligatorias valen doble) y después por fecha: hasta 2 en la carta y entre 3 y 5 en el CV.

#### El CV: hasta 1 página, en color y en inglés

`cv` admite un texto o una lista de puntos. Para las ofertas en inglés, cada elemento admite un campo `en` opcional:

```yaml
contacto:
  nombre: Marta Ejemplo Quiroga
  ciudad: Ciudad Ficticia
  en: {titular: Fictional developer, ciudad: Fictional City}
proyectos:
  - id: proy-panel
    # ... lo demás, como arriba
    cv:
      es: [Primer punto ficticio., Segundo punto ficticio., Tercer punto ficticio.]
      en: [First fictional point., Second fictional point., Third fictional point.]
    en: {nombre: fictional-dashboard}
experiencia:
  - id: exp-dev
    # ...
    tareas: [Tarea ficticia uno., Tarea ficticia dos.]
    en:
      puesto: Developer
      empresa: Own projects        # opcional; sin ella sale `empresa` tal cual, sin aviso
      tareas: [Fictional task one., Fictional task two.]   # mismo orden y número que `tareas`
formacion:
  - {id: form-1, nombre: Grado, evidencia: Diploma, titulo: Grado ficticio, centro: Universidad Ficticia, anio: 2015,
     en: {titulo: Fictional degree}}
certificaciones:
  - {id: cert-1, nombre: Certificado ficticio, evidencia: Diploma, emisor: Academia Ficticia, anio: 2020,
     en: {nombre: Fictional certificate}}
idiomas:
  - {id: id-es, nombre: Español, evidencia: Lengua materna, nivel: nativo, en: {nombre: Spanish, nivel: Native}}
competencias:
  - {id: comp-1, nombre: Trabajo en equipo, evidencia: Proyectos, en: {nombre: Teamwork}}
enfoques:
  - id: desarrollo
    nombre: Desarrollo de software
    titular: Desarrolladora de software
    en: {titular: Software developer}
```

- Si falta una traducción de algo que sale en el CV, va en español y un aviso dice cuál (también los nombres propios: se puede repetir el mismo en `en`). `nivel` solo hace falta para `nativo`. Las competencias sugeridas que marques en la revisión no tienen traducción y también se avisa. Los avisos se recalculan al editar el CV.
- La vista previa muestra 4 proyectos con 2 puntos, 3 tareas por puesto y 24 tecnologías. Al exportar, si sobra sitio se añaden el tercer punto y un quinto proyecto (el quinto, solo si no has cambiado la lista de proyectos). Si dejas 5 o más, se ven todos y, si no caben, se recorta a 4.
- Si no cabe en 1 página se recorta, por orden: tercer punto, quinto proyecto, tecnologías de cada proyecto, tecnologías que no pide la oferta, segundo punto, tareas (a 1) y cuarto proyecto. Quedan al menos 3 proyectos; si ni así cabe, se avisa. Hace falta LibreOffice para medirlo (unos 10 segundos por CV).
- Diseño de una columna en azul oscuro, apto para ATS: sin tablas, imágenes ni cuadros de texto; fechas a la derecha y enlaces sin `https://`.

## Ejemplo con los datos ficticios

Todos los datos de `data/ejemplos/` son inventados.

```powershell
python -m evaluador separar data/ejemplos/ofertas_ejemplo.txt
```

Salida:

```
Ofertas válidas: 4
Descartadas: 1

[1] Lumivex Analítica - con URL
[2] Brumaria Software - con URL
[3] Quelvia Logística - con URL
    aviso: Posiblemente cortada: tiene 94 caracteres (mínimo 300).
    aviso: La empresa 'Quelvia Logística' no aparece en el texto.
[4] Tecnorrío Sistemas - sin URL
[5] Lumivex Analítica - DESCARTADA: URL duplicada de la oferta 1

Avisos generales:
    aviso: Se ha ignorado 1 línea con texto antes de la primera cabecera.
```

Después, con Ollama en marcha:

```powershell
python -m evaluador evaluar data/ejemplos/ofertas_ejemplo.txt --perfil data/ejemplos/perfil_ejemplo.yaml --salida resultados
```

Tarda unos 20 segundos por oferta con `qwen3.5:9b` en una GPU de 8 GB. Con `--comparacion llm` tarda más, porque hace una llamada más por oferta.

El programa muestra el progreso oferta a oferta, el resumen de la separación, la tabla del semáforo y el número de ofertas de cada color. Escribe en `resultados/` dos archivos con la fecha y la hora en el nombre: `evaluacion_AAAAMMDD_HHMMSS.json` (todo el detalle) y `evaluacion_AAAAMMDD_HHMMSS.md` (el informe legible).

**Sobre la carpeta de salida:**

- `resultados/`, dentro del repositorio, está en el `.gitignore`. Se permite con un aviso, solo para la demo con datos ficticios.
- Cualquier otra carpeta dentro del repositorio da error, antes de llamar a Ollama: los resultados llevan empresas y citas de las ofertas.
- Con datos reales, usa una carpeta fuera del repositorio (por ejemplo, en tu repo privado de datos).

**Código de salida:** 0 si al menos una oferta tiene color verde, ámbar o rojo. Distinto de 0 si hay un error o si ninguna oferta se pudo evaluar.

## Cómo leer el semáforo

**Puntuación.** Se calcula sobre los requisitos obligatorios: `cumple` vale 1, `parcial` vale 0,5 y `hueco` vale 0. Es la media sobre 100, redondeada. Si la oferta no tiene obligatorios, se calcula con los deseables.

| Color | Regla |
|---|---|
| 🟢 Verde | Puntuación ≥ 80, como máximo 1 hueco obligatorio y ningún eliminatorio |
| 🟡 Ámbar | Puntuación ≥ 50, no es verde y ningún eliminatorio |
| 🔴 Rojo | Puntuación < 50 o al menos un eliminatorio |
| ⚪ Gris | Oferta no evaluada o sin requisitos: no hay datos para dar un color |

- **Eliminatorio:** un requisito obligatorio de categoría `idioma` o `formacion` en estado `hueco`. Pone la oferta en rojo sea cual sea la puntuación, y el informe lo da como motivo. Un `parcial` no es eliminatorio: si la oferta pide inglés B2 y el perfil tiene B1, no cuenta.
- **Deseables:** no cambian el color. Tienen su propia puntuación, que sirve para desempatar.
- **Gris:** la oferta no se pudo evaluar (respuesta no válida del LLM, fallo de Ollama, oferta demasiado larga) o no tiene requisitos. El motivo sale en la salida.
- **Orden de la tabla:** por color (verde, ámbar, rojo, gris), después por puntuación y después por puntuación de deseables.

El informe Markdown tiene una sección por oferta, con sus huecos (con la cita literal de la oferta), sus parciales con la justificación y lo que cumple con el `id` y la evidencia del perfil. Los umbrales, el valor de `parcial` y las categorías eliminatorias se cambian con `--config`.

## Fase 2: cartas y CV adaptados

La fase 2 toma las ofertas verdes y ámbar de la fase 1 y redacta para cada una una carta de presentación y un resumen para el CV, con el perfil como única fuente. Un guardián de veracidad comprueba cada frase, y nada se exporta sin que una persona lo apruebe en la web local.

### Instalación de la fase 2

Todo lo de la fase 1 sigue igual. Además:

1. **Dependencias de Python.** `python -m pip install -e .` (o `".[dev]"`) instala también `langgraph`, `langgraph-checkpoint-sqlite`, `python-docx`, `pypdf`, `fastapi` y `uvicorn`.
2. **LibreOffice** (solo para los PDF). Se usa para convertir el `.docx` a PDF. El programa busca `soffice` en el PATH y, si no lo encuentra, prueba `C:\Program Files\LibreOffice\program\soffice.exe`. Si está en otra ruta, indícala con la clave `soffice` del TOML de `--config`:
   ```toml
   soffice = "D:\\Programas\\LibreOffice\\program\\soffice.exe"
   ```
   Sin LibreOffice no falla nada: el documento sale con el aviso `sin_pdf` y se conserva el `.docx`.
3. **Node y la web.** Hace falta Node para construir la interfaz una vez:
   ```powershell
   cd web
   npm install
   npm run build
   ```
   `npm run build` genera `web/dist`, que es lo que sirve `python -m evaluador web`.

### Uso de la fase 2

```
python -m evaluador generar --resultados EVALUACION.json --perfil PERFIL.yaml --salida CARPETA [opciones]
python -m evaluador web --salida CARPETA [opciones]
```

#### `generar`

Parte del JSON que escribió `evaluar` (véase [Uso](#uso)).

| Opción | Obligatoria | Qué hace |
|---|---|---|
| `--resultados EVALUACION.json` | Sí | JSON de `evaluar` |
| `--perfil PERFIL.yaml` | Sí | Perfil, el mismo con el que se evaluó |
| `--salida CARPETA` | Sí | Carpeta de la fase 2 (borradores, estados y exportados) |
| `--numeros 3,7` | No | Procesa solo estas ofertas, por su número |
| `--rehacer` | No | Vuelve a generar también las ya aprobadas |
| `--modelo`, `--ollama-url`, `--config` | No | Igual que en `evaluar` |

Qué hace: selecciona las ofertas **verdes y ámbar**, muestra un resumen y las procesa **de una en una** desde una cola, con el progreso (`[2/5] Empresa… en_revision`). Al terminar lista el estado de cada oferta. Las que quedan `en_revision` se revisan en la web. Si Ollama no responde o falta el modelo, avisa y sale con error sin encolar nada. El progreso y el listado final muestran los tiempos de cada oferta (carta, resumen, exportación y total). También sale con error si alguna oferta termina en `error`.

#### `web`

La pantalla **Mis proyectos** añade, edita y borra los proyectos del perfil sin abrir `perfil.yaml`. Solo cambia lo que edites (los comentarios y el resto del fichero quedan igual), valida el perfil antes de guardar y deja la versión anterior al lado (`perfil.anterior.yaml`). Se puede añadir una tecnología nueva con su nivel y área. No guarda si el fichero cambió en disco (hay que recargar) ni borra un proyecto citado en un documento sin aprobar. Lo ya generado no cambia.

```powershell
python -m evaluador web --salida CARPETA
```

`--salida` es obligatoria. `--perfil` y `--resultados` son opcionales: si faltan se usan los de la última sesión de esa carpeta (y, sin resultados guardados, su `evaluacion_*.json` más reciente). Sin ninguna evaluación, la web empieza en **Nuevas ofertas**. `--sin-navegador` no abre el navegador. `--puerto` cambia el puerto (por defecto, la clave `puerto` del TOML o 8000). La web escucha solo en `127.0.0.1` y no usa conexión a internet: funciona solo en local. Si Ollama no está disponible, se puede revisar y aprobar, pero no generar: al pulsar Generar la web comprueba Ollama antes de encolar y, si no responde, avisa («Ollama no responde: arráncalo y vuelve a pulsar Generar») sin encolar nada. El panel lateral de la revisión muestra los tiempos de la oferta.

**Nuevas ofertas** evalúa sin usar la terminal: pega una o varias ofertas separadas con líneas de guiones, pulsa **Separar** para ver cuántas hay (no usa el modelo) y **Evaluar** para lanzar la evaluación con barra de progreso. Guarda el JSON y el Markdown en la carpeta de `--salida` y abre los Resultados. No se puede evaluar a la vez que se genera. En Resultados, **Cambiar** corrige el nombre de la empresa de una oferta antes de generar su carta (se guarda en `empresas.json`, en la carpeta de salida). El texto pegado no sale de tu equipo.

Flujo: **Resultados** (las ofertas evaluadas) → **Generar** (se lanza la redacción de las elegidas) → **Revisión** (carta y resumen, con sus avisos, que se pueden editar, pedir cambios o descartar) → **Aprobar** → **Exportados** (los `.docx` y PDF aprobados).

#### Abrir con doble clic (Windows)

`abrir.bat` arranca la web y abre el navegador cuando responde. Antes, una sola vez: crea `.venv`, instala el evaluador y compila la web (véase la instalación), y crea junto a `abrir.bat` el fichero `abrir.local.txt` con tus rutas completas (puede tener espacios; `#` al principio de una línea es un comentario):

```
PERFIL=C:\Mis datos\perfil.yaml
SALIDA=C:\Mis datos\resultados
# Opcionales
CONFIG=C:\Mis datos\config.toml
PUERTO=8000
```

Guarda `abrir.local.txt` como UTF-8 sin BOM.

`abrir.local.txt` está en `.gitignore`: no se sube. Si falta algo, la ventana dice qué. Para parar la web, cierra la ventana. `PUERTO` manda sobre la clave `puerto` del TOML.

![Pantalla de resultados con las ofertas evaluadas y su semáforo](docs/capturas/resultados.png)

*Pantalla de resultados. Datos ficticios.*

![Pantalla de revisión con la carta, el resumen y los avisos del guardián](docs/capturas/revision.png)

*Pantalla de revisión. Datos ficticios.*

![Pantalla de exportados con los documentos aprobados](docs/capturas/exportados.png)

*Pantalla de exportados. Datos ficticios.*

### El guardián de veracidad

Cada redacción pasa por el guardián antes de llegar a la revisión. Comprueba que:

- los `id` que cita el texto existen en el perfil;
- las tecnologías, empresas y títulos que aparecen están en el perfil;
- los números (años, cifras) y los niveles coinciden con el perfil;
- no se menciona nada de lo que la fase 1 marcó como `hueco`;
- las frases sin respaldo (G7) y las que **exageran** lo que dice la evidencia (`exagera`) se detectan con una llamada al LLM. Si esa llamada falla, se añade un aviso y no se bloquea.

Si una frase no pasa, se vuelve a redactar, **hasta 3 redacciones** (`max_redacciones`). Si sigue habiendo frases sin respaldo, esas frases **se quitan** y el documento queda `requiere_revision` (se pudo salvar con avisos) o `fallida` (no queda nada utilizable). Los huecos nunca se mencionan en el texto. **Nada se exporta sin aprobación humana**: aprobar un documento `requiere_revision` exige confirmarlo, y también si la versión vigente (por ejemplo, tras editarla) tiene avisos del guardián.

**Idioma.** La carta va en el idioma de la oferta (español o inglés), detectado con código, también en ofertas cortas. Si no se puede detectar, se escriben **dos cartas** (español e inglés): en la revisión hay una pestaña por idioma y se puede descartar la que no se quiera; se exportan las no descartadas. El CV sale una vez, en español. Una oferta larga en otro idioma se trata como inglés, con aviso.

| Estado de la oferta | Significado |
|---|---|
| `en_cola` | Pendiente de generar |
| `generando` | Se está redactando |
| `en_revision` | Borrador listo, esperando a la persona |
| `aprobada` | Aprobada y exportada |
| `descartada` | Descartada por la persona |
| `error` | Falló la generación (por ejemplo, Ollama) |

Cada documento (carta o resumen) tiene además su propio estado: `lista`, `requiere_revision` o `fallida`.

### Perfil: secciones opcionales

Además de las seis secciones de la fase 1, el perfil admite dos opcionales (hay un ejemplo en [`data/ejemplos/perfil_ejemplo.yaml`](data/ejemplos/perfil_ejemplo.yaml)):

- `contacto`: `nombre`, `email`, `telefono`, `ciudad`, `linkedin` y `github`. Es la cabecera del CV y la firma de la carta.
- `proyectos`: como el resto de elementos, con `id`, `nombre` y `evidencia` obligatoria, y además `descripcion`, `tecnologias` (ids de `tecnologias`), `url` y `anio`.

### Evaluación de la fase 2

Dos scripts en `backend/scripts/` miden la calidad de la fase 2 con un juicio por carta etiquetado como «evaluado por Claude»:

```powershell
# 1. Plantilla vacía del juicio, a partir de la carpeta de `generar`
python backend/scripts/plantilla_evaluacion_fase2.py --resultados CARPETA_FASE2 --conjunto prueba --salida juicios.yaml

# 2. Informe con las métricas automáticas y el juicio
python backend/scripts/evaluar_fase2.py juicios.yaml --resultados CARPETA_FASE2 --salida CARPETA_INFORME --acuerdo 4/5
```

`--conjunto` es `desarrollo` o `prueba`. `--acuerdo N/M` apunta cuántas cartas de la muestra de 5 revisó la persona y en cuántas está de acuerdo con el juicio. `--forzar` sobrescribe archivos existentes. Objetivos (RF-77):

| Métrica | Objetivo |
|---|---|
| Afirmaciones sin respaldo que llegan sin aviso | **0** (imprescindible) |
| Cartas `fallida` | ≤ 10 % |
| Cartas `lista` (a la primera o tras correcciones) | ≥ 70 % |
| Calidad media de la carta | ≥ 4 sobre 5 |
| Bloqueos injustos | ≤ 1 por carta de media |

Como con la fase 1, las ofertas y los resultados reales van fuera de este repositorio.

## Tildes al redirigir la salida en Windows

En la terminal, las tildes y los símbolos del semáforo se ven bien. El problema aparece al **redirigir** la salida en Windows PowerShell 5.1: con `>` o `Out-File`, PowerShell lee la salida con la codificación de la consola y las tildes se estropean (por ejemplo, `Anal├¡tica` en lugar de `Analítica`).

Soluciones:

- **La más sencilla:** usa los archivos JSON y Markdown que escribe `--salida`. Siempre están en UTF-8.
- Si quieres redirigir, cambia antes la codificación de la consola en esa sesión:
  ```powershell
  [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
  python -m evaluador separar data/ejemplos/ofertas_ejemplo.txt | Out-File -Encoding utf8 resumen.txt
  ```
  Con `>` también funciona, pero el archivo queda en UTF-16.

`$env:PYTHONIOENCODING = "utf-8"` no hace falta: el programa ya escribe en UTF-8. Lo que hay que cambiar es cómo lo lee PowerShell. En PowerShell 7 y en Linux o macOS no pasa.

## Métricas de la extracción

Dos scripts sirven para medir si el LLM extrae bien los requisitos, comparándolo con anotaciones hechas a mano sobre ofertas reales.

**1. Plantilla de anotaciones** (`backend/scripts/plantilla_anotaciones.py`):

```powershell
# Crear la plantilla vacía a partir de un archivo de ofertas
python backend/scripts/plantilla_anotaciones.py OFERTAS.txt --salida anotaciones.yaml

# Comprobar las anotaciones
python backend/scripts/plantilla_anotaciones.py --validar anotaciones.yaml
```

La plantilla tiene una entrada por oferta válida, con `puesto` vacío y sin requisitos: se anota a mano, sin sugerencias, para no sesgar las métricas. No sobrescribe un archivo existente salvo con `--forzar`. `--validar` muestra todos los errores: números de oferta, empresas, categorías, y que cada puesto anotado aparece en su oferta.

**2. Métricas** (`backend/scripts/evaluar_extraccion.py`):

```powershell
python backend/scripts/evaluar_extraccion.py anotaciones.yaml --salida CARPETA
```

Lee el archivo de ofertas que indica `archivo_ofertas` en las anotaciones (relativo a la carpeta del YAML), extrae las ofertas anotadas con el LLM y calcula la precisión, la cobertura, las citas rechazadas, las ofertas no evaluadas y los tiempos. Admite también `--modelo`, `--ollama-url`, `--config` y `--forzar`. Escribe un JSON con el detalle por oferta y un Markdown solo con cifras.

Como las ofertas y las anotaciones son reales, todo esto va **fuera de este repositorio**, en el repo privado de datos. `evaluar_extraccion.py` se niega a escribir dentro del repositorio.

**Métricas agregadas:** todavía no hay. Se publicarán cuando se anoten las ofertas del conjunto de evaluación (Hito C). Solo se publicarán las cifras, nunca los textos de las ofertas.

## Desarrollo

**Tests.** Los tests normales no necesitan Ollama: usan un LLM falso.

```powershell
python -m pytest -q -m "not ollama"
```

Los tests marcados `ollama` llaman al modelo real. Necesitan Ollama en marcha con `qwen3.5:9b`:

```powershell
python -m pytest -q -m ollama
```

**Estilo:**

```powershell
python -m ruff check .
```

**Web** (desde `web/`):

```powershell
npx tsc --noEmit
npx vitest run
```

**Spec Driven Development.** Primero se escribe la especificación y después el código:

- [`specs/`](specs/): requisitos con sus casos de prueba (`requisitos.md`), diseño (`diseno.md`), tareas (`tareas.md`), pipeline (`pipeline.md`) y registro de decisiones (`decisiones.md`).
- [`.claude/agents/`](.claude/agents/): dos subagentes de Claude Code. El `implementador` escribe primero un test por cada caso de prueba y después el código. El `revisor` lo comprueba contra la spec y no edita.
- [`.claude/hooks/`](.claude/hooks/): pasan ruff a cada archivo editado, pytest y ruff al terminar, y rechazan commits con firmas de IA.

Claude Code se usa como herramienta de desarrollo. No firma commits ni aparece como autor.

## Estructura

```
specs/              especificaciones y registro de decisiones
backend/evaluador/  paquete de Python: un módulo por paso, más CLI, configuración y salida
backend/scripts/    anotaciones y métricas de extracción; evaluación de la fase 2
backend/tests/      tests, con datos ficticios
data/ejemplos/      perfil y ofertas de ejemplo, ficticios
web/                web local de la fase 2 (React; `npm run build` genera `web/dist`)
.claude/            subagentes, hooks y skill del pipeline de desarrollo
```

## Privacidad

Este repositorio solo contiene código y datos ficticios. Los datos reales (CV, perfil, ofertas, anotaciones y resultados) se guardan en un repositorio privado aparte. El programa recibe el perfil por parámetro y no tiene ninguno por defecto. Como red de seguridad, `perfil.yaml`, `resultados/` y otras rutas de datos están en el `.gitignore`.

## Licencia

[MIT](LICENSE)
