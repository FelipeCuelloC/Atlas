"""Snapshot metrics for the TES monitor.

Units. Inside Python rates are decimals; in the snapshot the ``unit == "pct"`` metrics are
percent and ``unit == "bp"`` metrics are basis points. Every ``change_*`` field is expressed
in **basis points** (percent-unit metrics are converted: 0.01 percentage point = 1 bp), over
5 / 21 / 252 observations of the metric's own series ("1w" / "1m" / "1y"). Percentile ranks
and z-scores compare today's value with the trailing 252 (1y) and 1260 (5y) observations and
with the full history, all including today's value. Nothing is extrapolated: a metric that
cannot be computed is ``null`` and a text is appended to ``flags``.

Alignment. Policy rate is carried forward from its last observation on or before each TES
date. A monthly IPC index becomes usable ``IPC_PUBLICATION_LAG_DAYS`` calendar days after its
observation date (month end) to avoid look-ahead before DANE publishes it.
"""

from __future__ import annotations

from bisect import bisect_right
from datetime import date, timedelta

import numpy as np

from atlas_finance.fixed_income.analytics import bonds
from atlas_finance.fixed_income.analytics.conventions import Conventions
from atlas_finance.fixed_income.analytics.curve import (
    forward_rate,
    ns_fit_exact,
    ns_zero,
    par_yield,
)
from atlas_finance.fixed_income.analytics.events import (
    event_study,
    policy_change_dates,
    upcoming_events,
)
from atlas_finance.fixed_income.analytics.scenarios import apply_shock, scenario_definitions
from atlas_finance.fixed_income.analytics.stats import pca, percentile_rank, zscore
from atlas_finance.project_focus import DISCLAIMER

IPC_PUBLICATION_LAG_DAYS = 15
TENORS = (1.0, 5.0, 10.0)
CURVE_GRID = tuple(1.0 + 0.5 * k for k in range(19))
CHANGE_OFFSETS = {"1w": 5, "1m": 21, "1y": 252}

# id, label, group, unit, exactness
METRIC_DEFS = (
    ("cop_1y", "TES cero cupon COP 1a", "curva", "pct", "published"),
    ("cop_5y", "TES cero cupon COP 5a", "curva", "pct", "published"),
    ("cop_10y", "TES cero cupon COP 10a", "curva", "pct", "published"),
    ("uvr_1y", "TES cero cupon UVR 1a", "curva", "pct", "published"),
    ("uvr_5y", "TES cero cupon UVR 5a", "curva", "pct", "published"),
    ("uvr_10y", "TES cero cupon UVR 10a", "curva", "pct", "published"),
    ("slope_10_1", "Pendiente 10a - 1a", "curva", "bp", "exact"),
    ("slope_10_5", "Pendiente 10a - 5a", "curva", "bp", "exact"),
    ("slope_5_1", "Pendiente 5a - 1a", "curva", "bp", "exact"),
    ("butterfly", "Mariposa 2x5a - 1a - 10a", "curva", "bp", "exact"),
    ("spread_1y_policy", "Cero 1a - tasa de politica", "curva", "bp", "exact"),
    ("fwd_1y4y", "Forward 1a x 4a (1a a 5a)", "forwards", "pct", "exact"),
    ("fwd_5y5y", "Forward 5a x 5a (5a a 10a)", "forwards", "pct", "exact"),
    ("fwd_1y9y", "Forward 1a x 9a (1a a 10a)", "forwards", "pct", "exact"),
    ("bei_1y", "Inflacion implicita 1a", "inflacion", "pct", "exact"),
    ("bei_5y", "Inflacion implicita 5a", "inflacion", "pct", "exact"),
    ("bei_10y", "Inflacion implicita 10a", "inflacion", "pct", "exact"),
    ("bei_fwd_5y5y", "Inflacion implicita forward 5a x 5a", "inflacion", "pct", "exact"),
    ("real_policy_ex_ante", "Tasa real politica ex ante (vs BEI 1a)", "real", "pct", "exact"),
    ("real_policy_ex_post", "Tasa real politica ex post (vs IPC anual)", "real", "pct", "exact"),
)
METRIC_IDS = tuple(m[0] for m in METRIC_DEFS)


def breakeven(nominal: float, real: float) -> float:
    """Breakeven inflation (1 + n) / (1 + r) - 1."""
    return (1.0 + nominal) / (1.0 + real) - 1.0


def real_rate(nominal: float, inflation: float) -> float:
    """Real rate (1 + n) / (1 + pi) - 1."""
    return (1.0 + nominal) / (1.0 + inflation) - 1.0


# ---------------------------------------------------------------------------- series


def _align(panel_dates, obs_dates: list[str], obs_values: list[float]) -> np.ndarray:
    """Last observation with ``obs_dates <= date`` for each panel date, NaN before the first."""
    out = np.full(len(panel_dates), np.nan)
    for i, day in enumerate(panel_dates):
        j = bisect_right(obs_dates, day) - 1
        if j >= 0:
            out[i] = obs_values[j]
    return out


def ipc_table(ipc_rows) -> list[dict]:
    """Monthly and annual variation (decimals) for each index month, with availability date."""
    by_month = {}
    for day, value in ipc_rows:
        d = date.fromisoformat(day)
        by_month[(d.year, d.month)] = (day, float(value))
    out = []
    for (year, month), (day, value) in sorted(by_month.items()):
        prev = by_month.get((year - 1, 12) if month == 1 else (year, month - 1))
        yago = by_month.get((year - 1, month))
        out.append(
            {
                "date": day,
                "available_on": (
                    date.fromisoformat(day) + timedelta(days=IPC_PUBLICATION_LAG_DAYS)
                ).isoformat(),
                "index": value,
                "monthly": value / prev[1] - 1.0 if prev else None,
                "annual": value / yago[1] - 1.0 if yago else None,
            }
        )
    return out


def _latest_ipc(table: list[dict], day: str) -> dict | None:
    j = bisect_right([r["available_on"] for r in table], day) - 1
    return table[j] if j >= 0 else None


def metric_series(panel, conventions: Conventions, n: int | None = None):
    """(dates, {metric id: array in metric unit, plus ``policy_rate`` in percent}) up to row n."""
    n = len(panel.dates) if n is None else n
    dates = list(panel.dates[:n])
    nan = np.full(n, np.nan)

    def col(name):
        if name in panel.series:
            return panel.values[:n, panel.series.index(name)] / 100.0
        return nan.copy()

    c1, c5, c10 = col("tes_cop_1y"), col("tes_cop_5y"), col("tes_cop_10y")
    u1, u5, u10 = col("tes_uvr_1y"), col("tes_uvr_5y"), col("tes_uvr_10y")
    p_dates = [d for d, _ in panel.policy]
    policy = _align(dates, p_dates, [v / 100.0 for _, v in panel.policy])
    table = ipc_table(panel.ipc)
    annual = np.full(n, np.nan)
    for i, day in enumerate(dates):
        rec = _latest_ipc(table, day)
        if rec and rec["annual"] is not None:
            annual[i] = rec["annual"]
    comp = conventions.zero_compounding
    with np.errstate(all="ignore"):
        f14, f55, f19 = (
            forward_rate(c1, 1, c5, 5, comp),
            forward_rate(c5, 5, c10, 10, comp),
            forward_rate(c1, 1, c10, 10, comp),
        )
        uf55 = forward_rate(u5, 5, u10, 10, comp)
        bei1 = breakeven(c1, u1)
        raw = {
            "cop_1y": c1 * 100,
            "cop_5y": c5 * 100,
            "cop_10y": c10 * 100,
            "uvr_1y": u1 * 100,
            "uvr_5y": u5 * 100,
            "uvr_10y": u10 * 100,
            "slope_10_1": (c10 - c1) * 1e4,
            "slope_10_5": (c10 - c5) * 1e4,
            "slope_5_1": (c5 - c1) * 1e4,
            "butterfly": (2 * c5 - c1 - c10) * 1e4,
            "spread_1y_policy": (c1 - policy) * 1e4,
            "fwd_1y4y": f14 * 100,
            "fwd_5y5y": f55 * 100,
            "fwd_1y9y": f19 * 100,
            "bei_1y": bei1 * 100,
            "bei_5y": breakeven(c5, u5) * 100,
            "bei_10y": breakeven(c10, u10) * 100,
            "bei_fwd_5y5y": breakeven(f55, uf55) * 100,
            "real_policy_ex_ante": real_rate(policy, bei1) * 100,
            "real_policy_ex_post": real_rate(policy, annual) * 100,
            "policy_rate": policy * 100,
        }
    return dates, {k: np.asarray(v, dtype=float) for k, v in raw.items()}


# ---------------------------------------------------------------------------- helpers


def _num(value, digits: int = 8):
    if value is None:
        return None
    value = float(value)
    return round(value, digits) if np.isfinite(value) else None


def _metric_row(definition, series: np.ndarray) -> dict:
    mid, label, group, unit, exactness = definition
    row = {
        "id": mid,
        "label": label,
        "group": group,
        "value": None,
        "unit": unit,
        "exactness": exactness,
        "pctile_1y": None,
        "pctile_5y": None,
        "pctile_all": None,
        "z_1y": None,
        "n_all": int(np.isfinite(series).sum()),
        "change_1w": None,
        "change_1m": None,
        "change_1y": None,
    }
    if mid == "real_policy_ex_ante":
        row["note"] = "Compara una tasa de politica (overnight) con la inflacion implicita a 1 ano."
    if not series.size or not np.isfinite(series[-1]):
        return row
    value = float(series[-1])
    finite = series[np.isfinite(series)]
    scale = 100.0 if unit == "pct" else 1.0
    row["value"] = _num(value)
    row["pctile_1y"] = _num(percentile_rank(finite[-252:], value), 4)
    row["pctile_5y"] = _num(percentile_rank(finite[-1260:], value), 4)
    row["pctile_all"] = _num(percentile_rank(finite, value), 4)
    row["z_1y"] = _num(zscore(finite[-252:], value), 4)
    for label_, offset in CHANGE_OFFSETS.items():
        if finite.size > offset:
            row[f"change_{label_}"] = _num((value - float(finite[-1 - offset])) * scale, 6)
    return row


def _zero_fn(nodes: dict[float, float], tau: float):
    tenors = sorted(nodes)
    betas = ns_fit_exact(tenors, [nodes[t] for t in tenors], tau)
    low, high = tenors[0], tenors[-1]

    def zero(years: float) -> float:
        if not low - 1e-12 <= years <= high + 1e-12:
            raise ValueError(f"plazo {years} fuera de [{low}, {high}]")
        return ns_zero(years, betas, tau)

    return zero


def _linear_fn(nodes: dict[float, float]):
    tenors = sorted(nodes)
    zeros = [nodes[t] for t in tenors]
    return lambda years: float(np.interp(years, tenors, zeros))


def _carry_roll(coupon: float, tenor: float, zero_fn, horizon: float) -> dict:
    """Carry = coupon income accrued over the horizon; roll = change in clean price from
    ageing the bond along the *unchanged* curve. Both in bp of the starting dirty price."""
    aged = tenor - horizon
    if aged < 1.0 - 1e-9:
        return {
            "carry_bp": None,
            "roll_bp": None,
            "total_bp": None,
            "flag": "aged_maturity_below_1y",
        }
    start = bonds.price_from_curve(coupon, tenor, zero_fn)
    end = bonds.price_from_curve(coupon, aged, zero_fn)
    carry = bonds.FACE * coupon * horizon
    roll = end["clean"] - start["clean"]
    scale = 1e4 / start["dirty"]
    return {
        "carry_bp": _num(carry * scale, 4),
        "roll_bp": _num(roll * scale, 4),
        "total_bp": _num((carry + roll) * scale, 4),
    }


def _nodes_at(panel, row: int, prefix: str) -> dict[float, float] | None:
    """Decimal nodes for ``prefix`` ('cop'/'uvr') at a panel row, or None if incomplete."""
    out = {}
    for tenor in (1, 5, 10):
        name = f"tes_{prefix}_{tenor}y"
        if name not in panel.series:
            return None
        value = panel.values[row, panel.series.index(name)]
        if not np.isfinite(value):
            return None
        out[float(tenor)] = float(value) / 100.0
    return out


def _pct_nodes(nodes: dict[float, float] | None) -> dict:
    return {str(int(t)): (_num(nodes[t] * 100, 6) if nodes else None) for t in TENORS}


def _price_change_pct(coupon: float, tenor: int, base_fn, shocked_fn) -> float:
    base = bonds.price_from_curve(coupon, float(tenor), base_fn)["dirty"]
    shocked = bonds.price_from_curve(coupon, float(tenor), shocked_fn)["dirty"]
    return (shocked / base - 1.0) * 100.0


# ---------------------------------------------------------------------------- snapshot


def snapshot(panel, as_of, conventions: Conventions, events=None) -> dict:
    """Full snapshot document (``tes.analytics.snapshot.v1``); ``build_id`` is set by build."""
    as_of_iso = as_of.isoformat() if hasattr(as_of, "isoformat") else str(as_of)
    n = bisect_right(list(panel.dates), as_of_iso)
    if n == 0:
        raise ValueError(f"Sin datos TES hasta {as_of_iso}")
    row = n - 1
    flags: list[str] = []
    if not conventions.verified:
        flags.append("conventions_unverified")
        flags.append("exact_given_assumed_compounding")
    if panel.dates[row] != as_of_iso:
        flags.append(f"as_of_not_a_data_date:using_{panel.dates[row]}")
    tau = conventions.ns_tau_years

    dates, series = metric_series(panel, conventions, n)
    metrics = [_metric_row(d, series[d[0]]) for d in METRIC_DEFS]
    for m in metrics:
        if m["value"] is None:
            flags.append(f"metric_unavailable:{m['id']}")

    cop = _nodes_at(panel, row, "cop")
    uvr = _nodes_at(panel, row, "uvr")
    if cop is None:
        flags.append("cop_nodes_incomplete")
    if uvr is None:
        flags.append("uvr_unavailable")

    p_dates = [d for d, _ in panel.policy]
    pj = bisect_right(p_dates, as_of_iso) - 1
    policy_block = (
        {"value": _num(panel.policy[pj][1], 6), "date": panel.policy[pj][0]}
        if pj >= 0
        else {"value": None, "date": None}
    )
    if pj < 0:
        flags.append("policy_rate_unavailable")
    ipc_rec = _latest_ipc(ipc_table(panel.ipc), as_of_iso)
    ipc_block = {
        "index": _num(ipc_rec["index"], 4) if ipc_rec else None,
        "date": ipc_rec["date"] if ipc_rec else None,
        "annual_pct": _num(ipc_rec["annual"] * 100, 4) if ipc_rec and ipc_rec["annual"] else None,
        "monthly_pct": (
            _num(ipc_rec["monthly"] * 100, 4) if ipc_rec and ipc_rec["monthly"] else None
        ),
    }
    if ipc_rec is None:
        flags.append("ipc_unavailable")

    curve_block, par_bonds, scenarios = _curve_products(
        panel, row, cop, uvr, tau, conventions.ns_tau_grid_years, flags
    )

    pca_block = _pca_block(panel, n)
    changes = policy_change_dates([(d, v) for d, v in panel.policy if d <= as_of_iso])
    levels = {
        "tes_cop_1y": series["cop_1y"] * 100,
        "tes_cop_5y": series["cop_5y"] * 100,
        "tes_cop_10y": series["cop_10y"] * 100,
        "slope_10_1": series["slope_10_1"],
    }
    study = event_study(dates, levels, changes)
    flags.append("event_study_changes_only_effective_dates")
    if not changes:
        flags.append("no_policy_changes_in_sample")

    source_events = panel.events if events is None else events
    return {
        "schema": "tes.analytics.snapshot.v1",
        "as_of": as_of_iso,
        "build_id": None,
        "vintage": "current_known_versions",
        "conventions": {
            "zero_compounding": conventions.zero_compounding,
            "day_count": conventions.day_count,
            "verified": conventions.verified,
        },
        "inputs": [dict(i) for i in panel.inputs],
        "nodes": {"cop": _pct_nodes(cop), "uvr": _pct_nodes(uvr)},
        "policy_rate": policy_block,
        "ipc": ipc_block,
        "metrics": metrics,
        "curve": curve_block,
        "par_bonds": par_bonds,
        "scenarios": scenarios,
        "pca": pca_block,
        "events": {
            "upcoming": upcoming_events(source_events, as_of_iso),
            "banrep_changes": study,
        },
        "flags": flags,
        "attribution": [
            f"Fuente: Banco de la Republica, curva cero cupon TES, datos al {as_of_iso}. "
            "Calculos propios.",
            "Fuente: Departamento Administrativo Nacional de Estadistica: www.dane.gov.co",
        ],
        "disclaimer": DISCLAIMER,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }


def _curve_products(panel, row, cop, uvr, tau, tau_grid, flags):
    nulls = [None] * len(CURVE_GRID)
    block = {
        "tenors": [int(t) if float(t).is_integer() else t for t in CURVE_GRID],
        "tau": tau,
        "cop_ns": nulls,
        "cop_linear": nulls,
        "uvr_ns": nulls,
        "uvr_linear": nulls,
        "history": {},
    }
    par_bonds: list[dict] = []
    scenarios: list[dict] = []
    for prefix, nodes in (("cop", cop), ("uvr", uvr)):
        if nodes is None:
            continue
        ns_fn, lin_fn = _zero_fn(nodes, tau), _linear_fn(nodes)
        block[f"{prefix}_ns"] = [_num(ns_fn(t) * 100, 6) for t in CURVE_GRID]
        block[f"{prefix}_linear"] = [_num(lin_fn(t) * 100, 6) for t in CURVE_GRID]
        for tenor in (1, 5, 10):
            coupon = par_yield(tenor, ns_fn)
            ry = bonds.risk(coupon, float(tenor), coupon)
            carry = {}
            for label_, horizon in (("3m", 0.25), ("12m", 1.0)):
                carry[label_] = _carry_roll(coupon, float(tenor), ns_fn, horizon)
                if carry[label_].get("flag"):
                    flags.append(
                        f"carry_roll_null:{prefix}_{tenor}y_{label_}:aged_maturity_below_1y"
                    )
            par_bonds.append(
                {
                    "tenor": tenor,
                    "curve": prefix,
                    "par_yield": _num(coupon * 100, 6),
                    "macaulay": _num(ry["macaulay"], 6),
                    "modified": _num(ry["modified"], 6),
                    "convexity": _num(ry["convexity"], 6),
                    "dv01": _num(ry["dv01"], 8),
                    "dv01_bump": _num(ry["dv01_bump"], 8),
                    "exactness": "model",
                    "carry_roll": carry,
                    "carry_roll_unit": "bp of starting dirty price; unchanged curve; model",
                }
            )
    if cop is not None:
        block["tau_sensitivity_bp"] = _tau_sensitivity(cop, tau, tau_grid)
        base_fn = _zero_fn(cop, tau)
        coupons = {t: par_yield(t, base_fn) for t in (1, 5, 10)}
        for definition in scenario_definitions():
            shock = {float(k): float(v) for k, v in definition["shocks_bp"].items()}
            shocked_fn = _zero_fn(apply_shock(cop, shock), tau)
            definition = dict(definition)
            definition["curve"] = "cop"
            definition["price_change_pct"] = {
                str(t): _num(_price_change_pct(coupons[t], t, base_fn, shocked_fn), 6)
                for t in (1, 5, 10)
            }
            scenarios.append(definition)
    block["history"] = _history(panel, row)
    return block, par_bonds, scenarios


def _tau_sensitivity(cop: dict[float, float], tau: float, tau_grid) -> dict:
    """Max |NS(tau') - NS(tau)| in bp over the curve grid, for each tau' in the config grid."""
    base = _zero_fn(cop, tau)
    out = {}
    for other in tau_grid:
        alt = _zero_fn(cop, other)
        gap = max(abs(alt(t) - base(t)) for t in CURVE_GRID) * 1e4
        out[f"{other:g}"] = _num(gap, 4)
    return out


def _history(panel, row: int) -> dict:
    out = {}
    for label_, offset in CHANGE_OFFSETS.items():
        j = row - offset
        if j < 0:
            out[label_] = {"date": None, "cop": _pct_nodes(None), "uvr": _pct_nodes(None)}
            continue
        out[label_] = {
            "date": panel.dates[j],
            "cop": _pct_nodes(_nodes_at(panel, j, "cop")),
            "uvr": _pct_nodes(_nodes_at(panel, j, "uvr")),
        }
    return out


def _pca_block(panel, n: int) -> dict:
    names = ["tes_cop_1y", "tes_cop_5y", "tes_cop_10y"]
    base = {"window": "all", "n": 0, "labels": ["1a", "5a", "10a"], "explained": [], "loadings": []}
    if any(name not in panel.series for name in names):
        return base
    cols = [panel.series.index(name) for name in names]
    levels = panel.values[:n][:, cols]
    # Differences of consecutive rows only; any row with a missing node yields NaN and is dropped.
    changes = (levels[1:] - levels[:-1]) * 100.0
    result = pca(changes)
    base.update(
        n=result["n"],
        explained=[_num(v, 6) for v in result["explained"]],
        loadings=[[_num(v, 6) for v in comp] for comp in result["loadings"]],
        unit="daily change in bp",
        note="Tres nodos: tres componentes explican el 100% de la varianza por construccion.",
    )
    return base
