from __future__ import annotations

import csv
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas_finance.world.agents import WorldAgentError, run_world_agent_council


def test_specialized_agents_create_cited_unreviewed_proposals_and_replay(tmp_path: Path) -> None:
    world_dir = _world_artifact(tmp_path)
    calls: list[dict[str, object]] = []

    def transport(url: str, body: bytes, timeout: float) -> bytes:
        assert url == "http://127.0.0.1:11434/api/chat"
        assert timeout == 120.0
        request = json.loads(body)
        user_payload = json.loads(request["messages"][1]["content"])
        calls.append(user_payload)
        content = {
            "overview": "Bounded draft based only on the sealed package.",
            "findings": [
                {
                    "text": "The cited exposure deserves human review.",
                    "evidence_indices": [1],
                }
            ],
            "questions": ["What evidence would falsify this interpretation?"],
        }
        return json.dumps({"message": {"content": json.dumps(content)}}).encode()

    outcome = run_world_agent_council(
        tmp_path,
        world_run_id=world_dir.name,
        model="fixture:1b",
        observed_at=datetime(2026, 8, 23, 7, 0, tzinfo=UTC),
        transport=transport,
    )

    assert outcome.idempotent_replay is False
    assert outcome.summary["agents"] == 4
    assert outcome.summary["proposals"] == 4
    assert outcome.summary["model_requests"] == 4
    assert outcome.summary["model_successes"] == 4
    assert outcome.summary["human_review_required"] is True
    assert outcome.summary["accepted_proposals"] == 0
    assert outcome.summary["orders_sent"] == 0
    assert len(calls) == 4
    proposals = json.loads((outcome.artifact_dir / "proposals.json").read_text(encoding="utf-8"))
    assert {proposal["agent_id"] for proposal in proposals} == {
        "geopolitical_risk",
        "supply_chain",
        "corporate_network",
        "macro_regime",
    }
    assert all(proposal["accepted"] is False for proposal in proposals)
    assert all(proposal["model_status"] == "validated_draft" for proposal in proposals)

    replay = run_world_agent_council(
        tmp_path,
        world_run_id=world_dir.name,
        model="fixture:1b",
        observed_at=datetime(2026, 8, 23, 8, 0, tzinfo=UTC),
        transport=lambda *_: (_ for _ in ()).throw(AssertionError("model called")),
    )

    assert replay.idempotent_replay is True
    assert replay.run_id == outcome.run_id
    assert len(calls) == 4
    ledger = (tmp_path / "ledgers" / "world_agents.jsonl").read_text(encoding="utf-8")
    assert len(ledger.splitlines()) == 1


def test_world_agents_reject_tampered_source_artifact(tmp_path: Path) -> None:
    world_dir = _world_artifact(tmp_path)
    (world_dir / "exposures.csv").write_text("tampered", encoding="utf-8")

    with pytest.raises(WorldAgentError, match="hash mismatch"):
        run_world_agent_council(
            tmp_path,
            world_run_id=world_dir.name,
            use_ollama=False,
        )


def test_invalid_model_citations_fall_back_without_accepting_work(tmp_path: Path) -> None:
    world_dir = _world_artifact(tmp_path)

    def transport(*_: object) -> bytes:
        content = {
            "overview": "Invalid citation draft.",
            "findings": [{"text": "Unsupported", "evidence_indices": [99]}],
            "questions": [],
        }
        return json.dumps({"message": {"content": json.dumps(content)}}).encode()

    outcome = run_world_agent_council(
        tmp_path,
        world_run_id=world_dir.name,
        model="fixture:bad",
        transport=transport,
    )

    assert outcome.summary["model_successes"] == 0
    assert outcome.summary["model_failures"] == 4
    proposals = json.loads((outcome.artifact_dir / "proposals.json").read_text(encoding="utf-8"))
    assert all(proposal["model_status"] == "deterministic_only" for proposal in proposals)
    assert all(proposal["accepted"] is False for proposal in proposals)


def _world_artifact(runtime_root: Path) -> Path:
    world_dir = runtime_root / "artifacts" / "world" / "world-fixture"
    world_dir.mkdir(parents=True)
    source_hash = hashlib.sha256(b"source").hexdigest()
    source_id = "source:one"
    _write_csv(
        world_dir / "sources.csv",
        [{"source_id": source_id, "source_hash": source_hash}],
    )
    _write_csv(
        world_dir / "relations.csv",
        [
            {
                "relation_id": "relation:one",
                "subject_id": "company:Q312",
                "predicate": "chief_executive",
                "object_id": "person:Q19837",
                "source_id": source_id,
                "confidence": 0.68,
                "observed_at": "2026-08-23T06:00:00+00:00",
                "valid_from": "2026-08-23T06:00:00+00:00",
            }
        ],
    )
    exposure_rows = [
        _exposure("country:USA", "country", "United States", 0.8, source_id),
        _exposure("commodity:HS8542", "commodity", "Integrated circuits", 0.6, source_id),
        _exposure("company:Q312", "company", "Apple", 0.4, source_id),
        _exposure("security:AAPL", "security", "AAPL common equity", 0.4, source_id),
    ]
    _write_csv(world_dir / "exposures.csv", exposure_rows)
    _write_csv(
        world_dir / "trade_flows.csv",
        [
            {
                "status": "available",
                "period": "2024",
                "reporter_iso3": "USA",
                "partner_iso3": "CHN",
                "commodity_code": "8542",
                "commodity_name": "Integrated circuits",
                "bilateral_value_usd": 250_000_000,
                "bilateral_share": 0.25,
                "confidence": 0.8,
                "partner_source_id": source_id,
                "total_source_id": source_id,
                "derived_source_id": source_id,
            }
        ],
    )
    _write_csv(
        world_dir / "macro_observations.csv",
        [
            {
                "country_iso3": "USA",
                "indicator_code": "NY.GDP.MKTP.CD",
                "indicator_name": "GDP",
                "value": 29_000_000_000_000,
                "unit": "USD",
                "period": "2024",
                "publication_time_status": "not_provided_by_source",
                "source_id": source_id,
            }
        ],
    )
    _write_csv(world_dir / "events.csv", [{"event_id": "event:one"}])
    summary = {
        "run_id": world_dir.name,
        "status": "complete",
        "research_ready": True,
        "investment_ready": False,
        "live_trading": False,
    }
    audit = {"blocking_checks_passed": True}
    (world_dir / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    (world_dir / "audit.json").write_text(json.dumps(audit), encoding="utf-8")
    artifact_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in world_dir.iterdir()
        if path.is_file()
    }
    manifest = {
        "run_id": world_dir.name,
        "artifact_sha256": artifact_hashes,
        "orders_sent": 0,
        "investment_ready": False,
        "live_trading": False,
    }
    (world_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return world_dir


def _exposure(
    entity_id: str,
    entity_type: str,
    entity_name: str,
    score: float,
    source_id: str,
) -> dict[str, object]:
    return {
        "event_id": "event:one",
        "event_title": "Fixture geopolitical event",
        "entity_id": entity_id,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "exposure_score": score,
        "polarity": "adverse",
        "minimum_depth": 1,
        "top_path_json": json.dumps({"entities": ["country:USA", entity_id]}),
        "source_ids_json": json.dumps([source_id]),
    }


def _write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    columns = sorted({key for row in rows for key in row})
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
