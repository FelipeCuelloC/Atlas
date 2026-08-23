# Etapa 3 · Laboratorio cuantitativo

## Objetivo

Convertir el histórico auditado de Atlas en experimentos reproducibles que puedan refutarse. La
primera línea base combina momentum de 63 y 252 sesiones con baja volatilidad, construye una
cartera long-only y la compara contra dos referencias equiponderadas. No predice precios, no emite
recomendaciones y no opera.

La etapa se considera terminada únicamente cuando Atlas pueda comparar estrategias sin fuga
temporal, registrar experimentos y degradación, controlar sesgos de universo, construir carteras
con límites y ejecutar pruebas de estrés suficientes para paper trading. La línea base actual es el
primer incremento, no la culminación.

## Contrato temporal ejecutable

1. Un feature fechado en `t` usa precios disponibles hasta el cierre de `t`.
2. La decisión se registra en `t` y solo se ejecuta al cierre de la siguiente sesión disponible.
3. La posición nueva empieza a recibir rentabilidad en la sesión posterior a su ejecución.
4. El rebalanceo ocurre al final de cada mes y el calendario proviene de los datos almacenados.
5. La validación es expanding walk-forward. Entre entrenamiento y prueba se purgan al menos tantas
   sesiones como el horizonte de etiqueta; después de cada prueba existe embargo.

Esto es deliberadamente más conservador que atribuir a una orden el retorno close-to-close de la
misma barra usada para calcular su señal.

## Línea base v1

- Datos: `adjusted_close`, volumen, proveedor, hash y política `next_bar` del almacén local.
- Features: momentum a 63/252 sesiones y volatilidad realizada a 63 sesiones.
- Score: percentiles transversales con pesos explícitos en `config/quant_baseline.json`.
- Cartera: tres posiciones, ponderación inversa a volatilidad, máximo 45 %, long-only.
- Costos: 2 bps de comisión y 3 bps de deslizamiento por turnover unilateral.
- Referencias: equiponderación mensual y equiponderación buy-and-hold.
- Estrés: costo cero, costo base, costo doble, fricción de 25 bps y shocks estáticos.
- Salida: features, decisiones, posiciones, operaciones simuladas, curvas, folds, métricas,
  manifiesto de hashes, auditoría y resumen JSON estable para el frontend.

## Puertas bloqueantes

- `feature_as_of_date == decision_date`.
- `decision_date < effective_date < return_start_date`.
- Pesos no negativos, suma uno y límite por posición respetado.
- `net_return == gross_return - transaction_cost` y costos no negativos.
- Folds sin superposición temporal y purga no menor al horizonte.
- Repetir el motor en memoria produce exactamente las mismas tablas.
- Existen referencias comparables bajo los mismos datos y costos.
- `investment_ready` y `live_trading` permanecen en `false`.

## Cierre de los sesgos de implementación

v0.16 añadió una segunda ruta real de veinte valores cubiertos desde 2013, con identidades exactas,
nueve salidas, retornos terminales y liquidación forzada. Cada snapshot actual de ajustes queda
archivado por hash y hora de observación. Atlas no puede reconstruir revisiones ocurridas antes de
su primera captura, ni presenta la cohorte como índice o censo completo del mercado.

La capacidad usa ADV causal y el impacto combina spread, raíz cuadrada y una curva intradía
declarada. Esta última no contiene ticks, colas, subastas, halts ni fills observados. Esas
limitaciones impiden declarar resultados invertibles aunque la implementación de Fase 2 esté
completa.

## Ejecución

```powershell
.\scripts\run-stage3-quant.ps1
```

Cada corrida vive en `.atlas-runtime/artifacts/quant/<run-id>/`. `summary.json` y
`latest_portfolio.json` son contratos de lectura para cualquier interfaz; la lógica cuantitativa no
depende del frontend.

## Próximos incrementos

1. [Completado en v0.16] Cohorte histórica temporal, salidas, retornos terminales y snapshots
   inmutables de acciones corporativas y precios.
2. [Completado en v0.4] Registro y comparación de experimentos mediante la API local; MLflow/DVC se
   evaluarán únicamente cuando la línea base justifique su costo.
3. [Primer incremento en v0.4] Factores fundamentales point-in-time usando `filed_date`, con la
   limitación explícita de no conservar todavía vintages históricos del proveedor.
4. [Completado en v0.16] Optimización robusta con límites sectoriales, liquidez, volatilidad y
   capacidad; impacto no lineal e intradía declarado.
5. Monte Carlo, escenarios macro y degradación continua antes de habilitar paper trading.

El frontend consume el registro, los expedientes y las auditorías mediante el contrato de solo
lectura documentado en `docs/LOCAL_API_CONTRACT.md`.
El contrato siguiente se documenta en `docs/STAGE_4.md`.
