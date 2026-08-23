# Atlas v0.5 · Universo temporal y Capacity Lab

## Objetivo

Reducir dos fuentes de falsa confianza del laboratorio cuantitativo: tratar la lista actual de
empresas como si hubiera existido siempre y asumir que una cartera simulada puede escalar sin
considerar liquidez. v0.5 crea contratos versionados, linaje por decisión y diagnósticos causales;
no afirma que Atlas ya posea datos históricos completos ni convierte una estimación de capacidad
en una recomendación de capital.

## Contrato de universo

`config/quant_universe.json` separa el universo de investigación de la watchlist operativa. Admite
dos modos:

- `current_snapshot_backfill`: conserva la compatibilidad del piloto, pero cada decisión queda
  marcada como retroproyección de la lista actual. Este modo no puede declarar control de
  supervivencia ni delistings.
- `point_in_time_membership`: exige intervalos efectivos por símbolo. Un candidato solo puede
  entrar en una decisión cuando `valid_from <= decision_date <= valid_to`, con extremo final
  abierto cuando corresponda.

El cargador rechaza identificadores inseguros, intervalos invertidos o superpuestos y afirmaciones
incompatibles. El hash canónico del contrato entra al manifiesto. El esquema ya permite incorporar
constituyentes retirados o reingresos sin cambiar el motor; todavía falta adquirir y verificar esa
historia real.

## Capacity Lab

`config/quant_capacity.json` versiona:

- ventana y mínimo de observaciones del volumen monetario diario promedio (ADV);
- límite diagnóstico de participación;
- escenarios hipotéticos de AUM;
- escenarios de costos de transacción.

Para cada operación simulada, Atlas calcula el notional absoluto como
`abs(weight_delta) * AUM`. El ADV usa `raw_close * reported_volume` y termina en
`decision_date`; jamás usa el volumen de la ejecución ni días posteriores. Los artefactos muestran
cobertura, percentil 95, máximo, excesos e AUM implícito al límite. `automatic_aum` y
`recommendation` permanecen nulos.

Es una aproximación diaria de liquidez, no un modelo de impacto. No representa spread intradía,
profundidad, prioridad de cola, liquidaciones forzadas ni capacidad real de ejecución.

## Robustez de fricción

Cada estrategia completa se vuelve a ejecutar con 0, 5, 10 y 25 bps, además del costo base si fuera
distinto. Atlas conserva CAGR, Sharpe, drawdown, rotación y deltas frente al costo base. La tabla es
una prueba de sensibilidad común; no puntúa ni selecciona una ganadora.

## Artefactos nuevos

```text
universe_contract.json
capacity.json
capacity_summary.csv
capacity_trades.csv
robustness_cost_scenarios.csv
```

Todos entran en el manifiesto recursivo. La API los publica únicamente mediante recursos
permitidos y Quant Lab muestra el estado de supervivencia, tres escenarios de AUM y la fricción de
25 bps.

## Ejecución

```powershell
.\scripts\run-stage5-capacity.ps1
```

Después de revisar hora, rutas y supuestos, la tarea local puede instalarse con:

```powershell
.\scripts\install-stage5-task.ps1 -At '20:00'
```

La tarea usa datos almacenados, no contiene credenciales, no conecta un bróker y no envía órdenes.

## Definición de terminado

1. Universo y capacidad viven en contratos JSON versionados y validados.
2. Una prueba demuestra que un entrante futuro y un miembro expirado quedan fuera de la decisión.
3. El snapshot actual no puede afirmar control de supervivencia.
4. Cada operación usa ADV disponible como máximo en la fecha de decisión.
5. Alterar volumen futuro no cambia una estimación histórica de capacidad.
6. Todas las estrategias completas se prueban bajo la misma cuadrícula de costos.
7. Artefactos, API y Quant Lab exponen los diagnósticos sin selección automática.
8. `recommendation`, `automatic_aum`, `investment_ready` y `live_trading` permanecen nulos o falsos.
9. Pruebas, Ruff, TypeScript, build y corrida real terminan correctamente.

## Límites abiertos

- Ingesta de constituyentes históricos y delistings con licencias verificadas.
- Retornos de delisting y acciones corporativas con vintages del proveedor.
- Spread, impacto, profundidad e intradía.
- Optimización robusta fuera de muestra y límites de concentración por sector.
- Paper trading y reconciliación independiente.

Ningún resultado de v0.5 es `investment_ready`.
