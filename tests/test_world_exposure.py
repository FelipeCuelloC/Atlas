from __future__ import annotations

import hashlib
import json
from datetime import datetime

from atlas_finance.world.exposure import aggregate_entity_risk, propagate_exposures
from atlas_finance.world.temporal_graph import (
    EntityRecord,
    EventLinkRecord,
    EventRecord,
    RelationRecord,
    SourceRecord,
    TemporalGraph,
)


def instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def graph_fixture() -> TemporalGraph:
    graph = TemporalGraph()
    graph.add_source(
        SourceRecord(
            source_id="source:fixture",
            provider="fixture",
            source_type="event_and_relations",
            uri="https://example.test/world",
            source_hash=hashlib.sha256(b"world").hexdigest(),
            observed_at=instant("2026-08-23T12:00:00Z"),
            published_at=instant("2026-08-23T11:00:00Z"),
            license="test-only",
        )
    )
    for entity_id, entity_type, name in (
        ("country:CHN", "country", "China"),
        ("country:USA", "country", "United States"),
        ("company:apple", "company", "Apple"),
    ):
        graph.add_entity(
            EntityRecord(
                entity_id=entity_id,
                entity_type=entity_type,
                name=name,
                source_id="source:fixture",
                observed_at=instant("2026-08-23T12:00:00Z"),
            )
        )
    graph.add_relation(
        relation(
            "relation:usa_imports_china",
            "country:USA",
            "imports_from",
            "country:CHN",
            0.6,
            "target_to_source",
        )
    )
    graph.add_relation(
        relation(
            "relation:apple_usa",
            "company:apple",
            "headquartered_in",
            "country:USA",
            0.5,
            "target_to_source",
        )
    )
    graph.add_relation(
        relation(
            "relation:cycle",
            "country:CHN",
            "trades_with",
            "country:USA",
            0.4,
            "bidirectional",
        )
    )
    graph.add_event(
        EventRecord(
            event_id="event:shock",
            event_type="coercion_or_protest",
            title="Supply disruption",
            source_id="source:fixture",
            event_time=instant("2026-08-23T00:00:00Z"),
            published_at=instant("2026-08-23T11:00:00Z"),
            observed_at=instant("2026-08-23T12:00:00Z"),
            severity=0.8,
            tone=-5.0,
            attributes_json=json.dumps({"polarity": "adverse"}),
        )
    )
    graph.add_event_link(
        EventLinkRecord(
            event_link_id="event_link:shock_china",
            event_id="event:shock",
            entity_id="country:CHN",
            role="affected",
            source_id="source:fixture",
            confidence=0.9,
        )
    )
    return graph


def relation(
    relation_id: str,
    subject_id: str,
    predicate: str,
    object_id: str,
    weight: float,
    direction: str,
) -> RelationRecord:
    return RelationRecord(
        relation_id=relation_id,
        subject_id=subject_id,
        predicate=predicate,
        object_id=object_id,
        source_id="source:fixture",
        valid_from=instant("2026-01-01T00:00:00Z"),
        valid_to=None,
        published_at=instant("2026-08-23T11:00:00Z"),
        observed_at=instant("2026-08-23T12:00:00Z"),
        confidence=0.8,
        propagation_weight=weight,
        propagation_direction=direction,
    )


def test_exposure_propagates_through_dependencies_with_explainable_path() -> None:
    snapshot = graph_fixture().snapshot(instant("2026-08-23T12:00:00Z"))

    exposures, paths = propagate_exposures(
        snapshot,
        maximum_depth=4,
        minimum_path_score=0.001,
        event_half_life_days=365,
    )
    apple = next(row for row in exposures if row.entity_id == "company:apple")
    top_path = json.loads(apple.top_path_json)

    assert apple.polarity == "adverse"
    assert apple.minimum_depth == 2
    assert top_path["entities"] == ["country:CHN", "country:USA", "company:apple"]
    assert top_path["relations"] == [
        "relation:usa_imports_china",
        "relation:apple_usa",
    ]
    assert all(len(path.entity_path) == len(set(path.entity_path)) for path in paths)


def test_cycles_are_bounded_and_multiple_paths_are_aggregated() -> None:
    snapshot = graph_fixture().snapshot(instant("2026-08-23T12:00:00Z"))

    exposures, paths = propagate_exposures(
        snapshot,
        maximum_depth=8,
        minimum_path_score=0.0001,
        event_half_life_days=365,
        maximum_paths_per_entity=3,
    )
    usa = next(row for row in exposures if row.entity_id == "country:USA")

    assert len(paths) < 20
    assert 1 <= usa.path_count <= 3
    assert usa.exposure_score >= usa.maximum_path_score


def test_expired_relation_does_not_propagate_and_freshness_decays() -> None:
    graph = graph_fixture()
    snapshot = graph.snapshot(instant("2027-08-23T12:00:00Z"))

    exposures, _ = propagate_exposures(
        snapshot,
        maximum_depth=4,
        minimum_path_score=0.01,
        event_half_life_days=10,
    )

    assert exposures == ()


def test_entity_risk_summary_keeps_direction_and_top_event() -> None:
    snapshot = graph_fixture().snapshot(instant("2026-08-23T12:00:00Z"))
    exposures, _ = propagate_exposures(snapshot, event_half_life_days=365)

    summaries = aggregate_entity_risk(exposures)
    apple = next(row for row in summaries if row.entity_id == "company:apple")

    assert apple.adverse_exposure > 0
    assert apple.opportunity_exposure == 0
    assert apple.net_pressure == apple.adverse_exposure
    assert apple.top_event_id == "event:shock"
