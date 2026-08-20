# ADR 0001 · Monolito modular local primero

- Estado: aceptado
- Fecha: 2026-08-19

## Contexto

Atlas comienza en una laptop con recursos y espacio limitados, pero su visión incluye numerosas
fuentes, modelos, agentes e interfaces. Adoptar todos los servicios descargados desde el primer día
crearía más operación que producto.

## Decisión

Comenzar como un paquete Python modular con DuckDB y Polars. Las fronteras entre capas serán
explícitas, pero funcionarán en un solo proceso. Componentes externos entrarán mediante adaptadores
y pruebas de concepto, no mediante copia masiva de código.

## Consecuencias

- El primer flujo es fácil de ejecutar, probar, respaldar y entender.
- Podemos reemplazar una capa sin reescribir las demás.
- Algunas funciones avanzadas quedan pospuestas hasta demostrar una necesidad real.
- Escalar significará extraer módulos medidos, no diseñar microservicios hipotéticos.

