# ADR 0003 · Carpeta local autocontenida

- Estado: aceptado
- Fecha: 2026-08-20

## Contexto

El usuario prefiere que Atlas no dependa de OneDrive ni reparta sus archivos entre varias carpetas.
El proyecto debe ser fácil de encontrar, abrir y asociar con GitHub Desktop.

## Decisión

Mantener código, entorno y estado operativo bajo una sola carpeta local `Desktop\Atlas`. Git solo
versiona código y documentación; `.venv` y `.atlas-runtime` permanecen dentro de la carpeta, pero
están ignorados y nunca se suben. `ATLAS_HOME` conserva la posibilidad de separar los datos después.

## Consecuencias

- Mover o respaldar Atlas localmente requiere una sola carpeta.
- GitHub recibe únicamente archivos reproducibles y revisables.
- Borrar `.venv` no afecta datos; borrar `.atlas-runtime` sí elimina el historial local.
- La carpeta completa puede crecer, por lo que habrá que vigilar el espacio disponible.

