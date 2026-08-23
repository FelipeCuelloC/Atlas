# Etapa 16 · Cierre del Laboratorio Cuantitativo

## Objetivo

Atlas v0.16 cierra la Fase 2 con una segunda ruta cuantitativa real: una cohorte histórica
determinista que contiene activos vigentes y salidas, retornos terminales verificables, snapshots
inmutables de precios, optimización walk-forward con restricciones y escenarios explícitos de
impacto de ejecución. Sigue siendo investigación retrospectiva; no selecciona una estrategia, no
recomienda una inversión y no crea órdenes.

## Cohorte histórica verificable

La cohorte se forma el 2 de enero de 2013 a partir del directorio oficial de cobertura EOD de
Tiingo. El archivo bruto queda fijado por SHA-256. Atlas conserva únicamente acciones en USD de
NYSE, Nasdaq, AMEX y NYSE Arca, excluye símbolos ambiguos y cualquier ticker con más de un ciclo
histórico, y ordena los candidatos por `SHA-256(seed|ticker|coverage_start)`. Los primeros veinte
forman la muestra versionada.

Esto no es una reconstrucción de un índice ni una muestra representativa del mercado completo. Es
un cohorte reproducible dentro de la cobertura del proveedor, creado para probar de extremo a
extremo el tratamiento de desapariciones sin seleccionar ganadores actuales.

Cada identidad se contrasta con el endpoint exacto de metadatos EOD. Una cobertura terminada hace
menos de treinta días queda ambigua y bloquea; una salida antigua conserva fecha, bolsa, nombre,
hash, hora de observación y el indicador textual del proveedor cuando existe. La palabra
`delisted` no se inventa cuando el proveedor solo prueba que la cobertura terminó.

## Retorno y liquidación de salida

Para cada intervalo cerrado Atlas exige dos cierres ajustados válidos. El retorno terminal es:

```text
exit_return = last_adjusted_close / previous_adjusted_close - 1
```

El último cierre debe caer en o antes de la fecha de salida y no puede superar la tolerancia de
diez días calendario. El backtest recibe ese retorno y después liquida la posición a efectivo,
aplica el mismo costo unilateral y registra `forced_delisting_exit`, fecha y hash de fuente. Una
salida incompleta, duplicada o matemáticamente inconsistente bloquea una corrida que pretenda
control de supervivencia.

## Vintages de ajustes

Cada respuesta EOD bruta se archiva de forma inmutable con `observed_at` y SHA-256. La selección de
vintage usa el snapshot más reciente conocido por el corte declarado. La primera captura real no
puede reconstruir revisiones que ocurrieron antes de que Atlas empezara a observar el proveedor;
esa limitación permanece visible y no invalida la identidad exacta del snapshot utilizado.

## Optimización robusta fuera de muestra

Antes de cada decisión, Atlas estima media y covarianza exclusivamente con retornos anteriores.
Aplica shrinkage, penalización de incertidumbre y turnover, y proyecta los pesos sobre restricciones
bloqueantes:

- long-only y suma uno;
- máximo por activo y sector;
- máximo derivado de ADV y participación al AUM de diseño;
- exposición de volatilidad frente a equiponderación.

La salida es otra estrategia diagnóstica. No sustituye el torneo, no elige ganador y no promueve
parámetros.

## Impacto e intradía

El Execution Impact Lab combina spread estimado, impacto de raíz cuadrada y riesgo temporal con
tres estados de liquidez y una curva intradía de cinco buckets. ADV, volatilidad y estado de
mercado terminan a más tardar en la decisión. La curva es declarada, no observada: no representa
colas, subastas, halts, ticks ni fills reales. Sus filas son escenarios; `orders_created` permanece
en cero.

## Evidencia real de cierre

Corrida de ciclo de vida `lifecycle-20260823T034228318168Z-838f5207`:

- 20 identidades exactas: 11 vigentes y 9 salidas;
- 9/9 retornos terminales completos;
- 20 hashes de identidad y 20 snapshots de precios;
- universo point-in-time con control de supervivencia dentro del cohorte;
- cero tokens persistidos, brokers u órdenes.

Corrida cuantitativa `quant-20260823T034250380691Z-5361ddf9`:

- 3.409 observaciones desde febrero de 2013 hasta agosto de 2026;
- 10 folds walk-forward purgados y replay determinista;
- 9/9 intervalos cerrados con salida exacta y 6 liquidaciones forzadas realmente activadas;
- 163 decisiones del optimizador con restricciones satisfechas;
- 39.690 escenarios de impacto y 198.450 buckets intradía, con cobertura de 100 %;
- todos los controles bloqueantes aprobados;
- `research_ready: true`, `investment_ready: false`, `recommendation: null` y cero órdenes.

## Ejecución

```powershell
.\scripts\run-stage16-lifecycle-quant.ps1
```

El token gratuito de Tiingo se descifra únicamente en memoria mediante Windows DPAPI. La primera
corrida usa red; las respuestas archivadas permiten repeticiones posteriores. Cambiar el hash del
directorio, la cohorte, una identidad, un precio terminal o una restricción cambia los artefactos y
obliga a una nueva auditoría.

## Definición de terminado

- Cohorte histórica fijada sin tickers reciclados ni identidades ambiguas.
- Activos y salidas presentes con cobertura terminal completa.
- Snapshots crudos, horas de observación y hashes conservados.
- Backtests, torneo, costos y estrés comparten las mismas salidas forzadas.
- Optimización usa únicamente historia anterior y satisface todas las restricciones.
- Impacto e intradía son causales, explícitos y no generan órdenes.
- API y Quant Lab muestran optimización, impacto y ciclo de vida.
- Pruebas, Ruff, TypeScript, build y verificación visual aprobados.
- Ningún resultado se presenta como recomendación, evidencia confirmatoria o preparación para
  invertir dinero real.
