# Registro inicial de componentes

Los ZIP descargados son un catálogo de estudio. **No deben descomprimirse todos dentro de Atlas**:
duplicaría millones de líneas, mezclaría licencias y volvería imposible mantener el proyecto.

## Adoptar en la base

| Componente | Papel | Decisión inicial |
|---|---|---|
| DuckDB | consulta analítica local | dependencia directa |
| Polars | transformaciones columnares | dependencia directa |
| dlt | ingesta incremental | integrar cuando exista la primera fuente real |
| EdgarTools | documentos y datos SEC | primer conector empresarial candidato |
| Docling, Unstructured | extracción de documentos | comparar en un adaptador aislado |
| Qlib | investigación cuantitativa/ML | laboratorio aislado, no núcleo |
| skfolio | construcción y riesgo de cartera | segunda ruta vertical |
| Perspective | terminal de datos en tiempo real | interfaz candidata |
| Graphiti | grafo temporal con procedencia | prueba de concepto de memoria |

## Incorporar después mediante adaptadores

| Dominio | Candidatos | Regla de selección |
|---|---|---|
| Datos financieros | OpenBB, AKShare, findatapy | cobertura, licencia y estabilidad por fuente |
| Señales y evaluación | Alphalens Reloaded, purged-cross-validation, vectorbt, River, NeuralForecast, PyMC | evaluación temporal antes de complejidad |
| Ejecución simulada | LEAN, NautilusTrader | proceso aislado y sin credenciales al inicio |
| Agentes | TradingAgents, RD-Agent, LangGraph, maestro, daily_stock_analysis | proponen trabajos; no saltan controles |
| Memoria/búsqueda | Cognee, Qdrant, pgvector | evitar operar dos soluciones equivalentes |
| Orquestación | Dagster, Temporal | Dagster primero; Temporal solo al distribuir |
| ML y linaje | MLflow, Evidently, DVC, OpenLineage, Marquez | añadir con experimentos reales |
| Seguridad | Renovate, Semgrep, Trivy, OSV-Scanner, OpenSSF Scorecard | automatizar en CI por etapas |
| Referencia visual | worldmonitor, bloomberg-terminal, Maybe, Osiris | inspiración; no heredar arquitectura ciegamente |
| Formación | Awesome-FDE-Roadmap | guía de capacidades, no dependencia |

## Cuarentena o descarte inicial

- `palantir-java-format` es un formateador Java; no contiene el sistema interno de Palantir.
- Repositorios sin licencia clara no se copian ni redistribuyen.
- Proyectos abandonados, con poca actividad o afirmaciones extraordinarias requieren evaluación
  aislada y evidencia antes de entrar al producto.
- Código AGPL debe revisarse según la forma de distribución y despliegue antes de integrarse.

Cada adopción futura requiere un ADR con: problema, alternativas, licencia, costo operativo,
superficie de seguridad, prueba de salida y criterio de éxito.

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
