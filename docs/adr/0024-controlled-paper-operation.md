# ADR 0024 · Evidencia paper antes de cualquier piloto

## Estado

Adoptada en Atlas v0.20.

## Decisión

La Fase 4 empieza con un motor paper append-only, reconciliación independiente, límites fail-closed
y una compuerta de promoción separada. Las sesiones retrospectivas o capturadas tarde no cuentan
como madurez. Las aprobaciones humanas quedan ligadas al hash exacto de la evidencia y nunca
autorizan ejecución por sí mismas.

## Consecuencias

- Atlas debe esperar sesiones futuras reales para demostrar madurez.
- Un defecto compartido entre simulación y reporte tiene una segunda oportunidad de ser detectado.
- Cualquier kill switch, discrepancia o límite bloquea la operación paper y la promoción.
- No existe promoción automática, adaptador de bróker ni orden real en este incremento.
