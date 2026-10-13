# Corte 2026-10-02 · niveles actualizados

Refresco ejecutado el 2026-10-12 con los CSV de Banrep descargados ese día. Análisis educativo,
no asesoría de inversión. No se emitió ningún pronóstico ni se asignó probabilidad.

## Corte sellado

- Analítica sellada: `as_of` **2026-10-02**, build `66282841246838d5`
  (`.atlas-runtime/fixed-income/analytics/2026-10-02/66282841246838d5`).
- Monitor: instancia `12b9e87227abbd3b`, `status: ok`, `stale: false`.

## Última fecha por serie en el almacén

| Serie | Última fecha | 
|---|---|
| tes_cop_1y, tes_cop_5y, tes_cop_10y | 2026-10-02 |
| tes_uvr_1y, tes_uvr_5y, tes_uvr_10y | 2026-10-02 |
| policy_rate | 2026-10-12 |
| ipc_index, ipc_monthly, ipc_annual | 2026-09-30 |

## Atraso frente al umbral

- Atraso de la curva TES calculado por el monitor: **5 días hábiles**.
- `stale_business_days` (`config/tes_conventions.json`): **5**. El monitor rechaza más de 5, así
  que hoy (12-oct) acepta el corte con el margen justo.
- Mañana 13-oct el atraso sería 6 días hábiles (> 5) si Banrep no publica nodos posteriores al
  2-oct, y el monitor lo rechazaría.

## Niveles de `monitor1_preguntas_candidatas.md`

Valores tomados de `timeseries.json` de cada analítica sellada (el del 25-sep coincide con el
del nuevo archivo en esa fecha).

| Nivel | Candidata | Serie | 25-sep (anterior) | 2-oct (nuevo corte) | Cambio |
|---|---|---|---|---|---|
| L10 | C4 / C6 | `cop_10y` (% e.a.) | 13,06 | **13,30** | +24 pb |
| S | C5 | `slope_10_1` (pb) | 64 | **86** | +22 pb |
| B1 | C7 | `bei_1y` (%) | 7,0769 (7,08) | **7,2287 (7,23)** | +15 pb |
| Tasa de política | C1 | `policy_rate` (%) | 12,00 | **12,25** (almacén, 12-oct) | +25 pb |

Para C6 el umbral derivado sería L10 + 0,50 = 13,80 con este corte. El texto de cada pregunta
debe llevar el número sellado, no la letra.

Aviso: en el corte del 2-oct la tasa de política ya era 12,25 (vigente desde el 1-oct); a 25-sep
era 12,00.
