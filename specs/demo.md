# Demo pública (D56)

Dos formas de ver el evaluador sin instalarlo. Solo datos ficticios.

## Web con respuestas grabadas (GitHub Pages)

- La misma interfaz de `web/src`, sin cambios. `web/demo/` sustituye a la API en el navegador.
- Los datos salen de `backend/scripts/grabar_demo.py`, que ejecuta el evaluador real (`qwen3.5:9b`) con
  `data/ejemplos/`. Se vuelve a ejecutar a mano cuando cambien los tipos de la API o las ofertas de la demo.
- Funciona: ver resultados, generar (progreso simulado), revisar, aprobar, descartar, reabrir y descargar.
- No funciona, y lo dice: evaluar texto nuevo, editar, pedir cambios, cambiar enfoque y tocar el perfil.
- Un aviso fijo indica que las respuestas están grabadas.

## Prueba con una oferta propia (issue)

- Una issue con título `[demo]…` lanza `probar-oferta.yml`, que comenta el semáforo y cierra la issue.
- El texto es de un desconocido: entre 100 y 12000 caracteres, una sola oferta, solo en una variable de entorno,
  y lo que se cita en el comentario va sin menciones, enlaces ni HTML.
- El flujo solo puede leer el código y escribir en issues. No genera cartas.
