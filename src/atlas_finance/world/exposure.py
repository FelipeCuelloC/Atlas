from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC

from atlas_finance.world.temporal_graph import TemporalGraphError, TemporalGraphSnapshot


@dataclass(frozen=True)
class ExposurePath:
    event_id: str
    seed_entity_id: str
    entity_id: str
    depth: int
    score: float
    entity_path: tuple[str, ...]
    relation_path: tuple[str, ...]
    source_ids: tuple[str, ...]


@dataclass(frozen=True)
class ExposureRecord:
    event_id: str
    event_type: str
    event_title: str
    event_time: str
    entity_id: str
    entity_type: str
    entity_name: str
    polarity: str
    exposure_score: float
    maximum_path_score: float
    path_count: int
    minimum_depth: int
    top_path_json: str
    source_ids_json: str
    as_of: str


@dataclass(frozen=True)
class EntityRiskSummary:
    entity_id: str
    entity_type: str
    entity_name: str
    adverse_exposure: float
    opportunity_exposure: float
    net_pressure: float
    event_count: int
    maximum_single_exposure: float
    top_event_id: str | None
    as_of: str


def propagate_exposures(
    snapshot: TemporalGraphSnapshot,
    *,
    maximum_depth: int = 4,
    minimum_path_score: float = 0.01,
    event_half_life_days: float = 30.0,
    maximum_paths_per_entity: int = 12,
) -> tuple[tuple[ExposureRecord, ...], tuple[ExposurePath, ...]]:
    if not 0 <= maximum_depth <= 8:
        raise TemporalGraphError("maximum exposure depth must be between zero and eight")
    if not 0 < minimum_path_score <= 1:
        raise TemporalGraphError("minimum path score must be in (0, 1]")
    if not 0 < event_half_life_days <= 3_650:
        raise TemporalGraphError("event half-life must be in (0, 3650]")
    if not 1 <= maximum_paths_per_entity <= 100:
        raise TemporalGraphError("maximum paths per entity must be between one and 100")

    entities = {record.entity_id: record for record in snapshot.entities}
    events = {record.event_id: record for record in snapshot.events}
    adjacency: dict[str, list[tuple[str, object]]] = {}
    for relation in snapshot.relations:
        if relation.propagation_direction in {"source_to_target", "bidirectional"}:
            adjacency.setdefault(relation.subject_id, []).append((relation.object_id, relation))
        if relation.propagation_direction in {"target_to_source", "bidirectional"}:
            adjacency.setdefault(relation.object_id, []).append((relation.subject_id, relation))
    for values in adjacency.values():
        values.sort(key=lambda item: (item[0], item[1].relation_id))

    all_paths: list[ExposurePath] = []
    grouped: dict[tuple[str, str], list[ExposurePath]] = {}
    for link in sorted(snapshot.event_links, key=lambda item: item.event_link_id):
        event = events[link.event_id]
        age_days = max(0.0, (snapshot.as_of - event.event_time).total_seconds() / 86_400)
        freshness = 0.5 ** (age_days / event_half_life_days)
        seed_score = event.severity * link.confidence * freshness
        if seed_score < minimum_path_score:
            continue
        initial_sources = tuple(sorted({event.source_id, link.source_id}))
        queue: list[ExposurePath] = [
            ExposurePath(
                event_id=event.event_id,
                seed_entity_id=link.entity_id,
                entity_id=link.entity_id,
                depth=0,
                score=seed_score,
                entity_path=(link.entity_id,),
                relation_path=(),
                source_ids=initial_sources,
            )
        ]
        while queue:
            path = queue.pop(0)
            key = (path.event_id, path.entity_id)
            bucket = grouped.setdefault(key, [])
            if len(bucket) < maximum_paths_per_entity:
                bucket.append(path)
                all_paths.append(path)
            if path.depth >= maximum_depth:
                continue
            for next_entity, relation in adjacency.get(path.entity_id, []):
                if next_entity in path.entity_path:
                    continue
                score = path.score * relation.propagation_weight * relation.confidence
                if score < minimum_path_score:
                    continue
                queue.append(
                    ExposurePath(
                        event_id=path.event_id,
                        seed_entity_id=path.seed_entity_id,
                        entity_id=next_entity,
                        depth=path.depth + 1,
                        score=score,
                        entity_path=(*path.entity_path, next_entity),
                        relation_path=(*path.relation_path, relation.relation_id),
                        source_ids=tuple(sorted({*path.source_ids, relation.source_id})),
                    )
                )

    records: list[ExposureRecord] = []
    for (event_id, entity_id), paths in sorted(grouped.items()):
        selected = sorted(
            paths,
            key=lambda path: (-path.score, path.depth, path.entity_path, path.relation_path),
        )[:maximum_paths_per_entity]
        event = events[event_id]
        entity = entities[entity_id]
        top_path = selected[0]
        attributes = json.loads(event.attributes_json)
        polarity = str(attributes.get("polarity") or _polarity(event.tone))
        if polarity not in {"adverse", "opportunity", "mixed"}:
            polarity = "mixed"
        records.append(
            ExposureRecord(
                event_id=event_id,
                event_type=event.event_type,
                event_title=event.title,
                event_time=event.event_time.astimezone(UTC).isoformat(),
                entity_id=entity_id,
                entity_type=entity.entity_type,
                entity_name=entity.name,
                polarity=polarity,
                exposure_score=round(top_path.score, 10),
                maximum_path_score=round(top_path.score, 10),
                path_count=len(selected),
                minimum_depth=min(path.depth for path in selected),
                top_path_json=json.dumps(
                    {
                        "seed_entity_id": top_path.seed_entity_id,
                        "entities": top_path.entity_path,
                        "relations": top_path.relation_path,
                        "score": round(top_path.score, 10),
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                ),
                source_ids_json=json.dumps(
                    sorted({source for path in selected for source in path.source_ids}),
                    separators=(",", ":"),
                ),
                as_of=snapshot.as_of.astimezone(UTC).isoformat(),
            )
        )
    return tuple(records), tuple(
        sorted(
            all_paths,
            key=lambda path: (
                path.event_id,
                path.entity_id,
                -path.score,
                path.depth,
                path.entity_path,
            ),
        )
    )


def aggregate_entity_risk(
    exposures: tuple[ExposureRecord, ...],
) -> tuple[EntityRiskSummary, ...]:
    grouped: dict[str, list[ExposureRecord]] = {}
    for record in exposures:
        grouped.setdefault(record.entity_id, []).append(record)
    summaries: list[EntityRiskSummary] = []
    for entity_id, rows in sorted(grouped.items()):
        adverse = _risk_index(rows, "adverse")
        opportunity = _risk_index(rows, "opportunity")
        top = max(rows, key=lambda row: (row.exposure_score, row.event_id))
        summaries.append(
            EntityRiskSummary(
                entity_id=entity_id,
                entity_type=top.entity_type,
                entity_name=top.entity_name,
                adverse_exposure=round(adverse, 10),
                opportunity_exposure=round(opportunity, 10),
                net_pressure=round(adverse - opportunity, 10),
                event_count=len({row.event_id for row in rows}),
                maximum_single_exposure=top.exposure_score,
                top_event_id=top.event_id,
                as_of=top.as_of,
            )
        )
    return tuple(
        sorted(
            summaries,
            key=lambda row: (-abs(row.net_pressure), -row.maximum_single_exposure, row.entity_id),
        )
    )


def exposure_rows(records: tuple[object, ...]) -> list[dict[str, object]]:
    return [asdict(record) for record in records]


def _polarity(tone: float) -> str:
    if tone < -0.5:
        return "adverse"
    if tone > 0.5:
        return "opportunity"
    return "mixed"


def _risk_index(rows: list[ExposureRecord], polarity: str) -> float:
    scores = sorted((row.exposure_score for row in rows if row.polarity == polarity), reverse=True)[
        :5
    ]
    if not scores:
        return 0.0
    return 0.7 * scores[0] + 0.3 * (sum(scores) / len(scores))
