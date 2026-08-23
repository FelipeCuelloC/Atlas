# Contrato de la API local de Atlas

## Propósito

`atlas serve` expone proyecciones de solo lectura para el frontend. Traduce los artefactos locales
de Atlas a JSON estable sin permitir que el navegador lea rutas arbitrarias, consulte credenciales,
modifique datos o invoque trading.

La API usa únicamente la biblioteca estándar de Python, escucha en loopback y no requiere un
servicio premium. Por defecto vive en `http://127.0.0.1:8765/api`.

## Invariantes

- Solo acepta `GET` y `OPTIONS`; `POST` responde `405 read_only`.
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
| `GET /api/health` | Disponibilidad del runtime, almacén, terminal y corridas cuantitativas |
| `GET /api/status` | Resumen para el Control Center |
| `GET /api/watchlist` | Empresas y cobertura del terminal |
| `GET /api/companies/{ticker}` | Expediente y recursos disponibles |
| `GET /api/companies/{ticker}/{resource}` | Mercado, ratios, evidencia, valoración, alertas, tesis o manifiesto |
| `GET /api/quant/runs` | Registro de experimentos cuantitativos |
| `GET /api/quant/runs/{run_id}` | Configuración, torneo, monitoreo, métricas, auditoría, estrés y linaje de una corrida |
| `GET /api/quant/runs/{run_id}/{table}` | Curvas, folds, decisiones, comparación de estrategias, fundamentales point-in-time, posiciones u operaciones simuladas |
| `GET /api/audits/latest` | Última auditoría de la etapa 2 |
| `GET /api/automation/runs` | Historial de actualizaciones diarias |
| `GET /api/operations/runs` | Historial de ciclos Research Operations |
| `GET /api/operations/latest` | Última salud, alertas, auditoría y manifiesto operativo |
| `GET /api/shadow/runs` | Historial de conciliaciones de cartera sombra |
| `GET /api/shadow/latest` | Últimas cuentas, auditoría y manifiesto nocionales |
| `GET /api/decisions/runs` | Historial de snapshots del Decision Journal |
| `GET /api/decisions/latest` | Hipótesis, calibración y auditoría del último corte |
| `GET /api/work/runs` | Historial de snapshots de la cola de investigación |
| `GET /api/work/latest` | Propuestas, fuentes y auditoría de la última cola |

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
Todas conservan `recommendation: null`, `investment_ready: false` y `live_trading: false`.

## Arranque

```powershell
.\scripts\run-api.ps1
```

Durante desarrollo, el frontend configura su adaptador con
`http://127.0.0.1:8765/api`. Ningún componente debe importar fixtures o rutas del runtime de forma
directa; todo pasa por el repositorio tipado del frontend.

## Fuera de alcance

La versión 1 no ejecuta actualizaciones, no inicia experimentos y no sirve órdenes. Los futuros
endpoints mutables requerirán autenticación local, confirmación humana, idempotencia y un contrato
de permisos separado. No se añadirán como extensión silenciosa de esta API.
