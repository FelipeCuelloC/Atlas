from __future__ import annotations

import csv
import html
import json
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl

from atlas_finance import __version__
from atlas_finance.connectors.sec import SecClient, SecError
from atlas_finance.documents import (
    DocumentEvidencePackage,
    EvidenceFragment,
    build_document_evidence,
)
from atlas_finance.financial_normalizer import (
    FinancialNormalizationPackage,
    normalize_financials,
)
from atlas_finance.market import _summarize_prices
from atlas_finance.monitoring import (
    ResearchAlert,
    alerts_as_dicts,
    build_monitoring_snapshot,
    detect_research_alerts,
    evaluate_hypotheses,
)
from atlas_finance.storage import Warehouse
from atlas_finance.valuation import (
    DEFAULT_SCENARIOS,
    ValuationPackage,
    ValuationScenario,
    build_scenario_valuation,
)


class ResearchError(RuntimeError):
    """Raised when Atlas cannot build a source-complete research package."""


@dataclass(frozen=True)
class ResearchOutcome:
    run_id: str
    ticker: str
    artifact_dir: Path
    report_path: Path
    warehouse_path: Path
    summary: dict[str, object]


def build_research(
    runtime_root: Path,
    *,
    ticker: str,
    as_of: date,
    client: SecClient,
    refresh_documents: bool = False,
    offline: bool = False,
    valuation_scenarios: tuple[ValuationScenario, ...] = DEFAULT_SCENARIOS,
) -> ResearchOutcome:
    runtime_root = runtime_root.resolve()
    warehouse_path = runtime_root / "data" / "atlas.duckdb"
    if not warehouse_path.exists():
        raise ResearchError("Atlas has no local warehouse; run 'atlas company TICKER' first.")
    warehouse = Warehouse(warehouse_path)
    warehouse.initialize()
    normalized_ticker = ticker.strip().upper()
    profile = warehouse.load_company(normalized_ticker)
    if profile is None:
        raise ResearchError(
            f"No SEC dossier is stored for {normalized_ticker}; "
            f"run 'atlas company {normalized_ticker}' first."
        )
    facts = warehouse.load_company_facts(normalized_ticker)
    filings = warehouse.load_company_filings(normalized_ticker)
    if not facts:
        raise ResearchError(f"The stored dossier for {normalized_ticker} contains no facts.")

    started = datetime.now(UTC)
    run_id = f"research-{profile.ticker}-{started.strftime('%Y%m%dT%H%M%S%fZ')}"
    financials = normalize_financials(
        entity=profile.name,
        ticker=profile.ticker,
        cik=profile.cik,
        facts=facts,
        as_of=as_of,
    )
    if not financials.rows:
        raise ResearchError(
            f"No supported financial facts for {profile.ticker} were available "
            f"as of {as_of.isoformat()}."
        )
    try:
        documents = build_document_evidence(
            runtime_root,
            ticker=profile.ticker,
            cik=profile.cik,
            filings=filings,
            client=client,
            as_of=as_of,
            refresh=refresh_documents,
            offline=offline,
        )
    except SecError as exc:
        raise ResearchError(str(exc)) from exc
    market_prices = warehouse.load_market_prices(profile.ticker, as_of=as_of.isoformat())
    market_summary = _summarize_prices(market_prices) if not market_prices.is_empty() else None
    key_evidence = _select_key_evidence(documents.fragments)
    open_questions = _open_questions(financials, documents, market_prices)
    readiness = _research_readiness(financials, documents, market_prices)
    valuation = build_scenario_valuation(
        financials,
        ticker=profile.ticker,
        scenarios=valuation_scenarios,
    )
    monitoring_snapshot = build_monitoring_snapshot(financials, documents, valuation)
    previous_research = warehouse.latest_company_research_for_ticker(profile.ticker)
    previous_summary = None
    if previous_research and date.fromisoformat(str(previous_research["as_of"])) <= as_of:
        previous_summary = previous_research["summary"]
    alerts = detect_research_alerts(
        ticker=profile.ticker,
        as_of=as_of,
        previous_summary=previous_summary,
        current_snapshot=monitoring_snapshot,
    )
    thesis = _build_thesis(
        previous=warehouse.latest_thesis(profile.ticker, as_of=as_of.isoformat()),
        ticker=profile.ticker,
        company_name=profile.name,
        as_of=as_of,
        key_evidence=key_evidence,
        open_questions=open_questions,
        monitoring_snapshot=monitoring_snapshot,
    )

    summary: dict[str, object] = {
        "run_id": run_id,
        "ticker": profile.ticker,
        "cik": profile.cik,
        "company_name": profile.name,
        "as_of": as_of.isoformat(),
        "generated_at": started.isoformat(),
        "readiness": readiness,
        "financial_readiness": financials.readiness,
        "normalized_financial_rows": len(financials.rows),
        "ratio_rows": len(financials.ratios),
        "documents": len(documents.documents),
        "evidence_fragments": len(documents.fragments),
        "missing_document_families": list(documents.missing_families),
        "market_rows": market_prices.height,
        "market": market_summary,
        "valuation_status": valuation.status,
        "valuation_scenarios": len(valuation.scenarios),
        "alerts": len(alerts),
        "alert_severity": {
            "high": sum(alert.severity == "high" for alert in alerts),
            "medium": sum(alert.severity == "medium" for alert in alerts),
        },
        "monitoring_baseline": "compared" if previous_summary is not None else "established",
        "monitoring_snapshot": monitoring_snapshot,
        "hypothesis_outcomes": thesis["hypothesis_outcomes"],
        "open_questions": open_questions,
        "recommendation": None,
        "live_trading": False,
    }
    output_dir = runtime_root / "artifacts" / "research" / profile.ticker / run_id
    output_dir.mkdir(parents=True, exist_ok=False)
    _write_research_artifacts(
        output_dir,
        run_id=run_id,
        profile=profile,
        as_of=as_of,
        financials=financials,
        documents=documents,
        market_prices=market_prices,
        key_evidence=key_evidence,
        thesis=thesis,
        valuation=valuation,
        alerts=alerts,
        summary=summary,
    )
    report_path = _write_research_report(
        output_dir,
        profile=profile,
        financials=financials,
        key_evidence=key_evidence,
        valuation=valuation,
        alerts=alerts,
        summary=summary,
    )
    warehouse.write_document_evidence(documents)
    warehouse.write_financial_normalization(
        run_id=f"{run_id}-financials",
        generated_at=started.isoformat(),
        package=financials,
        summary={
            "parent_research_run": run_id,
            "ticker": profile.ticker,
            "as_of": as_of.isoformat(),
            "normalized_rows": len(financials.rows),
            "ratio_rows": len(financials.ratios),
            "readiness": financials.readiness,
        },
        artifact_dir=str(output_dir.relative_to(runtime_root)),
    )
    warehouse.record_company_research(
        run_id=run_id,
        ticker=profile.ticker,
        cik=profile.cik,
        as_of=as_of.isoformat(),
        generated_at=started.isoformat(),
        summary=summary,
        artifact_dir=str(output_dir.relative_to(runtime_root)),
    )
    warehouse.record_thesis_version(
        thesis=thesis,
        created_at=started.isoformat(),
        artifact_dir=str(output_dir.relative_to(runtime_root)),
        research_run_id=run_id,
    )
    warehouse.record_research_analysis(
        research_run_id=run_id,
        valuations=valuation.scenarios,
        alerts=alerts,
    )
    return ResearchOutcome(
        run_id=run_id,
        ticker=profile.ticker,
        artifact_dir=output_dir,
        report_path=report_path,
        warehouse_path=warehouse_path,
        summary=summary,
    )


def _write_research_artifacts(
    output_dir: Path,
    *,
    run_id: str,
    profile: object,
    as_of: date,
    financials: FinancialNormalizationPackage,
    documents: DocumentEvidencePackage,
    market_prices: pl.DataFrame,
    key_evidence: tuple[EvidenceFragment, ...],
    thesis: dict[str, object],
    valuation: ValuationPackage,
    alerts: tuple[ResearchAlert, ...],
    summary: dict[str, object],
) -> None:
    _write_csv(output_dir / "normalized_financials.csv", [asdict(row) for row in financials.rows])
    _write_csv(output_dir / "financial_ratios.csv", [asdict(row) for row in financials.ratios])
    _write_csv(output_dir / "qa_flags.csv", [asdict(flag) for flag in financials.flags])
    _write_csv(output_dir / "validation_checks.csv", [asdict(check) for check in financials.checks])
    _write_csv(output_dir / "documents.csv", [asdict(document) for document in documents.documents])
    _write_csv(output_dir / "evidence.csv", [asdict(fragment) for fragment in documents.fragments])
    _write_csv(output_dir / "source_index.csv", _source_index(financials, documents, market_prices))
    if not market_prices.is_empty():
        market_prices.write_csv(output_dir / "market_prices.csv")
    else:
        (output_dir / "market_prices.csv").write_text("", encoding="utf-8")
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8"
    )
    (output_dir / "thesis.json").write_text(
        json.dumps(thesis, indent=2, sort_keys=True), encoding="utf-8"
    )
    _write_csv(output_dir / "valuation_scenarios.csv", [asdict(row) for row in valuation.scenarios])
    (output_dir / "valuation.json").write_text(
        json.dumps(asdict(valuation), indent=2, sort_keys=True), encoding="utf-8"
    )
    (output_dir / "alerts.json").write_text(
        json.dumps(alerts_as_dicts(alerts), indent=2, sort_keys=True), encoding="utf-8"
    )
    market_hashes = (
        {str(value) for value in market_prices.get_column("source_hash").unique().to_list()}
        if not market_prices.is_empty()
        else set()
    )
    manifest = {
        "atlas_version": __version__,
        "run_id": run_id,
        "generated_at": summary["generated_at"],
        "ticker": profile.ticker,
        "cik": profile.cik,
        "as_of": as_of.isoformat(),
        "readiness": summary["readiness"],
        "source_hashes": sorted(
            {row.source_hash for row in financials.rows}
            | {document.source_hash for document in documents.documents}
            | market_hashes
        ),
        "artifacts": [
            "normalized_financials.csv",
            "financial_ratios.csv",
            "qa_flags.csv",
            "validation_checks.csv",
            "documents.csv",
            "evidence.csv",
            "source_index.csv",
            "market_prices.csv",
            "summary.json",
            "thesis.json",
            "valuation.json",
            "valuation_scenarios.csv",
            "alerts.json",
            "report.html",
        ],
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
    )


def _source_index(
    financials: FinancialNormalizationPackage,
    documents: DocumentEvidencePackage,
    market_prices: pl.DataFrame,
) -> list[dict[str, object]]:
    rows = [
        {
            "source_id": source.source_id,
            "source_type": "SEC company facts",
            "url": source.location,
            "source_hash": next(
                row.source_hash for row in financials.rows if row.source_id == source.source_id
            ),
            "observed_at": source.retrieved_at,
            "notes": source.period_covered,
        }
        for source in financials.sources
    ]
    rows.extend(
        {
            "source_id": document.document_id,
            "source_type": f"SEC {document.form}",
            "url": document.document_url,
            "source_hash": document.source_hash,
            "observed_at": document.observed_at,
            "notes": document.accession_number,
        }
        for document in documents.documents
    )
    if not market_prices.is_empty():
        for market in (
            market_prices.select(
                "provider", "source_url", "source_hash", "observed_at", "price_basis"
            )
            .unique()
            .iter_rows(named=True)
        ):
            rows.append(
                {
                    "source_id": f"MARKET-{str(market['source_hash'])[:12].upper()}",
                    "source_type": f"market prices · {market['provider']}",
                    "url": market["source_url"],
                    "source_hash": market["source_hash"],
                    "observed_at": str(market["observed_at"]),
                    "notes": market["price_basis"],
                }
            )
    return rows


def _build_thesis(
    *,
    previous: dict[str, object] | None,
    ticker: str,
    company_name: str,
    as_of: date,
    key_evidence: tuple[EvidenceFragment, ...],
    open_questions: list[str],
    monitoring_snapshot: dict[str, object],
) -> dict[str, object]:
    preserved = previous or {}
    hypotheses, outcomes = evaluate_hypotheses(
        preserved.get("hypotheses", []),
        snapshot=monitoring_snapshot,
        as_of=as_of,
    )
    return {
        "thesis_id": f"thesis-{ticker.lower()}",
        "version": int(preserved.get("version", 0)) + 1,
        "ticker": ticker,
        "company_name": company_name,
        "as_of": as_of.isoformat(),
        "status": "draft_needs_human_review",
        "thesis_statement": preserved.get("thesis_statement", ""),
        "evidence_for": preserved.get("evidence_for", []),
        "evidence_against": preserved.get("evidence_against", []),
        "falsifiers": preserved.get("falsifiers", []),
        "catalysts": preserved.get("catalysts", []),
        "risks": preserved.get("risks", []),
        "hypotheses": hypotheses,
        "hypothesis_outcomes": outcomes,
        "open_questions": open_questions,
        "candidate_fragment_ids": [fragment.fragment_id for fragment in key_evidence],
        "recommendation": None,
        "position": None,
    }


def _select_key_evidence(
    fragments: tuple[EvidenceFragment, ...], limit: int = 12
) -> tuple[EvidenceFragment, ...]:
    def score(fragment: EvidenceFragment) -> tuple[int, str, int]:
        section = fragment.section.lower()
        priority = 0
        if "risk" in section:
            priority = 5
        elif "management" in section or "item 7" in section or "item 2" in section:
            priority = 4
        elif "business" in section or "item 1" in section:
            priority = 3
        elif fragment.form == "8-K":
            priority = 2
        return -priority, fragment.filing_date, fragment.chunk_index

    return tuple(sorted(fragments, key=score)[:limit])


def _open_questions(
    financials: FinancialNormalizationPackage,
    documents: DocumentEvidencePackage,
    market_prices: pl.DataFrame,
) -> list[str]:
    questions = [
        flag.issue
        for flag in financials.flags
        if flag.area in {"model_readiness", "coverage", "source_conflict"}
    ][:8]
    if documents.missing_families:
        questions.append(
            "Missing filing families at as_of: " + ", ".join(documents.missing_families)
        )
    if not documents.documents:
        questions.append("No filing document text is available for evidence review.")
    if market_prices.is_empty():
        questions.append("No market-price history is stored for this ticker at as_of.")
    elif not _market_is_research_grade(market_prices):
        questions.append(
            "Market history needs at least ten years plus explicit adjusted-close, dividend and "
            "split fields before research-grade use."
        )
    return questions


def _research_readiness(
    financials: FinancialNormalizationPackage,
    documents: DocumentEvidencePackage,
    market_prices: pl.DataFrame,
) -> str:
    if financials.readiness == "not_ready":
        return "not_ready"
    if (
        documents.missing_families
        or not documents.documents
        or not _market_is_research_grade(market_prices)
    ):
        return "partial"
    return "research_grade"


def _market_is_research_grade(market_prices: pl.DataFrame) -> bool:
    if market_prices.is_empty():
        return False
    if market_prices.height < 2000:
        return False
    start = market_prices.get_column("date").min()
    end = market_prices.get_column("date").max()
    if start is None or end is None or (end - start).days < 3650:
        return False
    required = ("adjusted_close", "dividend_amount", "split_coefficient")
    fields_complete = all(
        column in market_prices.columns and market_prices.get_column(column).null_count() == 0
        for column in required
    )
    if not fields_complete:
        return False
    return bool(
        market_prices.get_column("adjusted_close").min() > 0
        and market_prices.get_column("dividend_amount").min() >= 0
        and market_prices.get_column("split_coefficient").min() > 0
    )


def _write_research_report(
    output_dir: Path,
    *,
    profile: object,
    financials: FinancialNormalizationPackage,
    key_evidence: tuple[EvidenceFragment, ...],
    valuation: ValuationPackage,
    alerts: tuple[ResearchAlert, ...],
    summary: dict[str, object],
) -> Path:
    latest_ratios: dict[str, object] = {}
    for ratio in sorted(financials.ratios, key=lambda item: item.period_end):
        if ratio.period_type == "annual":
            latest_ratios[ratio.ratio_id] = ratio
    ratio_cards = "".join(
        "<article><span>"
        + html.escape(ratio.ratio_name)
        + "</span><strong>"
        + html.escape(f"{ratio.value:,.2f} {ratio.units}")
        + "</strong><small>"
        + html.escape(ratio.period_label)
        + " · "
        + html.escape(ratio.formula)
        + "</small></article>"
        for ratio in latest_ratios.values()
    )
    evidence_cards = "".join(
        f'<article class="evidence"><span>{html.escape(fragment.form)} · '
        f"{html.escape(fragment.section)}</span><p>{html.escape(fragment.text[:520])}</p>"
        f'<small><a href="{html.escape(fragment.document_url)}">SEC source</a> · '
        f"<code>{html.escape(fragment.fragment_id[:16])}</code></small></article>"
        for fragment in key_evidence
    )
    questions = "".join(f"<li>{html.escape(item)}</li>" for item in summary["open_questions"])
    valuation_cards = "".join(
        "<article><span>"
        + html.escape(row.scenario_name)
        + " · exploratory</span><strong>"
        + html.escape(f"{row.present_value_per_share:,.2f} per share")
        + "</strong><small>"
        + html.escape(
            f"EPS growth {row.eps_growth_pct:g}% · exit P/E {row.exit_pe:g}x · "
            f"discount {row.discount_rate_pct:g}% · {row.horizon_years}y"
        )
        + "</small></article>"
        for row in valuation.scenarios
    )
    alert_cards = "".join(
        "<article class=\"evidence\"><span>"
        + html.escape(f"{alert.severity} · {alert.alert_type}")
        + "</span><strong>"
        + html.escape(alert.title)
        + "</strong><p>"
        + html.escape(alert.explanation)
        + "</p><small>"
        + html.escape(alert.source_ids)
        + "</small></article>"
        for alert in alerts
    )
    market = summary["market"]
    market_text = (
        f"{market['rows']} rows · {market['start_date']} to {market['end_date']} · "
        f"latest raw close {market['latest_close']:,.2f}"
        if market
        else "No stored market history at this as-of date."
    )
    document = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Atlas research · {html.escape(profile.ticker)}</title><style>
:root{{color-scheme:dark;font-family:Inter,ui-sans-serif,system-ui,sans-serif}}body{{margin:0;background:#07111f;color:#e6edf7}}
main{{max-width:1180px;margin:auto;padding:48px 24px 80px}}h1{{font-size:clamp(36px,6vw,66px);margin:.1em 0}}
.eyebrow{{color:#58d6b2;letter-spacing:.16em;font-size:12px;font-weight:700}}.muted,small{{color:#9fb0c8;line-height:1.55}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px}}article,section{{background:#0d1b2d;border:1px solid #1f3853;border-radius:16px}}
article{{padding:18px}}article span{{display:block;color:#8fa4be;font-size:13px}}article strong{{display:block;font-size:24px;margin:8px 0}}
section{{padding:24px;margin-top:18px}}.evidence p{{line-height:1.55}}a{{color:#70cfff}}code{{color:#b8e5d9}}.warning{{color:#ffcf70}}
</style></head><body><main><div class="eyebrow">ATLAS · SOURCE-TRACEABLE RESEARCH</div>
<h1>{html.escape(profile.name)}</h1><p class="muted">{html.escape(profile.ticker)} · as of {html.escape(summary["as_of"])} · readiness: {html.escape(summary["readiness"])}</p>
<section><h2>Market context</h2><p>{html.escape(market_text)}</p></section>
<section><h2>Latest annual calculated metrics</h2><div class="grid">{ratio_cards or "<p>No compatible ratios.</p>"}</div></section>
<section><h2>Scenario valuation</h2><p class="muted">Deterministic sensitivity analysis, not a target price. Assumptions are explicit and editable.</p><div class="grid">{valuation_cards or html.escape(valuation.reason or "Scenario valuation unavailable.")}</div></section>
<section><h2>Explainable alerts</h2><div class="grid">{alert_cards or "<p>No material changes versus the prior research snapshot.</p>"}</div></section>
<section><h2>Citable filing evidence</h2><div class="grid">{evidence_cards or "<p>No document evidence.</p>"}</div></section>
<section><h2>Open questions</h2><ul>{questions or "<li>No generated questions.</li>"}</ul></section>
<section><h2>Thesis status</h2><p>Blank draft created in <code>thesis.json</code>. It requires human review and explicit evidence before use.</p></section>
<p class="warning">No rating, target price, trade or recommendation was generated. Atlas is research software, not investment advice.</p>
</main></body></html>"""
    report_path = output_dir / "report.html"
    report_path.write_text(document, encoding="utf-8")
    return report_path


def _write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
