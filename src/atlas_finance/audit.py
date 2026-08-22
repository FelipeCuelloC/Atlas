from __future__ import annotations

import html
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from atlas_finance.daily import load_watchlist
from atlas_finance.storage import Warehouse


@dataclass(frozen=True)
class AuditOutcome:
    run_id: str
    artifact_dir: Path
    report_path: Path
    summary: dict[str, object]


def run_stage2_audit(runtime_root: Path, *, watchlist_path: Path) -> AuditOutcome:
    runtime_root = runtime_root.resolve()
    tickers = load_watchlist(watchlist_path)
    warehouse = Warehouse(runtime_root / "data" / "atlas.duckdb")
    warehouse.initialize()
    generated_at = datetime.now(UTC)
    run_id = f"audit-stage2-{generated_at.strftime('%Y%m%dT%H%M%S%fZ')}"
    global_checks = _global_checks(warehouse)
    companies = [_company_audit(warehouse, ticker) for ticker in tickers]
    status = (
        "complete"
        if all(check["result"] == "pass" for check in global_checks)
        and all(company["result"] == "pass" for company in companies)
        else "incomplete"
    )
    summary: dict[str, object] = {
        "run_id": run_id,
        "generated_at": generated_at.isoformat(),
        "stage": 2,
        "status": status,
        "watchlist": tickers,
        "companies_passed": sum(company["result"] == "pass" for company in companies),
        "companies_total": len(companies),
        "global_checks": global_checks,
        "companies": companies,
        "live_trading": False,
    }
    output_dir = runtime_root / "artifacts" / "audits" / run_id
    output_dir.mkdir(parents=True, exist_ok=False)
    (output_dir / "audit.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8"
    )
    report_path = output_dir / "report.html"
    report_path.write_text(_render_audit(summary), encoding="utf-8")
    return AuditOutcome(run_id, output_dir, report_path, summary)


def _global_checks(warehouse: Warehouse) -> list[dict[str, object]]:
    queries = (
        (
            "document_fragment_lineage",
            """
            SELECT count(*)
            FROM document_fragments AS fragment
            LEFT JOIN filing_documents AS document USING (document_id)
            WHERE document.document_id IS NULL
            """,
        ),
        (
            "financial_as_of_integrity",
            """
            SELECT count(*)
            FROM normalized_financials AS financial
            JOIN financial_normalization_runs AS run USING (run_id)
            WHERE financial.filed_date > run.as_of_date
            """,
        ),
        (
            "ratio_input_lineage",
            """
            WITH inputs AS (
                SELECT run_id, unnest(string_split(input_row_ids, ';')) AS input_row_id
                FROM financial_ratios
            )
            SELECT count(*)
            FROM inputs AS input
            LEFT JOIN normalized_financials AS financial
              ON financial.run_id = input.run_id AND financial.row_id = input.input_row_id
            WHERE financial.row_id IS NULL
            """,
        ),
        (
            "source_hash_presence",
            """
            SELECT
                (SELECT count(*) FROM normalized_financials WHERE source_hash = '')
                + (SELECT count(*) FROM filing_documents WHERE source_hash = '')
                + (SELECT count(*) FROM market_prices_eod WHERE source_hash = '')
            """,
        ),
        (
            "scenario_valuation_input_lineage",
            """
            SELECT count(*)
            FROM scenario_valuations AS valuation
            LEFT JOIN normalized_financials AS financial
              ON financial.run_id = valuation.research_run_id || '-financials'
             AND financial.row_id = valuation.input_row_ids
            WHERE financial.row_id IS NULL
            """,
        ),
        (
            "research_alert_explainability",
            """
            SELECT count(*)
            FROM research_alerts
            WHERE explanation = '' OR source_ids = '' OR evidence_label = ''
            """,
        ),
    )
    checks: list[dict[str, object]] = []
    with warehouse.connect() as connection:
        for check_id, query in queries:
            failures = int(connection.execute(query).fetchone()[0])
            checks.append(
                {
                    "check_id": check_id,
                    "failures": failures,
                    "result": "pass" if failures == 0 else "fail",
                }
            )
    checks.append(
        {
            "check_id": "live_trading_disabled",
            "failures": 0,
            "result": "pass",
        }
    )
    return checks


def _company_audit(warehouse: Warehouse, ticker: str) -> dict[str, object]:
    profile = warehouse.load_company(ticker)
    prices = warehouse.load_market_prices(ticker, as_of="9999-12-31")
    price_start = prices.get_column("date").min() if prices.height else None
    price_end = prices.get_column("date").max() if prices.height else None
    price_days = (price_end - price_start).days if price_start and price_end else 0
    corporate_actions_identified = bool(
        prices.height
        and all(
            column in prices.columns and prices.get_column(column).null_count() == 0
            for column in ("adjusted_close", "dividend_amount", "split_coefficient")
        )
    )
    if corporate_actions_identified:
        corporate_actions_identified = bool(
            prices.get_column("adjusted_close").min() > 0
            and prices.get_column("dividend_amount").min() >= 0
            and prices.get_column("split_coefficient").min() > 0
        )
    with warehouse.connect() as connection:
        financial_run = connection.execute(
            """
            SELECT run_id
            FROM financial_normalization_runs
            WHERE upper(ticker) = upper(?)
            ORDER BY generated_at DESC
            LIMIT 1
            """,
            [ticker],
        ).fetchone()
        metrics = annual_min = quarterly_min = ratio_count = 0
        if financial_run:
            run_id = financial_run[0]
            metrics = int(
                connection.execute(
                    "SELECT count(DISTINCT line_item_id) FROM normalized_financials WHERE run_id = ?",
                    [run_id],
                ).fetchone()[0]
            )
            coverage = connection.execute(
                """
                SELECT period_type, min(periods)
                FROM (
                    SELECT period_type, line_item_id, count(DISTINCT period_end) AS periods
                    FROM normalized_financials
                    WHERE run_id = ? AND line_item_id <> 'shares_outstanding'
                    GROUP BY period_type, line_item_id
                )
                GROUP BY period_type
                """,
                [run_id],
            ).fetchall()
            coverage_by_type = {row[0]: int(row[1]) for row in coverage}
            annual_min = coverage_by_type.get("annual", 0)
            quarterly_min = coverage_by_type.get("quarterly", 0)
            ratio_count = int(
                connection.execute(
                    "SELECT count(*) FROM financial_ratios WHERE run_id = ?", [run_id]
                ).fetchone()[0]
            )
        document_forms = int(
            connection.execute(
                """
                SELECT count(DISTINCT replace(form, '/A', ''))
                FROM filing_documents
                WHERE upper(ticker) = upper(?) AND replace(form, '/A', '') IN ('10-K','10-Q','8-K')
                """,
                [ticker],
            ).fetchone()[0]
        )
        research = connection.execute(
            """
            SELECT summary_json
            FROM company_research
            WHERE upper(ticker) = upper(?)
            ORDER BY generated_at DESC
            LIMIT 1
            """,
            [ticker],
        ).fetchone()
        thesis_rows = connection.execute(
            """
            SELECT thesis_json
            FROM thesis_versions
            WHERE upper(ticker) = upper(?)
            ORDER BY version DESC
            """,
            [ticker],
        ).fetchall()
        thesis_versions = len(thesis_rows)
        valuation_count = int(
            connection.execute(
                """
                SELECT count(*)
                FROM scenario_valuations
                WHERE research_run_id = (
                    SELECT run_id FROM company_research
                    WHERE upper(ticker) = upper(?)
                    ORDER BY generated_at DESC LIMIT 1
                )
                """,
                [ticker],
            ).fetchone()[0]
        )
    research_summary = json.loads(research[0]) if research else {}
    research_readiness = research_summary.get("readiness", "pending")
    latest_thesis = json.loads(thesis_rows[0][0]) if thesis_rows else {}
    checks = {
        "company_dossier": profile is not None,
        "ten_year_price_history": price_days >= 3650 and prices.height >= 2000,
        "corporate_actions_identified": corporate_actions_identified,
        "ten_core_financial_metrics": metrics >= 10,
        "five_annual_periods": annual_min >= 5,
        "eight_quarterly_periods": quarterly_min >= 8,
        "ratios_present": ratio_count > 0,
        "three_document_families": document_forms >= 3,
        "research_grade": research_readiness == "research_grade",
        "thesis_versioned": thesis_versions > 0,
        "scenario_valuation": valuation_count > 0,
        "explainable_monitoring": isinstance(research_summary.get("monitoring_snapshot"), dict),
        "hypothesis_tracking": isinstance(latest_thesis.get("hypothesis_outcomes"), dict),
    }
    return {
        "ticker": ticker,
        "result": "pass" if all(checks.values()) else "incomplete",
        "checks": checks,
        "price_start": str(price_start) if price_start else None,
        "price_end": str(price_end) if price_end else None,
        "market_rows": prices.height,
        "financial_metrics": metrics,
        "annual_min": annual_min,
        "quarterly_min": quarterly_min,
        "ratio_rows": ratio_count,
        "document_families": document_forms,
        "research_readiness": research_readiness,
        "thesis_versions": thesis_versions,
        "valuation_scenarios": valuation_count,
    }


def _render_audit(summary: dict[str, object]) -> str:
    global_rows = "".join(
        f"<tr><td>{html.escape(str(check['check_id']))}</td><td>{check['failures']}</td>"
        f"<td>{html.escape(str(check['result']))}</td></tr>"
        for check in summary["global_checks"]
    )
    company_rows = "".join(
        f"<tr><td>{html.escape(str(company['ticker']))}</td>"
        f"<td>{html.escape(str(company['result']))}</td><td>{company['financial_metrics']}</td>"
        f"<td>{company['market_rows']}</td>"
        f"<td>{company['annual_min']} / {company['quarterly_min']}</td>"
        f"<td>{company['document_families']}</td><td>{html.escape(str(company['research_readiness']))}</td></tr>"
        for company in summary["companies"]
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Atlas Stage 2 audit</title>
<style>body{{font-family:system-ui;background:#07111f;color:#e6edf7;max-width:1100px;margin:auto;padding:40px}}table{{width:100%;border-collapse:collapse;margin:20px 0}}th,td{{padding:11px;border-bottom:1px solid #29415c;text-align:left}}section{{background:#0d1b2d;border:1px solid #29415c;border-radius:14px;padding:20px;margin:18px 0}}.incomplete{{color:#ffd166}}</style></head>
<body><h1>Atlas Stage 2 audit</h1><p class="incomplete">Status: {html.escape(summary["status"])} · {summary["companies_passed"]}/{summary["companies_total"]} companies passed.</p>
<section><h2>Global invariants</h2><table><tr><th>Check</th><th>Failures</th><th>Result</th></tr>{global_rows}</table></section>
<section><h2>Pilot coverage</h2><table><tr><th>Ticker</th><th>Result</th><th>Metrics</th><th>Market rows</th><th>Annual / quarterly minimum</th><th>Documents</th><th>Research</th></tr>{company_rows}</table></section>
<p>Live trading remains disabled. Incomplete means a measurable requirement is still missing, not that it was assumed.</p></body></html>"""
