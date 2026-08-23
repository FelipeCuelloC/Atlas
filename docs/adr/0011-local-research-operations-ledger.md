# ADR 0011 · Ciclo local de Research Operations

## Estado

Aceptado para Atlas v0.8.

## Contexto

Las etapas anteriores podían ejecutarse por separado, pero dejar una laptop trabajando requiere
exclusión mutua, health checks, semántica de fallos, idempotencia y un historial operativo. Adoptar
Dagster o Temporal ahora añadiría servicios, dependencias y mantenimiento antes de demostrar que
el ciclo local necesita distribución.

## Decisión

Implementar primero un coordinador Python pequeño dentro del monolito modular. El coordinador:

- consume los contratos existentes sin duplicar lógica cuantitativa;
- bloquea ante datos no operativos o cadenas inválidas;
- usa una huella de entrada para evitar trabajo repetido;
- conserva artefactos por corrida, ledger SHA-256 y heartbeat atómico;
- expone solo proyecciones GET mediante la API loopback;
- mantiene ausentes ejecución, recomendación, permisos de bróker y promoción automática.

Windows Task Scheduler invoca un script versionado, pero su instalación continúa siendo una
acción humana separada.

## Consecuencias

Atlas puede operar diariamente en una laptop sin un servicio premium y deja evidencia suficiente
para diagnosticar fallos. La cadena detecta reescrituras accidentales, pero no sustituye una firma
externa ni almacenamiento inmutable. Las alertas son locales y requieren que una persona consulte
el terminal o el código de salida.

## Criterio para migrar

Evaluar Dagster cuando existan varias fuentes con dependencias, reintentos parciales y tiempos de
ejecución que ya no puedan explicarse con un único ciclo local. Evaluar Temporal solo cuando haya
trabajadores distribuidos o flujos que deban sobrevivir despliegues. Cualquier migración debe
preservar idempotencia, hashes, barreras temporales y ausencia de órdenes.
