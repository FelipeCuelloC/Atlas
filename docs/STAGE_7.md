# Atlas v0.7 · Forward Validation Ledger

## Objetivo

Empezar a acumular evidencia que nazca después de una señal, sin conectar un bróker. v0.7 sella la
cartera experimental vigente en cada fecha de corrida y permite que actualizaciones posteriores
midan horizontes futuros. Así Atlas deja de depender exclusivamente de historias que ya vimos.

## Contrato

`config/quant_forward_validation.json` fija:

- estrategia observada;
- horizontes de 21, 63 y 126 sesiones;
- costo de entrada explícito;
- número mínimo de posiciones;
- política `research_only_append_only_no_orders`.

Una corrida actual crea un registro con fecha de emisión, corte de datos SHA-256, decisión fuente,
pesos, horizontes y hash del registro anterior. El identificador depende de todo el contenido
económico. Repetir la misma fecha y los mismos datos no duplica; intentar sustituir esa fecha con
otra señal o revisión de datos hace fallar la corrida.

Las corridas históricas siguen siendo válidas para investigación, pero quedan marcadas como
`historical_replay_not_registered` y no escriben el ledger. Esto impide convertir una repetición
retroactiva en evidencia prospectiva.

## Reconciliación futura

Para cada registro Atlas toma retornos por símbolo únicamente cuando `date > issued_as_of`. Evalúa
una cartera estática con los pesos sellados y descuenta una vez el costo de entrada. Un horizonte
permanece `pending` hasta reunir todas sus sesiones completas; después conserva retorno realizado,
retorno anualizado, fechas y cobertura. Nunca usa sesiones anteriores para rellenar el resultado.

Los horizontes pueden solaparse entre emisiones diarias. Esa redundancia es deliberada: permite
medir estabilidad por cohortes de fecha en una etapa posterior sin modificar los registros
originales.

## Cadena y límites de seguridad

El ledger vive en `.atlas-runtime/state/quant_forward_validation.jsonl`, fuera de Git. Cada línea
incluye el hash anterior y su propio SHA-256. La escritura es atómica y vuelve a validar toda la
cadena. Esto hace visibles reescrituras accidentales o parciales; no es una prueba criptográfica
externa ni protege contra alguien que reescriba deliberadamente toda la cadena y sus artefactos.

`automatic_promotion`, `recommendation`, `investment_ready` y `live_trading` permanecen nulos o
falsos. No existe adaptador de órdenes.

## Artefactos nuevos

```text
forward_record.json
forward_validation.json
forward_evaluations.csv
```

El registro de la corrida y todas las evaluaciones disponibles entran al manifiesto. La API los
expone mediante recursos permitidos y Quant Lab muestra la cadena, la emisión y el progreso de cada
horizonte.

## Ejecución

```powershell
.\scripts\run-stage7-forward-validation.ps1
```

Después de revisar la hora y el contrato:

```powershell
.\scripts\install-stage7-task.ps1 -At '20:00'
```

## Definición de terminado

1. La política y los horizontes viven en un contrato versionado.
2. Cada registro enlaza su hash al anterior y la cadena completa se verifica antes de usarla.
3. Una repetición idéntica es idempotente.
4. Una sustitución distinta para la misma fecha falla cerrada.
5. Un replay histórico no puede registrarse como prospectivo.
6. Solo sesiones posteriores a la emisión afectan resultados.
7. Artefactos, API, informe y frontend exponen estados pendientes y completos.
8. Ningún resultado promueve una estrategia, recomienda o crea una orden.
9. Pruebas, Ruff, TypeScript, build, navegador y corrida real terminan correctamente.

## Lo que falta para paper trading

- Alimentación diaria continuada hasta madurar los primeros horizontes.
- Comparar previsión con una cuenta simulada independiente y reconciliar fills.
- Modelo de spread e impacto superior al costo fijo de entrada.
- Sellado externo o firma para elevar la garantía del ledger.
- Límites de riesgo, kill switch y separación de permisos antes de cualquier adaptador de broker.

v0.7 registra observaciones prospectivas; no ejecuta paper orders ni dinero real.
