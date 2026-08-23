# ADR 0010 · Ledger prospectivo antes de paper trading

## Estado

Aceptado para Atlas v0.7.

## Contexto

Las correcciones estadísticas de v0.6 siguen evaluando historia conocida. Conectar un motor de
paper trading ahora añadiría estado de órdenes, fills y permisos sin haber acumulado primero
predicciones selladas que puedan juzgarse después.

## Decisión

Atlas conserva diariamente la cartera experimental vigente en un JSONL local encadenado por hash.
El identificador fija fecha, datos fuente, pesos, costos y horizontes. La misma observación es
idempotente; otra observación para la misma fecha se rechaza. Solo datos posteriores pueden madurar
un horizonte. Replays históricos no crean registros.

La cadena se trata como evidencia contra reescrituras accidentales, no como almacenamiento
inmutable. No se añade una base distribuida, firma externa ni servicio pago. El módulo permanece
separado de ejecución y no tiene conceptos de orden o credencial.

## Consecuencias

Atlas ya puede trabajar cada día y construir un historial genuinamente posterior a la señal. Habrá
muchos horizontes pendientes durante los primeros meses, que es el comportamiento correcto. Paper
trading queda pospuesto hasta que exista evidencia madura suficiente y una reconciliación separada.
