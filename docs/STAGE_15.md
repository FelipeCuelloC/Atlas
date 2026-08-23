# Etapa 15 · Evidence-Aware Batch Planner

## Objetivo

Atlas v0.15 decide qué pocas tareas merecen llegar al worker local. La cola sellada puede contener
decenas de candidatas con la misma prioridad; tomar simplemente las primeras concentra el lote por
orden incidental. El planificador inspecciona todas con la compuerta v0.14 y propone un lote pequeño
sin invocar Ollama.

## Política determinista

Las candidatas se ordenan por:

1. prioridad explícita de la cola;
2. cobertura de términos de la pregunta;
3. score máximo de relevancia;
4. posición estable en la cola como desempate.

La primera pasada exige ticker y familia de pregunta nuevos. Una segunda pasada conserva diversidad
por ticker, y solo después rellena plazas restantes. La familia se deriva de los términos específicos
ya auditados por Evidence Gate. Cada paquete recibe `planned`, `ready_not_selected` o
`blocked_relevance`, además de ranking y posición del lote.

El worker v0.12 usa exactamente el mismo plan. Solo los paquetes `planned` pueden generar una
solicitud local; el fingerprint del intento incluye el plan completo para que un cambio en una
candidata no seleccionada también pueda alterar de forma trazable la elección.

## Resultado real inicial

`preflight-20260822-44883ee2` inspeccionó 49 candidatas: 49 relevantes, 3 planificadas, 46 diferidas
y 0 bloqueadas. El lote diverso fue:

- GOOGL · `operating_cash_flow`;
- AAPL · `net_income`;
- CAT · `capital_expenditures`.

Los tres primeros fragmentos proceden de estados financieros. El preflight hizo cero llamadas al
modelo, internet externo, credenciales, broker u órdenes. No se ejecutó un nuevo lote Ollama porque
la cola original ya agotó su presupuesto de intentos; v0.15 no evade esa barrera.

## Límites

El ranking no estima valor económico ni dificultad humana. Un score léxico alto puede favorecer
fragmentos largos o términos repetidos, y diversidad no equivale a utilidad. No existe todavía
feedback humano suficiente para aprender pesos o comparar esta heurística con otra. Las 46 tareas
diferidas siguen siendo propuestas, no trabajo rechazado ni completado.

## Definición de terminado

- Todas las candidatas elegibles se validan antes de seleccionar el lote.
- Solo evidencia `adequate` puede ser planificada.
- Prioridad, relevancia, ticker, familia y desempate son deterministas.
- Worker y preflight comparten el mismo plan y fingerprint.
- API y UI muestran inspeccionadas, relevantes, planificadas, bloqueadas y cero llamadas reales.
- La corrida real es idempotente y conserva todas las invariantes research-only.

