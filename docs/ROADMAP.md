# Hoja de ruta

## Fase 0 · Cimientos confiables

- [x] Almacén local, contratos de datos, control temporal, simulador mínimo y manifiestos.
- [x] Primera fuente real en modo lectura: SEC/EDGAR con caché, hashes y expediente HTML.
- [x] Fuentes reales de precios desacopladas; Tiingo EOD gratuito es el proveedor predeterminado.
- [x] CI en Windows y vigilancia automática de dependencias.
- [x] Escaneo de vulnerabilidades y secretos en CI.
- [x] Normalizador SEC inicial con corte temporal, cinco años, ocho trimestres y auditoría.

## Fase 1 · Analista aumentado

- Perfil temporal por empresa: estados financieros, eventos, tesis, riesgos y evidencia.
- Terminal local con búsqueda, comparaciones, alertas y explicación de cada cifra.
- Registro de hipótesis y resultado posterior para medir la calidad de nuestras decisiones.

La especificación ejecutable de esta fase vive en `docs/STAGE_2.md` bajo el nombre de producto
"Atlas Analyst Workbench".

## Fase 2 · Laboratorio cuantitativo

- [x] Línea base point-in-time con validación walk-forward/purgada, costos y sesgos documentados.
- [x] Contrato temporal de universo, filtro por intervalos y puerta explícita para snapshots
  retroproyectados.
- [ ] Ingesta verificada de membresía histórica, delistings, retornos de salida y vintages de
  ajustes.
- [x] Torneo de estrategias con tracking versionado y monitoreo de degradación; MLflow/DVC se
  adoptan solo si superan el benchmark operativo de la línea base.
- [x] Gateway local de solo lectura para terminal, expedientes, experimentos, auditoría y
  automatización, desacoplado del frontend.
- [x] Primera cartera long-only con límites, referencias y pruebas de estrés reproducibles.
- [x] Primer factor fundamental point-in-time con disponibilidad y linaje SEC conservadores.
- [x] Primer diagnóstico causal de capacidad por ADV, escenarios de AUM y robustez de costos.
- [x] Evidencia estrictamente fuera de muestra, intervalos por bloques y control diagnóstico de
  múltiples pruebas con registro retrospectivo explícito.
- [x] Ledger prospectivo encadenado, idempotente y reconciliable con sesiones futuras.
- [x] Ciclo local de Research Operations con health checks, alertas, lock, heartbeat e historial
  idempotente.
- [x] Cartera sombra nocional con entrada causal, fricción explícita, ledger de eventos y replay
  contable; sin bróker ni órdenes.
- [x] Decision Journal temporal con probabilidades humanas, Brier/log-loss y exclusión explícita de
  resoluciones no trazables.
- [x] Cola local deduplicada de investigación con frontera explícita entre propuesta, delegación y
  ejecución.
- [ ] Optimización robusta fuera de muestra, impacto de mercado e intradía.

La especificación y las limitaciones abiertas viven en `docs/STAGE_3.md`.
El incremento v0.4 de torneo, fundamentales y vigilancia vive en `docs/STAGE_4.md`.
El incremento v0.5 de universo temporal y capacidad vive en `docs/STAGE_5.md`.
El incremento v0.6 de gobernanza y evidencia estadística vive en `docs/STAGE_6.md`.
El incremento v0.7 de validación prospectiva vive en `docs/STAGE_7.md`.
El incremento v0.8 de operación autónoma research-only vive en `docs/STAGE_8.md`.
El incremento v0.9 de cartera sombra vive en `docs/STAGE_9.md`.
El incremento v0.10 de scorekeeping humano vive en `docs/STAGE_10.md`.
El incremento v0.11 de cola propositiva vive en `docs/STAGE_11.md`.

## Fase 3 · Inteligencia mundial

- Grafo temporal de compañías, personas, activos, cadenas de suministro y eventos geopolíticos.
- Propagación de exposición con fuente, confianza y vigencia.
- Agentes especializados que generan investigaciones y propuestas revisables.

## Fase 4 · Operación controlada

- [ ] Paper trading continuo con varias sesiones maduras y reconciliación independiente.
- Interruptor de emergencia, límites duros y separación de permisos.
- Solo tras evidencia sostenida: piloto real de tamaño mínimo con aprobación humana.

