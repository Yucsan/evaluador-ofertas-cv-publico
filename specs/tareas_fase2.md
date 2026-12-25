# Tareas — Fase 2

> **Estado:** aprobado el 2026-12-14, con modo autónomo para T16–T30, T32 y T34 (D40). Desarrolla [diseno_fase2.md](diseno_fase2.md). Cada tarea cita los requisitos (RF) y casos de prueba (CP) de [requisitos_fase2.md](requisitos_fase2.md) que cubre.

## Cómo se trabaja cada tarea

Igual que en la fase 1 ([tareas.md](tareas.md)): tests primero, implementación mínima, `pytest` y `ruff` en todo el proyecto (y, desde T28, `tsc --noEmit` y `vitest run` en `web/`), revisión y commit si hay repositorio git. Se lanza con `/tarea T16`, `/tarea T17`…

- Los tests de la fase 2 van en `backend/tests/fase2/` y sus datos, **ficticios**, en `backend/tests/fase2/datos/`.
- Las tareas marcadas **(chat principal)** usan datos reales del repo privado: no las hacen los subagentes, sino Claude en el chat principal, como T13.
- Los **hitos** (🏁) son puntos en los que el usuario puede usar algo real.

---

## Bloque E — Base

### T16. Dependencias, perfil ampliado y configuración
- **Qué:** dependencias nuevas en `pyproject.toml` (diseño §1); `Contacto`, `Proyecto` y los cambios en `Perfil` y `SECCIONES_PERFIL` (diseño §3 y §4.1); validación de `proyectos[].tecnologias` en `perfil.py`; claves nuevas de configuración (diseño §6); temperatura por instancia en `OllamaLLM` (diseño §4.5); `perfil_ejemplo.yaml` con contacto y dos proyectos ficticios.
- **Cubre:** RF-40 (parte del perfil) y RF-50. CP-111 (parte del perfil: sin `proyectos` no es error) y CP-112.
- **Hecho cuando:** además, todos los tests de la fase 1 siguen pasando y un proyecto cuenta como candidato en `comparacion.candidatos()`.

### T17. Entrada de la fase 2 (`fase2/modelos.py` bloque 1 + `fase2/entrada.py`)
- **Qué:** `OfertaFase2`, `Preparacion`, `cargar_ejecucion`, `preparar` e `identificador` (diseño §4.2).
- **Cubre:** RF-32 a RF-37. CP-70, CP-72 a CP-81.

### T18. Idioma y vocabulario (`fase2/idioma.py` + `fase2/vocabulario.py`)
- **Qué:** detección de idioma (diseño §4.3) y `data/vocabulario_tecnologias.txt` con unas 300 tecnologías comunes, más su carga.
- **Cubre:** RF-41. CP-84 a CP-86 (la parte de detección; que la carta salga en ese idioma se prueba en T21).

---

## Bloque F — Guardián y redacción

### T19. Guardián por código (`fase2/guardian.py`)
- **Qué:** G1 a G6 y G8, los avisos `sin_empresa`, `sin_puesto` e `idioma_distinto`, y el modo «contra todo el perfil» para las ediciones (diseño §4.4).
- **Cubre:** RF-44 (comprobaciones de código) y RF-60 (la función). CP-88 a CP-94, CP-97 y CP-105 (la parte del aviso).

### T20. Guardián con LLM (`guardian.py` + `prompts.AFIRMACIONES_V1` y `EXAGERA_V1`)
- **Qué:** G7 y el aviso `exagera`, una llamada cada uno, con `LLMFalso` en los tests; aviso `guardian_llm_no_disponible` si la llamada falla; las comprobaciones de LLM solo se hacen si pasan las de código (diseño §4.4).
- **Cubre:** RF-44 (G7 y `exagera`). CP-95 y CP-96.

### T21. Redacción (`fase2/redaccion.py` + `prompts.CARTA_V1` y `RESUMEN_V1`)
- **Qué:** mensajes de carta y resumen (sin los huecos), una redacción, `quitar_frases` y la firma por código (diseño §4.5).
- **Cubre:** RF-40 (firma y aviso `sin_contacto`), RF-41 (el idioma pedido al redactor), RF-42, RF-43, RF-45 (el mensaje de corrección), RF-46 (`quitar_frases`), RF-48 y RF-51 (redacción del resumen). CP-84 y CP-85 (el idioma llega al redactor), CP-87, CP-101 y CP-104.
- **Además:** un test `@pytest.mark.ollama` que redacta una carta real con el perfil de ejemplo y la pasa por el guardián.

---

## Bloque G — CV y exportación

### T22. CV adaptado (`fase2/cv.py`)
- **Qué:** `armar_cv` y `textos_cv` (diseño §4.6).
- **Cubre:** RF-49, RF-52, RF-53 y RF-56 (los datos del CV). CP-106 a CP-111, CP-114 y CP-118.

### T23. Exportación (`fase2/exportar.py`)
- **Qué:** .docx de CV y carta, PDF con `soffice`, páginas y nombres de archivo (diseño §4.7).
- **Cubre:** RF-54 y RF-55. CP-115 a CP-117 y CP-119.
- **Tests:** los de PDF llevan `@pytest.mark.libreoffice` y se saltan si `soffice` no está.

---

## Bloque H — Flujo, almacén y línea de comandos

### T24. Grafo de generación (`fase2/grafo.py`, hasta la revisión)
- **Qué:** el grafo de RF-57 hasta `revision_humana` con `interrupt`: bucles de redacción y guardián para carta y resumen, `quitar_frases` tras la tercera, `armar_cv`, y `Documento` con sus versiones (diseño §4.9). Empieza con una prueba pequeña de pausa y reanudación de la versión de LangGraph instalada (riesgo 4 del diseño).
- **Cubre:** RF-45, RF-46, RF-47, RF-51 (bucle del resumen), RF-57, RF-58 (estados de generación), RF-62 (reanudación) y RF-65. CP-98 a CP-100, CP-102, CP-103, CP-113, CP-120, CP-130 y CP-132.

### T25. Decisiones, almacén y servicio (`fase2/almacen.py` + `fase2/servicio.py` + resto de `grafo.py`)
- **Qué:** decisiones Aprobar, Editar, Pedir cambios, Descartar y Reabrir con sus validaciones; historial; tablas `ofertas` y `cola`, `sesion.json` y bloqueo; `servicio.py` completo salvo la CLI (diseño §4.8 a §4.10).
- **Cubre:** RF-36 (no repetir lo aprobado, `--rehacer`), RF-58, RF-59, RF-60 (aplicado a la edición), RF-61, RF-62 (bloqueo), RF-63 y RF-65. CP-82, CP-121 a CP-129, CP-131, CP-133 y CP-134.

### T26. Comando `generar`
- **Qué:** subcomando `generar` en `cli.py`, resumen de RF-39 y progreso (diseño §5).
- **Cubre:** RF-38, RF-39 y RF-64. CP-71 y CP-83.

---

## Bloque I — Web local

### T27. API y comando `web` (`api.py`)
- **Qué:** las rutas de diseño §4.11, `ErrorServicio` → HTTP, estáticos de `web/dist` y el subcomando `web` en `127.0.0.1`.
- **Cubre:** RF-66 (parte del servidor), RF-69 (descarga segura) y RF-70. CP-135, CP-143 y CP-145.

### T28. Base de la web y pantalla de resultados
- **Qué:** proyecto `web/` (Vite, React, TypeScript, Vitest), `tipos.ts`, `api.ts`, navegación por hash, `Resultados.tsx` con filtros, botón Generar e indicador de cola. Actualiza `.claude/hooks/calidad.py` y `CLAUDE.md` para `tsc --noEmit` y `vitest run` (diseño §7).
- **Cubre:** RF-67, RF-71 y RF-72. CP-136 a CP-138.

### T29. Pantalla de revisión
- **Qué:** `Revision.tsx` y sus componentes: oferta resaltada, carta con evidencia por frase, vista del CV editable, panel de avisos e historial, botones y confirmaciones.
- **Cubre:** RF-68. CP-139 a CP-142 y CP-144.

### T30. Documentos exportados y uso sin conexión 🏁
- **Qué:** `Exportados.tsx`; comprobación de que la web no pide nada fuera de `127.0.0.1`.
- **Cubre:** RF-66 (sin recursos de internet) y RF-69. CP-146.
- **🏁 Hito F:** el usuario arranca `python -m evaluador web` con sus resultados reales y su perfil, genera las cartas, revisa, aprueba y descarga los .docx y PDF.

---

## Bloque J — Perfil real, evaluación y documentación

### T31. Perfil real ampliado (chat principal, fuera del repo) 🏁
- **Qué:** Claude añade `contacto` y `proyectos` al `perfil.yaml` real del repo privado a partir de los CV y de la evidencia que ya tiene, y apunta en `REVISAR_PERFIL.md` lo que el usuario debe comprobar. Se puede hacer en cuanto esté T16.
- **🏁 Hito G:** el usuario revisa y aprueba los proyectos y el contacto. Sin esto, el CV sale sin proyectos y la carta sin firma.

### T32. Métricas de la fase 2 (`fase2/evaluacion.py` + scripts)
- **Qué:** `JuicioOferta`, `JuiciosFase2`, `InformeFase2`; `scripts/plantilla_evaluacion_fase2.py` y `scripts/evaluar_fase2.py` (JSON y Markdown) (diseño §3, bloque 6).
- **Cubre:** RF-74, RF-76 y RF-77. CP-147 a CP-153.

### T33. Evaluación real (chat principal, fuera del repo) 🏁
- **Qué:** `generar` sobre los JSON en modo `llm` del conjunto de desarrollo; Claude escribe el juicio (RF-75) y se afinan los prompts **solo con este conjunto**. Al final, una única pasada sobre el conjunto de prueba. El usuario revisa una muestra de 5 cartas (RF-78). Resultados en el repo privado; hallazgos en `specs/revision_fase2.md`.
- **Cubre:** RF-73, RF-75 y RF-78.
- **🏁 Hito H:** informe de la fase 2 con los objetivos de RF-77.
- **Nota:** las cifras de extracción del conjunto de prueba ya no son limpias (decisión «Anotaciones InfoJobs, alias y prompts V3 y V4»: V3 y V4 se derivaron en parte de sus fallos). Para la fase 2 sigue sirviendo, porque se evalúan cartas, no la extracción; aun así, si llega el tercer conjunto de ofertas nuevas, se usa ese como prueba.

### T34. Documentación de la fase 2
- **Qué:** README: instalación de LibreOffice y de la web (`npm install`, `npm run build`), uso de `generar` y `web`, el guardián, y capturas con datos ficticios.
- **Hecho cuando:** se comprueba con un clon limpio, como T15.

### T35. Ajustes tras la demo (D42)
- **Qué:** (1) idioma: mejor detección con textos cortos y carta en los dos idiomas si no se detecta (RF-41); (2) Aprobar exige confirmación si la versión vigente tiene avisos (RF-59); (3) tiempos de exportación y tiempos por oferta visibles (RF-74); (4) Ollama se comprueba antes de encolar (RF-70).
- **Cubre:** RF-41, RF-59, RF-70 y RF-74. CP-154 a CP-165.

### T36. Mes en los proyectos (D43)
- **Qué:** `Proyecto.mes` opcional (1–12) en `modelos.py`; orden por `(anio, mes)` y formato `MM/AAAA` en `fase2/cv.py` y en `comparacion.py`; ejemplo ficticio en `perfil_ejemplo.yaml` con un proyecto con mes y otro sin él; tipos de TypeScript de la web si incluyen el proyecto. Después, Claude pone `mes: 11` en Vetta en el perfil real.
- **Cubre:** RF-50. CP-166 a CP-170.
- **Hecho cuando:** pytest, ruff, `tsc --noEmit` y `vitest run` limpios, y los perfiles sin `mes` siguen funcionando igual.

### T37. CV centrado en desarrollo y más parecido al de referencia (D44)
- **Qué:** `Experiencia.otra`, `Tecnologia.area` y `Contacto.titular` en `modelos.py`; `fase2/cv.py` con el orden de secciones de RF-49, Experiencia y Otras experiencias (RF-79), Competencias técnicas por áreas sin nivel (RF-80), titular, línea de tecnologías en los proyectos y fechas con mes en letras (RF-81), certificaciones solo relevantes y sin competencias blandas; `CVArmado` con `otras` y sin `competencias`; `config.py` con `cv_max_tecnologias` 30 y sin `cv_max_competencias`; `titulos` en español e inglés; prompt del resumen (RF-81); exportación a .docx y vista previa de la web con las claves nuevas; `perfil_ejemplo.yaml` ficticio con puestos `otra`, áreas y titular; actualizar los tests de CP-106 y CP-110. Después, Claude añade al perfil real `otra: true` (los puestos de otros sectores y el de diseño gráfico de 2017), el `area` de cada tecnología y el `titular`, y el usuario los revisa (Hito I).
- **Cubre:** RF-49, RF-52, RF-79, RF-80 y RF-81. CP-171 a CP-186, y CP-106 y CP-110 actualizados.
- **Hecho cuando:** pytest, ruff, `tsc --noEmit` y `vitest run` limpios; un perfil sin los campos nuevos produce un CV válido; el .docx y el PDF coinciden (CP-115); y el CV de una oferta de prueba con el `perfil_ejemplo.yaml` sale con las secciones de RF-49.
- **Antes de empezar:** T36 hecha.

### T38. Barra de progreso al generar y al exportar (D44)
- **Qué:** modelo `Progreso`; aviso de paso desde el grafo y desde `exportar.py`; estado en memoria con su propio *lock* en el servicio; `/api/cola` con el progreso de la tanda y `GET /api/ofertas/{id}/exportacion`; `tipos.ts` y `api.ts`; componente `BarraProgreso.tsx` en Resultados (generación) y en Revisión (exportación, con los botones desactivados) (diseño 4.12).
- **Cubre:** RF-82. CP-187 a CP-193.
- **Hecho cuando:** pytest, ruff, `tsc --noEmit` y `vitest run` limpios; un test con exportación simulada comprueba que el progreso se lee mientras `aprobar` aún no ha terminado y que el porcentaje no retrocede; y el usuario ve la barra en una generación real (parte del Hito F).
- **Antes de empezar:** T37 hecha (tocan archivos cercanos; se hacen una detrás de otra).

### T39. Enfoques del CV en el servidor (D46)
- **Qué:** `Enfoque`, `Experiencia.etiquetas` y `Perfil.enfoques` en `modelos.py`, con sus errores de carga; `fase2/enfoques.py` (general por defecto, detección, avisos y sugeridas); `armar_cv` y `secciones_cv` con enfoque, reparto por etiquetas, tecnologías según el enfoque, sección Competencias y titular editado; campos nuevos de `CVArmado`; `config.py` con `cv_max_competencias` 8; acción `enfoque` en el servicio; prompts con la orientación; avisos del perfil en la CLI y la API; `perfil_ejemplo.yaml` con 5 enfoques y etiquetas (RF-89); README.
- **Cubre:** RF-83 a RF-88 (parte del servidor) y RF-89. CP-194 a CP-213, CP-215, CP-217 a CP-221 (en el servidor), y CP-186 actualizado.
- **Hecho cuando:** pytest y ruff limpios; CP-194 comprueba con un perfil sin enfoques que el CV es idéntico al de antes; y un CV con el `perfil_ejemplo.yaml` para una oferta de almacén sale con el enfoque `operario`.
- **Antes de empezar:** T38 hecha o aparcada por el usuario (tocan el servicio).

### T40. Enfoques del CV en la web (D46)
- **Qué:** `tipos.ts` y `api.ts`; en `VistaCV.tsx`, el desplegable de enfoque con confirmación, el titular con la casilla «Sin titular» y las casillas de competencias sugeridas; los avisos del perfil en Resultados.
- **Cubre:** RF-86 a RF-88 (parte de la web). CP-213 a CP-218 en la web.
- **Hecho cuando:** `tsc --noEmit` y `vitest run` limpios, y el usuario cambia el enfoque, el titular y las competencias de una oferta real y los ve en el .docx exportado.
- **Antes de empezar:** T39 hecha.

### T41. Enfoques en el perfil real (chat principal, Hito J)
- **Qué:** Claude añade al `perfil.yaml` real (repo privado) los enfoques `desarrollo`, `operario`, `atencion_cliente`, `diseno_grafico` y `general`, y las etiquetas de cada puesto; quita `otra` y pasa `contacto.titular` al enfoque `desarrollo`. Deja las dudas en `REVISAR_PERFIL.md`.
- **Hecho cuando:** el perfil carga sin avisos de RF-88, la oferta de mozo de almacén sale con `operario` y el usuario aprueba el perfil (Hito J).
- **Antes de empezar:** T39 hecha (T40 puede ir en paralelo).

### T42. Ajuste del guardián tras la pasada de prueba (D48)
- **Qué:** `alias_debil` en el perfil y G4 (RF-90); cifras de la oferta y «un año» en G5 (RF-91); G9 `afirmacion_sin_dato` y G10 `titulacion` (RF-92); carta corta (RF-93); empresa desconocida y diagnóstico del JSON inválido (RF-94); ejemplo en `perfil_ejemplo.yaml`; recuentos nuevos en las métricas (`alias_dudoso`, `corta`, G9, G10). Después, Claude añade los `alias_debil` al perfil real (repo privado) y mide con el conjunto de desarrollo (RF-95).
- **Cubre:** RF-90 a RF-96. CP-222 a CP-237.
- **Hecho cuando:** pytest, ruff, `tsc --noEmit` y `vitest run` limpios; los perfiles sin `alias_debil` cargan igual; cada CP tiene su prueba; y el conjunto de desarrollo se ha medido contra RF-77.
- **Antes de empezar:** el usuario aprueba el bloque 9 de `requisitos_fase2.md` y D48.
- **Después (chat principal):** Hito K (el usuario revisa los alias débiles de su perfil) y una única pasada sobre el conjunto de prueba (Hito H).

### T43. Ofertas separadas con guiones (D49)
- **Qué:** RF-97 en `separacion.py`; pregunta de empresa (RF-98) en la evaluación; README y ejemplo ficticio en `data/ejemplos/`.
- **Cubre:** RF-97 y RF-98. CP-238 a CP-244.
- **Hecho cuando:** pytest y ruff limpios, el formato con cabeceras da lo mismo que antes y `ofertas2.txt` (repo privado) se separa en sus ofertas.

### T44. Pantalla «Nuevas ofertas» (D49)
- **Qué:** RF-99 en la API y la web; corregir el nombre de la empresa (RF-98).
- **Cubre:** RF-98 y RF-99. CP-245 a CP-248.
- **Hecho cuando:** pytest, ruff, `tsc --noEmit` y `vitest run` limpios, y el usuario pega ofertas, las evalúa y genera una carta sin usar la terminal.
- **Antes de empezar:** T43 hecha.

---

## Orden y dependencias

```
T16 ─► T17 ─► T18 ─► T19 ─► T20 ─► T21 ─► T22 ─► T23 ─► T24 ─► T25 ─► T26 ─► T27 ─► T28 ─► T29 ─► T30 ─► T32 ─► T34
  └─► T31 (chat principal, en paralelo)                                                         T30 + T31 + T32 ─► T33
```

T37 y T38 (D44) van después de T36 y **antes de las cartas de T33** (la revisión de 5 cartas de RF-78), para que lo que revise el usuario ya tenga el formato nuevo. La parte de evaluación de T33 (extracción y comparación) no depende de ellas.

T39 → T40 (D46) van después de T38; T41 (perfil real) después de T39. Conviene que las cartas de T33 vayan después de T39, porque el prompt recibe el enfoque.

---

## Cobertura de casos de prueba

| Tarea | CP |
|---|---|
| T16 | CP-111 (perfil), CP-112 |
| T17 | CP-70, CP-72 a CP-81 |
| T18 | CP-84 a CP-86 (detección) |
| T19 | CP-88 a CP-94, CP-97, CP-105 (aviso) |
| T20 | CP-95, CP-96 |
| T21 | CP-84 y CP-85 (redactor), CP-87, CP-101, CP-104 |
| T22 | CP-106 a CP-111, CP-114, CP-118 |
| T23 | CP-115 a CP-117, CP-119 |
| T24 | CP-98 a CP-100, CP-102, CP-103, CP-113, CP-120, CP-130, CP-132 |
| T25 | CP-82, CP-121 a CP-129, CP-131, CP-133, CP-134 |
| T26 | CP-71, CP-83 |
| T27 | CP-135, CP-143, CP-145 |
| T28 | CP-136 a CP-138 |
| T29 | CP-139 a CP-142, CP-144 |
| T30 | CP-146 |
| T32 | CP-147 a CP-153 |
| T35 | CP-154 a CP-165 |
| T36 | CP-166 a CP-170 |
| T37 | CP-171 a CP-186 (y CP-106 y CP-110 actualizados) |
| T38 | CP-187 a CP-193 |
| T39 | CP-194 a CP-213, CP-215, CP-217 a CP-221 (servidor) y CP-186 actualizado |
| T40 | CP-213 a CP-218 (web) |
| T42 | CP-222 a CP-237 |
| T43 | CP-238 a CP-244 |
| T44 | CP-245 a CP-248 |

Todos los CP de CP-70 a CP-153 están cubiertos. CP-124 usa la función de T19 y se prueba en T25 (la edición).

---

## Cambios en el pipeline para la fase 2

- `/tarea` busca la tarea en `tareas.md` (T01–T15) o en `tareas_fase2.md` (T16 en adelante).
- El implementador y el revisor leen `requisitos_fase2.md` y `diseno_fase2.md` en las tareas T16 en adelante, y ponen los tests en `backend/tests/fase2/`.
- Desde T28 el revisor también ejecuta `tsc --noEmit` y `vitest run` en `web/`.
- T31 y T33 no se lanzan con `/tarea`: son del chat principal.

## T45 — Textos fijos y CV en 1 página (D50)

RF-100 a RF-104, CP-249 a CP-260. El perfil de ejemplo no cambia de comportamiento; se documenta `textos` en el README con datos ficticios.

Hecho cuando: pytest, ruff, tsc y vitest limpios, y con el perfil real las cartas salen al momento y el CV en 1 página.

## T46 — Pantalla «Mis proyectos» (D50, D54)

- **Qué:** RF-111 a RF-115 en la API y la web.
- **Cubre:** CP-269 a CP-274.
- **Hecho cuando:** pytest, ruff, `tsc --noEmit` y `vitest run` limpios, y el usuario añade un proyecto desde la web y sale en un CV.
- **Antes de empezar:** el usuario aprueba el bloque 13. Va antes que T44.
- **T44 añade (D54):** RF-116 y RF-117 (CP-275).

## T47 — CV más completo, con color y en inglés (D51)

RF-105 a RF-108, CP-261 a CP-266. Antes de T46.

Hecho cuando: pytest, ruff, tsc y vitest limpios, y con el perfil real cada CV llena 1 página.

## T48 — Eliminar documentos exportados (D55)

RF-118, CP-276 a CP-279.
