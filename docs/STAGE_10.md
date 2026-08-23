# Etapa 10 · Decision Journal

## Objetivo

Atlas v0.10 empieza a medir la calidad de nuestras propias hipótesis. Toma las versiones de tesis
existentes al corte, construye un registro temporal de cada afirmación humana y calcula métricas de
calibración solo cuando existe una probabilidad previa, un resultado resuelto y evidencia
identificada.

El journal no decide qué comprar. Conserva `calibration_claim`, `automatic_conclusion` y
`recommendation` en `null`; `investment_ready` y `live_trading` permanecen en `false`.

## Cómo se crea una predicción calificable

Una hipótesis sigue necesitando afirmación, métrica, operador, umbral y fecha límite. v0.10 añade
una probabilidad humana entre 0,01 y 0,99:

```powershell
.\scripts\run-thesis-add.ps1 AAPL `
  -Statement "El margen operativo se mantiene por encima de 25%" `
  -Metric operating_margin -Operator '>=' -Threshold 25 `
  -Deadline 2027-12-31 -Confidence 0.65
```

La probabilidad se captura antes del resultado. No incluirla sigue siendo válido para hipótesis
antiguas o cualitativas, pero esa observación se marca como no calificable y no altera Brier ni
log-loss. Cambiar después la probabilidad no crea una segunda versión de la misma afirmación.

## Contrato temporal y de evidencia

1. El journal lee la última versión de cada tesis con `as_of_date <= corte`.
2. Rechaza hipótesis creadas o evaluadas después del corte.
3. Una condición incumplida se resuelve `not_met` en su fecha límite, no un día después.
4. Solo puntúa estados `met` o `not_met` con probabilidad explícita y al menos un `evidence_id`.
5. Hipótesis abiertas, sin definición, sin probabilidad o sin evidencia permanecen visibles pero no
   calificables.
6. Una revisión distinta para un corte ya sellado falla; debe publicarse en una fecha posterior.

## Métricas

- **Brier score:** error cuadrático medio entre probabilidad y resultado binario; 0 es perfecto.
- **Log-loss:** penaliza especialmente la seguridad alta en resultados incorrectos.
- **Hit rate:** fracción observada de hipótesis resueltas como `met`.
- **Bins de calibración:** confianza media y frecuencia observada por intervalo configurable.

El umbral inicial exige 30 resoluciones calificables antes de llamar a la muestra
`descriptive_sample_available`. Incluso entonces Atlas no emite por sí solo una afirmación de
calibración, causalidad, habilidad inversora o recomendación.

## Ledger y artefactos

`state/decision_journal.jsonl` es append-only, idempotente y encadenado por SHA-256. Cada corrida
vive en `.atlas-runtime/artifacts/decisions/<run-id>/` y contiene:

- `summary.json`: conteos, estado de muestra y métricas agregadas.
- `hypotheses.json`: registro normalizado, estado, probabilidad, resultado y evidencia.
- `calibration.json`: scores y bins, incluidos los bins vacíos.
- `audit.json`: barreras temporales, de evidencia y research-only.
- `config.json` y `manifest.json`: contrato aplicado y hashes de artefactos.

La cadena detecta reescrituras, pero no reemplaza firmas externas ni almacenamiento inmutable.

## Ejecución

El ciclo completo recomendado es:

```powershell
.\scripts\run-stage10-decision-journal.ps1
```

Para diagnóstico aislado:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance decision-journal --as-of 2026-08-22
```

La tarea diaria es opcional y no se instala sola:

```powershell
.\scripts\install-stage10-task.ps1 -At '21:00'
```

## Fuera de alcance

- Inventar probabilidades faltantes con un LLM o inferir intención del texto.
- Editar retrospectivamente una predicción después de observar el resultado.
- Calificar hipótesis sin evidencia o usar ejemplos demo como datos reales.
- Confundir hit rate con retorno, alfa, significancia o capacidad de inversión.
- Recomendaciones, capital automático, broker u órdenes.

## Definición de terminado

- Las probabilidades humanas válidas se conservan en tesis versionadas.
- El corte excluye versiones, creaciones y evaluaciones futuras.
- Solo resoluciones con probabilidad y evidencia contribuyen a Brier y log-loss.
- Repetir el mismo corte es idempotente; revisarlo falla de forma cerrada.
- Research Operations, API y Evidence Explorer proyectan el journal sin conclusiones automáticas.
- Pruebas, Ruff, TypeScript, build, navegador y corrida real pasan.
