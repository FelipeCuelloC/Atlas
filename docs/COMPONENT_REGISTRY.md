# Registro de componentes

Revisión del 3 de octubre de 2026 sobre los 60 ZIP de `Downloads\GITS` (56 repositorios; cuatro
están duplicados). De cada uno se leyó la licencia y el README. **Ningún ZIP se descomprime ni se
copia dentro de Atlas.** Lo que Atlas usa de un proyecto entra por `pip` con un ADR, o se
reimplementa la técnica con pruebas propias. Por eso los ZIP no hacen falta en disco después de
esta revisión.

## Ya son dependencias

| Repositorio | Licencia | Uso |
|---|---|---|
| duckdb | MIT | almacén analítico; instalado por `pip` |
| polars | MIT | tablas y CSV; instalado por `pip` |

Además, desde v0.25 (ADR 0030): numpy y scipy, ambos BSD-3-Clause. Las técnicas de
purged-cross-validation, alphalens-reloaded, skfolio y qanat ya están reimplementadas en
`atlas_finance.lab`; de RD-Agent se tomó el ciclo de la fábrica.

## Técnica que Atlas toma (reimplementada o como dependencia con ADR)

| Repositorio | Licencia | Qué se toma | Dónde aterriza |
|---|---|---|---|
| purged-cross-validation | MIT | CV combinatoria purgada con embargo y reconstrucción de trayectorias | laboratorio econométrico: segunda validación además del walk-forward |
| alphalens-reloaded | Apache-2.0 | coeficiente de información por horizonte, retornos por cuantil, rotación del factor | laboratorio: diagnóstico de cada señal antes de armar cartera |
| skfolio | BSD-3 | paridad de riesgo jerárquica, covarianzas con contracción, medidas de diversificación | laboratorio: carteras alternativas y panel de diversificación |
| qlib | MIT | catálogo de factores de precio y volumen; registro de experimentos | laboratorio: familias de señales candidatas |
| RD-Agent | MIT | ciclo hipótesis, experimento, retroalimentación | fábrica de investigación continua |
| qanat | MIT | ledger de intentos, refutar primero, auditoría de fugas temporales | registro de experimentos y presupuesto real de pruebas |
| river | BSD-3 | detectores de deriva en línea (ADWIN, Page-Hinkley) | monitoreo de degradación del modelo |
| pymc | Apache-2.0 | contracción bayesiana de medias | laboratorio, solo si un estimador simple no basta |
| OpenBB | Apache-2.0 | catálogo de pruebas econométricas; línea de comandos por función | laboratorio y terminal |
| TradingAgents | Apache-2.0 | debate a favor y en contra antes de una conclusión | borradores de investigación |
| edgartools | MIT | formularios 4 (internos) y 13F | etapa de datos; hoy Atlas tiene conector SEC propio |
| bloomberg-terminal, gloomberb | sin licencia / MIT | densidad, línea de comandos, teclas por pantalla | terminal v0.24; solo ideas, sin código |

## Solo estudio

| Repositorio | Licencia | Motivo |
|---|---|---|
| Financial-Models-Numerical-Methods | AGPL-3.0 | buenos cuadernos de GARCH y Kalman; la licencia impide copiar |
| LSTM-Neural-Network-for-Time-Series-Prediction | AGPL-3.0 | ídem |
| stock-prediction-deep-neural-learning | Apache-2.0 | su propio README advierte que predecir precio con LSTM no es evidencia |
| neuralforecast | Apache-2.0 | útil con cientos de series; con 10 tickers diarios solo añade sobreajuste. Entra a la fábrica cuando el universo crezca, contra la misma barrera |
| vectorbt | Apache-2.0 + Commons Clause | barridos rápidos; Atlas ya tiene backtest con costos y la cláusula restringe el uso |
| nautilus_trader, Lean | LGPL-3.0, Apache-2.0 | motores de ejecución con bróker; fuera del alcance de Atlas |
| worldmonitor, osiris | AGPL-3.0, MIT | tableros de eventos mundiales; ideas de fuentes públicas |
| daily_stock_analysis | MIT | reporte diario con LLM; el patrón ya existe en los borradores locales |

## Descartados

| Repositorio | Motivo |
|---|---|
| stockpredictionai, StockPredictionRNN, IntroNeuralNetworks | tutoriales de 2016 a 2019 sin validación fuera de muestra; uno sin licencia |
| FinceptTerminal | AGPL más licencia comercial, e incluye envío de órdenes |
| maybe | finanzas personales, AGPL, sin mantenimiento |
| akshare | datos de mercados chinos |
| findatapy, realtime-newsapi | envoltorios de fuentes de pago o sin valor añadido sobre los conectores actuales |
| union, dagster, temporal, dlt | orquestación para equipos y clústeres; una laptop con tres tareas programadas no la necesita |
| mlflow, dvc, OpenLineage, marquez, evidently | seguimiento de experimentos y linaje como servicio; el ledger encadenado de Atlas cubre lo necesario |
| qdrant, pgvector, cognee, graphiti, unstructured, docling | búsqueda vectorial y extracción de documentos; la búsqueda exacta sobre fragmentos SEC basta hoy |
| langgraph, maestro | orquestación de agentes; Atlas usa un worker local acotado |
| perspective | rejilla WebAssembly para datos en streaming; Atlas no tiene streaming |
| trivy, semgrep, osv-scanner, scorecard, renovate | herramientas de seguridad para CI; se usan como servicio, no como código |
| Awesome-FDE-Roadmap | lista de lectura |

Reglas que no cambian: un repositorio sin licencia no se copia; el código AGPL no entra; cada
dependencia nueva requiere un ADR con licencia, costo y superficie de seguridad.

## Componentes internos ya medidos

| Componente | Papel | Estado |
|---|---|---|
| `quant.universe` | membresía temporal y puerta de supervivencia | adoptado en v0.5 |
| `quant.capacity` | ADV causal, escenarios AUM y robustez de costos | adoptado en v0.5 |
| `quant.evidence` | OOS purgado, bootstrap por bloques y búsqueda múltiple | adoptado en v0.6 |
| `quant.forward_validation` | ledger prospectivo y reconciliación de horizontes | adoptado en v0.7 |
| `research_ops` | health checks, exclusión, alertas e historial operativo | adoptado en v0.8 |
| `shadow_portfolio` | cuentas nocionales, fricción y replay contable | adoptado en v0.9 |
| `decision_journal` | scorekeeping temporal y calibración de hipótesis humanas | adoptado en v0.10 |
| `research_work_queue` | deduplicación y prioridad de propuestas trazables | adoptado en v0.11 |
| `research_drafts` + `ollama_worker` | paquetes SEC sellados y borradores locales citados | adoptado en v0.12 |
| `draft_review` | feedback humano inmutable y métricas de utilidad del worker | adoptado en v0.13 |
| `evidence_relevance` | ranking exacto y compuerta previa a generación | adoptado en v0.14 |
| `research_drafts.plan_delegable_tasks` | lote por prioridad, relevancia y diversidad | adoptado en v0.15 |
| `connectors.tiingo_directory` + `quant.security_lifecycle` | cohorte histórica, identidad exacta, snapshots y retornos terminales | adoptado en v0.16 |
| `quant.robust_optimization` | optimización walk-forward con restricciones conjuntas | adoptado en v0.16 |
| `quant.execution_impact` | spread, impacto no lineal y escenarios intradía sin órdenes | adoptado en v0.16 |
| `world.temporal_graph` | entidades, relaciones y eventos point-in-time con procedencia | adoptado en v0.17 |
| `connectors.world_*` | World Bank, Wikidata, UN Comtrade y GDELT con caché verificada | adoptado en v0.17 |
| `world.exposure` | caminos dirigidos, vigentes y conservadores de exposición | adoptado en v0.18 |
| `world.agents` | cuatro roles, evidencia sellada y propuestas revisables vía Ollama | adoptado en v0.19 |
| `paper_sessions` | sesiones prospectivas elegibles y ledger causal | adoptado en v0.20 |
| `paper_reconciliation` | replay contable independiente y comparación publicada | adoptado en v0.20 |
| `control_plane` | kill switch, límites duros y capacidades por rol | adoptado en v0.20 |
| `promotion_gate` | madurez, aprobaciones ligadas a evidencia y cero autopromoción | adoptado en v0.20 |
| `operator_identity` | roles sensibles ligados a SID/UID con ledger y fingerprints | adoptado en v0.21 |
| `session_continuity` | detección fail-closed de sesiones omitidas y cobertura parcial | adoptado en v0.21 |

Estos módulos mantienen el contrato mínimo dentro del núcleo. Un framework externo solo los
reemplazará si conserva sus invariantes y supera una comparación reproducible de operación,
mantenimiento y resultados.

## PDF.js · v0.27

Mozilla `pdfjs-dist` 6.4.299, Apache-2.0; dependencia npm fijada, sin copiar código a `src/`.
Procedencia oficial, licencia del paquete y auditoría pnpm revisadas el 4 de octubre de 2026:
0 avisos conocidos. Worker y recursos locales; carga diferida y errores de lectura visibles.
Node 24 verificado. La excepción de antigüedad mínima permite únicamente esta versión recién
publicada; instalación sin scripts nuevos. ADR 0032 documenta costo y superficie de seguridad.
