from __future__ import annotations

import csv
import hashlib
import html
import json
import math
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from atlas_finance.connectors.gdelt import GdeltClient
from atlas_finance.connectors.un_comtrade import ComtradeFlow, UnComtradeClient
from atlas_finance.connectors.wikidata import WikidataClient, WikidataRelation
from atlas_finance.connectors.world_bank import WorldBankClient
from atlas_finance.connectors.world_common import (
    RetrievedWorldSource,
    WorldSourceTransport,
)
from atlas_finance.world.exposure import (
    aggregate_entity_risk,
    exposure_rows,
    propagate_exposures,
)
from atlas_finance.world.temporal_graph import (
    EntityRecord,
    EventLinkRecord,
    EventRecord,
    RelationRecord,
    SourceRecord,
    TemporalGraph,
    stable_world_id,
)

WORLD_POLICY = "research_only_temporal_world_graph_v1"
ISO2_PATTERN = re.compile(r"[A-Z]{2}")
ISO3_PATTERN = re.compile(r"[A-Z]{3}")


class WorldIntelligenceError(RuntimeError):
    """Raised when a World Intelligence run cannot satisfy its audit contract."""


@dataclass(frozen=True)
class WorldIntelligenceOutcome:
    run_id: str
    artifact_dir: Path
    summary: dict[str, object]


def load_world_config(path: Path) -> dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WorldIntelligenceError(f"cannot read world-intelligence config: {exc}") from exc
    if not isinstance(payload, dict):
        raise WorldIntelligenceError("world-intelligence config must contain an object")
    _validate_config(payload)
    return payload


def run_world_intelligence(
    runtime_root: Path,
    *,
    config_path: Path,
    offline: bool = False,
    observed_at: datetime | None = None,
    transports: dict[str, WorldSourceTransport] | None = None,
) -> WorldIntelligenceOutcome:
    runtime_root = runtime_root.resolve()
    config_path = config_path.resolve()
    config = load_world_config(config_path)
    run_instant = (observed_at or datetime.now(UTC)).astimezone(UTC)
    config_hash = hashlib.sha256(config_path.read_bytes()).hexdigest()
    fingerprint = _hash_json(
        {
            "config_hash": config_hash,
            "offline": offline,
            "policy": WORLD_POLICY,
            "observed_at": run_instant.isoformat(),
        }
    )
    run_id = (
        f"world-{run_instant.strftime('%Y%m%dT%H%M%S%fZ')}-"
        f"{fingerprint[:8]}"
    )
    artifact_root = runtime_root / "artifacts" / "world"
    artifact_dir = artifact_root / run_id
    if artifact_dir.exists():
        raise WorldIntelligenceError(f"world-intelligence run already exists: {run_id}")
    cache_root = runtime_root / "cache" / "world"
    graph = TemporalGraph()
    config_source = SourceRecord(
        source_id=f"source:{config_hash[:32]}",
        provider="atlas",
        source_type="world_intelligence_configuration",
        uri=config_path.as_uri(),
        source_hash=config_hash,
        observed_at=run_instant,
        license="project-configuration",
        retrieval_method="local_file",
    )
    graph.add_source(config_source)
    countries = _countries(config)
    companies = _companies(config)
    country_by_iso3 = {str(row["iso3"]): row for row in countries}
    country_by_gdelt = {str(row["gdelt"]): row for row in countries}
    country_by_qid = {str(row["qid"]): row for row in countries}
    company_by_qid = {str(row["qid"]): row for row in companies}
    entity_ids: set[str] = set()
    _add_configured_entities(
        graph,
        config_source=config_source,
        countries=countries,
        companies=companies,
        entity_ids=entity_ids,
        observed_at=run_instant,
    )

    source_records: dict[str, SourceRecord] = {config_source.source_id: config_source}
    macro_rows: list[dict[str, object]] = []
    trade_rows: list[dict[str, object]] = []
    transport_map = transports or {}

    world_bank = WorldBankClient(
        cache_root,
        transport=transport_map.get("world_bank"),
    )
    world_bank_config = _object(config, "world_bank")
    for indicator in _string_list(world_bank_config, "indicators"):
        source, observations = world_bank.fetch_indicator(
            country_codes=tuple(str(row["iso2"]) for row in countries),
            indicator_code=indicator,
            start_year=_integer(world_bank_config, "start_year"),
            end_year=_integer(world_bank_config, "end_year"),
            offline=offline,
            observed_at=run_instant,
        )
        source_record = _add_retrieved_source(graph, source_records, source)
        for observation in observations:
            macro_rows.append(
                {
                    **asdict(observation),
                    "source_id": source_record.source_id,
                    "source_hash": source.source_hash,
                    "observed_at": source.observed_at.isoformat(),
                    "publication_time_status": "not_provided_by_source",
                }
            )

    wikidata = WikidataClient(cache_root, transport=transport_map.get("wikidata"))
    wikidata_source, wikidata_relations = wikidata.fetch_company_relations(
        tuple(str(row["qid"]) for row in companies),
        offline=offline,
        observed_at=run_instant,
    )
    wikidata_source_record = _add_retrieved_source(
        graph, source_records, wikidata_source
    )
    _add_wikidata_relations(
        graph,
        relations=wikidata_relations,
        source=wikidata_source_record,
        country_by_qid=country_by_qid,
        company_by_qid=company_by_qid,
        entity_ids=entity_ids,
        observed_at=run_instant,
    )

    trade_config = _object(config, "trade")
    trade_period = _integer(trade_config, "period")
    comtrade = UnComtradeClient(cache_root, transport=transport_map.get("un_comtrade"))
    flow_specs_by_reporter: dict[str, list[dict[str, object]]] = {}
    for flow_spec in _object_list(trade_config, "flows"):
        flow_specs_by_reporter.setdefault(str(flow_spec["reporter_iso3"]), []).append(
            flow_spec
        )
    for reporter_iso3, flow_specs in sorted(flow_specs_by_reporter.items()):
        reporter = country_by_iso3[reporter_iso3]
        partner_codes = tuple(
            sorted(
                {
                0,
                *(
                    int(country_by_iso3[str(spec["partner_iso3"])]["m49"])
                    for spec in flow_specs
                ),
                }
            )
        )
        commodity_codes = tuple(str(spec["commodity_code"]) for spec in flow_specs)
        batch_source, batch_flows = comtrade.fetch_flows(
            period=trade_period,
            reporter_code=int(reporter["m49"]),
            partner_codes=partner_codes,
            commodity_codes=commodity_codes,
            offline=offline,
            observed_at=run_instant,
        )
        batch_source_record = _add_retrieved_source(
            graph, source_records, batch_source
        )
        flow_by_key = {
            (flow.partner_code, flow.commodity_code): flow for flow in batch_flows
        }
        for flow_spec in flow_specs:
            partner_iso3 = str(flow_spec["partner_iso3"])
            commodity_code = str(flow_spec["commodity_code"])
            commodity_name = str(flow_spec["commodity_name"])
            partner = country_by_iso3[partner_iso3]
            total_flow = flow_by_key.get((0, commodity_code))
            if total_flow is None:
                raise WorldIntelligenceError(
                    f"UN Comtrade omitted world denominator for HS {commodity_code}"
                )
            partner_flow = flow_by_key.get((int(partner["m49"]), commodity_code))
            if partner_flow is None:
                trade_rows.append(
                    {
                        "status": "not_returned_by_preview",
                        "period": str(trade_period),
                        "reporter_iso3": reporter_iso3,
                        "partner_iso3": partner_iso3,
                        "commodity_code": commodity_code,
                        "commodity_name": commodity_name,
                        "bilateral_value_usd": None,
                        "world_value_usd": total_flow.primary_value_usd,
                        "bilateral_share": 0.0,
                        "propagation_weight": 0.0,
                        "confidence": 0.0,
                        "is_reported": None,
                        "is_aggregate": None,
                        "partner_source_id": batch_source_record.source_id,
                        "partner_source_hash": batch_source_record.source_hash,
                        "total_source_id": batch_source_record.source_id,
                        "total_source_hash": batch_source_record.source_hash,
                        "derived_source_id": None,
                        "observed_at": run_instant.isoformat(),
                    }
                )
                continue
            _add_trade_dependency(
                graph,
                reporter=reporter,
                partner=partner,
                commodity_code=commodity_code,
                commodity_name=commodity_name,
                partner_flow=partner_flow,
                total_flow=total_flow,
                partner_source=batch_source_record,
                total_source=batch_source_record,
                source_records=source_records,
                entity_ids=entity_ids,
                observed_at=run_instant,
                output=trade_rows,
            )

    gdelt_config = _object(config, "gdelt")
    gdelt = GdeltClient(cache_root, transport=transport_map.get("gdelt"))
    gdelt_index, gdelt_archive, gdelt_events = gdelt.fetch_latest_events(
        country_codes=tuple(str(row["gdelt"]) for row in countries),
        minimum_absolute_goldstein=_number(gdelt_config, "minimum_absolute_goldstein"),
        minimum_sources=_integer(gdelt_config, "minimum_sources"),
        maximum_events=_integer(gdelt_config, "maximum_events"),
        maximum_event_age_days=_integer(gdelt_config, "maximum_event_age_days"),
        cross_border_only=bool(gdelt_config.get("cross_border_only", False)),
        feed=str(gdelt_config.get("feed", "daily")),
        offline=offline,
        observed_at=run_instant,
    )
    _add_retrieved_source(graph, source_records, gdelt_index)
    gdelt_source = _add_retrieved_source(graph, source_records, gdelt_archive)
    _add_gdelt_events(
        graph,
        gdelt_events=gdelt_events,
        source=gdelt_source,
        country_by_gdelt=country_by_gdelt,
        observed_at=run_instant,
    )

    snapshot = graph.snapshot(run_instant)
    exposure_config = _object(config, "exposure")
    exposures, exposure_paths = propagate_exposures(
        snapshot,
        maximum_depth=_integer(exposure_config, "maximum_depth"),
        minimum_path_score=_number(exposure_config, "minimum_path_score"),
        event_half_life_days=_number(exposure_config, "event_half_life_days"),
        maximum_paths_per_entity=_integer(
            exposure_config, "maximum_paths_per_entity"
        ),
    )
    risk_summaries = aggregate_entity_risk(exposures)
    graph_quality = graph.quality_report(run_instant)
    audit = _audit(
        snapshot=snapshot,
        graph_quality=graph_quality,
        macro_rows=macro_rows,
        trade_rows=trade_rows,
        exposures=exposures,
        risk_summaries=risk_summaries,
        configured_companies=len(companies),
        configured_countries=len(countries),
    )
    if not audit["blocking_checks_passed"]:
        failed = [
            str(check["id"])
            for check in audit["checks"]
            if check["blocking"] and not check["passed"]
        ]
        raise WorldIntelligenceError(
            "world-intelligence audit failed: " + ", ".join(failed)
        )

    summary = _summary(
        run_id=run_id,
        observed_at=run_instant,
        offline=offline,
        config_hash=config_hash,
        snapshot=snapshot,
        macro_rows=macro_rows,
        trade_rows=trade_rows,
        exposures=exposures,
        risk_summaries=risk_summaries,
        audit=audit,
    )
    artifact_dir.mkdir(parents=True, exist_ok=False)
    _write_csv(artifact_dir / "sources.csv", TemporalGraph.rows(snapshot.sources))
    _write_csv(artifact_dir / "entities.csv", TemporalGraph.rows(snapshot.entities))
    _write_csv(artifact_dir / "relations.csv", TemporalGraph.rows(snapshot.relations))
    _write_csv(artifact_dir / "events.csv", TemporalGraph.rows(snapshot.events))
    _write_csv(artifact_dir / "event_links.csv", TemporalGraph.rows(snapshot.event_links))
    _write_csv(artifact_dir / "macro_observations.csv", macro_rows)
    _write_csv(artifact_dir / "trade_flows.csv", trade_rows)
    _write_csv(artifact_dir / "exposures.csv", exposure_rows(exposures))
    _write_csv(artifact_dir / "exposure_paths.csv", exposure_rows(exposure_paths))
    _write_csv(artifact_dir / "entity_risk_summary.csv", exposure_rows(risk_summaries))
    _write_json(artifact_dir / "config.json", config)
    _write_json(artifact_dir / "summary.json", summary)
    _write_json(artifact_dir / "audit.json", audit)
    (artifact_dir / "report.html").write_text(
        _report_html(summary, risk_summaries), encoding="utf-8"
    )
    manifest = {
        "schema_version": 1,
        "run_id": run_id,
        "policy": WORLD_POLICY,
        "input_fingerprint": fingerprint,
        "artifact_sha256": {
            path.name: _file_sha256(path)
            for path in sorted(artifact_dir.iterdir())
            if path.is_file()
        },
        "research_only": True,
        "investment_ready": False,
        "live_trading": False,
        "broker_connected": False,
        "orders_sent": 0,
    }
    _write_json(artifact_dir / "manifest.json", manifest)
    return WorldIntelligenceOutcome(run_id, artifact_dir, summary)


def _add_configured_entities(
    graph: TemporalGraph,
    *,
    config_source: SourceRecord,
    countries: list[dict[str, object]],
    companies: list[dict[str, object]],
    entity_ids: set[str],
    observed_at: datetime,
) -> None:
    for country in countries:
        entity_id = f"country:{country['iso3']}"
        graph.add_entity(
            EntityRecord(
                entity_id=entity_id,
                entity_type="country",
                name=str(country["name"]),
                source_id=config_source.source_id,
                observed_at=observed_at,
                canonical_uri=f"https://www.wikidata.org/entity/{country['qid']}",
                country_code=str(country["iso3"]),
                identifiers_json=json.dumps(
                    {
                        "iso2": country["iso2"],
                        "iso3": country["iso3"],
                        "m49": country["m49"],
                        "gdelt": country["gdelt"],
                        "wikidata": country["qid"],
                    },
                    sort_keys=True,
                ),
            )
        )
        entity_ids.add(entity_id)
    for company in companies:
        company_id = f"company:{company['qid']}"
        security_id = f"security:{company['ticker']}"
        graph.add_entity(
            EntityRecord(
                entity_id=company_id,
                entity_type="company",
                name=str(company["name"]),
                source_id=config_source.source_id,
                observed_at=observed_at,
                canonical_uri=f"https://www.wikidata.org/entity/{company['qid']}",
                country_code=str(company["country_iso3"]),
                identifiers_json=json.dumps(
                    {"ticker": company["ticker"], "wikidata": company["qid"]},
                    sort_keys=True,
                ),
            )
        )
        graph.add_entity(
            EntityRecord(
                entity_id=security_id,
                entity_type="security",
                name=f"{company['ticker']} common equity",
                source_id=config_source.source_id,
                observed_at=observed_at,
                country_code=str(company["country_iso3"]),
                identifiers_json=json.dumps({"ticker": company["ticker"]}),
            )
        )
        entity_ids.update((company_id, security_id))
        graph.add_relation(
            RelationRecord(
                relation_id=stable_world_id(
                    "relation", security_id, "represents_equity_of", company_id
                ),
                subject_id=security_id,
                predicate="represents_equity_of",
                object_id=company_id,
                source_id=config_source.source_id,
                valid_from=observed_at,
                valid_to=None,
                published_at=observed_at,
                observed_at=observed_at,
                confidence=1.0,
                propagation_weight=1.0,
                propagation_direction="target_to_source",
                attributes_json=json.dumps({"basis": "configured_security_identity"}),
            )
        )
        country_id = f"country:{company['country_iso3']}"
        graph.add_relation(
            RelationRecord(
                relation_id=stable_world_id(
                    "relation", company_id, "research_scope_country", country_id
                ),
                subject_id=company_id,
                predicate="research_scope_country",
                object_id=country_id,
                source_id=config_source.source_id,
                valid_from=observed_at,
                valid_to=None,
                published_at=observed_at,
                observed_at=observed_at,
                confidence=0.55,
                propagation_weight=0.35,
                propagation_direction="target_to_source",
                attributes_json=json.dumps(
                    {"basis": "operator_scope_seed", "factual_claim": False}
                ),
            )
        )


def _add_wikidata_relations(
    graph: TemporalGraph,
    *,
    relations: tuple[WikidataRelation, ...],
    source: SourceRecord,
    country_by_qid: dict[str, dict[str, object]],
    company_by_qid: dict[str, dict[str, object]],
    entity_ids: set[str],
    observed_at: datetime,
) -> None:
    direction_and_weight = {
        "has_subsidiary": ("source_to_target", 0.75),
        "parent_organization": ("target_to_source", 0.75),
        "industry": ("target_to_source", 0.45),
        "headquarters_location": ("target_to_source", 0.65),
        "country_of_origin": ("target_to_source", 0.7),
        "chief_executive": ("target_to_source", 0.3),
        "listed_on": ("target_to_source", 0.15),
    }
    for row in relations:
        subject_id = f"company:{row.company_qid}"
        if subject_id not in entity_ids:
            raise WorldIntelligenceError(f"Wikidata returned unknown company {row.company_qid}")
        if row.target_qid in country_by_qid:
            target_id = f"country:{country_by_qid[row.target_qid]['iso3']}"
        elif row.target_qid in company_by_qid:
            target_id = f"company:{row.target_qid}"
        else:
            target_id = f"{row.target_type}:{row.target_qid}"
            if target_id not in entity_ids:
                graph.add_entity(
                    EntityRecord(
                        entity_id=target_id,
                        entity_type=row.target_type,
                        name=row.target_label,
                        source_id=source.source_id,
                        observed_at=observed_at,
                        canonical_uri=f"https://www.wikidata.org/entity/{row.target_qid}",
                        identifiers_json=json.dumps({"wikidata": row.target_qid}),
                    )
                )
                entity_ids.add(target_id)
        if subject_id == target_id:
            continue
        direction, weight = direction_and_weight[row.relation_type]
        graph.add_relation(
            RelationRecord(
                relation_id=stable_world_id(
                    "relation", subject_id, row.relation_type, target_id, source.source_id
                ),
                subject_id=subject_id,
                predicate=row.relation_type,
                object_id=target_id,
                source_id=source.source_id,
                valid_from=observed_at,
                valid_to=None,
                published_at=observed_at,
                observed_at=observed_at,
                confidence=0.68,
                propagation_weight=weight,
                propagation_direction=direction,
                attributes_json=json.dumps(
                    {
                        "basis": "wikidata_truthy_assertion",
                        "validity_precision": "observation_only",
                    },
                    sort_keys=True,
                ),
            )
        )


def _add_trade_dependency(
    graph: TemporalGraph,
    *,
    reporter: dict[str, object],
    partner: dict[str, object],
    commodity_code: str,
    commodity_name: str,
    partner_flow: ComtradeFlow,
    total_flow: ComtradeFlow,
    partner_source: SourceRecord,
    total_source: SourceRecord,
    source_records: dict[str, SourceRecord],
    entity_ids: set[str],
    observed_at: datetime,
    output: list[dict[str, object]],
) -> None:
    if total_flow.primary_value_usd <= 0:
        raise WorldIntelligenceError("UN Comtrade denominator is zero")
    raw_share = partner_flow.primary_value_usd / total_flow.primary_value_usd
    if raw_share < 0 or raw_share > 1.05:
        raise WorldIntelligenceError("UN Comtrade bilateral share is outside a valid range")
    share = min(1.0, raw_share)
    reporter_id = f"country:{reporter['iso3']}"
    partner_id = f"country:{partner['iso3']}"
    commodity_id = f"commodity:HS{commodity_code}"
    if commodity_id not in entity_ids:
        graph.add_entity(
            EntityRecord(
                entity_id=commodity_id,
                entity_type="commodity",
                name=commodity_name,
                source_id=partner_source.source_id,
                observed_at=observed_at,
                canonical_uri=f"https://unstats.un.org/unsd/classifications/Econ/Detail/EN/32/{commodity_code}",
                identifiers_json=json.dumps({"classification": "HS", "code": commodity_code}),
            )
        )
        entity_ids.add(commodity_id)
    derivation = {
        "formula": "sqrt(bilateral_import_value / world_import_value)",
        "partner_source_id": partner_source.source_id,
        "partner_source_hash": partner_source.source_hash,
        "total_source_id": total_source.source_id,
        "total_source_hash": total_source.source_hash,
        "share": share,
    }
    derivation_hash = _hash_json(derivation)
    derived_source = SourceRecord(
        source_id=f"source:{derivation_hash[:32]}",
        provider="atlas",
        source_type="derived_trade_dependency",
        uri=f"atlas://world/trade-dependency/{derivation_hash}",
        source_hash=derivation_hash,
        observed_at=observed_at,
        published_at=observed_at,
        license="derived-from-UN-Comtrade",
        retrieval_method="deterministic_derivation",
    )
    graph.add_source(derived_source)
    source_records[derived_source.source_id] = derived_source
    weight = min(0.9, math.sqrt(share)) if share > 0 else 0.0
    confidence = 0.82 if partner_flow.is_reported and total_flow.is_reported else 0.6
    if share > 0:
        common_attributes = {
            "period": partner_flow.period,
            "commodity_code": commodity_code,
            "commodity_name": commodity_name,
            "bilateral_value_usd": partner_flow.primary_value_usd,
            "world_value_usd": total_flow.primary_value_usd,
            "bilateral_share": share,
            "weight_formula": derivation["formula"],
            "partner_source_id": partner_source.source_id,
            "total_source_id": total_source.source_id,
            "preview_endpoint": True,
        }
        graph.add_relation(
            RelationRecord(
                relation_id=stable_world_id(
                    "relation", reporter_id, "imports_from", partner_id, commodity_code
                ),
                subject_id=reporter_id,
                predicate="imports_from",
                object_id=partner_id,
                source_id=derived_source.source_id,
                valid_from=observed_at,
                valid_to=None,
                published_at=observed_at,
                observed_at=observed_at,
                confidence=confidence,
                propagation_weight=weight,
                propagation_direction="target_to_source",
                measurement_start=f"{partner_flow.period}-01-01",
                measurement_end=f"{partner_flow.period}-12-31",
                attributes_json=json.dumps(common_attributes, sort_keys=True),
            )
        )
        graph.add_relation(
            RelationRecord(
                relation_id=stable_world_id(
                    "relation",
                    reporter_id,
                    "depends_on_commodity",
                    commodity_id,
                    partner_id,
                ),
                subject_id=reporter_id,
                predicate="depends_on_commodity",
                object_id=commodity_id,
                source_id=derived_source.source_id,
                valid_from=observed_at,
                valid_to=None,
                published_at=observed_at,
                observed_at=observed_at,
                confidence=confidence,
                propagation_weight=weight,
                propagation_direction="target_to_source",
                measurement_start=f"{partner_flow.period}-01-01",
                measurement_end=f"{partner_flow.period}-12-31",
                attributes_json=json.dumps(common_attributes, sort_keys=True),
            )
        )
        graph.add_relation(
            RelationRecord(
                relation_id=stable_world_id(
                    "relation", partner_id, "supplies_commodity", commodity_id
                ),
                subject_id=partner_id,
                predicate="supplies_commodity",
                object_id=commodity_id,
                source_id=derived_source.source_id,
                valid_from=observed_at,
                valid_to=None,
                published_at=observed_at,
                observed_at=observed_at,
                confidence=confidence,
                propagation_weight=1.0,
                propagation_direction="source_to_target",
                measurement_start=f"{partner_flow.period}-01-01",
                measurement_end=f"{partner_flow.period}-12-31",
                attributes_json=json.dumps(common_attributes, sort_keys=True),
            )
        )
    output.append(
        {
            "status": "available",
            "period": partner_flow.period,
            "reporter_iso3": reporter["iso3"],
            "partner_iso3": partner["iso3"],
            "commodity_code": commodity_code,
            "commodity_name": commodity_name,
            "bilateral_value_usd": partner_flow.primary_value_usd,
            "world_value_usd": total_flow.primary_value_usd,
            "bilateral_share": share,
            "propagation_weight": weight,
            "confidence": confidence,
            "is_reported": partner_flow.is_reported,
            "is_aggregate": partner_flow.is_aggregate,
            "partner_source_id": partner_source.source_id,
            "partner_source_hash": partner_source.source_hash,
            "total_source_id": total_source.source_id,
            "total_source_hash": total_source.source_hash,
            "derived_source_id": derived_source.source_id,
            "observed_at": observed_at.isoformat(),
        }
    )


def _add_gdelt_events(
    graph: TemporalGraph,
    *,
    gdelt_events: tuple[object, ...],
    source: SourceRecord,
    country_by_gdelt: dict[str, dict[str, object]],
    observed_at: datetime,
) -> None:
    for row in gdelt_events:
        event_id = f"event:gdelt_{row.global_event_id}"
        publication = datetime.fromisoformat(row.date_added).astimezone(UTC)
        if publication > observed_at:
            raise WorldIntelligenceError("GDELT event publication is after observation time")
        actors = [value for value in (row.actor1_name, row.actor2_name) if value]
        title_actor = " → ".join(actors) if actors else row.action_location or "Unnamed actors"
        polarity = "adverse" if row.goldstein_scale < 0 else "opportunity"
        graph.add_event(
            EventRecord(
                event_id=event_id,
                event_type=row.event_type,
                title=f"GDELT · {title_actor}: {row.event_type.replace('_', ' ')}",
                source_id=source.source_id,
                event_time=datetime.fromisoformat(row.event_date).replace(tzinfo=UTC),
                published_at=publication,
                observed_at=observed_at,
                severity=row.severity,
                tone=row.average_tone,
                status="observed",
                source_url=row.source_url,
                attributes_json=json.dumps(
                    {
                        "actor1_name": row.actor1_name,
                        "actor1_country": row.actor1_country,
                        "actor2_name": row.actor2_name,
                        "actor2_country": row.actor2_country,
                        "action_location": row.action_location,
                        "action_country": row.action_country,
                        "event_code": row.event_code,
                        "root_event_code": row.root_event_code,
                        "classification_system": "CAMEO root event code",
                        "classification_scope": "machine-coded report; human verification required",
                        "quad_class": row.quad_class,
                        "goldstein_scale": row.goldstein_scale,
                        "mentions": row.mentions,
                        "sources": row.sources,
                        "articles": row.articles,
                        "polarity": polarity,
                    },
                    sort_keys=True,
                ),
            )
        )
        linked: dict[str, str] = {}
        for code in (row.actor1_country, row.actor2_country):
            if code in country_by_gdelt:
                linked[str(code)] = "actor"
        if row.action_country in country_by_gdelt:
            linked[str(row.action_country)] = "affected"
        for code, role in sorted(linked.items()):
            entity_id = f"country:{country_by_gdelt[code]['iso3']}"
            graph.add_event_link(
                EventLinkRecord(
                    event_link_id=stable_world_id(
                        "event_link", event_id, entity_id, role, source.source_id
                    ),
                    event_id=event_id,
                    entity_id=entity_id,
                    role=role,
                    source_id=source.source_id,
                    confidence=row.confidence,
                )
            )


def _add_retrieved_source(
    graph: TemporalGraph,
    store: dict[str, SourceRecord],
    source: RetrievedWorldSource,
) -> SourceRecord:
    existing = store.get(source.source_id)
    if existing is not None:
        return existing
    record = SourceRecord(
        source_id=source.source_id,
        provider=source.provider,
        source_type=source.source_type,
        uri=source.uri,
        source_hash=source.source_hash,
        observed_at=source.observed_at,
        license=source.license,
    )
    graph.add_source(record)
    store[record.source_id] = record
    return record


def _audit(
    *,
    snapshot: object,
    graph_quality: dict[str, object],
    macro_rows: list[dict[str, object]],
    trade_rows: list[dict[str, object]],
    exposures: tuple[object, ...],
    risk_summaries: tuple[object, ...],
    configured_companies: int,
    configured_countries: int,
) -> dict[str, object]:
    entity_types: dict[str, int] = {}
    for entity in snapshot.entities:
        entity_types[entity.entity_type] = entity_types.get(entity.entity_type, 0) + 1
    providers = {source.provider for source in snapshot.sources}
    company_exposure = any(record.entity_type == "company" for record in exposures)
    security_exposure = any(record.entity_type == "security" for record in exposures)
    checks = [
        _check("temporal_graph_quality", bool(graph_quality["blocking_checks_passed"])),
        _check(
            "mandatory_providers_complete",
            {"world_bank", "wikidata", "un_comtrade", "gdelt"} <= providers,
        ),
        _check(
            "configured_countries_complete",
            entity_types.get("country", 0) >= configured_countries,
        ),
        _check(
            "configured_companies_complete",
            entity_types.get("company", 0) >= configured_companies,
        ),
        _check(
            "security_identity_complete",
            entity_types.get("security", 0) >= configured_companies,
        ),
        _check("people_present", entity_types.get("person", 0) > 0),
        _check("assets_present", entity_types.get("commodity", 0) > 0),
        _check("macro_observations_present", len(macro_rows) >= configured_countries),
        _check(
            "trade_dependencies_present",
            any(float(row["bilateral_share"]) > 0 for row in trade_rows),
        ),
        _check("geopolitical_events_present", len(snapshot.events) > 0),
        _check("event_links_present", len(snapshot.event_links) > 0),
        _check("exposure_paths_present", len(exposures) > 0),
        _check("company_exposure_explainable", company_exposure),
        _check("security_exposure_explainable", security_exposure),
        _check("risk_summaries_present", len(risk_summaries) > 0),
        _check("broker_disconnected", True),
        _check("orders_absent", True),
        _check("investment_not_enabled", True),
        _check("live_trading_disabled", True),
    ]
    return {
        "schema_version": 1,
        "status": "complete" if all(check["passed"] for check in checks) else "blocked",
        "blocking_checks_passed": all(check["passed"] for check in checks),
        "checks": checks,
        "graph_quality": graph_quality,
        "research_only": True,
        "investment_ready": False,
        "live_trading": False,
        "broker_connected": False,
        "orders_sent": 0,
    }


def _summary(
    *,
    run_id: str,
    observed_at: datetime,
    offline: bool,
    config_hash: str,
    snapshot: object,
    macro_rows: list[dict[str, object]],
    trade_rows: list[dict[str, object]],
    exposures: tuple[object, ...],
    risk_summaries: tuple[object, ...],
    audit: dict[str, object],
) -> dict[str, object]:
    entity_types: dict[str, int] = {}
    for entity in snapshot.entities:
        entity_types[entity.entity_type] = entity_types.get(entity.entity_type, 0) + 1
    return {
        "schema_version": 1,
        "run_id": run_id,
        "status": "complete",
        "policy": WORLD_POLICY,
        "observed_at": observed_at.isoformat(),
        "offline": offline,
        "config_sha256": config_hash,
        "providers": sorted({source.provider for source in snapshot.sources}),
        "counts": {
            "sources": len(snapshot.sources),
            "entities": len(snapshot.entities),
            "relations": len(snapshot.relations),
            "events": len(snapshot.events),
            "event_links": len(snapshot.event_links),
            "macro_observations": len(macro_rows),
            "trade_flows": len(trade_rows),
            "exposures": len(exposures),
            "entity_risk_summaries": len(risk_summaries),
        },
        "entity_types": dict(sorted(entity_types.items())),
        "top_risks": [asdict(row) for row in risk_summaries[:12]],
        "blocking_checks_passed": audit["blocking_checks_passed"],
        "research_ready": bool(audit["blocking_checks_passed"]),
        "recommendation": None,
        "research_only": True,
        "investment_ready": False,
        "live_trading": False,
        "broker_connected": False,
        "orders_sent": 0,
    }


def _report_html(summary: dict[str, object], risk_summaries: tuple[object, ...]) -> str:
    counts = summary["counts"]
    rows = "".join(
        "<tr>"
        f"<td>{html.escape(row.entity_name)}</td>"
        f"<td>{html.escape(row.entity_type)}</td>"
        f"<td>{row.adverse_exposure:.3f}</td>"
        f"<td>{row.opportunity_exposure:.3f}</td>"
        f"<td>{row.net_pressure:.3f}</td>"
        f"<td>{row.event_count}</td>"
        "</tr>"
        for row in risk_summaries[:25]
    )
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><title>Atlas World Intelligence</title>
<style>
body{{font-family:system-ui;background:#07111f;color:#dce8f5;margin:32px}}
.grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}}
.card{{background:#102036;padding:16px;border-radius:12px}}
table{{width:100%;border-collapse:collapse;margin-top:24px}}
th,td{{padding:9px;border-bottom:1px solid #29415e;text-align:left}}
.ok{{color:#56ddb4}}small{{color:#8ba2ba}}</style></head><body>
<h1>Atlas World Intelligence</h1><p class="ok">Corrida auditada · research-only</p>
<small>{html.escape(str(summary['run_id']))} · {html.escape(str(summary['observed_at']))}</small>
<div class="grid">
<div class="card"><b>{counts['entities']}</b><br>entidades</div>
<div class="card"><b>{counts['relations']}</b><br>relaciones</div>
<div class="card"><b>{counts['events']}</b><br>eventos</div>
<div class="card"><b>{counts['exposures']}</b><br>exposiciones explicables</div>
</div><h2>Presión por entidad</h2><table><thead><tr>
<th>Entidad</th><th>Tipo</th><th>Adversa</th><th>Oportunidad</th>
<th>Neta</th><th>Eventos</th></tr></thead>
<tbody>{rows}</tbody></table><p><small>No es una recomendación de inversión.
No conecta con bróker ni envía órdenes.</small></p>
</body></html>"""


def _validate_config(config: dict[str, object]) -> None:
    if config.get("schema_version") != 1 or config.get("policy") != WORLD_POLICY:
        raise WorldIntelligenceError("unsupported world-intelligence schema or policy")
    countries = _object_list(config, "countries")
    companies = _object_list(config, "companies")
    if not countries or not companies:
        raise WorldIntelligenceError("countries and companies cannot be empty")
    iso3_values: set[str] = set()
    for country in countries:
        required = {"name", "iso2", "iso3", "m49", "gdelt", "qid"}
        if set(country) != required:
            raise WorldIntelligenceError("country config fields are invalid")
        if not ISO2_PATTERN.fullmatch(str(country["iso2"])) or not ISO3_PATTERN.fullmatch(
            str(country["iso3"])
        ):
            raise WorldIntelligenceError("country ISO codes are invalid")
        if str(country["iso3"]) in iso3_values or int(country["m49"]) <= 0:
            raise WorldIntelligenceError("country identities must be unique and valid")
        iso3_values.add(str(country["iso3"]))
    tickers: set[str] = set()
    qids: set[str] = set()
    for company in companies:
        required = {"ticker", "name", "qid", "country_iso3"}
        if set(company) != required or str(company["country_iso3"]) not in iso3_values:
            raise WorldIntelligenceError("company config fields are invalid")
        ticker = str(company["ticker"])
        qid = str(company["qid"])
        if not re.fullmatch(r"[A-Z0-9.-]{1,10}", ticker) or not re.fullmatch(
            r"Q[1-9][0-9]{0,14}", qid
        ):
            raise WorldIntelligenceError("company ticker or Wikidata QID is invalid")
        if ticker in tickers or qid in qids:
            raise WorldIntelligenceError("company identities must be unique")
        tickers.add(ticker)
        qids.add(qid)
    world_bank = _object(config, "world_bank")
    if _integer(world_bank, "start_year") > _integer(world_bank, "end_year"):
        raise WorldIntelligenceError("World Bank year range is invalid")
    if not _string_list(world_bank, "indicators"):
        raise WorldIntelligenceError("World Bank indicators cannot be empty")
    trade = _object(config, "trade")
    for flow in _object_list(trade, "flows"):
        if set(flow) != {
            "reporter_iso3",
            "partner_iso3",
            "commodity_code",
            "commodity_name",
        }:
            raise WorldIntelligenceError("trade flow fields are invalid")
        if (
            str(flow["reporter_iso3"]) not in iso3_values
            or str(flow["partner_iso3"]) not in iso3_values
            or flow["reporter_iso3"] == flow["partner_iso3"]
        ):
            raise WorldIntelligenceError("trade flow country identities are invalid")
    _object(config, "gdelt")
    _object(config, "exposure")


def _countries(config: dict[str, object]) -> list[dict[str, object]]:
    return _object_list(config, "countries")


def _companies(config: dict[str, object]) -> list[dict[str, object]]:
    return _object_list(config, "companies")


def _object(mapping: dict[str, object], key: str) -> dict[str, object]:
    value = mapping.get(key)
    if not isinstance(value, dict):
        raise WorldIntelligenceError(f"{key} must contain an object")
    return value


def _object_list(mapping: dict[str, object], key: str) -> list[dict[str, object]]:
    value = mapping.get(key)
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise WorldIntelligenceError(f"{key} must contain an object array")
    return value


def _string_list(mapping: dict[str, object], key: str) -> list[str]:
    value = mapping.get(key)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise WorldIntelligenceError(f"{key} must contain a string array")
    return value


def _integer(mapping: dict[str, object], key: str) -> int:
    value = mapping.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise WorldIntelligenceError(f"{key} must be an integer")
    return value


def _number(mapping: dict[str, object], key: str) -> float:
    value = mapping.get(key)
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise WorldIntelligenceError(f"{key} must be numeric")
    return float(value)


def _write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    columns = sorted({key for row in rows for key in row})
    with path.open("w", encoding="utf-8", newline="") as handle:
        if not columns:
            handle.write("")
            return
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="raise")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _csv_value(row.get(key)) for key in columns})


def _csv_value(value: object) -> object:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, list | tuple | dict):
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    if value is None:
        return ""
    return value


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )


def _hash_json(value: object) -> str:
    payload = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _check(check_id: str, passed: bool) -> dict[str, object]:
    return {"id": check_id, "passed": bool(passed), "blocking": True}
