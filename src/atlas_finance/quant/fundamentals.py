from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, timedelta

import polars as pl

from atlas_finance.connectors.sec import FundamentalFact
from atlas_finance.financial_normalizer import FinancialRatio, normalize_financials
from atlas_finance.storage import Warehouse

FACTOR_RATIO_IDS = (
    "operating_margin",
    "net_margin",
    "revenue_growth",
    "return_on_assets",
)
FUNDAMENTAL_SCHEMA: dict[str, pl.DataType] = {
    "decision_date": pl.Date,
    "symbol": pl.String,
    "operating_margin": pl.Float64,
    "net_margin": pl.Float64,
    "revenue_growth": pl.Float64,
    "return_on_assets": pl.Float64,
    "fundamental_period_end": pl.Date,
    "fundamental_filed_date": pl.Date,
    "fundamental_available_date": pl.Date,
    "fundamental_source_hashes": pl.String,
}


def load_point_in_time_fundamentals(
    warehouse: Warehouse,
    *,
    symbols: Iterable[str],
    decision_dates: Iterable[date],
) -> pl.DataFrame:
    facts_by_symbol = {
        symbol.strip().upper(): warehouse.load_company_facts(symbol)
        for symbol in dict.fromkeys(symbols)
    }
    return build_point_in_time_fundamentals(
        facts_by_symbol,
        decision_dates=decision_dates,
    )


def build_point_in_time_fundamentals(
    facts_by_symbol: Mapping[str, Iterable[FundamentalFact]],
    *,
    decision_dates: Iterable[date],
) -> pl.DataFrame:
    """Reconstruct annual quality factors using only SEC filings known before each decision."""
    rows: list[dict[str, object]] = []
    dates = sorted(set(decision_dates))
    for raw_symbol, raw_facts in sorted(facts_by_symbol.items()):
        symbol = raw_symbol.strip().upper()
        facts = tuple(raw_facts)
        if not facts:
            continue
        cik = facts[0].cik
        for decision_date in dates:
            # A filing dated on the decision day is deliberately unavailable. This one-day
            # publication lag is conservative for daily-close research and avoids same-day bias.
            cutoff = decision_date - timedelta(days=1)
            package = normalize_financials(
                entity=symbol,
                ticker=symbol,
                cik=cik,
                facts=facts,
                as_of=cutoff,
            )
            selected = _latest_complete_annual_ratios(package.ratios)
            if selected is None:
                continue
            ratio_by_id = {ratio.ratio_id: ratio for ratio in selected}
            row_by_id = {row.row_id: row for row in package.rows}
            lineage = {
                row_by_id[row_id]
                for ratio in selected
                for row_id in ratio.input_row_ids.split(";")
                if row_id in row_by_id
            }
            if not lineage:
                continue
            filed_date = max(date.fromisoformat(row.filed_date) for row in lineage)
            available_date = filed_date + timedelta(days=1)
            if available_date > decision_date:
                continue
            rows.append(
                {
                    "decision_date": decision_date,
                    "symbol": symbol,
                    **{
                        ratio_id: float(ratio_by_id[ratio_id].value)
                        for ratio_id in FACTOR_RATIO_IDS
                    },
                    "fundamental_period_end": max(
                        date.fromisoformat(row.period_end) for row in lineage
                    ),
                    "fundamental_filed_date": filed_date,
                    "fundamental_available_date": available_date,
                    "fundamental_source_hashes": ";".join(
                        sorted({row.source_hash for row in lineage})
                    ),
                }
            )
    if not rows:
        return pl.DataFrame(schema=FUNDAMENTAL_SCHEMA)
    return pl.DataFrame(rows, schema=FUNDAMENTAL_SCHEMA).sort(["decision_date", "symbol"])


def enrich_features_with_fundamentals(
    features: pl.DataFrame,
    fundamentals: pl.DataFrame,
) -> pl.DataFrame:
    if fundamentals.is_empty():
        expressions = [
            pl.lit(None).cast(dtype).alias(name)
            for name, dtype in FUNDAMENTAL_SCHEMA.items()
            if name not in {"decision_date", "symbol"}
        ]
        return features.with_columns(expressions)
    lookup = fundamentals.rename({"decision_date": "date"})
    return features.join(lookup, on=["date", "symbol"], how="left")


def _latest_complete_annual_ratios(
    ratios: Iterable[FinancialRatio],
) -> tuple[FinancialRatio, ...] | None:
    by_period: dict[str, dict[str, FinancialRatio]] = {}
    for ratio in ratios:
        if ratio.period_type != "annual" or ratio.ratio_id not in FACTOR_RATIO_IDS:
            continue
        by_period.setdefault(ratio.period_label, {})[ratio.ratio_id] = ratio
    complete = [
        period
        for period in by_period.values()
        if all(ratio_id in period for ratio_id in FACTOR_RATIO_IDS)
    ]
    if not complete:
        return None
    latest = max(complete, key=lambda period: max(row.period_end for row in period.values()))
    return tuple(latest[ratio_id] for ratio_id in FACTOR_RATIO_IDS)
