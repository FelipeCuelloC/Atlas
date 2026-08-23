# ADR 0008 · Contratos internos para universo temporal y capacidad

## Estado

Aceptado para Atlas v0.5.

## Contexto

El torneo v0.4 usaba la watchlist actual durante toda la historia y modelaba costos lineales sin
relacionar el tamaño hipotético de las operaciones con liquidez. Adoptar un motor externo antes de
definir estas semánticas trasladaría los sesgos a otra dependencia sin resolverlos.

## Decisión

Atlas incorpora dos módulos pequeños y deterministas en el núcleo:

- un contrato de membresía con intervalos efectivos, fuente y hash;
- un diagnóstico de capacidad basado en ADV causal y escenarios explícitos de AUM/costos.

El modo de compatibilidad se denomina `current_snapshot_backfill` y no puede declarar control de
supervivencia. La capacidad nunca produce un AUM recomendado. Ambos módulos operan sobre tablas
Polars, sin red, interfaz o proveedor de IA.

## Consecuencias

- El historial real de membresía puede llegar después mediante un adaptador sin reescribir la
  selección de cartera.
- Las corridas actuales siguen siendo comparables, pero la limitación de supervivencia se vuelve
  verificable en lugar de quedar solo en texto.
- El cálculo diario permite detectar órdenes evidentemente grandes, aunque no sustituye un modelo
  de impacto o microestructura.
- MLflow, DVC, Qlib, LEAN o NautilusTrader siguen fuera del núcleo hasta demostrar una ventaja
  operacional medida sobre este contrato simple.
