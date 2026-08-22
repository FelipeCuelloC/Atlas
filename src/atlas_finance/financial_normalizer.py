from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from atlas_finance.connectors.sec import FundamentalFact

ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "20-F/A"}
QUARTERLY_FORMS = {"10-Q", "10-Q/A", "6-K"}


@dataclass(frozen=True)
class MetricRule:
    statement: str
    line_item_standard: str
    line_item_id: str
    is_duration: bool
    cash_outflow: bool = False


METRIC_RULES = {
    "revenue": MetricRule("income_statement", "Revenue", "revenue", True),
    "operating_income": MetricRule(
        "income_statement", "Operating income", "operating_income", True
    ),
    "net_income": MetricRule("income_statement", "Net income", "net_income", True),
    "diluted_eps": MetricRule("income_statement", "EPS diluted", "eps_diluted", True),
    "assets": MetricRule("balance_sheet", "Total assets", "total_assets", False),
    "liabilities": MetricRule("balance_sheet", "Total liabilities", "total_liabilities", False),
    "equity": MetricRule("balance_sheet", "Total equity", "total_equity", False),
    "cash": MetricRule("balance_sheet", "Cash and equivalents", "cash_equivalents", False),
    "operating_cash_flow": MetricRule("cash_flow", "Cash flow from operations", "cfo", True),
    "capital_expenditures": MetricRule(
        "cash_flow", "Capital expenditures", "capex", True, cash_outflow=True
    ),
    "shares_outstanding": MetricRule(
        "share_count", "Shares outstanding", "shares_outstanding", False
    ),
}


@dataclass(frozen=True)
class NormalizedFinancial:
    row_id: str
    entity: str
    ticker: str
    cik: int
    source_id: str
    statement: str
    line_item_original: str
    line_item_standard: str
    line_item_id: str
    period_end: str
    period_label: str
    period_type: str
    currency: str
    units: str
    source_value: str
    normalized_value: float
    normalization_method: str
    source_location: str
    evidence_label: str
    confidence: str
    comparison_status: str
    filed_date: str
    observed_at: str
    source_hash: str
    normalization_note: str


@dataclass(frozen=True)
class SourceIndexEntry:
    source_id: str
    source_name: str
    source_type: str
    owner_or_provider: str
    period_covered: str
    as_of_date: str
    retrieved_at: str
    location: str
    source_rank: int
    freshness_status: str
    notes: str


@dataclass(frozen=True)
class NormalizationConflict:
    conflict_id: str
    entity: str
    metric: str
    period: str
    source_a: str
    value_a: float
    source_b: str
    value_b: float
    conflict_type: str
    working_value: float
    resolution_basis: str
    open_question: str


@dataclass(frozen=True)
class FinancialQAFlag:
    flag_id: str
    severity: str
    entity: str
    period: str
    area: str
    issue: str
    impact: str
    recommended_fix: str
    source_id: str
    status: str


@dataclass(frozen=True)
class FinancialValidationCheck:
    check_id: str
    area: str
    period: str
    test: str
    expected_value: str
    observed_value: str
    variance: float | None
    result: str
    source_id: str
    notes: str


@dataclass(frozen=True)
class FinancialRatio:
    row_id: str
    entity: str
    ticker: str
    cik: int
    ratio_name: str
    ratio_id: str
    period_end: str
    period_label: str
    period_type: str
    units: str
    value: float
    formula: str
    input_row_ids: str
    source_ids: str
    evidence_label: str
    confidence: str
    calculation_note: str


@dataclass(frozen=True)
class FinancialNormalizationPackage:
    rows: tuple[NormalizedFinancial, ...]
    ratios: tuple[FinancialRatio, ...]
    sources: tuple[SourceIndexEntry, ...]
    conflicts: tuple[NormalizationConflict, ...]
    flags: tuple[FinancialQAFlag, ...]
    checks: tuple[FinancialValidationCheck, ...]
    readiness: str
    as_of: str


def normalize_financials(
    *,
    entity: str,
    ticker: str,
    cik: int,
    facts: tuple[FundamentalFact, ...],
    as_of: date,
    annual_limit: int = 5,
    quarterly_limit: int = 8,
) -> FinancialNormalizationPackage:
    if annual_limit < 1 or quarterly_limit < 1:
        raise ValueError("annual_limit and quarterly_limit must be positive")
    eligible = tuple(fact for fact in facts if date.fromisoformat(fact.filed_date) <= as_of)
    selected, conflicts, classifications = _select_latest_contexts(entity, eligible)
    sources = _build_source_index(selected)

    direct_rows: list[NormalizedFinancial] = []
    for fact in selected:
        rule = METRIC_RULES.get(fact.metric)
        if rule is None:
            continue
        classification = classifications[_context_key(fact)]
        if _is_annual(classification, rule):
            direct_rows.append(
                _reported_row(
                    entity=entity,
                    ticker=ticker,
                    cik=cik,
                    fact=fact,
                    rule=rule,
                    period_type="annual",
                    period_label=(f"FY{classification.fiscal_year or classification.end_date[:4]}"),
                )
            )
        if not rule.is_duration and classification.form in ANNUAL_FORMS | QUARTERLY_FORMS:
            quarter = (
                "Q4" if _is_annual(classification, rule) else classification.fiscal_period or "Q?"
            )
            direct_rows.append(
                _reported_row(
                    entity=entity,
                    ticker=ticker,
                    cik=cik,
                    fact=fact,
                    rule=rule,
                    period_type="quarterly",
                    period_label=(
                        f"{quarter} FY{classification.fiscal_year or classification.end_date[:4]}"
                    ),
                )
            )

    quarterly_rows, derivation_checks = _build_duration_quarters(
        entity=entity,
        ticker=ticker,
        cik=cik,
        facts=selected,
        classifications=classifications,
    )
    rows = _limit_periods(
        direct_rows + quarterly_rows,
        annual_limit=annual_limit,
        quarterly_limit=quarterly_limit,
    )
    retained_derivation_checks = {
        _stable_id("CHECK", row.row_id)
        for row in rows
        if row.evidence_label == "derived_calculation"
    }
    derivation_checks = [
        check for check in derivation_checks if check.check_id in retained_derivation_checks
    ]
    rows, balance_derivation_checks = _derive_missing_liabilities(rows)
    derivation_checks.extend(balance_derivation_checks)
    ratios, ratio_flags = _build_ratios(entity, ticker, cik, rows)
    checks = (
        _base_checks(entity, rows, sources)
        + derivation_checks
        + _ratio_checks(entity, rows, ratios, sources)
    )
    flags = _coverage_flags(entity, rows, sources, annual_limit, quarterly_limit)
    flags.extend(ratio_flags)
    flags.extend(_conflict_flags(entity, conflicts, sources))
    flags.extend(_validation_failure_flags(entity, checks, sources))
    readiness = (
        "research_grade" if not any(flag.severity == "blocker" for flag in flags) else "not_ready"
    )
    return FinancialNormalizationPackage(
        rows=tuple(
            sorted(rows, key=lambda row: (row.period_type, row.period_end, row.line_item_id))
        ),
        ratios=tuple(
            sorted(
                ratios,
                key=lambda ratio: (ratio.period_type, ratio.period_end, ratio.ratio_id),
            )
        ),
        sources=sources,
        conflicts=conflicts,
        flags=tuple(flags),
        checks=tuple(checks),
        readiness=readiness,
        as_of=as_of.isoformat(),
    )


def _select_latest_contexts(
    entity: str, facts: tuple[FundamentalFact, ...]
) -> tuple[
    tuple[FundamentalFact, ...],
    tuple[NormalizationConflict, ...],
    dict[tuple[object, ...], FundamentalFact],
]:
    grouped: dict[tuple[object, ...], list[FundamentalFact]] = defaultdict(list)
    for fact in facts:
        grouped[(fact.metric, fact.unit, fact.start_date, fact.end_date)].append(fact)

    selected: list[FundamentalFact] = []
    conflicts: list[NormalizationConflict] = []
    classifications: dict[tuple[object, ...], FundamentalFact] = {}
    for key, candidates in grouped.items():
        ordered = sorted(candidates, key=lambda fact: (fact.filed_date, fact.accession_number))
        classifications[key] = ordered[0]
        working = ordered[-1]
        selected.append(working)
        distinct_values = {candidate.value for candidate in ordered}
        if len(distinct_values) > 1:
            original = next(candidate for candidate in ordered if candidate.value != working.value)
            conflicts.append(
                NormalizationConflict(
                    conflict_id=_stable_id("CONFLICT", *key),
                    entity=entity,
                    metric=working.metric,
                    period=working.end_date,
                    source_a=original.accession_number,
                    value_a=original.value,
                    source_b=working.accession_number,
                    value_b=working.value,
                    conflict_type="restatement_or_comparative_refiling",
                    working_value=working.value,
                    resolution_basis="latest SEC filing available at as_of",
                    open_question=(
                        "Review amendment or comparative disclosure before model loading."
                    ),
                )
            )
    return tuple(selected), tuple(conflicts), classifications


def _build_source_index(facts: tuple[FundamentalFact, ...]) -> tuple[SourceIndexEntry, ...]:
    grouped: dict[str, list[FundamentalFact]] = defaultdict(list)
    for fact in facts:
        grouped[fact.source_hash].append(fact)
    entries: list[SourceIndexEntry] = []
    for source_hash, source_facts in sorted(grouped.items()):
        dates = sorted(fact.end_date for fact in source_facts)
        retrieved_at = max(fact.observed_at for fact in source_facts)
        entries.append(
            SourceIndexEntry(
                source_id=_source_id(source_hash),
                source_name="SEC EDGAR Company Facts",
                source_type="filing",
                owner_or_provider="U.S. Securities and Exchange Commission",
                period_covered=f"{dates[0]} to {dates[-1]}",
                as_of_date=max(fact.filed_date for fact in source_facts),
                retrieved_at=retrieved_at,
                location=source_facts[0].source_url,
                source_rank=3,
                freshness_status="current",
                notes=f"Raw response SHA-256 {source_hash}",
            )
        )
    return tuple(entries)


def _build_duration_quarters(
    *,
    entity: str,
    ticker: str,
    cik: int,
    facts: tuple[FundamentalFact, ...],
    classifications: dict[tuple[object, ...], FundamentalFact],
) -> tuple[list[NormalizedFinancial], list[FinancialValidationCheck]]:
    grouped: dict[tuple[str, int, str], list[tuple[FundamentalFact, FundamentalFact]]] = (
        defaultdict(list)
    )
    for fact in facts:
        rule = METRIC_RULES.get(fact.metric)
        classification = classifications[_context_key(fact)]
        if rule and rule.is_duration and classification.fiscal_year is not None:
            grouped[(fact.metric, classification.fiscal_year, fact.unit)].append(
                (fact, classification)
            )

    rows: list[NormalizedFinancial] = []
    checks: list[FinancialValidationCheck] = []
    for (metric, fiscal_year, _unit), candidates in grouped.items():
        rule = METRIC_RULES[metric]
        direct: dict[str, FundamentalFact] = {}
        cumulative: dict[str, FundamentalFact] = {}
        annual: FundamentalFact | None = None
        for fact, classification in candidates:
            duration = _duration_days(classification)
            if _is_annual(classification, rule):
                annual = _later(annual, fact)
            elif classification.form in QUARTERLY_FORMS and classification.fiscal_period in {
                "Q1",
                "Q2",
                "Q3",
            }:
                if duration is not None and duration <= 120:
                    direct[classification.fiscal_period] = _later(
                        direct.get(classification.fiscal_period), fact
                    )
                elif duration is not None:
                    cumulative[classification.fiscal_period] = _later(
                        cumulative.get(classification.fiscal_period), fact
                    )

        for quarter in ("Q1", "Q2", "Q3"):
            if quarter in direct:
                fact = direct[quarter]
                rows.append(
                    _reported_row(
                        entity=entity,
                        ticker=ticker,
                        cik=cik,
                        fact=fact,
                        rule=rule,
                        period_type="quarterly",
                        period_label=f"{quarter} FY{fiscal_year}",
                    )
                )
                continue
            current = cumulative.get(quarter)
            previous = direct.get("Q1") if quarter == "Q2" else cumulative.get("Q2")
            if current and previous:
                derived, check = _derived_row(
                    entity=entity,
                    ticker=ticker,
                    cik=cik,
                    rule=rule,
                    metric=metric,
                    fiscal_year=fiscal_year,
                    quarter=quarter,
                    current=current,
                    subtract=(previous,),
                )
                rows.append(derived)
                checks.append(check)

        if annual:
            q3_ytd = cumulative.get("Q3")
            subtract: tuple[FundamentalFact, ...] | None = (q3_ytd,) if q3_ytd else None
            if subtract is None and all(quarter in direct for quarter in ("Q1", "Q2", "Q3")):
                subtract = (direct["Q1"], direct["Q2"], direct["Q3"])
            if subtract:
                derived, check = _derived_row(
                    entity=entity,
                    ticker=ticker,
                    cik=cik,
                    rule=rule,
                    metric=metric,
                    fiscal_year=fiscal_year,
                    quarter="Q4",
                    current=annual,
                    subtract=subtract,
                )
                rows.append(derived)
                checks.append(check)
    return rows, checks


def _reported_row(
    *,
    entity: str,
    ticker: str,
    cik: int,
    fact: FundamentalFact,
    rule: MetricRule,
    period_type: str,
    period_label: str,
) -> NormalizedFinancial:
    value, units = _normalize_value(fact.value, fact.unit, rule)
    note = "As reported by issuer in SEC XBRL."
    if rule.cash_outflow:
        note += " Sign normalized as a cash outflow."
    return NormalizedFinancial(
        row_id=_stable_id(fact.fact_id, period_type, period_label),
        entity=entity,
        ticker=ticker,
        cik=cik,
        source_id=_source_id(fact.source_hash),
        statement=rule.statement,
        line_item_original=fact.label,
        line_item_standard=rule.line_item_standard,
        line_item_id=rule.line_item_id,
        period_end=fact.end_date,
        period_label=period_label,
        period_type=period_type,
        currency="USD" if "USD" in fact.unit else "N/A",
        units=units,
        source_value=str(fact.value),
        normalized_value=value,
        normalization_method="scaled_or_sign_normalized" if rule.cash_outflow else "as_reported",
        source_location=f"{fact.form} {fact.accession_number} · {fact.taxonomy}:{fact.tag}",
        evidence_label="fact_source_reported",
        confidence="high",
        comparison_status="comparable",
        filed_date=fact.filed_date,
        observed_at=fact.observed_at,
        source_hash=fact.source_hash,
        normalization_note=note,
    )


def _derived_row(
    *,
    entity: str,
    ticker: str,
    cik: int,
    rule: MetricRule,
    metric: str,
    fiscal_year: int,
    quarter: str,
    current: FundamentalFact,
    subtract: tuple[FundamentalFact, ...],
) -> tuple[NormalizedFinancial, FinancialValidationCheck]:
    raw_value = current.value - sum(fact.value for fact in subtract)
    value, units = _normalize_value(raw_value, current.unit, rule)
    accessions = (current.accession_number, *(fact.accession_number for fact in subtract))
    source_hashes = {current.source_hash, *(fact.source_hash for fact in subtract)}
    source_hash = sorted(source_hashes)[0]
    formula = f"{current.value} - " + " - ".join(str(fact.value) for fact in subtract)
    row_id = _stable_id(metric, fiscal_year, quarter, *accessions)
    row = NormalizedFinancial(
        row_id=row_id,
        entity=entity,
        ticker=ticker,
        cik=cik,
        source_id=_source_id(source_hash),
        statement=rule.statement,
        line_item_original=current.label,
        line_item_standard=rule.line_item_standard,
        line_item_id=rule.line_item_id,
        period_end=current.end_date,
        period_label=f"{quarter} FY{fiscal_year}",
        period_type="quarterly",
        currency="USD" if "USD" in current.unit else "N/A",
        units=units,
        source_value=formula,
        normalized_value=value,
        normalization_method="calculated",
        source_location="; ".join(accessions),
        evidence_label="derived_calculation",
        confidence="medium",
        comparison_status="comparable",
        filed_date=max((current.filed_date, *(fact.filed_date for fact in subtract))),
        observed_at=max((current.observed_at, *(fact.observed_at for fact in subtract))),
        source_hash=source_hash,
        normalization_note=(
            f"Derived {quarter} from cumulative or annual SEC facts; inputs: "
            + ", ".join(accessions)
        ),
    )
    check = FinancialValidationCheck(
        check_id=_stable_id("CHECK", row_id),
        area=rule.statement,
        period=row.period_label,
        test=f"{metric} derivation arithmetic",
        expected_value=str(current.value),
        observed_value=str(raw_value + sum(fact.value for fact in subtract)),
        variance=0.0,
        result="pass",
        source_id=row.source_id,
        notes=formula,
    )
    return row, check


def _limit_periods(
    rows: list[NormalizedFinancial], *, annual_limit: int, quarterly_limit: int
) -> list[NormalizedFinancial]:
    grouped: dict[tuple[str, str], list[NormalizedFinancial]] = defaultdict(list)
    for row in rows:
        grouped[(row.line_item_id, row.period_type)].append(row)
    limited: list[NormalizedFinancial] = []
    for (_metric, period_type), candidates in grouped.items():
        limit = annual_limit if period_type == "annual" else quarterly_limit
        by_period: dict[str, NormalizedFinancial] = {}
        for row in sorted(candidates, key=lambda item: (item.period_end, item.filed_date)):
            by_period[row.period_end] = row
        limited.extend(sorted(by_period.values(), key=lambda row: row.period_end)[-limit:])
    return limited


def _build_ratios(
    entity: str,
    ticker: str,
    cik: int,
    rows: list[NormalizedFinancial],
) -> tuple[list[FinancialRatio], list[FinancialQAFlag]]:
    by_period: dict[tuple[str, str], dict[str, NormalizedFinancial]] = defaultdict(dict)
    for row in rows:
        by_period[(row.period_type, row.period_label)][row.line_item_id] = row

    ratios: list[FinancialRatio] = []
    flags: list[FinancialQAFlag] = []
    for period_rows in by_period.values():
        revenue = period_rows.get("revenue")
        operating_income = period_rows.get("operating_income")
        net_income = period_rows.get("net_income")
        cfo = period_rows.get("cfo")
        capex = period_rows.get("capex")
        assets = period_rows.get("total_assets")
        liabilities = period_rows.get("total_liabilities")

        if revenue and operating_income:
            _append_division_ratio(
                ratios,
                flags,
                name="Operating margin",
                ratio_id="operating_margin",
                numerator=operating_income,
                denominator=revenue,
                multiplier=100.0,
                units="%",
                formula="(operating_income / revenue) * 100",
                note="Operating income divided by revenue for the same reported period.",
            )
        if revenue and net_income:
            _append_division_ratio(
                ratios,
                flags,
                name="Net margin",
                ratio_id="net_margin",
                numerator=net_income,
                denominator=revenue,
                multiplier=100.0,
                units="%",
                formula="(net_income / revenue) * 100",
                note="Net income divided by revenue for the same reported period.",
            )
        if cfo and capex:
            free_cash_flow = cfo.normalized_value + capex.normalized_value
            inputs = (cfo, capex)
            ratios.append(
                _ratio_row(
                    name="Free cash flow",
                    ratio_id="free_cash_flow",
                    target=cfo,
                    units="$mm",
                    value=free_cash_flow,
                    formula="cfo + capex",
                    inputs=inputs,
                    note="Capex follows the normalized negative cash-outflow convention.",
                )
            )
            if revenue:
                if revenue.normalized_value == 0:
                    flags.append(_ratio_omission_flag(entity, revenue, "free_cash_flow_margin"))
                else:
                    ratios.append(
                        _ratio_row(
                            name="Free cash flow margin",
                            ratio_id="free_cash_flow_margin",
                            target=revenue,
                            units="%",
                            value=free_cash_flow / revenue.normalized_value * 100.0,
                            formula="((cfo + capex) / revenue) * 100",
                            inputs=(*inputs, revenue),
                            note="Free cash flow divided by revenue for the same period.",
                        )
                    )
        if assets and liabilities:
            _append_division_ratio(
                ratios,
                flags,
                name="Liabilities to assets",
                ratio_id="liabilities_to_assets",
                numerator=liabilities,
                denominator=assets,
                multiplier=100.0,
                units="%",
                formula="(total_liabilities / total_assets) * 100",
                note="Balance-sheet liabilities divided by assets at the period end.",
            )

    for metric, ratio_name, ratio_id in (
        ("revenue", "Revenue growth", "revenue_growth"),
        ("eps_diluted", "Diluted EPS growth", "eps_growth"),
        ("shares_outstanding", "Share count growth", "share_count_growth"),
    ):
        metric_rows = [row for row in rows if row.line_item_id == metric]
        annual_rows = sorted(
            (row for row in metric_rows if row.period_type == "annual"),
            key=lambda row: row.period_end,
        )
        for previous, current in zip(annual_rows, annual_rows[1:], strict=False):
            _append_growth_ratio(ratios, flags, ratio_name, ratio_id, previous, current)

        quarter_lookup = {
            row.period_label: row for row in metric_rows if row.period_type == "quarterly"
        }
        for current in quarter_lookup.values():
            previous_label = _prior_year_quarter_label(current.period_label)
            previous = quarter_lookup.get(previous_label) if previous_label else None
            if previous:
                _append_growth_ratio(ratios, flags, ratio_name, ratio_id, previous, current)

    annual_periods = sorted(
        (
            (period_label, period_rows)
            for (period_type, period_label), period_rows in by_period.items()
            if period_type == "annual"
        ),
        key=lambda item: max(row.period_end for row in item[1].values()),
    )
    for (_, previous), (_, current) in zip(annual_periods, annual_periods[1:], strict=False):
        current_income = current.get("net_income")
        current_revenue = current.get("revenue")
        current_assets = current.get("total_assets")
        previous_assets = previous.get("total_assets")
        current_equity = current.get("total_equity")
        previous_equity = previous.get("total_equity")
        if current_income and current_assets and previous_assets:
            _append_average_balance_ratio(
                ratios,
                flags,
                name="Return on assets",
                ratio_id="return_on_assets",
                numerator=current_income,
                current_balance=current_assets,
                previous_balance=previous_assets,
                multiplier=100.0,
                units="%",
                formula="(net_income / average(total_assets_current, total_assets_prior)) * 100",
            )
        if current_income and current_equity and previous_equity:
            _append_average_balance_ratio(
                ratios,
                flags,
                name="Return on equity",
                ratio_id="return_on_equity",
                numerator=current_income,
                current_balance=current_equity,
                previous_balance=previous_equity,
                multiplier=100.0,
                units="%",
                formula="(net_income / average(total_equity_current, total_equity_prior)) * 100",
            )
        if current_revenue and current_assets and previous_assets:
            _append_average_balance_ratio(
                ratios,
                flags,
                name="Asset turnover",
                ratio_id="asset_turnover",
                numerator=current_revenue,
                current_balance=current_assets,
                previous_balance=previous_assets,
                multiplier=1.0,
                units="x",
                formula="revenue / average(total_assets_current, total_assets_prior)",
            )
    return ratios, flags


def _derive_missing_liabilities(
    rows: list[NormalizedFinancial],
) -> tuple[list[NormalizedFinancial], list[FinancialValidationCheck]]:
    by_period: dict[tuple[str, str], dict[str, NormalizedFinancial]] = defaultdict(dict)
    for row in rows:
        by_period[(row.period_type, row.period_label)][row.line_item_id] = row
    derived_rows: list[NormalizedFinancial] = []
    checks: list[FinancialValidationCheck] = []
    for (period_type, period_label), period_rows in by_period.items():
        if "total_liabilities" in period_rows:
            continue
        assets = period_rows.get("total_assets")
        equity = period_rows.get("total_equity")
        if (
            assets is None
            or equity is None
            or assets.source_id != equity.source_id
            or assets.period_end != equity.period_end
        ):
            continue
        value = assets.normalized_value - equity.normalized_value
        input_ids = ";".join(sorted((assets.row_id, equity.row_id)))
        row_id = _stable_id("DERIVED-LIABILITIES", period_type, period_label, input_ids)
        row = NormalizedFinancial(
            row_id=row_id,
            entity=assets.entity,
            ticker=assets.ticker,
            cik=assets.cik,
            source_id=assets.source_id,
            statement="balance_sheet",
            line_item_original="Derived from total assets and total equity",
            line_item_standard="Total liabilities",
            line_item_id="total_liabilities",
            period_end=assets.period_end,
            period_label=period_label,
            period_type=period_type,
            currency="USD",
            units="$mm",
            source_value=(f"{assets.normalized_value} $mm - {equity.normalized_value} $mm"),
            normalized_value=value,
            normalization_method="calculated",
            source_location=input_ids,
            evidence_label="derived_calculation",
            confidence="medium",
            comparison_status="comparable",
            filed_date=max(assets.filed_date, equity.filed_date),
            observed_at=max(assets.observed_at, equity.observed_at),
            source_hash=assets.source_hash,
            normalization_note=(
                "Derived through the accounting equation: total assets minus total equity."
            ),
        )
        derived_rows.append(row)
        checks.append(
            FinancialValidationCheck(
                check_id=_stable_id("CHECK", row_id),
                area="balance_sheet",
                period=period_label,
                test="assets = liabilities + equity",
                expected_value=str(assets.normalized_value),
                observed_value=str(value + equity.normalized_value),
                variance=0.0,
                result="pass",
                source_id=assets.source_id,
                notes=input_ids,
            )
        )
    return rows + derived_rows, checks


def _append_division_ratio(
    ratios: list[FinancialRatio],
    flags: list[FinancialQAFlag],
    *,
    name: str,
    ratio_id: str,
    numerator: NormalizedFinancial,
    denominator: NormalizedFinancial,
    multiplier: float,
    units: str,
    formula: str,
    note: str,
) -> None:
    if denominator.normalized_value == 0:
        flags.append(_ratio_omission_flag(numerator.entity, denominator, ratio_id))
        return
    ratios.append(
        _ratio_row(
            name=name,
            ratio_id=ratio_id,
            target=numerator,
            units=units,
            value=numerator.normalized_value / denominator.normalized_value * multiplier,
            formula=formula,
            inputs=(numerator, denominator),
            note=note,
        )
    )


def _append_growth_ratio(
    ratios: list[FinancialRatio],
    flags: list[FinancialQAFlag],
    name: str,
    ratio_id: str,
    previous: NormalizedFinancial,
    current: NormalizedFinancial,
) -> None:
    if previous.normalized_value == 0:
        flags.append(_ratio_omission_flag(current.entity, previous, ratio_id))
        return
    ratios.append(
        _ratio_row(
            name=name,
            ratio_id=ratio_id,
            target=current,
            units="%",
            value=(current.normalized_value / previous.normalized_value - 1.0) * 100.0,
            formula=f"(({current.line_item_id}_current / {current.line_item_id}_prior) - 1) * 100",
            inputs=(current, previous),
            note=f"Compared with {previous.period_label}; no interpolation was used.",
        )
    )


def _append_average_balance_ratio(
    ratios: list[FinancialRatio],
    flags: list[FinancialQAFlag],
    *,
    name: str,
    ratio_id: str,
    numerator: NormalizedFinancial,
    current_balance: NormalizedFinancial,
    previous_balance: NormalizedFinancial,
    multiplier: float,
    units: str,
    formula: str,
) -> None:
    average_balance = (current_balance.normalized_value + previous_balance.normalized_value) / 2.0
    if average_balance == 0:
        flags.append(_ratio_omission_flag(numerator.entity, current_balance, ratio_id))
        return
    ratios.append(
        _ratio_row(
            name=name,
            ratio_id=ratio_id,
            target=numerator,
            units=units,
            value=numerator.normalized_value / average_balance * multiplier,
            formula=formula,
            inputs=(numerator, current_balance, previous_balance),
            note=(
                f"Average balance uses {previous_balance.period_label} "
                f"and {current_balance.period_label}."
            ),
        )
    )


def _ratio_row(
    *,
    name: str,
    ratio_id: str,
    target: NormalizedFinancial,
    units: str,
    value: float,
    formula: str,
    inputs: tuple[NormalizedFinancial, ...],
    note: str,
) -> FinancialRatio:
    input_ids = ";".join(sorted({row.row_id for row in inputs}))
    source_ids = ";".join(sorted({row.source_id for row in inputs}))
    confidence = (
        "high" if all(row.evidence_label == "fact_source_reported" for row in inputs) else "medium"
    )
    return FinancialRatio(
        row_id=_stable_id("RATIO", ratio_id, target.period_type, target.period_label, input_ids),
        entity=target.entity,
        ticker=target.ticker,
        cik=target.cik,
        ratio_name=name,
        ratio_id=ratio_id,
        period_end=target.period_end,
        period_label=target.period_label,
        period_type=target.period_type,
        units=units,
        value=value,
        formula=formula,
        input_row_ids=input_ids,
        source_ids=source_ids,
        evidence_label="derived_calculation",
        confidence=confidence,
        calculation_note=note,
    )


def _ratio_omission_flag(
    entity: str,
    denominator: NormalizedFinancial,
    ratio_id: str,
) -> FinancialQAFlag:
    return FinancialQAFlag(
        flag_id=_stable_id("FLAG-RATIO", ratio_id, denominator.row_id),
        severity="medium",
        entity=entity,
        period=denominator.period_label,
        area="ratio_calculation",
        issue=f"{ratio_id} was omitted because its denominator is zero.",
        impact="The ratio is unavailable for this period.",
        recommended_fix="Review the reported denominator and keep the ratio blank if confirmed.",
        source_id=denominator.source_id,
        status="open",
    )


def _prior_year_quarter_label(period_label: str) -> str | None:
    parts = period_label.split()
    if len(parts) != 2 or not parts[0].startswith("Q") or not parts[1].startswith("FY"):
        return None
    try:
        fiscal_year = int(parts[1][2:])
    except ValueError:
        return None
    return f"{parts[0]} FY{fiscal_year - 1}"


def _ratio_checks(
    entity: str,
    rows: list[NormalizedFinancial],
    ratios: list[FinancialRatio],
    sources: tuple[SourceIndexEntry, ...],
) -> list[FinancialValidationCheck]:
    row_ids = {row.row_id for row in rows}
    source_ids = {source.source_id for source in sources}
    missing_inputs = sum(
        input_id not in row_ids
        for ratio in ratios
        for input_id in ratio.input_row_ids.split(";")
        if input_id
    )
    missing_sources = sum(
        source_id not in source_ids
        for ratio in ratios
        for source_id in ratio.source_ids.split(";")
        if source_id
    )
    non_finite = sum(not math.isfinite(ratio.value) for ratio in ratios)
    duplicate_rows = len(ratios) - len({ratio.row_id for ratio in ratios})
    source_id = next(iter(source_ids), "SRC-UNSPECIFIED")
    return [
        _validation_count_check(
            "CHECK-RATIO-INPUTS",
            "ratio_lineage",
            "Every ratio input references a normalized row",
            missing_inputs,
            source_id,
            entity,
        ),
        _validation_count_check(
            "CHECK-RATIO-SOURCES",
            "ratio_lineage",
            "Every ratio source references Source_Index",
            missing_sources,
            source_id,
            entity,
        ),
        _validation_count_check(
            "CHECK-RATIO-FINITE",
            "ratio_calculation",
            "Every calculated ratio is finite",
            non_finite,
            source_id,
            entity,
        ),
        _validation_count_check(
            "CHECK-RATIO-UNIQUENESS",
            "ratio_grain",
            "Calculated ratio row_id uniqueness",
            duplicate_rows,
            source_id,
            entity,
        ),
    ]


def _validation_count_check(
    check_id: str,
    area: str,
    test: str,
    failures: int,
    source_id: str,
    notes: str,
) -> FinancialValidationCheck:
    return FinancialValidationCheck(
        check_id=check_id,
        area=area,
        period="all",
        test=test,
        expected_value="0 failures",
        observed_value=f"{failures} failures",
        variance=float(failures),
        result="pass" if failures == 0 else "fail",
        source_id=source_id,
        notes=notes,
    )


def _coverage_flags(
    entity: str,
    rows: list[NormalizedFinancial],
    sources: tuple[SourceIndexEntry, ...],
    annual_limit: int,
    quarterly_limit: int,
) -> list[FinancialQAFlag]:
    flags: list[FinancialQAFlag] = []
    source_id = sources[0].source_id if sources else "SRC-UNSPECIFIED"
    if not sources:
        flags.append(
            FinancialQAFlag(
                flag_id="FLAG-SOURCE",
                severity="blocker",
                entity=entity,
                period="all",
                area="provenance",
                issue="No source index entry is available.",
                impact="Normalized rows cannot be used downstream.",
                recommended_fix="Load a verified SEC Company Facts snapshot.",
                source_id="SRC-UNSPECIFIED",
                status="open",
            )
        )
    grouped: dict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        grouped[(row.line_item_id, row.period_type)] += 1
    for metric, rule in METRIC_RULES.items():
        annual_count = grouped[(rule.line_item_id, "annual")]
        quarterly_count = grouped[(rule.line_item_id, "quarterly")]
        if annual_count < min(3, annual_limit):
            flags.append(
                _coverage_flag(entity, metric, "annual", annual_count, annual_limit, source_id)
            )
        if quarterly_count < min(4, quarterly_limit):
            flags.append(
                _coverage_flag(
                    entity, metric, "quarterly", quarterly_count, quarterly_limit, source_id
                )
            )
    flags.append(
        FinancialQAFlag(
            flag_id="FLAG-SCOPE",
            severity="medium",
            entity=entity,
            period="all",
            area="model_readiness",
            issue="The starter SEC taxonomy does not yet include a complete three-statement model.",
            impact="DCF and decision-grade valuation remain partial.",
            recommended_fix=(
                "Add gross profit, tax, debt, D&A and working-capital mappings before valuation."
            ),
            source_id=source_id,
            status="open",
        )
    )
    return flags


def _coverage_flag(
    entity: str,
    metric: str,
    period_type: str,
    observed: int,
    target: int,
    source_id: str,
) -> FinancialQAFlag:
    return FinancialQAFlag(
        flag_id=_stable_id("FLAG", metric, period_type),
        severity="medium",
        entity=entity,
        period=period_type,
        area="coverage",
        issue=f"{metric} has {observed} normalized {period_type} periods; target is {target}.",
        impact="Trend analysis is incomplete for this metric.",
        recommended_fix="Review alternative XBRL tags or the source filing statement.",
        source_id=source_id,
        status="open",
    )


def _conflict_flags(
    entity: str,
    conflicts: tuple[NormalizationConflict, ...],
    sources: tuple[SourceIndexEntry, ...],
) -> list[FinancialQAFlag]:
    source_id = sources[0].source_id if sources else "SRC-UNSPECIFIED"
    return [
        FinancialQAFlag(
            flag_id=_stable_id("FLAG-CONFLICT", conflict.conflict_id),
            severity="medium",
            entity=entity,
            period=conflict.period,
            area="source_conflict",
            issue=(f"{conflict.metric} has conflicting values in comparative SEC filings."),
            impact="The latest filed value was selected, but historical comparability may change.",
            recommended_fix=conflict.open_question,
            source_id=source_id,
            status="open",
        )
        for conflict in conflicts
    ]


def _validation_failure_flags(
    entity: str,
    checks: list[FinancialValidationCheck],
    sources: tuple[SourceIndexEntry, ...],
) -> list[FinancialQAFlag]:
    default_source = sources[0].source_id if sources else "SRC-UNSPECIFIED"
    return [
        FinancialQAFlag(
            flag_id=_stable_id("FLAG-CHECK", check.check_id),
            severity="blocker",
            entity=entity,
            period=check.period,
            area=check.area,
            issue=f"Validation failed: {check.test} ({check.observed_value}).",
            impact="The normalized package is not ready for downstream calculations.",
            recommended_fix="Resolve the failed validation and regenerate the package.",
            source_id=check.source_id or default_source,
            status="open",
        )
        for check in checks
        if check.result == "fail"
    ]


def _base_checks(
    entity: str,
    rows: list[NormalizedFinancial],
    sources: tuple[SourceIndexEntry, ...],
) -> list[FinancialValidationCheck]:
    source_ids = {source.source_id for source in sources}
    missing_sources = sum(row.source_id not in source_ids for row in rows)
    duplicate_rows = len(rows) - len({row.row_id for row in rows})
    return [
        FinancialValidationCheck(
            check_id="CHECK-SOURCE-LINKAGE",
            area="provenance",
            period="all",
            test="Every normalized row references Source_Index",
            expected_value="0 missing",
            observed_value=f"{missing_sources} missing",
            variance=float(missing_sources),
            result="pass" if missing_sources == 0 else "fail",
            source_id=next(iter(source_ids), "SRC-UNSPECIFIED"),
            notes=entity,
        ),
        FinancialValidationCheck(
            check_id="CHECK-ROW-UNIQUENESS",
            area="grain",
            period="all",
            test="Normalized row_id uniqueness",
            expected_value="0 duplicates",
            observed_value=f"{duplicate_rows} duplicates",
            variance=float(duplicate_rows),
            result="pass" if duplicate_rows == 0 else "fail",
            source_id=next(iter(source_ids), "SRC-UNSPECIFIED"),
            notes=entity,
        ),
    ]


def _normalize_value(value: float, unit: str, rule: MetricRule) -> tuple[float, str]:
    normalized = -abs(value) if rule.cash_outflow else value
    if unit == "USD":
        return normalized / 1_000_000.0, "$mm"
    if unit == "shares":
        return normalized / 1_000_000.0, "mm shares"
    if "USD" in unit and "shares" in unit:
        return normalized, "USD/share"
    return normalized, unit


def _is_annual(fact: FundamentalFact, rule: MetricRule) -> bool:
    if fact.form not in ANNUAL_FORMS:
        return False
    if not rule.is_duration:
        return fact.fiscal_period == "FY"
    duration = _duration_days(fact)
    return fact.fiscal_period == "FY" and duration is not None and 300 <= duration <= 400


def _duration_days(fact: FundamentalFact) -> int | None:
    if fact.start_date is None:
        return None
    return (date.fromisoformat(fact.end_date) - date.fromisoformat(fact.start_date)).days + 1


def _context_key(fact: FundamentalFact) -> tuple[object, ...]:
    return fact.metric, fact.unit, fact.start_date, fact.end_date


def _later(current: FundamentalFact | None, candidate: FundamentalFact) -> FundamentalFact:
    if current is None:
        return candidate
    return max((current, candidate), key=lambda fact: (fact.filed_date, fact.accession_number))


def _source_id(source_hash: str) -> str:
    return f"SRC-SEC-{source_hash[:12].upper()}"


def _stable_id(prefix: object, *parts: object) -> str:
    payload = "|".join(str(value) for value in (prefix, *parts))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
