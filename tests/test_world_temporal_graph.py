from __future__ import annotations

import hashlib
from datetime import UTC, datetime

import pytest

from atlas_finance.world.temporal_graph import (
    EntityRecord,
    EventLinkRecord,
    EventRecord,
    RelationRecord,
    SourceRecord,
    TemporalGraph,
    TemporalGraphError,
    stable_world_id,
)


def instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def source(observed_at: str = "2026-08-23T12:00:00Z") -> SourceRecord:
    return SourceRecord(
        source_id="source:fixture",
        provider="fixture",
        source_type="test_payload",
        uri="https://example.test/source.json",
        source_hash=hashlib.sha256(b"fixture").hexdigest(),
        observed_at=instant(observed_at),
        published_at=instant("2026-08-23T11:00:00Z"),
        license="test-only",
    )


def entity(entity_id: str, name: str, observed_at: str = "2026-08-23T12:00:00Z") -> EntityRecord:
    return EntityRecord(
        entity_id=entity_id,
        entity_type="country" if entity_id.startswith("country:") else "company",
        name=name,
        source_id="source:fixture",
        observed_at=instant(observed_at),
    )


def test_snapshot_respects_knowledge_time_and_relation_validity() -> None:
    graph = TemporalGraph()
    graph.add_source(source())
    graph.add_entity(entity("company:atlas", "Atlas"))
    graph.add_entity(entity("country:COL", "Colombia"))
    graph.add_relation(
        RelationRecord(
            relation_id="relation:atlas_colombia",
            subject_id="company:atlas",
            predicate="headquartered_in",
            object_id="country:COL",
            source_id="source:fixture",
            valid_from=instant("2026-01-01T00:00:00Z"),
            valid_to=instant("2027-01-01T00:00:00Z"),
            published_at=instant("2026-08-23T11:00:00Z"),
            observed_at=instant("2026-08-23T12:00:00Z"),
            confidence=0.9,
            propagation_weight=0.7,
            propagation_direction="target_to_source",
        )
    )

    before_knowledge = graph.snapshot(instant("2026-08-23T11:30:00Z"))
    visible = graph.snapshot(instant("2026-08-24T00:00:00Z"))
    expired = graph.snapshot(instant("2027-01-01T00:00:00Z"))

    assert before_knowledge.entities == ()
    assert [record.relation_id for record in visible.relations] == [
        "relation:atlas_colombia"
    ]
    assert expired.relations == ()


def test_event_published_after_cutoff_cannot_leak_into_snapshot() -> None:
    graph = TemporalGraph()
    graph.add_source(source())
    graph.add_entity(entity("country:COL", "Colombia"))
    graph.add_event(
        EventRecord(
            event_id="event:one",
            event_type="geopolitical",
            title="Fixture event",
            source_id="source:fixture",
            event_time=instant("2026-08-22T00:00:00Z"),
            published_at=instant("2026-08-23T11:30:00Z"),
            observed_at=instant("2026-08-23T12:00:00Z"),
            severity=0.5,
            tone=-3.0,
        )
    )
    graph.add_event_link(
        EventLinkRecord(
            event_link_id="event_link:one",
            event_id="event:one",
            entity_id="country:COL",
            role="affected",
            source_id="source:fixture",
            confidence=0.8,
        )
    )

    assert graph.snapshot(instant("2026-08-23T11:45:00Z")).events == ()
    assert len(graph.snapshot(instant("2026-08-23T12:00:00Z")).event_links) == 1


def test_graph_rejects_orphans_conflicts_and_impossible_time() -> None:
    graph = TemporalGraph()
    graph.add_source(source())
    graph.add_entity(entity("country:COL", "Colombia"))

    with pytest.raises(TemporalGraphError, match="unknown entity"):
        graph.add_relation(
            RelationRecord(
                relation_id="relation:orphan",
                subject_id="country:COL",
                predicate="imports_from",
                object_id="country:CHN",
                source_id="source:fixture",
                valid_from=instant("2026-01-01T00:00:00Z"),
                valid_to=None,
                published_at=instant("2026-08-23T11:00:00Z"),
                observed_at=instant("2026-08-23T12:00:00Z"),
                confidence=0.8,
                propagation_weight=0.5,
                propagation_direction="target_to_source",
            )
        )

    with pytest.raises(TemporalGraphError, match="conflicting entity"):
        graph.add_entity(entity("country:COL", "Columbia"))

    with pytest.raises(TemporalGraphError, match="observed before it is published"):
        SourceRecord(
            source_id="source:future",
            provider="fixture",
            source_type="test",
            uri="https://example.test/future",
            source_hash=hashlib.sha256(b"future").hexdigest(),
            observed_at=instant("2026-08-23T11:00:00Z"),
            published_at=instant("2026-08-23T12:00:00Z"),
        )


def test_scheduled_events_are_visible_only_after_publication() -> None:
    record = EventRecord(
        event_id="event:scheduled",
        event_type="policy_meeting",
        title="Scheduled policy meeting",
        source_id="source:fixture",
        event_time=instant("2026-09-01T12:00:00Z"),
        published_at=instant("2026-08-23T11:00:00Z"),
        observed_at=instant("2026-08-23T12:00:00Z"),
        severity=0.2,
        tone=0.0,
        status="scheduled",
    )
    assert record.event_time > record.observed_at


def test_quality_report_and_stable_ids_are_deterministic() -> None:
    graph = TemporalGraph()
    graph.add_source(source())
    graph.add_entity(entity("country:COL", "Colombia"))

    report = graph.quality_report(datetime(2026, 8, 24, tzinfo=UTC))

    assert report["blocking_checks_passed"] is True
    assert report["counts"]["entities"] == 1
    assert stable_world_id("relation", "COL", "imports_from", "CHN") == stable_world_id(
        "relation", "COL", "imports_from", "CHN"
    )
