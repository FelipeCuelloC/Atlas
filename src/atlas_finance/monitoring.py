from __future__ import annotations

import hashlib
import math
from dataclasses import asdict, dataclass
from datetime import date

from atlas_finance.documents import DocumentEvidencePackage
from atlas_finance.financial_normalizer import FinancialNormalizationPackage
from atlas_finance.valuation import ValuationPackage


@dataclass(frozen=True)
class ResearchAlert:
    alert_id: str
    ticker: str
    as_of: str
    alert_type: str
    severity: str
    title: str
    explanation: str
    current_value: float | None
    previous_value: float | None
    delta: float | None
    units: str | None
    current_period: str | None
    previous_period: str | None
    source_ids: str
    evidence_label: str
    status: str


def build_monitoring_snapshot(
    financials: FinancialNormalizationPackage,
    documents: DocumentEvidencePackage,
    valuation: ValuationPackage,
) -> dict[str, object]:
    latest: dict[tuple[str, str], object] = {}
    for ratio in sorted(financials.ratios, key=lambda item: (item.period_end, item.period_label)):
        latest[(ratio.ratio_id, ratio.period_type)] = ratio
    metrics = {
        f"{ratio_id}:{period_type}": {
            "metric_id": ratio.ratio_id,
            "period_type": ratio.period_type,
            "period": ratio.period_label,
            "period_end": ratio.period_end,
            "value": ratio.value,
            "units": ratio.units,
            "source_ids": ratio.source_ids,
            "input_row_ids": ratio.input_row_ids,
        }
        for (ratio_id, period_type), ratio in sorted(latest.items())
    }
    filings = [
        {
            "document_id": document.document_id,
            "accession_number": document.accession_number,
            "form": document.form,
            "filing_date": document.filing_date,
            "source_hash": document.source_hash,
            "document_url": document.document_url,
        }
        for document in sorted(
            documents.documents,
            key=lambda item: (item.filing_date, item.form, item.accession_number),
        )
    ]
    return {
        "schema_version": "1.0",
        "as_of": financials.as_of,
        "filings": filings,
        "metrics": metrics,
        "valuation_status": valuation.status,
        "valuation_model": valuation.model_id,
    }


def detect_research_alerts(
    *,
    ticker: str,
    as_of: date,
    previous_summary: dict[str, object] | None,
    current_snapshot: dict[str, object],
) -> tuple[ResearchAlert, ...]:
    previous_snapshot = (
        previous_summary.get("monitoring_snapshot") if isinstance(previous_summary, dict) else None
    )
    if not isinstance(previous_snapshot, dict):
        return ()
    alerts: list[ResearchAlert] = []
    previous_filings = {
        str(item.get("accession_number")): item
        for item in previous_snapshot.get("filings", [])
        if isinstance(item, dict) and item.get("accession_number")
    }
    for filing in current_snapshot.get("filings", []):
        if not isinstance(filing, dict):
            continue
        accession = str(filing.get("accession_number", ""))
        if not accession or accession in previous_filings:
            continue
        form = str(filing.get("form", "filing"))
        filing_date = str(filing.get("filing_date", ""))
        source_hash = str(filing.get("source_hash", ""))
        alerts.append(
            ResearchAlert(
                alert_id=_stable_id(ticker, "new_filing", accession),
                ticker=ticker,
                as_of=as_of.isoformat(),
                alert_type="new_sec_filing",
                severity="medium",
                title=f"New {form} filing detected",
                explanation=(
                    f"Accession {accession} filed on {filing_date} was not present in the prior "
                    "research snapshot. Review its cited document fragments before changing "
                    "a thesis."
                ),
                current_value=None,
                previous_value=None,
                delta=None,
                units=None,
                current_period=filing_date,
                previous_period=None,
                source_ids=source_hash,
                evidence_label="reported_exact",
                status="open_needs_human_review",
            )
        )
    current_metrics = current_snapshot.get("metrics", {})
    previous_metrics = previous_snapshot.get("metrics", {})
    if isinstance(current_metrics, dict) and isinstance(previous_metrics, dict):
        for key, current in current_metrics.items():
            previous = previous_metrics.get(key)
            if not isinstance(current, dict) or not isinstance(previous, dict):
                continue
            alert = _metric_alert(ticker, as_of, str(key), previous, current)
            if alert is not None:
                alerts.append(alert)
    return tuple(
        sorted(alerts, key=lambda alert: (alert.severity, alert.alert_type, alert.alert_id))
    )


def evaluate_hypotheses(
    hypotheses: object,
    *,
    snapshot: dict[str, object],
    as_of: date,
) -> tuple[list[dict[str, object]], dict[str, int]]:
    raw_hypotheses = hypotheses if isinstance(hypotheses, list) else []
    metrics = snapshot.get("metrics", {})
    metrics = metrics if isinstance(metrics, dict) else {}
    evaluated: list[dict[str, object]] = []
    for index, raw in enumerate(raw_hypotheses):
        if not isinstance(raw, dict):
            evaluated.append(
                {
                    "hypothesis_id": f"invalid-{index + 1}",
                    "statement": str(raw),
                    "status": "needs_definition",
                    "evaluation": "Hypothesis must be a structured object.",
                    "last_evaluated_as_of": as_of.isoformat(),
                    "evidence_ids": [],
                }
            )
            continue
        item = dict(raw)
        item.setdefault("hypothesis_id", _stable_id(item.get("statement", ""))[:16])
        item.setdefault("created_as_of", as_of.isoformat())
        if item.get("status") in {"met", "not_met"}:
            evaluated.append(item)
            continue
        metric_id = str(item.get("metric_id", ""))
        operator = str(item.get("operator", ""))
        try:
            threshold = float(item["threshold"])
        except (KeyError, TypeError, ValueError):
            evaluated.append(_undefined_hypothesis(item, as_of, "A numeric threshold is required."))
            continue
        metric = _find_metric(metrics, metric_id)
        if metric is None or operator not in {">", ">=", "<", "<="}:
            reason = (
                f"Metric {metric_id!r} is unavailable."
                if metric is None
                else f"Operator {operator!r} is unsupported."
            )
            evaluated.append(_undefined_hypothesis(item, as_of, reason))
            continue
        value = float(metric["value"])
        condition_met = _compare(value, operator, threshold)
        deadline = _parse_deadline(item.get("deadline"))
        if condition_met:
            status = "met"
        elif deadline is not None and as_of >= deadline:
            status = "not_met"
        else:
            status = "open"
        item.update(
            {
                "threshold": threshold,
                "status": status,
                "last_evaluated_as_of": as_of.isoformat(),
                "observed_value": value,
                "observed_units": metric.get("units"),
                "observed_period": metric.get("period"),
                "evidence_ids": _split_ids(metric.get("source_ids")),
                "evaluation": (
                    f"Observed {metric_id} {value:g} {metric.get('units', '')}; "
                    f"condition is {operator} {threshold:g}."
                ),
            }
        )
        evaluated.append(item)
    counts = {status: 0 for status in ("open", "met", "not_met", "needs_definition")}
    for item in evaluated:
        status = str(item.get("status", "needs_definition"))
        counts[status if status in counts else "needs_definition"] += 1
    return evaluated, counts


def _metric_alert(
    ticker: str,
    as_of: date,
    metric_key: str,
    previous: dict[str, object],
    current: dict[str, object],
) -> ResearchAlert | None:
    try:
        old = float(previous["value"])
        new = float(current["value"])
    except (KeyError, TypeError, ValueError):
        return None
    if not math.isfinite(old) or not math.isfinite(new) or old == new:
        return None
    units = str(current.get("units", ""))
    metric_id = str(current.get("metric_id", metric_key))
    if units == "%":
        delta = new - old
        threshold = 2.0 if "margin" in metric_id else 5.0
        material = abs(delta) >= threshold
        comparison = f"{delta:+.2f} percentage points; materiality threshold {threshold:.2f} pp"
    else:
        if old == 0:
            return None
        delta = (new - old) / abs(old) * 100.0
        threshold = 20.0 if metric_id == "free_cash_flow" else 15.0
        material = abs(delta) >= threshold
        comparison = f"{delta:+.2f}%; materiality threshold {threshold:.2f}%"
    if not material:
        return None
    severity = "high" if abs(delta) >= threshold * 2 else "medium"
    current_period = str(current.get("period", ""))
    previous_period = str(previous.get("period", ""))
    source_ids = sorted(
        set(_split_ids(previous.get("source_ids"))) | set(_split_ids(current.get("source_ids")))
    )
    return ResearchAlert(
        alert_id=_stable_id(
            ticker,
            "metric_deviation",
            metric_key,
            previous_period,
            current_period,
            old,
            new,
        ),
        ticker=ticker,
        as_of=as_of.isoformat(),
        alert_type="material_metric_deviation",
        severity=severity,
        title=f"Material change in {metric_id}",
        explanation=(
            f"{metric_id} changed from {old:g} {units} ({previous_period}) to "
            f"{new:g} {units} ({current_period}), a change of {comparison}."
        ),
        current_value=new,
        previous_value=old,
        delta=delta,
        units=units,
        current_period=current_period,
        previous_period=previous_period,
        source_ids=";".join(source_ids),
        evidence_label="derived_comparison",
        status="open_needs_human_review",
    )


def _find_metric(metrics: dict[str, object], metric_id: str) -> dict[str, object] | None:
    for period_type in ("annual", "quarterly"):
        candidate = metrics.get(f"{metric_id}:{period_type}")
        if isinstance(candidate, dict):
            return candidate
    return None


def _undefined_hypothesis(
    item: dict[str, object], as_of: date, reason: str
) -> dict[str, object]:
    item.update(
        {
            "status": "needs_definition",
            "last_evaluated_as_of": as_of.isoformat(),
            "evaluation": reason,
            "evidence_ids": [],
        }
    )
    return item


def _parse_deadline(value: object) -> date | None:
    if value in {None, ""}:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _compare(value: float, operator: str, threshold: float) -> bool:
    return {
        ">": value > threshold,
        ">=": value >= threshold,
        "<": value < threshold,
        "<=": value <= threshold,
    }[operator]


def _split_ids(value: object) -> list[str]:
    return [item for item in str(value or "").split(";") if item]


def alerts_as_dicts(alerts: tuple[ResearchAlert, ...]) -> list[dict[str, object]]:
    return [asdict(alert) for alert in alerts]


def _stable_id(*parts: object) -> str:
    payload = "|".join(str(value) for value in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
