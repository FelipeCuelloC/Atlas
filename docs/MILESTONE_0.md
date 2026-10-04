# Hito 0 · Cerrar y congelar

Fecha: 4 de octubre de 2026. Versión: 0.27.1. Estado: verificaciones completadas; integración final registrada en el informe de entrega.

## Cambio

Biblioteca v0.27 y correcciones revisadas, foco TES por configuración, cuatro accesos
principales (Inicio, Biblioteca, Postmaker, Trabajos) y laboratorio sin arranque automático.
Los enlaces directos a áreas congeladas muestran el motivo. Se conservan código, datos y pruebas.
Los cinco trabajos heredados y sus comandos mutantes quedan pausados; Quant/Fase 4 siguen como consulta histórica. Los comandos, incluidos los invocados por scripts, se bloquean antes
de producir evidencia. Los scripts con credenciales tienen preflight antes de cargarlas.

README nuevo, roadmap por hitos y ADR 0033. Postmaker es un espacio preparado: generación
PNG vinculada al monitor real en Hito 2. No existe aún una imagen de análisis TES para publicar.

## Verificación

- Suite completa offline: **440 passed**, código de salida 0, 212,04 segundos.
- Pruebas específicas del foco: **24 passed**; incluyen rutas indirectas y cinco jobs.
- Ruff y formato de archivos Python modificados: limpios.
- TypeScript y build de producción: limpios; cinco pruebas de navegación/frontend pasan.
- Todos los scripts PowerShell analizados mediante AST: sin errores de sintaxis.
- Navegador: Inicio y Postmaker comprobados y capturados; cuatro accesos principales,
  enlace directo a Empresa bloqueado, PDF local con texto seleccionable y cambios de página.
  Sin errores de consola ni desbordamiento horizontal en la ventana de 1280 píxeles comprobada.
- Revisión independiente: dos rutas indirectas detectadas y corregidas; relectura confirmó cierre.
- Doce archivos financieros (once ledgers y DuckDB) conservan los hashes del inicio de Hito 0.
- Inventario de procesos: ningún worker lab-run activo. Tres tareas Atlas permanecen registradas;
  sus scripts mutantes comprueban la política antes de ejecutar.

Capturas: `docs/assets/hito0-monitor.png` y `docs/assets/hito0-postmaker.png`.
La suite completa se repitió después de corregir los hallazgos; no se certifica solo la ejecución previa.
Las pruebas heredadas CLI se ejecutan con congelamiento desactivado exclusivamente en tests;
las nuevas pruebas comprueban la política activa, errores y ausencia de escrituras.

## Pendientes y riesgos

Hito 1 exige revisar fuentes y términos antes de integrar. No hay datos TES cargados,
pronósticos TES, Brier del nuevo producto ni publicaciones. No se atribuye al monitor
evidencia antigua de acciones estadounidenses. Las tareas programadas no se borran;
los comandos congelados devuelven error y podrían producir avisos del programador.

No se tocó promoción ni identidades. Sin trading real; análisis educativo, no asesoría.
