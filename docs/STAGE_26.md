# Etapa 26 · Referencia prospectiva y base de Economic Brain

## Resultado

La estrategia principal permanece vigente. Igual peso aparece como referencia retrospectiva
en el torneo sobre su ventana común y como una comparación nueva sellada hacia adelante.
Los pronósticos, registros paper y artefactos anteriores conservan sus bytes.

El torneo proyecta el presupuesto actual de búsqueda: 8 intentos declarados de Quant y
320 especificaciones distintas de carteras intentadas en Laboratorio, incluidos intentos
fallidos o inconclusos. **328 es un límite inferior documentado**, no una estimación de todos
los experimentos históricos. No se conocen series OOS comparables de toda la familia;
la probabilidad deflactada actual se abstiene (`null`). La p histórica conserva su etiqueta
de cohorte Quant; no es una prueba conjunta sobre los 328 intentos.

Economic Brain tiene una base matemática y un panel inicial: cinco eventos definidos,
horizontes de 6/12/24/48 meses y abstención explícita. **No tiene modelos macro entrenados,
una red causal ajustada ni probabilidades en vivo.** El diseño de crecimiento está en
`docs/economic-brain/DISENO.md`; contratos y validación acompañan ese documento.

## Definición de terminado

1. Preservar la estrategia principal, configuraciones forward y ledgers históricos.
2. Mostrar igual peso mensual en el torneo sobre la misma ventana y costos ya archivados,
   rotulado como referencia retrospectiva, sin convertirlo en candidato ganador.
3. Sellar ambos pesos de una comparación nueva, con universo elegible, fuente y costos
   verificables; una sola comparación por decisión, sin reemplazo económico.
4. Capturar exclusivamente sesiones cerradas posteriores al sello, sin backfill; descontar
   entrada de la madurez y registrar huecos, precios ausentes y costos para ambos lados.
5. Continuar todos los pares activos hasta 126 sesiones posteriores a entrada; integrar la
   captura en trabajos y scripts nocturnos. Un par bloqueado se informa sin impedir otros.
6. Proyectar el presupuesto real conocido de Laboratorio junto al declarado de Quant;
   retirar el porcentaje corregido actual cuando la búsqueda conjunta no es reconstruible.
7. Instalar funciones puras de hazards acumulativas, exposición ponderada con cobertura y
   riesgo por escenarios conjuntos, y cinco contratos de eventos con los cuatro horizontes.
8. Superar suite offline, Ruff, TypeScript, build y navegador, con revisión independiente.
9. Ejecutar dos corridas reales idempotentes y comprobar hashes de ledgers previos y DuckDB.

## Operación

```powershell
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime reference-run
```

El catálogo de trabajos continúa teniendo cinco entradas. Correr quant, Fase 4 y Ciclo completo
añaden el paso de referencia; los scripts de operaciones y Fase 4 lo ejecutan solo en corridas
del día. `run-phase4.ps1 -ReadOnly` sigue sin escribir.

La comparación usa precios ajustados de dos cierres de la misma vintage observada al capturar,
con evidencia de ambos precios y hashes. La primera sesión establece la entrada al cierre y
descuenta 5 pb en ambos lados; no atribuye el retorno anterior a la entrada. Las siguientes
sesiones conservan la deriva de pesos, sin rebalanceo dentro del par. No hay costos de salida,
impuestos, FX, fills, custodia ni ejecución real. Si falta un precio, no se introduce retorno cero.

`state/equal_weight_reference.jsonl` es append-only y encadenado. Permanece fuera de Git.
No alimenta la compuerta de promoción: esta etapa añade una comparación investigable,
no sustituye la evidencia paper principal ni sus requisitos de identidad.

## Evidencia real · 3 de octubre de 2026 en Colombia

Sello UTC: `2026-10-04T00:46:19.683433+00:00`. Pronóstico de origen:
`forward-2026-10-03-7bd095f6ce47`, decisión del 30 de septiembre.
Referencia: diez acciones al 10 %. Principal: AAPL 38,9434 %, GOOGL 32,4368 %, NVDA 28,6197 %.
Ambas con costo de entrada de 5 pb.

Dos invocaciones conservan **un sello**, cero sesiones elegibles y ninguna valoración.
Repetición sin duplicar: SHA-256 del archivo nuevo
`6490a41dde631d7792788bf85d46ff65ddf8e738420a8c30813bc43f0d3d97b3`.
Los diez ledgers anteriores y la base DuckDB conservan sus hashes.
El primer cierre futuro posible es el lunes 5 de octubre; no se fabrica una sesión el fin de semana.

Validación final: **381 pruebas offline**, Ruff y formato de archivos modificados limpios,
TypeScript y build completos. Navegador sobre el runtime real: referencia visible, 328 intentos,
porcentaje corregido ausente, eventos 6/12/24/48 meses sin estimación y cambio de capital
de USD 500 a USD 1.000 que expresa la pérdida hipotética del 20 % como USD 200.
Sin errores en consola. Revisión independiente detectó y corrigió la continuidad de pares
anteriores; segunda revisión sin hallazgos importantes.

## Siguiente tramo de Economic Brain

Fuentes macro con publicaciones y vintages, calendario por fuente, definición final/licencia de
los benchmarks, modelos de primera ocurrencia, validación cronológica por horizonte,
resoluciones y calibración prospectiva. Después, red temporal con relaciones identificadas,
rezagos y escenarios conjuntos. Una red neuronal será un challenger medible, nunca la fuente
de porcentajes sin evidencia. El ponderado de países no equivale a la probabilidad de recesión global.

`recommendation: null`, `investment_ready: false`, `live_trading: false`.
