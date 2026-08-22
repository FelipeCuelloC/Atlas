from __future__ import annotations

import csv
import html
import json
from dataclasses import asdict
from pathlib import Path

from atlas_finance.connectors.sec import CompanyBundle, FundamentalFact, latest_facts_by_metric


def write_company_report(
    output_dir: Path,
    *,
    run_id: str,
    bundle: CompanyBundle,
    summary: dict[str, object],
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=False)
    _write_csv(output_dir / "filings.csv", [asdict(item) for item in bundle.filings])
    _write_csv(output_dir / "facts.csv", [asdict(item) for item in bundle.facts])
    (output_dir / "company.json").write_text(
        json.dumps(asdict(bundle.profile), indent=2, sort_keys=True), encoding="utf-8"
    )
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8"
    )

    latest = latest_facts_by_metric(bundle.facts)
    metric_cards = "".join(_metric_card(fact) for fact in latest.values())
    filing_rows = "".join(
        _filing_row(filing)
        for filing in bundle.filings
        if filing.form in {"10-K", "10-K/A", "10-Q", "10-Q/A", "8-K", "20-F", "6-K"}
    )
    profile = bundle.profile
    source_hashes = "".join(
        f"<li><code>{html.escape(snapshot.sha256[:16])}</code> · "
        f'<a href="{html.escape(snapshot.url)}">{html.escape(snapshot.url)}</a></li>'
        for snapshot in bundle.snapshots
    )
    document = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Atlas · {html.escape(profile.ticker)} company dossier</title>
  <style>
    :root {{ color-scheme: dark; font-family: Inter, ui-sans-serif, system-ui, sans-serif; }}
    body {{ margin:0; background:#07111f; color:#e6edf7; }}
    main {{ max-width:1120px; margin:auto; padding:48px 24px 80px; }}
    .eyebrow {{ color:#58d6b2; letter-spacing:.18em; font-size:12px; font-weight:700; }}
    h1 {{ font-size:clamp(34px,6vw,64px); margin:8px 0; }}
    .subtitle, small {{ color:#9fb0c8; line-height:1.6; }}
    .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(210px,1fr)); gap:14px; margin:30px 0; }}
    article, section {{ background:#0d1b2d; border:1px solid #1f3853; border-radius:16px; }}
    article {{ padding:18px; }} article span {{ display:block; color:#8fa4be; font-size:13px; }}
    article strong {{ display:block; margin-top:7px; font-size:23px; }}
    article small {{ display:block; margin-top:7px; }}
    section {{ padding:22px; margin-top:18px; overflow:auto; }}
    table {{ border-collapse:collapse; width:100%; }} th,td {{ padding:11px; text-align:left; border-bottom:1px solid #1f3853; }}
    th {{ color:#8fa4be; font-size:12px; text-transform:uppercase; }}
    a {{ color:#70cfff; }} code {{ color:#b8e5d9; }} .warning {{ color:#ffcf70; }}
  </style>
</head>
<body><main>
  <div class="eyebrow">ATLAS · SEC/EDGAR DOSSIER</div>
  <h1>{html.escape(profile.name)}</h1>
  <p class="subtitle">{html.escape(profile.ticker)} · CIK {profile.cik:010d} · {html.escape(profile.exchange)} ·
  {html.escape(profile.sic_description or "SIC not reported")}</p>
  <div class="grid">{metric_cards or "<article><span>Fundamentals</span><strong>No selected facts</strong></article>"}</div>
  <section><h2>Recent material filings</h2><table><thead><tr><th>Filed</th><th>Form</th><th>Period</th><th>Description</th></tr></thead>
  <tbody>{filing_rows or '<tr><td colspan="4">No recent material filings in this snapshot.</td></tr>'}</tbody></table></section>
  <section><h2>Profile</h2><table><tbody>
    <tr><th>Entity type</th><td>{html.escape(profile.entity_type)}</td></tr>
    <tr><th>Fiscal year end</th><td>{html.escape(profile.fiscal_year_end)}</td></tr>
    <tr><th>State of incorporation</th><td>{html.escape(profile.state_of_incorporation)}</td></tr>
    <tr><th>Filer category</th><td>{html.escape(profile.category)}</td></tr>
  </tbody></table></section>
  <section><h2>Source lineage</h2><ul>{source_hashes}</ul><small>Run {html.escape(run_id)}. Raw responses are cached locally and verified by SHA-256.</small></section>
  <section><h2>Data quality gate</h2><pre>{html.escape(json.dumps(summary["quality"], indent=2, sort_keys=True))}</pre></section>
  <p class="warning">Facts are shown as filed and may include restatements, amendments, differing periods or issuer-specific taxonomy choices. This is not investment advice.</p>
</main></body></html>"""
    report_path = output_dir / "report.html"
    report_path.write_text(document, encoding="utf-8")
    return report_path


def _metric_card(fact: FundamentalFact) -> str:
    value = _format_value(fact.value, fact.unit)
    period = f"{fact.form} · period ended {fact.end_date} · filed {fact.filed_date}"
    return (
        f"<article><span>{html.escape(fact.label)}</span><strong>{html.escape(value)}</strong>"
        f"<small>{html.escape(period)}</small></article>"
    )


def _filing_row(filing: object) -> str:
    link = (
        f'<a href="{html.escape(filing.document_url)}">{html.escape(filing.form)}</a>'
        if filing.document_url
        else html.escape(filing.form)
    )
    return (
        f"<tr><td>{html.escape(filing.filing_date)}</td><td>{link}</td>"
        f"<td>{html.escape(filing.report_date or '')}</td>"
        f"<td>{html.escape(filing.description or filing.primary_document or '')}</td></tr>"
    )


def _format_value(value: float, unit: str) -> str:
    if unit == "USD":
        absolute = abs(value)
        if absolute >= 1_000_000_000:
            return f"${value / 1_000_000_000:,.2f}B"
        if absolute >= 1_000_000:
            return f"${value / 1_000_000:,.2f}M"
        return f"${value:,.0f}"
    if "USD" in unit and "shares" in unit:
        return f"${value:,.2f}"
    if unit == "shares":
        return f"{value / 1_000_000:,.2f}M shares"
    return f"{value:,.2f} {unit}"


def _write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
