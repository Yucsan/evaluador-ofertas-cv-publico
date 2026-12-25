# Registro de decisiones (índice)

Proyecto: **Evaluador de ofertas contra el CV**. Spec Driven Development: primero `specs/`, después el código.

Este archivo es el **índice corto**. Léelo entero al empezar una sesión; abre solo el archivo de decisiones que necesites.

## Estado actual (2026-12-15)

- **Fase 1 terminada** (T01–T15), pendiente de revisar con el usuario (`specs/revision_fase1.md`).
- **Fase 2, en implementación** (`specs/tareas_fase2.md`): T16 a T30, T32, T34 y T35 hechas (2026-12-14). **T35** (ajustes tras la demo, D42: idioma con carta bilingüe, confirmar al aprobar tras editar, tiempos visibles, Ollama antes de encolar) aprobada por el usuario; 702 pytest y 46 vitest limpios. **T31** hecha (2026-12-14): `contacto` y 9 `proyectos` añadidos al `perfil.yaml` real y dudas en `REVISAR_PERFIL.md` (Hito G: el usuario debe aprobarlos). **T36** hecha (D43: `mes` opcional en los proyectos, aprobada por el usuario; 714 pytest y 46 vitest limpios; Vetta con `mes: 11` en el perfil real). **Hito G aprobado por el usuario (2026-12-15)**: el perfil real (contacto, proyectos y tecnologías) revisado y aprobado. Los dos repositorios están en GitHub como **privados** (código y datos); en el código se sustituyeron los nombres reales de empresas por genéricos, también en el historial. **Especificación de D44 escrita y aprobada por el usuario (2026-12-15), incluidas sus tres añadidos: solo certificaciones relevantes en el CV, fechas con mes en letras también en los proyectos (solo en el CV) y tope de 30 tecnologías:** CV centrado en desarrollo con «Otras experiencias», competencias técnicas por áreas y barra de progreso (tareas T37 y T38). **T37 hecha (2026-12-15)**, aprobada por el usuario (730 pytest y 49 vitest al cerrarla; con los ajustes de D45, 733 y 56), y perfil real ajustado (Hito I: `otra`, `area` y `titular`, dudas en `REVISAR_PERFIL.md`, pendiente de revisar por el usuario). **Especificación de D46 escrita y aprobada por el usuario (2026-12-15), con los cuatro añadidos de Claude:** enfoques del CV por oferta configurables en el perfil (detección por palabras clave, desplegable, titular editable y competencias sugeridas; bloque 8, RF-83 a RF-89, CP-194 a CP-221; tareas T39 a T41). **Modo autónomo (D47):** Claude hace T39 → T40 → T41 → T38 sin confirmar cada paso, con commits locales y sin subir nada. **T39 hecha (2026-12-15)**, aprobada por el revisor (811 pytest; dudas menores en `revision_fase2.md`). **T40 hecha (2026-12-15)**, aprobada por el revisor (70 vitest). **T41 hecha (2026-12-15)**: enfoques y etiquetas en el perfil real, sin avisos; dudas en `REVISAR_PERFIL.md` (**Hito J**, pendiente del usuario). **T38 hecha (2026-12-15)**, aprobada por el revisor (821 pytest y 78 vitest). **Modo autónomo de D47 terminado.** Pendiente del usuario: probar en la web (enfoques, titular, competencias y barra) y el Hito J. Quedan, **T33** (chat principal, datos reales; las cartas, tras T37 y T38) y el hito F del usuario.
- Modo autónomo de la fase 2 (D40): T16 a T30, T32 y T34 en orden; T31 y T33 las hace Claude en el chat principal.
- Historial detallado de cada tarea: `specs/historial_estado.md`.

**D56 (2026-12-25), demo pública:** web con respuestas grabadas en GitHub Pages y prueba con una oferta por issue ([demo.md](demo.md)). Con 4 núcleos y sin GPU, `qwen3.5:9b` tarda entre 51 y 100 s por oferta en GitHub Actions.

## Archivos

| Archivo | Contenido |
|---|---|
| `specs/decisiones.md` | Este índice: estado y próximos pasos. |
| `specs/historial_estado.md` | Registro tarea a tarea de la fase 1 y la fase 2. |
| `specs/decisiones/fase1.md` | D1 a D36. |
| `specs/decisiones/fase2.md` | D37 a D55. |

Al tomar una decisión nueva: añádela al archivo de su fase y apunta aquí el número y el título.

## Índice de decisiones

- D1 Objetivo · D2 Fases · D3 Guardrails · D4 Formato de entrada · D5 Stack · D6 Código y datos separados · D7 Escaparate · D8 Privacidad y autoría · D9 Referencias · D10 Estructura del repositorio · D11 Acceso a otros proyectos · D12 Separación de ofertas · D13 Extracción de requisitos · D14 Perfil y comparación · D15 Semáforo y salida · D16 Diseño fase 1 · D17 Pipeline de desarrollo · D18 Cita vacía · D19 Etiqueta URL y espacios · D20 Ofertas de LinkedIn sin URL · D21 Validación de anotaciones · D22 Configuración y Ollama · D23 Criterios de extracción · D24 Métricas de extracción · D25 Avance autónomo fase 1 · D26 Palabras completas en comparación · D27 Carpeta de salida · D28 Comparación con LLM · D29 Cierre fase 1 · D30 Perfil revisado · D31 Alias completos · D32 Modelo por subagente · D33 Anotaciones de ofertas1 · D34 CV adaptado · D35 Prompt V2 · D36 Conjunto de desarrollo y prueba → `decisiones/fase1.md`
- D37 Alcance fase 2 · D38 Requisitos fase 2 · D37 (2.ª) Anotaciones InfoJobs, V3 y V4 · D39 Diseño fase 2 · D40 Tareas fase 2 y modo autónomo · D41 Ahorro de tokens · D42 Ajustes tras la demo (T35) · D43 Mes en los proyectos (T36) · D44 CV centrado en desarrollo y barra de progreso (T37, T38) · D45 Ajustes tras probar T37 · D46 Enfoques del CV por oferta (T39 a T41) · D47 Modo autónomo para D46 y T38 · D48 Ajuste del guardián tras la pasada de prueba (T42) · D49 Ofertas sin cabecera y pantalla para pegarlas (T43, T44) · D50 Textos fijos y CV en 1 página · D51 CV más completo y en inglés · D52 Proyectos destacados · D53 Formación con fechas y ciudad · D54 Cierre del proyecto → `decisiones/fase2.md`

(Nota: hay dos D37, escritas a la vez desde dos chats. Antes de añadir una decisión, mira el último número.)

## Próximos pasos

1. Revisión de la fase 1 con el usuario (`specs/revision_fase1.md`, `REVISAR_PERFIL.md`).
2. Fase 2, en este orden: ~~T35~~ (hecha) → ~~T31~~ (hecha; Hito G aprobado el 2026-12-15) → **Hito F** (el usuario ejecuta `npm install` y `npm run build` en `web/`, y después `python -m evaluador web --salida CARPETA --resultados EVALUACION.json --perfil PERFIL.yaml`, genera, revisa, aprueba y descarga) → **T37 y T38** (D44, con el usuario aprobando antes su especificación; después, perfil real y Hito I) → **D46** (especificación aprobada el 2026-12-15: T39, T40 y T41 con el Hito J) → **T33** (evaluación real con el conjunto de desarrollo y una única pasada de prueba; el usuario revisa 5 cartas, RF-78).
3. **Pasada de prueba de T33 (2026-12-15): objetivos de RF-77 no cumplidos.** Especificado el ajuste del guardián (D48, bloque 9 de `requisitos_fase2.md`, T42), pendiente de aprobar. Después: T42 → Hito K (alias débiles del perfil) → pasada única de prueba → Hito H. La revisión de 5 cartas (RF-78) sigue pendiente del usuario.
**Siguiente (D49):** ~~T43~~ (hecha el 2026-12-17) → T44 → T42.
4. Dudas abiertas para el usuario en `specs/revision_fase2.md` (secciones T17, T25, T29, T32 y T34). Ya resueltas el 2026-12-14: confirmar al aprobar tras editar, idioma y tiempos (D42), Ollama antes de encolar (D42); sin cambios: el guardián (se mide en T33), `--acuerdo N/M` y la repetida de mayor puntuación.

---

## Estructura del repositorio (confirmada el 2026-12-13)

```
Evaluador_ofertas_cv/
├── specs/            requisitos*.md, diseno*.md, tareas*.md, decisiones.md, decisiones/, historial_estado.md
├── backend/          Python (FastAPI + CLI) con tests/
├── web/              React + TS + Vite
├── data/ejemplos/    ofertas de ejemplo + perfil_ejemplo.yaml (ficticio)
├── .claude/agents/   implementador y revisor
├── .claude/settings.json
├── CLAUDE.md
├── README.md
├── LICENSE           MIT
└── .gitignore        perfil.yaml, .env, node_modules/, .venv/, __pycache__/
```

## Estado 2026-12-17 (D50, T45)

T45 hecha: con `textos` en el perfil, las cartas y el resumen salen de textos fijos y el CV cabe en 1 página (probado con los datos reales: 9 cartas sin fallidas, 9 CV de 1 página). Siguiente: el usuario revisa los PDF; después T46 (pantalla «Mis proyectos») y T44 (pegar ofertas). T42 aparcada. Pendiente menor: en CV en inglés, formación y experiencia siguen en español.

## Estado 2026-12-17 (D51, T47)

T47 hecha: CV con color, relleno automático hasta 1 página y en inglés (probado con los datos reales: 9 CV de 1 página). Siguiente: el usuario revisa los PDF; después T46 (pantalla «Mis proyectos») y T44 (pegar ofertas). La variante con banda y foto queda pendiente de que la pida.

## Estado 2026-12-17 (D54, cierre)

Hechas D52 y D53. Para cerrar, en orden: bloque 13 aprobado → T46 → T44 → repaso final (datos personales en `specs/`, README, búsqueda sensible) → decidir si el repositorio pasa a público. Fuera: CV con foto y T42.

T46 y T44 hechas y subidas (2026-12-17). Siguiente: el usuario las prueba; después, repaso final. Anotado para entonces: tras evaluar desde la web, las ofertas en revisión de la evaluación anterior no salen en Resultados.

## Estado 2026-12-18 (D55, T48)

T48 hecha: botón «Eliminar» en «Documentos exportados» (RF-118). Sin commit hasta que el usuario lo pruebe.
