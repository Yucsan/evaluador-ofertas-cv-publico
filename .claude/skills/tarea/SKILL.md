---
name: tarea
description: Orquesta una tarea de specs/tareas.md o specs/tareas_fase2.md (por ejemplo /tarea T03 o /tarea T16) con los subagentes implementador y revisor. Solo la invoca el usuario.
disable-model-invocation: true
argument-hint: T01..T34
---

Orquesta la tarea **$ARGUMENTS** según `specs/pipeline.md` (sección 4). Habla con el usuario en español.

## 1. Comprobar
- Busca `$ARGUMENTS` en `specs/tareas.md` (T01–T15) o en `specs/tareas_fase2.md` (T16 en adelante). Si no existe o falta el argumento, dilo y para.
- Si la tarea está marcada **(chat principal)** (por ejemplo T31 o T33), no lances subagentes: dilo y para.
- Lee el estado en `specs/decisiones.md`. Si la tarea anterior no figura como hecha, avisa al usuario y para hasta que lo confirme.
- Si la tarea necesita algo del usuario (por ejemplo T13: permiso para leer los CV, o datos del repo privado), pídelo y para. Los subagentes nunca acceden al repo privado.

## 2. Implementar
Lanza el subagente `implementador` con: la tarea `$ARGUMENTS` y, en rondas siguientes, el informe completo del revisor.
Si su informe trae **dudas sobre la spec**, preséntaselas al usuario y para: las specs solo cambian con su aprobación.

## 3. Revisar
Lanza el subagente `revisor` con la tarea y el informe del implementador.

## 4. Corregir
Si el veredicto es `CAMBIOS`, vuelve al paso 2 con el informe del revisor. Como máximo **2 rondas de corrección**. Si tras la segunda sigue en `CAMBIOS`, para y presenta los problemas pendientes al usuario.

## 5. Presentar al usuario
Un resumen breve:
- qué se ha hecho (archivos),
- CP cubiertos,
- resultado de `pytest` y `ruff`,
- veredicto del revisor y sugerencias no bloqueantes,
- si la tarea tiene hito 🏁, qué puede probar el usuario y con qué comando.

Termina preguntando si da la tarea por buena.

## 6. Tras la confirmación del usuario
- Actualiza la sección de estado de `specs/decisiones.md` (tarea hecha y fecha).
- Si existe el repositorio git: ejecuta el grep de datos sensibles, propón el mensaje de commit (en español, sin `Co-Authored-By` ni menciones a Claude) y haz el commit solo si el usuario lo aprueba.
