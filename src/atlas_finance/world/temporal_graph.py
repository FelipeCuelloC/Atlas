from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import ClassVar


class TemporalGraphError(RuntimeError):
    """Raised when world-intelligence evidence violates a temporal invariant."""


ENTITY_ID_PATTERN = re.compile(r"[a-z][a-z0-9_]*:[A-Za-z0-9._-]{1,160}")
SHA256_PATTERN = re.compile(r"[a-f0-9]{64}")


def _instant(value: datetime, label: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise TemporalGraphError(f"{label} must be timezone-aware")
    return value.astimezone(UTC)


def _identifier(value: str, label: str) -> str:
    normalized = value.strip()
    if not ENTITY_ID_PATTERN.fullmatch(normalized):
        raise TemporalGraphError(f"{label} is invalid: {value!r}")
    return normalized


def _confidence(value: float, label: str) -> float:
    normalized = float(value)
    if not 0.0 <= normalized <= 1.0:
        raise TemporalGraphError(f"{label} must be between zero and one")
    return normalized


@dataclass(frozen=True)
class SourceRecord:
    source_id: str
    provider: str
    source_type: str
    uri: str
    source_hash: str
    observed_at: datetime
    published_at: datetime | None = None
    license: str = "unknown"
    retrieval_method: str = "https_get"

    def __post_init__(self) -> None:
        object.__setattr__(self, "source_id", _identifier(self.source_id, "source_id"))
        if not self.provider.strip() or not self.source_type.strip() or not self.uri.strip():
            raise TemporalGraphError("source provider, type and URI are required")
        if not SHA256_PATTERN.fullmatch(self.source_hash):
            raise TemporalGraphError("source_hash must be a lowercase SHA-256")
        observed_at = _instant(self.observed_at, "source observed_at")
        object.__setattr__(self, "observed_at", observed_at)
        if self.published_at is not None:
            published_at = _instant(self.published_at, "source published_at")
            if published_at > observed_at:
                raise TemporalGraphError("source cannot be observed before it is published")
            object.__setattr__(self, "published_at", published_at)


@dataclass(frozen=True)
class EntityRecord:
    ALLOWED_TYPES: ClassVar[frozenset[str]] = frozenset(
        {
            "company",
            "person",
            "security",
            "country",
            "industry",
            "commodity",
            "facility",
            "organization",
            "location",
        }
    )

    entity_id: str
    entity_type: str
    name: str
    source_id: str
    observed_at: datetime
    canonical_uri: str | None = None
    country_code: str | None = None
    identifiers_json: str = "{}"

    def __post_init__(self) -> None:
        object.__setattr__(self, "entity_id", _identifier(self.entity_id, "entity_id"))
        object.__setattr__(self, "source_id", _identifier(self.source_id, "source_id"))
        if self.entity_type not in self.ALLOWED_TYPES:
            raise TemporalGraphError(f"unsupported entity type: {self.entity_type}")
        if not self.name.strip():
            raise TemporalGraphError("entity name is required")
        object.__setattr__(self, "observed_at", _instant(self.observed_at, "entity observed_at"))
        try:
            identifiers = json.loads(self.identifiers_json)
        except json.JSONDecodeError as exc:
            raise TemporalGraphError("entity identifiers_json is invalid") from exc
        if not isinstance(identifiers, dict):
            raise TemporalGraphError("entity identifiers_json must contain an object")


@dataclass(frozen=True)
class RelationRecord:
    ALLOWED_DIRECTIONS: ClassVar[frozenset[str]] = frozenset(
        {"source_to_target", "target_to_source", "bidirectional", "none"}
    )

    relation_id: str
    subject_id: str
    predicate: str
    object_id: str
    source_id: str
    valid_from: datetime
    valid_to: datetime | None
    published_at: datetime
    observed_at: datetime
    confidence: float
    propagation_weight: float
    propagation_direction: str
    measurement_start: str | None = None
    measurement_end: str | None = None
    attributes_json: str = "{}"

    def __post_init__(self) -> None:
        object.__setattr__(self, "relation_id", _identifier(self.relation_id, "relation_id"))
        object.__setattr__(self, "subject_id", _identifier(self.subject_id, "subject_id"))
        object.__setattr__(self, "object_id", _identifier(self.object_id, "object_id"))
        object.__setattr__(self, "source_id", _identifier(self.source_id, "source_id"))
        if self.subject_id == self.object_id:
            raise TemporalGraphError("self-relations are not allowed")
        if not self.predicate.strip():
            raise TemporalGraphError("relation predicate is required")
        valid_from = _instant(self.valid_from, "relation valid_from")
        observed_at = _instant(self.observed_at, "relation observed_at")
        published_at = _instant(self.published_at, "relation published_at")
        object.__setattr__(self, "valid_from", valid_from)
        object.__setattr__(self, "observed_at", observed_at)
        object.__setattr__(self, "published_at", published_at)
        if published_at > observed_at:
            raise TemporalGraphError("relation cannot be observed before it is published")
        if self.valid_to is not None:
            valid_to = _instant(self.valid_to, "relation valid_to")
            if valid_to <= valid_from:
                raise TemporalGraphError("relation valid_to must be after valid_from")
            object.__setattr__(self, "valid_to", valid_to)
        object.__setattr__(self, "confidence", _confidence(self.confidence, "confidence"))
        object.__setattr__(
            self,
            "propagation_weight",
            _confidence(self.propagation_weight, "propagation_weight"),
        )
        if self.propagation_direction not in self.ALLOWED_DIRECTIONS:
            raise TemporalGraphError("relation propagation_direction is invalid")
        try:
            attributes = json.loads(self.attributes_json)
        except json.JSONDecodeError as exc:
            raise TemporalGraphError("relation attributes_json is invalid") from exc
        if not isinstance(attributes, dict):
            raise TemporalGraphError("relation attributes_json must contain an object")

    def active_at(self, as_of: datetime) -> bool:
        instant = _instant(as_of, "snapshot as_of")
        return (
            self.published_at <= instant
            and self.observed_at <= instant
            and self.valid_from <= instant
            and (self.valid_to is None or instant < self.valid_to)
        )


@dataclass(frozen=True)
class EventRecord:
    ALLOWED_STATUSES: ClassVar[frozenset[str]] = frozenset(
        {"observed", "scheduled", "forecast", "cancelled"}
    )

    event_id: str
    event_type: str
    title: str
    source_id: str
    event_time: datetime
    published_at: datetime
    observed_at: datetime
    severity: float
    tone: float
    status: str = "observed"
    source_url: str | None = None
    attributes_json: str = "{}"

    def __post_init__(self) -> None:
        object.__setattr__(self, "event_id", _identifier(self.event_id, "event_id"))
        object.__setattr__(self, "source_id", _identifier(self.source_id, "source_id"))
        if not self.event_type.strip() or not self.title.strip():
            raise TemporalGraphError("event type and title are required")
        event_time = _instant(self.event_time, "event_time")
        published_at = _instant(self.published_at, "event published_at")
        observed_at = _instant(self.observed_at, "event observed_at")
        object.__setattr__(self, "event_time", event_time)
        object.__setattr__(self, "published_at", published_at)
        object.__setattr__(self, "observed_at", observed_at)
        if published_at > observed_at:
            raise TemporalGraphError("event cannot be observed before it is published")
        if self.status == "observed" and event_time > observed_at:
            raise TemporalGraphError("an observed event cannot occur after observation")
        if self.status not in self.ALLOWED_STATUSES:
            raise TemporalGraphError("event status is invalid")
        object.__setattr__(self, "severity", _confidence(self.severity, "event severity"))
        normalized_tone = float(self.tone)
        if not -100.0 <= normalized_tone <= 100.0:
            raise TemporalGraphError("event tone must be between -100 and 100")
        object.__setattr__(self, "tone", normalized_tone)
        try:
            attributes = json.loads(self.attributes_json)
        except json.JSONDecodeError as exc:
            raise TemporalGraphError("event attributes_json is invalid") from exc
        if not isinstance(attributes, dict):
            raise TemporalGraphError("event attributes_json must contain an object")


@dataclass(frozen=True)
class EventLinkRecord:
    event_link_id: str
    event_id: str
    entity_id: str
    role: str
    source_id: str
    confidence: float

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "event_link_id", _identifier(self.event_link_id, "event_link_id")
        )
        object.__setattr__(self, "event_id", _identifier(self.event_id, "event_id"))
        object.__setattr__(self, "entity_id", _identifier(self.entity_id, "entity_id"))
        object.__setattr__(self, "source_id", _identifier(self.source_id, "source_id"))
        if self.role not in {"actor", "location", "affected", "mentioned"}:
            raise TemporalGraphError("event-link role is invalid")
        object.__setattr__(self, "confidence", _confidence(self.confidence, "link confidence"))


@dataclass(frozen=True)
class TemporalGraphSnapshot:
    as_of: datetime
    sources: tuple[SourceRecord, ...]
    entities: tuple[EntityRecord, ...]
    relations: tuple[RelationRecord, ...]
    events: tuple[EventRecord, ...]
    event_links: tuple[EventLinkRecord, ...]


class TemporalGraph:
    def __init__(self) -> None:
        self._sources: dict[str, SourceRecord] = {}
        self._entities: dict[str, EntityRecord] = {}
        self._relations: dict[str, RelationRecord] = {}
        self._events: dict[str, EventRecord] = {}
        self._event_links: dict[str, EventLinkRecord] = {}

    def add_source(self, record: SourceRecord) -> None:
        self._insert(self._sources, record.source_id, record, "source")

    def add_entity(self, record: EntityRecord) -> None:
        self._require_source(record.source_id)
        if record.observed_at < self._sources[record.source_id].observed_at:
            raise TemporalGraphError("entity predates its source observation")
        self._insert(self._entities, record.entity_id, record, "entity")

    def add_relation(self, record: RelationRecord) -> None:
        self._require_source(record.source_id)
        self._require_entity(record.subject_id)
        self._require_entity(record.object_id)
        if record.observed_at < self._sources[record.source_id].observed_at:
            raise TemporalGraphError("relation predates its source observation")
        self._insert(self._relations, record.relation_id, record, "relation")

    def add_event(self, record: EventRecord) -> None:
        self._require_source(record.source_id)
        if record.observed_at < self._sources[record.source_id].observed_at:
            raise TemporalGraphError("event predates its source observation")
        self._insert(self._events, record.event_id, record, "event")

    def add_event_link(self, record: EventLinkRecord) -> None:
        self._require_source(record.source_id)
        self._require_entity(record.entity_id)
        if record.event_id not in self._events:
            raise TemporalGraphError(f"event link references unknown event: {record.event_id}")
        self._insert(self._event_links, record.event_link_id, record, "event link")

    def snapshot(self, as_of: datetime) -> TemporalGraphSnapshot:
        instant = _instant(as_of, "snapshot as_of")
        sources = {
            key: value
            for key, value in self._sources.items()
            if value.observed_at <= instant
            and (value.published_at is None or value.published_at <= instant)
        }
        entities = {
            key: value
            for key, value in self._entities.items()
            if value.source_id in sources and value.observed_at <= instant
        }
        relations = tuple(
            sorted(
                (
                    value
                    for value in self._relations.values()
                    if value.source_id in sources
                    and value.subject_id in entities
                    and value.object_id in entities
                    and value.active_at(instant)
                ),
                key=lambda value: value.relation_id,
            )
        )
        events = {
            key: value
            for key, value in self._events.items()
            if value.source_id in sources
            and value.published_at <= instant
            and value.observed_at <= instant
        }
        event_links = tuple(
            sorted(
                (
                    value
                    for value in self._event_links.values()
                    if value.source_id in sources
                    and value.entity_id in entities
                    and value.event_id in events
                ),
                key=lambda value: value.event_link_id,
            )
        )
        return TemporalGraphSnapshot(
            as_of=instant,
            sources=tuple(sorted(sources.values(), key=lambda value: value.source_id)),
            entities=tuple(sorted(entities.values(), key=lambda value: value.entity_id)),
            relations=relations,
            events=tuple(sorted(events.values(), key=lambda value: value.event_id)),
            event_links=event_links,
        )

    def quality_report(self, as_of: datetime) -> dict[str, object]:
        snapshot = self.snapshot(as_of)
        source_ids = {record.source_id for record in snapshot.sources}
        entity_ids = {record.entity_id for record in snapshot.entities}
        event_ids = {record.event_id for record in snapshot.events}
        checks = [
            _quality_check("source_hashes_complete", all(r.source_hash for r in snapshot.sources)),
            _quality_check(
                "entity_sources_resolved",
                all(record.source_id in source_ids for record in snapshot.entities),
            ),
            _quality_check(
                "relation_endpoints_resolved",
                all(
                    record.subject_id in entity_ids and record.object_id in entity_ids
                    for record in snapshot.relations
                ),
            ),
            _quality_check(
                "relation_sources_resolved",
                all(record.source_id in source_ids for record in snapshot.relations),
            ),
            _quality_check(
                "event_links_resolved",
                all(
                    record.event_id in event_ids and record.entity_id in entity_ids
                    for record in snapshot.event_links
                ),
            ),
            _quality_check(
                "knowledge_visible_at_cutoff",
                all(record.observed_at <= snapshot.as_of for record in snapshot.sources)
                and all(record.observed_at <= snapshot.as_of for record in snapshot.entities)
                and all(record.observed_at <= snapshot.as_of for record in snapshot.relations)
                and all(record.observed_at <= snapshot.as_of for record in snapshot.events),
            ),
        ]
        return {
            "schema_version": 1,
            "status": "complete" if all(item["passed"] for item in checks) else "blocked",
            "blocking_checks_passed": all(item["passed"] for item in checks),
            "grain": {
                "sources": "one immutable retrieved payload",
                "entities": "one canonical entity identity",
                "relations": "one sourced assertion over one validity interval",
                "events": "one sourced event identity",
                "event_links": "one sourced event-to-entity role",
            },
            "counts": {
                "sources": len(snapshot.sources),
                "entities": len(snapshot.entities),
                "relations": len(snapshot.relations),
                "events": len(snapshot.events),
                "event_links": len(snapshot.event_links),
            },
            "checks": checks,
            "research_only": True,
            "investment_ready": False,
            "live_trading": False,
        }

    @staticmethod
    def rows(records: tuple[object, ...]) -> list[dict[str, object]]:
        return [_jsonable(asdict(record)) for record in records]

    @staticmethod
    def _insert(store: dict[str, object], key: str, value: object, label: str) -> None:
        existing = store.get(key)
        if existing is not None and existing != value:
            raise TemporalGraphError(f"conflicting {label} identity: {key}")
        store[key] = value

    def _require_source(self, source_id: str) -> None:
        if source_id not in self._sources:
            raise TemporalGraphError(f"unknown source: {source_id}")

    def _require_entity(self, entity_id: str) -> None:
        if entity_id not in self._entities:
            raise TemporalGraphError(f"unknown entity: {entity_id}")


def stable_world_id(prefix: str, *parts: object) -> str:
    normalized_prefix = prefix.strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]*", normalized_prefix):
        raise TemporalGraphError("stable ID prefix is invalid")
    payload = json.dumps(parts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return f"{normalized_prefix}:{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:32]}"


def _quality_check(check_id: str, passed: bool) -> dict[str, object]:
    return {"id": check_id, "passed": bool(passed), "blocking": True}


def _jsonable(value: object) -> object:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value
