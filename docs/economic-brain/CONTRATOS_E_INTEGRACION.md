# Contratos e integración futura

## Estado leído y fronteras

Lectura del 3 de octubre de 2026: README v0.24, HEAD observado
`1cfd768e0e08609dbac5b8db33d766cf7f3818ec` y un laboratorio presente en el árbol con ADR 0030
para v0.25. Claude está trabajando: este HEAD no certifica el contenido sin commit ni representa
una versión congelada. Los hashes de los archivos realmente consultados se guardan aparte.

| Componente actual | Reutilización candidata | Límite |
|---|---|---|
| `world/temporal_graph.py` | IDs, fuentes, entidades y corte temporal | No contiene el contrato de una probabilidad futura |
| `world/exposure.py` | Caminos y exposición explicable | `net_pressure` y pesos de propagación no son probabilidades |
| `connectors/world_common.py` | Caché, procedencia y verificación SHA-256 | Revalidar autenticación, licencias y vintages por fuente |
| `connectors/world_bank.py` | Macro estructural por país | Observaciones anuales actuales no bastan para reconstruir información histórica |
| `lab/estimators.py`, `lab/ledger.py` | Estimadores y registro de experimentos candidatos | En desarrollo; no asumir API estable ni capacidad probabilística |
| `local_api.py`, `frontend_data.py` | Lectura local y contratos paginados | No añadir escrituras arbitrarias ni cambiar catálogo sin revisión |
| ADR 0024/0025 | Invariantes research-only y autoridad humana | Ninguna probabilidad autoriza promociones o ejecución |

## Registros principales

**Observation**: observation_id, entidad, indicador, valor, unidad, periodo medido,
published_at, observed_at, ingested_at, vintage_id, source_id, source_hash, calidad y licencia.
Disponibilidad para pronóstico operativo exige published_at y observed_at <= as_of.
Reconstruction histórica exige demostrar disponibilidad pública al corte y declara
`historical_vintage_replay`; no se hace pasar por emisión prospectiva.
Fecha de periodo no sustituye fecha de publicación. Si esta se desconoce, se usa observación
como fecha conservadora y se declara la limitación.

**EventDefinition**: event_id, definition_version, entidad, pregunta, unidad, umbral,
agregación, first_passage/occupancy/terminal/window, origen, horizontes admitidos, fuente
de resolución, política de revisiones, tratamiento del estado actual y cobertura requerida.
Cambiar un umbral crea otra versión y no reetiqueta pronósticos emitidos.

**ProbabilityForecast**: forecast_id, event_id, definition_version, as_of, window_start/end,
horizon_months, probability o null, intervalo de incertidumbre de parámetros/modelo o null,
status, reason_code, model_id/version, training_cutoff, data_manifest_hash, model_hash,
calibration_report_id, dependency_snapshot_hash y lineage. Ver `probabilidad.schema.json`.
Un intervalo sobre P(evento) no es un intervalo de retorno ni el conjunto de resultados binarios.
Además del JSON Schema, el validador semántico debe comprobar: window_start >= as_of,
window_end > window_start con H meses exactos según calendario, training_cutoff <= as_of,
orden de extremos del intervalo, existencia/hash de todas las fuentes, cortes temporales y
monotonía conjunta por evento/versión/origen. El Schema por sí solo no impone esas relaciones.

**TransmissionEdge**: origen, destino, variable/ unidad, desfase, asociación/escenario/causal,
identificación, distribución del coeficiente, régimen, vigencia, fuentes y versión.
No es compatible por simple renombrado con RelationRecord.propagation_weight.

**ScenarioRun**: query_id, baseline_forecast_ids, intervention_vs_conditioning, supuestos,
choques, distribución conjunta, horizonte, semilla, simulaciones, error Monte Carlo y manifiesto.
Una intervención hipotética no reemplaza el pronóstico base ni actualiza el ledger de realidad.

**PortfolioRiskQuery**: capital, moneda, referencia total-return o vehículo, precio de origen,
costos entrada/salida/gestión, inflación, impuestos declarados o fuera de alcance, dividendos,
fracciones, calendario y horizonte. Una consulta con costos no fijados devuelve error accionable
para probabilidades netas; aún puede mostrar el benchmark bruto si se pide explícitamente.

**ResolutionEvent**: forecast_id, resultado verdadero/falso/pendiente/disputado,
fecha del hecho, fecha de adjudicación, vintage y hashes de evidencia. La demora de publicación
no se interpreta como no ocurrencia. Correcciones se añaden; nunca sobrescriben la emisión.

## Persistencia propuesta

Fuera de Git, dentro de un runtime dedicado y posteriormente aprobado:

```
cache/economic_brain/<provider>/<hash>/payload
state/economic_brain_forecasts.jsonl
state/economic_brain_resolutions.jsonl
artifacts/economic_brain/<run_id>/
  summary.json
  probabilities.json
  world_weights.csv
  transmission_edges.json
  scenarios.json
  portfolio_risk.json
  calibration.json
  manifest.json
```

DuckDB agrega proyecciones consultables en tablas nuevas; el ledger y los snapshots sellados son
la fuente de auditoría. Nunca migrar, borrar o recrear una base existente automáticamente.
La futura instalación anuncia migraciones y requiere la autorización correspondiente.

La huella semántica incluye pregunta/versiones, corte, snapshots, configuración, código y modelo.
Un replay con los mismos insumos devuelve la misma emisión; una petición idéntica no duplica
pronósticos. Un heartbeat sin datos nuevos no crea evidencia de aprendizaje.
Los escenarios añaden su semilla y configuración a su propia huella.
Escritura con lock, comprobación de punta y append; interrupciones se registran y exigen revisión.

## Interfaces futuras propuestas, no existentes

Paquete candidato `atlas_finance/economic_brain/`, con módulos pequeños para events,
observations, weights, probability, temporal_network, scenarios, portfolio_risk, scoring y pipeline.
Adaptadores de fuentes separados del núcleo puro. Se evita otra fábrica de trabajos competidora:
integrar el pipeline con el coordinador existente una vez termine Claude.

API de lectura propuesta:

- GET `/api/economic-brain/status`: cobertura, frescura y bloqueos.
- GET `/api/economic-brain/events`: catálogo y estado de resolución.
- GET `/api/economic-brain/probabilities`: última emisión por evento/horizonte.
- GET `/api/economic-brain/history`: historial paginado de emisiones.
- GET `/api/economic-brain/network`: snapshot acotado de relaciones y fuentes.
- GET `/api/economic-brain/scenarios/<id>`: escenario ya sellado.
- GET `/api/economic-brain/portfolio-risk/<id>`: consulta ya calculada.

Cálculos persistentes se lanzan por CLI/coordinador con parámetros validados. No usar GET para
crear escenarios o escribir historial. Un posible trabajo de terminal requiere un contrato separado
de POST y catálogo cerrado; no se introduce como parte del diagnóstico de lectura.
Todos los listados aceptan filtros por IDs permitidos y límites; ninguno acepta rutas de archivos.

## Actualización y errores

En vivo significa «recalculado cuando llega evidencia nueva verificable». Macro mensual conserva
su fecha original. El estado es available, research_only, stale, insufficient_evidence,
unsupported_horizon, blocked, pending_resolution o disputed según corresponda.
La última emisión histórica puede verse con su fecha; no se publica como actual si quedó stale.

Fallo de fuente: mostrar proveedor, consulta pública, antigüedad, acción y reintento acotado.
No mostrar cabeceras de autenticación ni URLs con tokens. Respuestas originales con secretos
requieren sanitización o almacenamiento restringido fuera de los artefactos de lectura.
No sustituir fallos por ceros, probabilidades «neutrales» de 50%, datos demo o noticias inventadas.

## Entregas para implementar después

1. **Contrato y datos:** eventos, vintages, fuentes, pesos y núcleo de evaluación temporal.
2. **Probabilidades iniciales:** tasa base, modelo hazard de EE.UU., crédito, petróleo e inflación;
   horizontes solicitados con abstención donde no exista validación.
3. **Consulta de USD 500:** benchmark total-return, distribución de riesgo y costos explícitos;
   primera combinación condicionada sin asumir efectos causales.
4. **Red de transmisión:** relaciones justificadas, desfases y escenarios conjuntos con auditoría.
5. **Cobertura global y challenger:** más países/fuentes, red dinámica extendida y candidato GNN.

Cada entrega tiene sus pruebas y evidencia; el fracaso de un challenger no bloquea el baseline.
No se promete que todos los horizontes y eventos estarán calibrados desde la primera instalación.

## Procedimiento de instalación futura

El diseño no toca Atlas ni su worktree de v0.22. Cuando termine Claude:
leer reglas y cambios nuevos, comparar hashes e interfaces, acordar alcance de la primera entrega,
crear aislamiento autorizado, revisar dependencias/licencias y construir con fixtures offline.
Luego validar en runtime separado, con red real solo para adaptadores aprobados, y presentar diff,
pruebas y migraciones antes de integrar. No ejecutar un instalador contra un árbol en modificación.
No copiar código de repositorios externos ni acoplar el motor a un servicio de apuestas.
