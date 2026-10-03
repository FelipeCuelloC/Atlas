# ADR 0030 · Laboratorio econométrico y fábrica de investigación

Fecha: 2026-10-03. Estado: aceptado para v0.25.

## Contexto

Atlas no tenía econometría: ninguna regresión, ningún modelo de volatilidad, ninguna medida de
diversificación. Evaluaba cuatro estrategias fijas contra un presupuesto de pruebas declarado a
mano (`declared_total_trials: 8`) y nunca las comparaba con la alternativa trivial de repartir
igual entre los diez activos. Tampoco investigaba por su cuenta: solo corría ciclos pedidos.

## Decisión

**Laboratorio (`atlas_finance.lab.estimators`).** Funciones puras sobre numpy y scipy, cada una
con una prueba sintética de respuesta conocida:

| Estimador | Para qué | Origen de la idea |
|---|---|---|
| OLS con errores Newey-West | alfa y beta frente a un índice | texto estándar |
| IC de rangos y diferencial por cuantiles | si una señal ordena el retorno siguiente | alphalens-reloaded |
| Covarianza Ledoit-Wolf | covarianzas estables con pocas observaciones | skfolio |
| Paridad de riesgo jerárquica, mínima varianza, volatilidad inversa | esquemas de pesos | skfolio |
| Medidas de diversificación, incluido el piso s·√c | cuánto riesgo no se puede diversificar | nota del usuario |
| GARCH(1,1) por máxima verosimilitud | volatilidad esperada y su persistencia | Financial-Models-Numerical-Methods (solo estudio) |
| Engle-Granger | pares cointegrados | texto estándar |
| Beta con filtro de Kalman | beta que cambia en el tiempo, sin mirar adelante | ídem |
| CV combinatoria purgada con embargo | estabilidad por bloques | purged-cross-validation |
| Sharpe deflactado | probabilidad de que una ventaja no sea azar | qanat, Bailey y López de Prado |

No se copió código de ningún repositorio.

**Familias de experimentos**, en este orden:

1. `refute`: ataca las estrategias vigentes con sus propios retornos fuera de muestra: bloques
   de cinco años, alfa frente a igual peso, deterioro reciente.
2. `risk`: GARCH y beta por activo, diversificación de la cartera del modelo, barrido de
   cointegración.
3. `signal_ic`: diez señales de precio y volumen por tres horizontes y dos universos.
4. `portfolio`: las mismas señales como carteras, por tamaño, esquema de pesos, rebalanceo y
   universo, con costos, ejecución un cierre después y tope de 40 % por posición.

El espacio vive en `config/research_lab.json`: 414 experimentos.

**Registro (`state/lab_trials.jsonl`).** Encadenado por hash. Se escribe la intención antes de
correr y el resultado después, así un fallo también cuenta. El número de carteras distintas
intentadas es el presupuesto real de pruebas.

**Barrera.** Una cartera solo llega a `proposal_for_human_review` si cumple todo: muestra
suficiente, alfa con t ≥ 2 frente a igual peso, alfa positiva con 25 pb de costo, gana al índice
en al menos 60 % de los bloques y su Sharpe sobre el índice supera el máximo esperado por azar
dado el número real de carteras probadas. La barrera está en código y configuración; la fábrica
no puede cambiarlas.

**Fábrica (`atlas_finance.lab.factory`).** La aplicación de escritorio arranca un proceso de baja
prioridad que corre lo que falte para los datos actuales y se duerme cuando no queda nada. Se
pausa en batería, espera si hay un trabajo en curso, respeta un tope diario y termina al cerrar
la ventana. Con precios nuevos el espacio se reabre. Su estado sale en la barra superior.

## Componentes externos

| Componente | Licencia | Papel |
|---|---|---|
| numpy 2 | BSD-3-Clause | álgebra |
| scipy 1 | BSD-3-Clause | optimización, estadística, agrupamiento |

`statsmodels` se descartó: Smart App Control bloquea una DLL de `pandas` en el equipo de destino.
Por eso OLS-HAC, ADF y GARCH están implementados aquí.

## Límites

- El universo de diez activos son sobrevivientes elegidos hoy; todo resultado sobre él está
  sesgado a favor. El universo `all_stored` incluye empresas que dejaron de cotizar, pero son 31.
- Las carteras no tienen parámetros ajustados, así que la CV combinatoria mide estabilidad por
  bloques, no error de generalización.
- El torneo cuantitativo de `quant.evidence` sigue usando su presupuesto declarado; unificarlo
  con el registro del laboratorio cambiaría la huella de los pronósticos sellados y se deja para
  una etapa propia.
- Un activo sin precio mientras está en cartera rinde cero hasta el siguiente rebalanceo.
- Nada de esto es una recomendación: `recommendation: null`, `investment_ready: false`,
  `live_trading: false`. Una propuesta solo pide revisión humana.
