# ADR 0033 · Foco en renta fija colombiana durante ocho semanas

Estado: aceptado · 4 de octubre de 2026, por aprobación explícita del usuario.

## Razón

Atlas abarca muchas áreas pero no tiene resultados prospectivos del producto que justifiquen
seguir ampliando alcance. Se prioriza una entrega semanal verificable: monitor de una página
de TES colombianos y macro relevante, con pronósticos fechados y calificados.

## Decisión

Cerrar Biblioteca v0.27 y aplicar configuración compartida `project_focus.json`.
Empresa, Mundo, red causal, Economic Brain y laboratorio quedan congelados. Ocultar navegación
y bloquear comandos/trabajos mutantes relacionados; no arrancar el worker del laboratorio.
Conservar implementación, pruebas y datos. No entrenar modelos nuevos durante el congelamiento.
Las tareas programadas existentes permanecen registradas, pero sus comandos congelados fallan
explícitamente; no modificar el programador de Windows ni leer sus credenciales.

La configuración exige un booleano y fechas separadas por 56 días. Ausencia o invalidez
bloquea la operación con error accionable; la fecha final no desbloquea nada automáticamente.
Las pruebas heredadas CLI usan la bandera desactivada dentro del test, nunca en producción.
Quant/Fase 4 conservan consultas históricas fuera del menú principal; sus escritores y los cinco jobs heredados quedan pausados para impedir rutas indirectas hacia módulos congelados. El foco no avala resultados.

Solo integrar fuentes públicas después de revisar términos y formato. Conservar fuente, URL,
fecha de consulta y fecha del dato. Documentar huecos de licencia/disponibilidad.
No presentar datos reconstruidos como pronósticos prospectivos.

En Hito 2, cada pronóstico público será una entrada nueva y un commit fechado. La resolución
y las correcciones serán entradas adicionales, sin editar la emisión. Se definirán reglas
de resolución y puntuación antes de publicar; el historial público no contiene datos privados.
Git es trazabilidad, no garantiza inmutabilidad frente a reescritura administrativa: el Hito 2
deberá incluir verificaciones de append y documentar las protecciones del repositorio.

LinkedIn será la vitrina y GitHub Pages el archivo. Postmaker generará PNG desde el monitor
del mismo corte, con fuentes, fecha y aviso educativo. Hito 0 crea el espacio sin exportar
cifras inexistentes; Hito 2 implementará el generador con datos reales. No publicar automáticamente.

## Consecuencias

El producto inicial puede mostrar pendientes hasta disponer de fuentes permitidas. Se evita
confundir desarrollo con validación. Cada hito necesita plan aprobado y evidencia de cierre.
Semanas 5–8 admiten solo correcciones y ahorro de tiempo; el Hito 8 decide continuidad.
Sin órdenes, bróker, custodia ni asesoría. Se conservan los tres flags de investigación.
