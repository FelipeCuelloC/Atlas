# Contrato de la API local de Atlas

## Propósito

`atlas serve` expone proyecciones de lectura para el frontend. Traduce los artefactos locales
de Atlas a JSON estable sin permitir que el navegador lea rutas arbitrarias, consulte credenciales
o invoque trading. Desde v0.24, un servidor arrancado con `--actions` (o la aplicación de
escritorio) puede además lanzar un trabajo del catálogo cerrado; ver
[ADR 0029](adr/0029-operable-terminal.md).

La API usa únicamente la biblioteca estándar de Python, escucha en loopback y no requiere un
servicio premium. Por defecto vive en `http://127.0.0.1:8765/api`.

## Trabajos y actividad (v0.24)

| Endpoint | Función |
|---|---|
| `GET /api/monitor` | Precios, retornos, atraso por ticker y lista de atención |
| `GET /api/activity` | Trabajo en curso, historial, tareas programadas y catálogo |
| `GET /api/jobs/{run_id}/log` | Salida de una corrida |
| `POST /api/jobs/{job_id}/run` | Lanza `prices`, `ops`, `phase4`, `cycle` o `world` |

El `POST` exige el origen del propio terminal y la cabecera `X-Atlas-Action: run`; responde 403 a
cualquier otra petición, 403 `jobs_disabled` si el servidor es de solo lectura, 404 a un trabajo
fuera del catálogo y 409 si ya hay uno corriendo. El cuerpo se ignora.

## Invariantes

- Acepta `GET`, `OPTIONS` y el único `POST` descrito arriba.
- Solo puede enlazarse a `127.0.0.1`, `localhost` o `::1`.
- CORS permite únicamente orígenes locales declarados.
- Recursos y tablas pertenecen a listas cerradas; ningún parámetro se convierte en una ruta libre.
- No devuelve tokens, variables de entorno ni rutas absolutas.
- Todas las respuestas operativas conservan `live_trading: false` cuando aplica.
- No hay caché HTTP para evitar presentar como actual un estado anterior.

## Endpoints v1

| Endpoint | Proyección |
|---|---|
| `GET /api` | Contrato y recursos permitidos |
| `GET /api/health` | Disponibilidad del runtime, almacén, terminal y corridas cuantitativas y mundiales |
| `GET /api/status` | Resumen para el Control Center |
| `GET /api/watchlist` | Empresas y cobertura del terminal |
| `GET /api/companies/{ticker}` | Expediente y recursos disponibles |
| `GET /api/companies/{ticker}/{resource}` | Mercado, ratios, evidencia, valoración, alertas, tesis o manifiesto |
| `GET /api/quant/runs` | Registro de experimentos cuantitativos |
| `GET /api/quant/runs/{run_id}` | Configuración, torneo, monitoreo, métricas, auditoría, estrés y linaje de una corrida |
| `GET /api/quant/runs/{run_id}/{table}` | Curvas, folds, decisiones, comparación de estrategias, fundamentales point-in-time, posiciones u operaciones simuladas |
| `GET /api/world/runs` | Registro de corridas del grafo y propagación mundial |
| `GET /api/world/latest` | Último resumen, auditoría, previews y agentes asociados |
| `GET /api/world/runs/{run_id}` | Detalle sellado de una corrida mundial |
| `GET /api/world/runs/{run_id}/{table}` | Fuentes, entidades, relaciones, eventos, comercio, exposición o riesgo paginados |
| `GET /api/world-agents/runs` | Historial de células de agentes especializados |
| `GET /api/world-agents/latest` | Últimas propuestas, paquetes de evidencia y auditoría |
| `GET /api/audits/latest` | Última auditoría de la etapa 2 |
| `GET /api/automation/runs` | Historial de actualizaciones diarias |
| `GET /api/operations/runs` | Historial de ciclos Research Operations |
| `GET /api/operations/latest` | Última salud, alertas, auditoría y manifiesto operativo |
| `GET /api/shadow/runs` | Historial de conciliaciones de cartera sombra |
| `GET /api/shadow/latest` | Últimas cuentas, auditoría y manifiesto nocionales |
| `GET /api/phase4/runs` | Historial de ciclos paper controlados |
| `GET /api/phase4/latest` | Sesiones, reconciliación, límites y compuerta de promoción del último ciclo |
| `GET /api/decisions/runs` | Historial de snapshots del Decision Journal |
| `GET /api/decisions/latest` | Hipótesis, calibración y auditoría del último corte |
| `GET /api/work/runs` | Historial de snapshots de la cola de investigación |
| `GET /api/work/latest` | Propuestas, fuentes y auditoría de la última cola |
| `GET /api/drafts/runs` | Historial de lotes del worker local |
| `GET /api/drafts/latest` | Borradores citados, rechazos y auditoría del último lote |
| `GET /api/draft-preflight/runs` | Historial de compuertas de relevancia sin modelo |
| `GET /api/draft-preflight/latest` | Último ranking, cobertura, plan de lote, bloqueos y auditoría |
| `GET /api/draft-reviews/runs` | Historial de revisiones humanas selladas |
| `GET /api/draft-reviews/latest` | Último feedback y métricas agregadas; vacío real si no existe |

Los recursos tabulares aceptan `offset` y `limit`. El límite máximo es 10.000 filas y la respuesta
incluye `total`, `returned` y `has_more`.

Las tablas de v0.4 son `strategy-comparison`, `strategy-fold-metrics` y `fundamentals-pit`. v0.5
añade `capacity-summary`, `capacity-trades` y `robustness-cost`. El detalle también incluye
`strategy_registry`, `tournament`, `monitoring`, `universe_contract` y `capacity`. v0.6 añade
`oos-returns` y `statistical-evidence`, además de `evidence_contract` y
`statistical_evidence` en el detalle. v0.7 añade `forward-evaluations`, `forward_validation` y
`forward_record`.
v0.8 añade las proyecciones de operaciones. Siguen siendo lecturas de artefactos: la API no puede
iniciar, reintentar, confirmar ni cancelar un ciclo.
v0.9 añade las proyecciones de cartera sombra. No contienen acciones de broker, credenciales ni
órdenes.
v0.10 añade el Decision Journal. La API no puede crear, editar, resolver ni cambiar probabilidades
de hipótesis y conserva nulas la conclusión automática y la recomendación.
v0.11 añade la Research Work Queue. La API puede mostrar propuestas y capacidades candidatas, pero
no puede aprobarlas, delegarlas, ejecutarlas ni marcarlas como terminadas.
v0.12 añade los resultados del worker Ollama. La API puede leer borradores y errores, pero no puede
invocar el modelo, aceptar un borrador ni completar una tarea.
v0.13 añade el Human Draft Review Bench. La API muestra feedback y métricas, pero no puede registrar,
corregir ni atribuir una revisión humana.
v0.14 añade Evidence Relevance Gate. La API muestra el preflight sellado, pero no puede invocar el
modelo, cambiar umbrales ni desbloquear una tarea.
v0.15 amplía esa proyección con ranking y estado de todas las candidatas. Mostrar `planned` no
ejecuta el lote ni consume el presupuesto del worker.
v0.16 añade `optimized-equity`, `optimization-diagnostics`, `execution-impact-summary`,
`execution-impact-trades` y `execution-intraday`. El resumen también expone ciclo de vida,
retornos terminales y salidas forzadas. Son artefactos de simulación: ningún endpoint puede crear
una orden.
v0.19 añade World Intelligence. Sus tablas permitidas son `sources`, `entities`, `relations`,
`events`, `event-links`, `macro-observations`, `trade-flows`, `exposures`, `exposure-paths` y
`risk-summary`. El preview de la última corrida está acotado y las tablas de exposición permanecen
paginadas. La API no puede actualizar fuentes, ejecutar agentes, aceptar propuestas ni alterar el
grafo.
v0.20 añade la proyección de Fase 4. La API muestra evidencia paper, discrepancias, límites,
permisos y requisitos de promoción, pero no puede accionar el kill switch, registrar aprobaciones,
habilitar un bróker ni crear órdenes.
v0.21 añade `session_continuity` y el estado saneado de `operator_identity`. Solo expone
fingerprints agregados, estado de inscripción, captura y huecos; nunca el SID/UID original.
Todas conservan `recommendation: null`, `investment_ready: false` y `live_trading: false`.

## Arranque

```powershell
.\scripts\run-api.ps1
```

Durante desarrollo, el frontend configura su adaptador con
`http://127.0.0.1:8765/api`. Ningún componente debe importar fixtures o rutas del runtime de forma
directa; todo pasa por el repositorio tipado del frontend.

## Terminal servido por la API (v0.23)

Con `serve --terminal`, o dentro de la aplicación de escritorio, el mismo servidor entrega el
build de `frontend/dist` en la raíz y el frontend usa `/api` de su propio origen.

- Solo `GET`; `POST` sigue devolviendo 405.
- Solo loopback. La aplicación de escritorio toma un puerto libre en `127.0.0.1`.
- Solo archivos dentro del build y con extensión conocida; cualquier otra ruta devuelve 404.
- El HTML lleva una CSP propia que limita scripts, estilos, fuentes y conexiones al mismo origen.
  Las respuestas JSON conservan `default-src 'none'`.
- El origen propio del servidor queda permitido; cualquier otro `Origin` no declarado recibe 403.

## Fuera de alcance

La versión 1 no ejecuta actualizaciones, no inicia experimentos y no sirve órdenes. Los futuros
endpoints mutables requerirán autenticación local, confirmación humana, idempotencia y un contrato
de permisos separado. No se añadirán como extensión silenciosa de esta API.
