from __future__ import annotations

import html
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from atlas_finance.daily import load_watchlist
from atlas_finance.storage import Warehouse


@dataclass(frozen=True)
class TerminalOutcome:
    path: Path
    summary_path: Path
    summary: dict[str, object]


def build_terminal(
    runtime_root: Path,
    *,
    watchlist_path: Path,
) -> TerminalOutcome:
    runtime_root = runtime_root.resolve()
    tickers = load_watchlist(watchlist_path)
    warehouse = Warehouse(runtime_root / "data" / "atlas.duckdb")
    warehouse.initialize()
    latest_research: dict[str, dict[str, object]] = {}
    for item in warehouse.latest_company_research(limit=100):
        latest_research.setdefault(str(item["ticker"]), item)
    companies: list[dict[str, object]] = []
    for ticker in tickers:
        profile = warehouse.load_company(ticker)
        prices = warehouse.load_market_prices(ticker, as_of="9999-12-31")
        research = latest_research.get(ticker)
        thesis = warehouse.latest_thesis(ticker)
        alerts = warehouse.latest_research_alerts(ticker)
        outcomes = thesis.get("hypothesis_outcomes", {}) if thesis else {}
        companies.append(
            {
                "ticker": ticker,
                "company_name": profile.name if profile else "Dossier pending",
                "company_ready": profile is not None,
                "market_rows": prices.height,
                "market_start": str(prices.get_column("date").min()) if prices.height else None,
                "market_end": str(prices.get_column("date").max()) if prices.height else None,
                "research_readiness": (
                    research["summary"].get("readiness", "unknown") if research else "pending"
                ),
                "research_as_of": research["as_of"] if research else None,
                "research_report": (
                    _relative_report_link(runtime_root, str(research["artifact_dir"]))
                    if research
                    else None
                ),
                "thesis_version": thesis.get("version") if thesis else None,
                "thesis_status": thesis.get("status") if thesis else "pending",
                "open_questions": len(thesis.get("open_questions", [])) if thesis else 0,
                "valuation_status": (
                    research["summary"].get("valuation_status", "pending")
                    if research
                    else "pending"
                ),
                "alerts": len(alerts),
                "high_alerts": sum(alert["severity"] == "high" for alert in alerts),
                "hypotheses_met": int(outcomes.get("met", 0)),
                "hypotheses_total": sum(int(value) for value in outcomes.values()),
            }
        )
    generated_at = datetime.now(UTC).isoformat()
    summary: dict[str, object] = {
        "generated_at": generated_at,
        "watchlist": tickers,
        "companies": companies,
        "dossiers_ready": sum(bool(item["company_ready"]) for item in companies),
        "research_ready": sum(item["research_readiness"] == "research_grade" for item in companies),
        "research_partial": sum(item["research_readiness"] == "partial" for item in companies),
        "open_alerts": sum(int(item["alerts"]) for item in companies),
        "live_trading": False,
    }
    output_dir = runtime_root / "terminal"
    output_dir.mkdir(parents=True, exist_ok=True)
    summary_path = output_dir / "terminal.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    terminal_path = output_dir / "index.html"
    terminal_path.write_text(_render_terminal(summary), encoding="utf-8")
    return TerminalOutcome(terminal_path, summary_path, summary)


def _relative_report_link(runtime_root: Path, artifact_dir: str) -> str:
    report = runtime_root / artifact_dir / "report.html"
    return "../" + report.relative_to(runtime_root).as_posix()


def _render_terminal(summary: dict[str, object]) -> str:
    rows = "".join(_company_row(company) for company in summary["companies"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Atlas Analyst Terminal</title><style>
:root{{color-scheme:dark;font-family:Inter,ui-sans-serif,system-ui,sans-serif}}body{{margin:0;background:#050b14;color:#e7eef8}}
main{{max-width:1320px;margin:auto;padding:40px 24px 80px}}.eyebrow{{color:#5de1b9;letter-spacing:.18em;font-size:12px;font-weight:800}}
h1{{font-size:clamp(38px,7vw,72px);margin:6px 0}}.muted{{color:#91a4bd}}.cards{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:28px 0}}
.card,section{{background:#0c1828;border:1px solid #1f3853;border-radius:17px}}.card{{padding:20px}}.card span{{display:block;color:#91a4bd}}.card strong{{font-size:34px}}
section{{overflow:auto}}table{{width:100%;border-collapse:collapse}}th,td{{padding:15px 13px;text-align:left;border-bottom:1px solid #1a3048}}th{{font-size:11px;color:#91a4bd;text-transform:uppercase;letter-spacing:.08em}}
.ready{{color:#5de1b9}}.partial{{color:#ffd166}}.pending{{color:#91a4bd}}a{{color:#73d2ff}}code{{color:#b8e5d9}}@media(max-width:760px){{.cards{{grid-template-columns:1fr}}}}
</style></head><body><main><div class="eyebrow">ATLAS · LOCAL ANALYST WORKBENCH</div><h1>Research terminal</h1>
<p class="muted">Generated {html.escape(summary["generated_at"])}. Read-only research view; live trading is disabled.</p>
<div class="cards"><div class="card"><span>Watchlist</span><strong>{len(summary["watchlist"])}</strong></div>
<div class="card"><span>SEC dossiers</span><strong>{summary["dossiers_ready"]}</strong></div>
<div class="card"><span>Research grade / partial</span><strong>{summary["research_ready"]} / {summary["research_partial"]}</strong></div>
<div class="card"><span>Explainable alerts</span><strong>{summary["open_alerts"]}</strong></div></div>
<section><table><thead><tr><th>Ticker</th><th>Company</th><th>Market</th><th>Research</th><th>Valuation</th><th>Thesis</th><th>Hypotheses</th><th>Alerts</th><th>Open</th></tr></thead>
<tbody>{rows}</tbody></table></section></main></body></html>"""


def _company_row(company: dict[str, object]) -> str:
    readiness = str(company["research_readiness"])
    css_class = "ready" if readiness == "research_grade" else readiness
    report = (
        f'<a href="{html.escape(str(company["research_report"]))}">report</a>'
        if company["research_report"]
        else "—"
    )
    market = (
        f"{company['market_rows']:,} · {html.escape(str(company['market_start']))} → "
        f"{html.escape(str(company['market_end']))}"
        if company["market_rows"]
        else "pending"
    )
    thesis = (
        f"v{company['thesis_version']} · {html.escape(str(company['thesis_status']))}"
        if company["thesis_version"]
        else "pending"
    )
    hypotheses = f"{company['hypotheses_met']} / {company['hypotheses_total']} met"
    alerts = str(company["alerts"])
    if company["high_alerts"]:
        alerts += f" ({company['high_alerts']} high)"
    return (
        f"<tr><td><code>{html.escape(str(company['ticker']))}</code></td>"
        f"<td>{html.escape(str(company['company_name']))}</td>"
        f'<td>{market}</td><td class="{html.escape(css_class)}">{html.escape(readiness)}</td>'
        f"<td>{html.escape(str(company['valuation_status']))}</td><td>{thesis}</td>"
        f"<td>{hypotheses}</td><td>{html.escape(alerts)}</td><td>{report}</td></tr>"
    )
