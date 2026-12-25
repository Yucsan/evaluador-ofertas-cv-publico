# CLAUDE.md

Proyecto: **Evaluador de ofertas contra el CV**, desarrollado con Spec Driven Development.

**Lee primero [specs/decisiones.md](specs/decisiones.md).** Contiene las decisiones tomadas, el estado actual y los próximos pasos.

## Reglas
- Habla con el usuario en español y avanza paso a paso, confirmando cada paso antes de pasar al siguiente.
- No se escribe código hasta que la especificación correspondiente esté aprobada en `specs/`.
- Nunca guardes en este repositorio datos personales reales (CV, `perfil.yaml` real, ofertas reales). Van en el repo privado de datos, aparte.
- Claude nunca firma ni aparece como contribuidor: sin `Co-Authored-By` ni "Generated with Claude" en commits, PR o textos.
- Antes de cada commit: `pytest` y `ruff`; si existe `web/package.json`, también `npx tsc --noEmit` y `npx vitest run` en `web/`. Antes de cada subida: grep de datos sensibles y `git log --grep=claude -i`.
- Cuando se tome una decisión nueva, añádela a `specs/decisiones.md` y actualiza su sección de estado.
