# Revisión de la fase 1 (pendiente con el usuario)

Dudas resueltas por Claude durante el avance autónomo (D25). Cada una indica la opción elegida para revisarla juntos.

## Pendiente del usuario
- ~~Ruta de los CV para T13~~: resuelto, están en el repo privado (`cv/`).

## Dudas por tarea

### T09. Perfil
- Los años de una experiencia se calculan con los meses completos, contando el de inicio y el de fin: de 2023-01 a 2023-12 sale 1 año. En el puesto actual, el mes en curso cuenta entero.
- `id`: solo minúsculas, números y guiones (`^[a-z0-9-]+$`), sin tildes ni `ñ`.
- Un texto de solo espacios cuenta como vacío. `hasta: ""` equivale al puesto actual.
- Las seis secciones son opcionales. No se comprueba que `hasta` sea posterior a `desde`: si no lo es, los años salen 0.
- El código de salida de CP-36 (perfil sin evidencia) se prueba en T12, con `evaluar --perfil`.
- El perfil de ejemplo no tiene nombre de persona, porque el modelo no tiene ese campo.

### T10. Comparación por código
- **Se aparta del diseño §4.6 (D26):** los nombres y alias del perfil se buscan en la cita como **palabras completas**, para todos los nombres y no solo los de menos de 3 caracteres. Así «Java» no casa con «JavaScript» ni «SQL» con «PostgreSQL». A cambio, «Python» no casa con «Python3» ni «Git» con «GitHub» si no se añaden como alias.
- Una oferta sin requisitos queda `no_evaluada`, con el motivo «sin requisitos que comparar» (sale gris).
- Si el perfil no tiene los años del elemento, el requisito queda en `cumple` y la justificación avisa de que el perfil no indica los años.
- Si hay varios candidatos, en los años cuenta el que más tiene. En los idiomas cuenta el nivel más bajo y, si la cita da varios niveles, se toma el más bajo.
- Años en la cita: «N», «N+», «N-M», «N o más», «entre N y M», «N to M», «yrs» y números con letras hasta diez. En los rangos se toma la cifra más baja. La edad («mayor de 18 años», «over 18») no cuenta.
- `comparar()` trabaja oferta a oferta; el modo sale de `config.comparacion`.

### T11. Semáforo
- Si una oferta no tiene requisitos obligatorios, la puntuación se calcula con los deseables, pero para el verde solo cuentan los huecos obligatorios (que son 0). Por eso 10 deseables con 2 huecos dan 80 y verde, mientras que 10 obligatorios con 2 huecos dan ámbar. Revisar en el Hito E.
- En ese caso, `puntuacion_deseables` vale lo mismo que `puntuacion`.
- Una oferta sin deseables tiene `puntuacion_deseables = None` y, al desempatar, va detrás de una con deseables al 0 %.
- El redondeo es «la mitad hacia arriba» (12,5 → 13), no el de Python (12,5 → 12).

### T12. Salida y comando `evaluar`
- **Carpeta de salida (D27):** fuera del repo, sin aviso; dentro de `<raíz>/resultados/` (en `.gitignore`), se permite con aviso, para la demo; en cualquier otro sitio del repo, error antes de contactar con Ollama. `evaluar_extraccion.py` sigue rechazando todo lo que esté dentro del repo.
- El JSON guarda el modelo de extracción y `modo_comparacion` aparte. El «sin-llm» de RF-29 ya no tiene sentido, porque la extracción siempre usa el LLM.
- `--perfil` y `--salida` son obligatorios. Si faltan, el mensaje sale en español y el código de salida es 1.
- La tabla muestra el número de avisos; el texto de los avisos va en el Markdown.
- Las ofertas grises van aparte y no cuentan como fallos. Si todas son grises, se escriben los archivos y el código de salida es distinto de 0.
- Un eliminatorio aparece en «Eliminatorios» y también en «Huecos obligatorios».
- **Limitación conocida:** en modo `codigo`, un requisito de experiencia sin tecnología («Experiencia mínima de dos años») no tiene candidatos y sale `hueco`. En la demo, Quelvia queda en rojo con 0. Revisar con T14 (modo `llm`) o en el Hito E.

### T14. Comparación con LLM (D28)
- Las reglas fijas de idiomas y años se aplican como tope después del LLM: solo bajan `cumple` a `parcial`. Alternativa descartada: dejar que el LLM decida solo.
- El perfil que se envía al LLM lleva más campos que los del diseño §4.6 (alias, datos de las experiencias, formación y certificaciones), nunca la evidencia.
- Un `hueco` del LLM que trae `id` los pierde sin aviso. El aviso `revisar_hueco` solo sale cuando el `hueco` lo dice el LLM, no cuando lo pone el guardrail.
- `VERSION_COMPARACION` no se guarda en el JSON. Revisar cuando se comparen los dos modos con métricas.
- La limitación de T12 se resuelve en modo `llm`: en la demo, «Experiencia mínima de dos años» sale `cumple` con un `id` de `experiencia`.

### Pipeline (pregunta del usuario, 2026-12-13)
- ¿Subagentes con Sonnet para ahorrar tokens? Propuesta: el implementador con Sonnet y el revisor con el modelo de la sesión, porque `pipeline.md` §2.3 avisa de que un revisor más débil deja pasar errores. Cambiaría §2.3 y el frontmatter de `.claude/agents/implementador.md`. Pendiente de decidir para la fase 2; no se ha tocado nada.

### T13 / Hito E. Primera evaluación real (detalle en `REVISAR_PERFIL.md` del repo privado)
- Se evaluaron 38 ofertas reales (dos archivos) en los dos modos. Resultados en el repo privado, `resultados/`.
- **Modo `codigo`:** 3 verdes de 38. Demasiado estricto: los requisitos de años sin tecnología, las competencias redactadas de otra forma y la formación salen `hueco`.
- **Modo `llm`:** 13 verdes de 38. Demasiado generoso con las competencias (categoría `otro`): las respalda con `id` poco relacionados, a veces con todas las tecnologías a la vez. D3 se cumple siempre (hay un `id` real), pero el respaldo es flojo. Resuelve la limitación de T12 (años sin tecnología).
- **Falso eliminatorio:** pedir un título de nivel inferior (FP de grado medio, ESO) sale `hueco` aunque el perfil tenga uno superior. Opciones: alias en el perfil o, en la fase 2, una regla de «un título superior cubre uno inferior» o una indicación en el prompt. **Resuelto con los alias de `fp-dam` (D31, confirmado en D37).**
- **Grises en modo `llm`:** 2 ofertas con «respuesta no válida en la comparación» tras 2 intentos. Es probable que la causa sea la justificación de 200 caracteres como máximo o los índices en ofertas con muchos requisitos. El motivo concreto no se guarda; convendría registrarlo.
- Una oferta real supera los 16 000 caracteres y sale gris (D13: se dividirá en trozos solo si el problema se repite).
- La extracción a veces toma como requisitos los beneficios de la oferta, y no saca el puesto cuando el título no va en la primera línea.
- **Umbrales:** no se cambian. El problema está en la comparación, no en 80 / 50. Se decide después del Hito C y de revisar a mano unas cuantas ofertas en los dos modos.
- **Ideas para después de la revisión** (sin implementar): que `otro` no cuente para la puntuación o pese menos; limitar el número de `id` por requisito; un prompt más exigente con las competencias; guardar en el JSON el motivo de cada respuesta no válida.
- Tiempos con `qwen3.5:9b`: unos 10 s por oferta en modo `codigo` y unos 20–25 s en modo `llm`.

### T15. Documentación
- El README se comprobó con un clon limpio en una carpeta temporal: `py -m venv`, `pip install -e ".[dev]"`, `separar` (salida idéntica a la del README), `evaluar` del ejemplo con Ollama (19 s, código 0), 321 tests y ruff.
- **Fallo de T12 corregido durante T15:** `minimo_caracteres_oferta` del TOML no tenía efecto; ahora `evaluar` lo aplica. `separar` no tiene `--config` y usa siempre 300. Test nuevo en `test_cli.py`.
- Tildes en PowerShell 5.1: `PYTHONIOENCODING` no arregla la redirección. Lo que funciona es `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`. El README lo explica.
- El README propone `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` como alternativa a llamar a `.venv\Scripts\python.exe`. Quítalo si prefieres no recomendarlo.
- Métricas agregadas: el README dice que aún no hay (Hito C).
- RF-29 aún menciona «sin-llm», que D27 dejó obsoleto. Falta limpiar la spec.

### Privacidad (antes de subir el repo)
- `specs/diseno.md` cita dos empresas de las ofertas reales como ejemplo (líneas 155 y 197: el ejemplo del progreso de `evaluar` y el de las anotaciones). Conviene cambiarlas por empresas ficticias antes de hacer público el repo. No las he cambiado porque son specs aprobadas.
