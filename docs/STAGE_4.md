# Atlas v0.4 · Torneo de investigación y vigilancia

## Objetivo

Comparar varias ideas cuantitativas de forma reproducible sin convertir el mejor resultado
histórico en una recomendación. v0.4 añade un registro versionado, el primer factor fundamental
SEC point-in-time, artefactos por candidato, vigilancia entre corridas y una vista operativa en
Quant Lab. Sigue siendo investigación local: no predice con certeza, no optimiza dinero real y no
envía órdenes.

## Registro y contrato común

`config/quant_strategies.json` declara cuatro candidatos:

- momentum de 63/252 sesiones más baja volatilidad;
- momentum puro como ablación;
- baja volatilidad como control defensivo;
- calidad y crecimiento con márgenes, crecimiento anual y retorno sobre activos SEC.

Los pesos deben ser positivos, sumar uno y usar factores permitidos. Todos los candidatos comparten
los precios, calendario mensual, ejecución al siguiente cierre, inicio de atribución posterior,
cartera long-only, límite por posición, costo total y folds walk-forward purgados de
`config/quant_baseline.json`. La política obligatoria es
`research_only_no_automatic_winner`; `automatic_winner` y `recommendation` siempre son nulos.
Atlas conserva las métricas de historia completa de cada candidato y calcula además una ventana
común, iniciada cuando todos tienen señal disponible. La interfaz compara CAGR, Sharpe, drawdown y
rotación de esa ventana homogénea para no enfrentar periodos distintos como si fueran equivalentes.

## Fundamentales point-in-time

Para cada fecha de decisión Atlas reconstruye los estados anuales disponibles hasta el día
anterior y exige un periodo completo para:

- margen operativo;
- margen neto;
- crecimiento anual de ingresos;
- retorno sobre activos promedio.

Una presentación fechada en `t` se considera utilizable desde `t + 1 día calendario`. Las
correcciones y comparativos posteriores solo cambian decisiones posteriores. Cada fila conserva
periodo económico, última fecha de presentación, primera fecha de disponibilidad y hashes de las
fuentes SEC utilizadas.

El corte por fecha de presentación controla la fuga económica, pero Atlas todavía reconstruye el
pasado desde la descarga actual de Company Facts. No existen snapshots históricos del proveedor;
esta limitación se declara como `fundamental_vendor_vintage_bias` y prohíbe interpretar el resultado
como invertible.

## Artefactos

Cada corrida añade:

```text
strategy_registry.json
tournament.json
strategy_comparison.csv
strategy_fold_metrics.csv
fundamentals_pit.csv
monitoring.json
strategies/<strategy_id>/
  decisions.csv
  metrics.json
  fold_metrics.csv
  equity.csv          # solo cuando existen datos suficientes
  positions.csv
  trades.csv
```

El manifiesto calcula SHA-256 de forma recursiva y el fingerprint central incluye comparación,
folds y fundamentales. Los archivos históricos de la línea base se conservan para compatibilidad.

## Vigilancia

La primera ejecución establece una línea base. Las siguientes comparan candidatos equivalentes y
ponen el estado en `watch` cuando aparece cualquiera de estos cambios:

- caída de Sharpe mayor a 0,50;
- caída de CAGR mayor a 5 puntos porcentuales;
- drawdown que empeora más de 5 puntos;
- rotación superior a 1,5 veces la corrida anterior;
- cobertura fundamental completa inferior a 50 %;
- menos de tres candidatos o ausencia de métricas por fold.

Los avisos explican el umbral y el delta, pero no cambian una tesis ni promueven una estrategia.

## Ejecución y automatización

```powershell
.\scripts\run-stage4-tournament.ps1
```

La corrida usa únicamente datos ya almacenados. Después de revisar hora, rutas y supuestos, la tarea
local puede registrarse con:

```powershell
.\scripts\install-stage4-task.ps1 -At '19:30'
```

La tarea no descarga credenciales ni ejecuta brókeres. Debe programarse después de la actualización
diaria de datos.

## Puertas verificables y límites abiertos

La suite cubre validación del registro, temporalidad de mercado, presentación SEC del mismo día,
correcciones posteriores, reproducibilidad, monitoreo y contrato API. El frontend debe superar
TypeScript, build y revisión visual.

Siguen abiertos el universo histórico sin supervivencia, delistings, vintages de ajustes y de
Company Facts, capacidad, impacto de mercado, datos intradía y paper trading. Ningún resultado de
v0.4 es `investment_ready`.

v0.5 construye el contrato temporal y el primer diagnóstico de capacidad sin afirmar que los datos
históricos faltantes ya existan. Consulta `docs/STAGE_5.md`.
