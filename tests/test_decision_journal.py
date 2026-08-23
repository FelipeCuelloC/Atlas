from __future__ import annotations

import json
import math
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from atlas_finance.decision_journal import (
    DecisionJournalError,
    update_decision_journal,
)
from atlas_finance.storage import Warehouse


def _config(path: Path, *, minimum: int = 2) -> Path:
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "policy": "human_forecast_scorekeeping_no_recommendation",
                "calibration_bin_edges": [0.0, 0.5, 1.0],
                "minimum_scored_resolutions": minimum,
            }
        ),
        encoding="utf-8",
    )
    return path


def _hypothesis(
    hypothesis_id: str,
    *,
    status: str,
    probability: float | None,
    evidence: list[str] | None = None,
) -> dict[str, object]:
    return {
        "hypothesis_id": hypothesis_id,
        "statement": f"Hypothesis {hypothesis_id}",
        "metric_id": "operating_margin",
        "operator": ">=",
        "threshold": 12.0,
        "deadline": "2026-08-22",
        "created_as_of": "2026-01-01",
        "last_evaluated_as_of": "2026-08-22" if status in {"met", "not_met"} else None,
        "observed_value": 13.0 if status == "met" else 10.0,
        "observed_units": "%",
        "observed_period": "FY2025",
        "evidence_ids": evidence if evidence is not None else [f"SRC-{hypothesis_id}"],
        "evaluation": "source-traceable fixture",
        "status": status,
        "confidence_probability": probability,
        "confidence_source": "human_supplied" if probability is not None else None,
    }


def _record_thesis(
    runtime_root: Path,
    *,
    ticker: str = "ATLS",
    version: int = 1,
    as_of: str = "2026-08-22",
    hypotheses: list[dict[str, object]] | None = None,
) -> None:
    warehouse = Warehouse(runtime_root / "data" / "atlas.duckdb")
    warehouse.initialize()
    thesis = {
        "ticker": ticker,
        "thesis_id": f"thesis-{ticker.lower()}",
        "version": version,
        "as_of": as_of,
        "status": "draft_needs_human_review",
        "hypotheses": hypotheses or [],
        "recommendation": None,
        "position": None,
    }
    warehouse.record_thesis_version(
        thesis=thesis,
        created_at=f"{as_of}T12:00:00+00:00",
        artifact_dir=f"artifacts/theses/{ticker}/v{version}",
        research_run_id=f"thesis-{ticker}-{version}",
    )


def test_empty_journal_is_complete_but_makes_no_calibration_claim(tmp_path: Path) -> None:
    _record_thesis(tmp_path)

    outcome = update_decision_journal(
        tmp_path,
        as_of=date(2026, 8, 22),
        config_path=_config(tmp_path / "decisions.json"),
        now=datetime(2026, 8, 22, 12, tzinfo=UTC),
    )

    assert outcome.summary["status"] == "complete"
    assert outcome.summary["hypotheses_total"] == 0
    assert outcome.summary["mean_brier_score"] is None
    assert outcome.summary["calibration_claim"] is None
    assert outcome.summary["investment_ready"] is False


def test_only_resolved_probabilistic_hypotheses_are_scored(tmp_path: Path) -> None:
    _record_thesis(
        tmp_path,
        hypotheses=[
            _hypothesis("met", status="met", probability=0.8),
            _hypothesis("miss", status="not_met", probability=0.3),
            _hypothesis("open", status="open", probability=0.7),
            _hypothesis("legacy", status="met", probability=None),
        ],
    )

    outcome = update_decision_journal(
        tmp_path,
        as_of=date(2026, 8, 22),
        config_path=_config(tmp_path / "decisions.json"),
        now=datetime(2026, 8, 22, 12, tzinfo=UTC),
    )

    assert outcome.summary["resolved_hypotheses"] == 3
    assert outcome.summary["scored_resolutions"] == 2
    assert outcome.summary["unscored_resolutions"] == 1
    assert math.isclose(float(outcome.summary["mean_brier_score"]), 0.065)
    calibration = json.loads((outcome.artifact_dir / "calibration.json").read_text("utf-8"))
    assert calibration["sample_threshold_met"] is True
    assert calibration["calibration_claim"] is None
    audit = json.loads((outcome.artifact_dir / "audit.json").read_text("utf-8"))
    assert audit["blocking_checks_passed"] is True


def test_resolved_hypothesis_without_evidence_is_not_scored(tmp_path: Path) -> None:
    _record_thesis(
        tmp_path,
        hypotheses=[_hypothesis("unsupported", status="met", probability=0.9, evidence=[])],
    )

    outcome = update_decision_journal(
        tmp_path,
        as_of=date(2026, 8, 22),
        config_path=_config(tmp_path / "decisions.json"),
    )

    assert outcome.summary["resolved_hypotheses"] == 1
    assert outcome.summary["scored_resolutions"] == 0
    rows = json.loads((outcome.artifact_dir / "hypotheses.json").read_text("utf-8"))
    assert rows[0]["evidence_complete"] is False


def test_future_thesis_version_is_excluded_by_as_of_cutoff(tmp_path: Path) -> None:
    _record_thesis(
        tmp_path,
        version=1,
        as_of="2026-08-22",
        hypotheses=[_hypothesis("known", status="open", probability=0.6)],
    )
    _record_thesis(
        tmp_path,
        version=2,
        as_of="2027-01-01",
        hypotheses=[_hypothesis("future", status="met", probability=0.99)],
    )

    outcome = update_decision_journal(
        tmp_path,
        as_of=date(2026, 8, 22),
        config_path=_config(tmp_path / "decisions.json"),
    )

    rows = json.loads((outcome.artifact_dir / "hypotheses.json").read_text("utf-8"))
    assert [row["hypothesis_id"] for row in rows] == ["known"]


def test_identical_journal_is_idempotent_and_revised_same_cut_is_rejected(
    tmp_path: Path,
) -> None:
    _record_thesis(
        tmp_path,
        hypotheses=[_hypothesis("original", status="open", probability=0.6)],
    )
    config = _config(tmp_path / "decisions.json")
    first = update_decision_journal(
        tmp_path,
        as_of=date(2026, 8, 22),
        config_path=config,
        now=datetime(2026, 8, 22, 12, tzinfo=UTC),
    )

    second = update_decision_journal(
        tmp_path,
        as_of=date(2026, 8, 22),
        config_path=config,
        now=datetime(2026, 8, 22, 13, tzinfo=UTC),
    )

    assert second.run_id == first.run_id
    assert second.idempotent_replay is True
    assert len((tmp_path / "state" / "decision_journal.jsonl").read_text().splitlines()) == 1

    _record_thesis(
        tmp_path,
        version=2,
        hypotheses=[
            _hypothesis("original", status="open", probability=0.6),
            _hypothesis("late", status="open", probability=0.7),
        ],
    )
    with pytest.raises(DecisionJournalError, match="different decision-journal snapshot"):
        update_decision_journal(
            tmp_path,
            as_of=date(2026, 8, 22),
            config_path=config,
        )


def test_tampered_decision_ledger_fails_closed(tmp_path: Path) -> None:
    _record_thesis(tmp_path)
    config = _config(tmp_path / "decisions.json")
    update_decision_journal(
        tmp_path,
        as_of=date(2026, 8, 22),
        config_path=config,
    )
    ledger = tmp_path / "state" / "decision_journal.jsonl"
    payload = json.loads(ledger.read_text(encoding="utf-8"))
    payload["source_fingerprint"] = "forged"
    ledger.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    with pytest.raises(DecisionJournalError, match="record hash"):
        update_decision_journal(
            tmp_path,
            as_of=date(2026, 8, 23),
            config_path=config,
        )


def test_config_rejects_non_increasing_bins(tmp_path: Path) -> None:
    _record_thesis(tmp_path)
    path = _config(tmp_path / "decisions.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["calibration_bin_edges"] = [0.0, 0.8, 0.4, 1.0]
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(DecisionJournalError, match="increasing"):
        update_decision_journal(
            tmp_path,
            as_of=date(2026, 8, 22),
            config_path=path,
        )
