from __future__ import annotations

from datetime import date
from pathlib import Path

from atlas_finance.monitoring import detect_research_alerts, evaluate_hypotheses
from atlas_finance.storage import Warehouse


def _snapshot(value: float, *, accession: str = "old") -> dict[str, object]:
    return {
        "filings": [
            {
                "accession_number": accession,
                "form": "10-Q",
                "filing_date": "2026-05-01",
                "source_hash": "a" * 64,
            }
        ],
        "metrics": {
            "operating_margin:annual": {
                "metric_id": "operating_margin",
                "period_type": "annual",
                "period": "FY2025",
                "value": value,
                "units": "%",
                "source_ids": "SRC-1",
            }
        },
    }


def test_alerts_detect_new_filing_and_material_numeric_deviation() -> None:
    previous = {"monitoring_snapshot": _snapshot(10.0)}
    current = _snapshot(13.0, accession="new")

    alerts = detect_research_alerts(
        ticker="ATLS",
        as_of=date(2026, 8, 21),
        previous_summary=previous,
        current_snapshot=current,
    )

    assert {alert.alert_type for alert in alerts} == {
        "new_sec_filing",
        "material_metric_deviation",
    }
    metric_alert = next(
        alert for alert in alerts if alert.alert_type == "material_metric_deviation"
    )
    assert metric_alert.delta == 3.0
    assert "threshold 2.00 pp" in metric_alert.explanation
    assert metric_alert.source_ids == "SRC-1"
    assert all(alert.status == "open_needs_human_review" for alert in alerts)


def test_first_snapshot_creates_no_false_alerts() -> None:
    alerts = detect_research_alerts(
        ticker="ATLS",
        as_of=date(2026, 8, 21),
        previous_summary=None,
        current_snapshot=_snapshot(10.0),
    )

    assert alerts == ()


def test_hypotheses_are_measured_against_sourced_metric_and_deadline() -> None:
    hypotheses = [
        {
            "hypothesis_id": "margin-12",
            "statement": "Operating margin reaches 12%",
            "metric_id": "operating_margin",
            "operator": ">=",
            "threshold": 12,
            "deadline": "2026-12-31",
            "status": "open",
        },
        {
            "hypothesis_id": "margin-20",
            "statement": "Operating margin reaches 20%",
            "metric_id": "operating_margin",
            "operator": ">=",
            "threshold": 20,
            "deadline": "2026-01-01",
            "status": "open",
        },
    ]

    evaluated, counts = evaluate_hypotheses(
        hypotheses,
        snapshot=_snapshot(13.0),
        as_of=date(2026, 8, 21),
    )

    assert evaluated[0]["status"] == "met"
    assert evaluated[0]["evidence_ids"] == ["SRC-1"]
    assert evaluated[1]["status"] == "not_met"
    assert counts == {"open": 0, "met": 1, "not_met": 1, "needs_definition": 0}


def test_unmet_hypothesis_resolves_on_its_deadline() -> None:
    evaluated, _counts = evaluate_hypotheses(
        [
            {
                "hypothesis_id": "deadline",
                "statement": "Operating margin reaches 20%",
                "metric_id": "operating_margin",
                "operator": ">=",
                "threshold": 20,
                "deadline": "2026-08-21",
                "status": "open",
            }
        ],
        snapshot=_snapshot(13.0),
        as_of=date(2026, 8, 21),
    )

    assert evaluated[0]["status"] == "not_met"


def test_explainable_alert_rows_can_be_persisted(tmp_path: Path) -> None:
    alerts = detect_research_alerts(
        ticker="ATLS",
        as_of=date(2026, 8, 21),
        previous_summary={"monitoring_snapshot": _snapshot(10.0)},
        current_snapshot=_snapshot(13.0, accession="new"),
    )
    warehouse = Warehouse(tmp_path / "atlas.duckdb")
    warehouse.initialize()

    warehouse.record_research_analysis(
        research_run_id="research-1",
        valuations=(),
        alerts=alerts,
    )

    with warehouse.connect() as connection:
        assert connection.execute("SELECT count(*) FROM research_alerts").fetchone()[0] == 2
        assert (
            connection.execute(
                "SELECT count(*) FROM research_alerts WHERE explanation = '' OR source_ids = ''"
            ).fetchone()[0]
            == 0
        )
