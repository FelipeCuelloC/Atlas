# Contrato TES: interfaces entre frentes

Este documento es la interfaz entre los frentes del Hito 2. Si un frente necesita cambiarlo,
lo reporta; no lo cambia por su cuenta.

## Reglas comunes

- Dentro de Python las tasas son **decimales** (0,1242). En artefactos JSON y API son
  **porcentaje** (12.42) y los diferenciales en **puntos básicos** cuando `unit` es `"bp"`.
- Plazos en años como `float`. Precios por 100 de nominal.
- Nada de pandas ni statsmodels (Smart App Control los bloquea). numpy y scipy sí.
- Toda salida lleva `recommendation: null`, `investment_ready: false`, `live_trading: false`.
- `exactness` es uno de `"published"` (dato de la fuente), `"exact"` (aritmética sobre datos
  publicados) o `"model"` (depende de interpolación o supuestos).
- Sin datos inventados: un valor no calculable es `null` y se añade un texto a `flags`.

## Convenciones (`config/tes_conventions.json`)

```json
{"schema_version": 1, "zero_compounding": "effective_annual",
 "policy_rate_convention": "effective_annual", "coupon_frequency": 1,
 "day_count": "365_no_leap", "yield_convention": "effective_annual",
 "ns_tau_years": 2.0, "ns_tau_grid_years": [1.0, 2.0, 3.0],
 "stale_business_days": 5, "verified": false,
 "note": "Supuestos pendientes de verificar contra metodología oficial"}
```

`atlas_finance.fixed_income.analytics.conventions`:

```python
@dataclass(frozen=True)
class Conventions:
    zero_compounding: str; policy_rate_convention: str; coupon_frequency: int
    day_count: str; yield_convention: str; ns_tau_years: float
    ns_tau_grid_years: tuple[float, ...]; stale_business_days: int; verified: bool
def load_conventions(path: Path | None = None) -> Conventions  # default config_root()/tes_conventions.json
def discount_factor(rate: float, years: float, compounding: str = "effective_annual") -> float
def rate_from_discount_factor(df: float, years: float, compounding: str = "effective_annual") -> float
```

`compounding` admite `"effective_annual"` y `"continuous"`.

## Series del almacén

`tes_cop_1y`, `tes_cop_5y`, `tes_cop_10y`, `tes_uvr_1y`, `tes_uvr_5y`, `tes_uvr_10y`
(porcentaje, diarias hábiles), `policy_rate`, `ipc_index` (mensual, base dic-2018 = 100).
`FixedIncomeStore(runtime).observations(known_at=None)` devuelve dicts con al menos
`series, observed_on (ISO), value, source_id, source_url, raw_sha256, first_seen`.

## Analítica (`atlas_finance.fixed_income.analytics`)

```python
# curve.py
def forward_rate(rate_a, years_a, rate_b, years_b, compounding="effective_annual") -> float
def ns_fit_exact(tenors: Sequence[float], zeros: Sequence[float], tau: float) -> tuple[float, float, float]
def ns_zero(years: float, betas: tuple[float, float, float], tau: float) -> float
def interp_zero(years, tenors, zeros, *, method="ns", tau=2.0) -> float   # method: "ns" | "linear"; ValueError fuera de [min, max]
def par_yield(years: int, zero_fn: Callable[[float], float], compounding="effective_annual") -> float

# bonds.py  (cupón y rendimiento en decimal; tiempos en años hasta el vencimiento)
def cashflows(coupon: float, maturity_years: float, frequency: int = 1) -> list[tuple[float, float]]  # (t, flujo por 100)
def price_from_yield(coupon, maturity_years, yield_rate, frequency=1) -> dict  # {"dirty","clean","accrued"}
def yield_from_price(coupon, maturity_years, clean_price, frequency=1) -> float
def price_from_curve(coupon, maturity_years, zero_fn, frequency=1) -> dict     # mismas claves
def risk(coupon, maturity_years, yield_rate, frequency=1) -> dict
    # {"macaulay","modified","convexity","dv01","dv01_bump"}; dv01 por 100 de nominal y 1 pb

# metrics.py
def breakeven(nominal: float, real: float) -> float            # (1+n)/(1+r) - 1
def real_rate(nominal: float, inflation: float) -> float       # (1+n)/(1+pi) - 1

# stats.py
def percentile_rank(history: np.ndarray, value: float) -> float   # 0..100, ignora NaN
def zscore(history: np.ndarray, value: float) -> float
def pca(changes: np.ndarray) -> dict   # {"explained": [...], "loadings": [[...]], "n": int}

# scenarios.py
def apply_shock(nodes: dict[float, float], shock_bp: dict[float, float]) -> dict[float, float]

# build.py
@dataclass(frozen=True)
class Panel:
    dates: tuple[str, ...]            # ISO ascendente, unión de fechas TES
    series: tuple[str, ...]
    values: np.ndarray                # fechas x series, NaN donde falta, en porcentaje
    inputs: tuple[dict, ...]          # una fila por serie: series, source_id, source_url, last_observed_on, rows, raw_sha256
    fingerprint: str
def load_panel(runtime: Path, known_at=None) -> Panel
def build(runtime: Path, *, as_of: date | None = None, known_at=None) -> dict   # manifest
def latest(runtime: Path) -> dict | None                                        # manifest de latest.json
```

Con cupón anual en fecha de cupón, `accrued` es 0. Convexidad con composición efectiva
anual: `sum(t(t+1) CF_t (1+y)^-(t+2)) / precio` (para un cero, `T(T+1)/(1+y)^2`).

### Archivos sellados

`.atlas-runtime/fixed-income/analytics/<as_of>/<build_id>/{snapshot.json, timeseries.json, manifest.json}`
y `.atlas-runtime/fixed-income/analytics/latest.json` (único puntero mutable).
`build_id = sha256(fingerprint | analytics_version | convenciones)[:16]`. Reconstruir con los
mismos insumos no escribe nada y devuelve el mismo manifiesto.

`manifest.json`: `{schema:"tes.analytics.manifest.v1", as_of, build_id, built_at,
analytics_version, input_fingerprint, files:{nombre: sha256}, path}`.

### `snapshot.json` (`schema: "tes.analytics.snapshot.v1"`)

```json
{
 "schema": "tes.analytics.snapshot.v1", "as_of": "2026-09-25", "build_id": "…",
 "vintage": "current_known_versions",
 "conventions": {"zero_compounding": "effective_annual", "day_count": "365_no_leap", "verified": false},
 "inputs": [{"series": "tes_cop_1y", "source_id": "tes", "source_url": "…", "last_observed_on": "2026-09-25", "rows": 5773, "raw_sha256": "…"}],
 "nodes": {"cop": {"1": 12.42, "5": 12.90, "10": 13.06}, "uvr": {"1": 4.99, "5": 6.48, "10": 6.64}},
 "policy_rate": {"value": 12.25, "date": "2026-10-04"},
 "ipc": {"index": 160.42, "date": "2026-08-31", "annual_pct": 6.24, "monthly_pct": 0.39},
 "metrics": [
  {"id": "slope_10_1", "label": "Pendiente 10a − 1a", "group": "curva", "value": 64.0, "unit": "bp",
   "exactness": "exact", "pctile_1y": 12.0, "pctile_5y": 30.1, "pctile_all": 22.4, "z_1y": -1.1,
   "n_all": 5773, "change_1w": -3.0, "change_1m": 10.0, "change_1y": -40.0}
 ],
 "curve": {"tenors": [1, 1.5, 2, "… hasta 10"], "tau": 2.0,
           "cop_ns": [], "cop_linear": [], "uvr_ns": [], "uvr_linear": [],
           "history": {"1w": {"date": "…", "cop": {"1": 0, "5": 0, "10": 0}, "uvr": {}}, "1m": {}, "1y": {}}},
 "par_bonds": [{"tenor": 5, "curve": "cop", "par_yield": 12.87, "macaulay": 4.0, "modified": 3.6,
                "convexity": 17.0, "dv01": 0.036, "exactness": "model",
                "carry_roll": {"3m": {"carry_bp": 0, "roll_bp": 0, "total_bp": 0}, "12m": {}}}],
 "scenarios": [{"id": "parallel_up_100", "label": "Paralelo +100 pb", "shocks_bp": {"1": 100, "5": 100, "10": 100},
                "price_change_pct": {"1": -0.9, "5": -3.5, "10": -5.6}}],
 "pca": {"window": "all", "n": 5700, "labels": ["1a", "5a", "10a"], "explained": [0.9, 0.08, 0.02], "loadings": [[0, 0, 0]]},
 "events": {"upcoming": [{"date": "…", "kind": "policy_decision", "label": "…"}],
            "banrep_changes": {"n": 138, "windows": [{"window_days": 1, "series": "tes_cop_1y", "mean_bp": 0, "t_stat": 0, "n": 0}]}},
 "flags": ["conventions_unverified"],
 "attribution": ["Fuente: Banco de la República, curva cero cupón TES, consultado <fecha>. Cálculos propios.",
                 "Fuente: Departamento Administrativo Nacional de Estadística: www.dane.gov.co"],
 "disclaimer": "Análisis educativo, no asesoría de inversión.",
 "recommendation": null, "investment_ready": false, "live_trading": false
}
```

Identificadores de `metrics` (todos presentes; `value` puede ser `null`):
`cop_1y, cop_5y, cop_10y, uvr_1y, uvr_5y, uvr_10y` (published, pct);
`slope_10_1, slope_10_5, slope_5_1, butterfly, spread_1y_policy` (exact, bp);
`fwd_1y4y, fwd_5y5y, fwd_1y9y` (exact, pct);
`bei_1y, bei_5y, bei_10y, bei_fwd_5y5y` (exact, pct);
`real_policy_ex_ante` (exact, pct; política contra `bei_1y`), `real_policy_ex_post`
(exact, pct; política contra IPC anual). Grupos: `curva`, `forwards`, `inflacion`, `real`.

`timeseries.json`: `{schema:"tes.analytics.timeseries.v1", dates:[ISO…], series:{<metric id>:[número|null…]}}`
con las mismas claves de `metrics` más `policy_rate`.

## Catálogo, pronósticos y publicación

Sobre de cada instancia (`fixed-income/catalog/<product>/<as_of>/<instance_id>/artifact.json`):

```json
{"schema": "tes.<product>.v1", "product_id": "…", "instance_id": "…", "as_of": "…", "built_at": "…",
 "code_version": "…", "analytics_build_id": "…", "vintage": "current_known_versions",
 "inputs": [], "conventions": {}, "exactness": {}, "data": {}, "flags": [], "attribution": [],
 "disclaimer": "…", "supersedes": null,
 "recommendation": null, "investment_ready": false, "live_trading": false, "sha256": "…"}
```

Productos (`config/tes_catalog.json`): `curva, forwards, inflacion-implicita, tasa-real,
percentiles, pca, carry-roll, sensibilidad, eventos-banrep, monitor-semanal, pronosticos`.

Funciones que el motor (W5) invoca:

```python
# fixed_income/catalog/__init__.py
def load_registry(path=None) -> list[dict]
def build_catalog(runtime: Path) -> dict        # crea una instancia por producto desde latest(); idempotente
def list_instances(runtime: Path) -> list[dict] # registro + instancias [{instance_id, as_of, built_at, sha256, superseded_by}]
def read_instance(runtime: Path, product_id: str, instance_id: str) -> dict
def verify_catalog(runtime: Path) -> dict       # {"ok": bool, "errors": [...]}

# fixed_income/forecasts.py
def add_forecast(runtime, *, question, outcomes, probabilities, resolves_on, rule, now=None) -> dict
def resolve_due(runtime, now=None) -> dict
def forecasts_payload(runtime) -> dict          # {"forecasts": [...], "scoring": {...}}

# fixed_income/publish/__init__.py
def publication_gate(path=None) -> dict         # {"reviewed": bool, "reviewed_on": str|None, "note": str}
def build_monitor(runtime: Path, *, allow_stale=False) -> dict   # sella monitor-semanal: page.html, card.svg (+png/pdf si Edge está)
def latest_monitor(runtime: Path) -> dict | None                 # {instance_id, as_of, dir, files}
def export_colpulse(runtime: Path, out_dir: Path | None = None, *, public=False) -> dict
```

**Decisión del dueño (2026-10-07):** la vitrina pública es ColPulse (`colpulse.online`), no un
sitio propio. Atlas no genera sitio; exporta un paquete de archivos que ColPulse ingiere. La
vista previa privada es el `page.html` del monitor. `export_colpulse` escribe en
`<runtime>/fixed-income/export/colpulse/` (o `out_dir`) siempre un paquete válido:

- `manifest.json`: `{schema:"atlas.tes.export.v1", status:"ok"|"no_data"|"draft", exported_at,
  as_of, source_consulted_on, analytics_build_id, publication:{reviewed, reviewed_on}, files:{nombre: sha256},
  attribution:[…], disclaimer, recommendation:null, investment_ready:false, live_trading:false}`.
  Con `status:"no_data"` los demás archivos pueden faltar; nunca se lanza excepción por falta
  de datos (ColPulse no debe dejar de publicar porque Atlas no entregó).
- `source_consulted_on` (fecha ISO `AAAA-MM-DD`, o `null` sin datos): día calendario de Bogotá
  de la consulta más reciente (`receipts.consulted_at`, estado `ok`) de los archivos originales
  de la curva TES (series `tes_*`, por su `raw_sha256` en `inputs`) que alimentan la analítica
  exportada. Es la fecha en que Atlas descargó o importó el original del Banco de la República
  (para la bandeja, la de importación, no la de descarga manual). No es `as_of` (fecha del dato)
  ni `exported_at`. Es el "Fecha de consulta" de la condición de publicación. Cambio aditivo:
  el esquema sigue siendo `atlas.tes.export.v1`. El campo vive solo en `manifest.json`, que no
  se autohashea: ColPulse registra su sha256 al importar.
- `snapshot.json`: el `snapshot.json` sellado, sin cambios.
- `series.json`: `{schema:"atlas.tes.series.v1", series:[{indicator_id, label, unit,
  obs_status:"official"|"derived", exactness, source_url, source_hash, values:[[fecha ISO, número]…]}]}`
  con una entrada por métrica escalar (los 20 ids de `metrics`); `source_hash` es el
  `raw_sha256` del archivo de Banrep del que sale; solo fechas con valor.
- `forecasts.json`: `forecasts_payload`.
- `card.svg`: tarjeta del último monitor, si existe.

Solo ASCII escapado en JSON (`ensure_ascii=True`), sin NaN. Sin `public=True` o sin revisión
registrada, `status` es `"draft"` y el manifiesto lo dice; con `public=True` y sin revisión
se rechaza con error.

## API (`/api/tes/…`, solo lectura de archivos sellados)

| Ruta | Respuesta |
|---|---|
| `GET /api/tes/summary` | `{as_of, data_date, business_days_behind, stale, build_id, conventions_verified, publication:{reviewed}, latest_monitor:{instance_id, as_of}|null, inbox_pending:int}` |
| `GET /api/tes/analytics/latest` | `snapshot.json` tal cual, o 404 |
| `GET /api/tes/series?ids=a,b` | `{dates:[…], series:{id:[…]}}` |
| `GET /api/tes/bond?coupon=&maturity_years=&yield=` (o `price=`), `frequency=` | `{inputs, price:{dirty,clean,accrued}, yield, risk:{…}, from_curve:{price, yield}|null, scenarios:[{id,label,price_change_pct}], conventions_verified, exactness}` (porcentajes) |
| `GET /api/tes/catalog` | `{products:[{…registro, instances:[…]}]}` |
| `GET /api/tes/catalog/{product}/{instance}` | sobre |
| `GET /api/tes/forecasts` | `forecasts_payload` |
| `GET /api/tes/monitor/latest/{page.html|card.svg|card.png}` | archivo sellado |

Trabajos (`POST /api/jobs/{id}/run`, ya existente): `tes-update`, `tes-build`, `tes-monitor`,
`tes-export` (paquete para ColPulse), `tes-weekly`.
