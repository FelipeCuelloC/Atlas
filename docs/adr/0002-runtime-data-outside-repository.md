# ADR 0002 · Datos operativos fuera del repositorio

- Estado: reemplazado por ADR 0003
- Fecha: 2026-08-20

## Contexto

El repositorio está dentro de OneDrive. DuckDB, informes y archivos temporales cambian con frecuencia;
sincronizarlos puede consumir espacio, generar conflictos y bloquear archivos abiertos.

## Decisión

Mantener únicamente código y archivos pequeños versionables en el repositorio. El estado operativo
vive por defecto en `%LOCALAPPDATA%\Atlas`. La variable `ATLAS_HOME` permite trasladarlo a otra unidad
sin cambiar el código.

## Consecuencias

- OneDrive no sincroniza la base ni los informes generados.
- El repositorio puede borrarse o clonarse de nuevo sin mezclar código con estado local.
- Respaldar el repositorio no respalda los datos; el plan de copias de seguridad será independiente.
- Los comandos muestran siempre la ruta efectiva para que no exista estado oculto.
