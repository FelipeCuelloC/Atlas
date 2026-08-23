from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from atlas_finance.connectors.world_common import (
    RetrievedWorldSource,
    WorldSourceError,
    WorldSourceTransport,
    fetch_immutable_source,
    parse_json_payload,
)

WIKIDATA_ENDPOINT = "https://query.wikidata.org/sparql"
QID_PATTERN = re.compile(r"Q[1-9][0-9]{0,14}")


@dataclass(frozen=True)
class WikidataRelation:
    company_qid: str
    company_label: str
    relation_type: str
    target_qid: str
    target_label: str
    target_type: str


RELATION_PROPERTIES = {
    "has_subsidiary": "P355",
    "parent_organization": "P749",
    "industry": "P452",
    "headquarters_location": "P159",
    "country_of_origin": "P495",
    "chief_executive": "P169",
    "listed_on": "P414",
}
TARGET_TYPES = {
    "has_subsidiary": "company",
    "parent_organization": "organization",
    "industry": "industry",
    "headquarters_location": "location",
    "country_of_origin": "country",
    "chief_executive": "person",
    "listed_on": "organization",
}


class WikidataClient:
    def __init__(
        self,
        cache_root: Path,
        *,
        timeout: float = 45.0,
        transport: WorldSourceTransport | None = None,
    ) -> None:
        self.cache_root = cache_root
        self.timeout = timeout
        self.transport = transport

    def fetch_company_relations(
        self,
        company_qids: tuple[str, ...],
        *,
        offline: bool = False,
        observed_at: datetime | None = None,
    ) -> tuple[RetrievedWorldSource, tuple[WikidataRelation, ...]]:
        qids = tuple(sorted(set(company_qids)))
        if not qids or not all(QID_PATTERN.fullmatch(qid) for qid in qids):
            raise WorldSourceError("Wikidata company QIDs are invalid")
        branches = []
        for relation, property_id in RELATION_PROPERTIES.items():
            branches.append(
                "{ ?company wdt:"
                + property_id
                + f' ?target . BIND("{relation}" AS ?relation) }}'
            )
        query = "\n".join(
            [
                "SELECT ?company ?companyLabel ?relation ?target ?targetLabel WHERE {",
                "VALUES ?company { " + " ".join(f"wd:{qid}" for qid in qids) + " }",
                " UNION ".join(branches),
                'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }',
                "}",
                "ORDER BY ?company ?relation ?target",
            ]
        )
        uri = f"{WIKIDATA_ENDPOINT}?{urllib.parse.urlencode({'query': query, 'format': 'json'})}"
        source = fetch_immutable_source(
            provider="wikidata",
            source_type="company_relation_query",
            uri=uri,
            cache_root=self.cache_root,
            license_name="CC0-1.0",
            timeout=self.timeout,
            offline=offline,
            observed_at=observed_at,
            transport=self.transport,
            headers={"Accept": "application/sparql-results+json"},
            suffix=".json",
        )
        payload = parse_json_payload(source)
        results = payload.get("results") if isinstance(payload, dict) else None
        bindings = results.get("bindings") if isinstance(results, dict) else None
        if not isinstance(bindings, list):
            raise WorldSourceError("Wikidata response schema is invalid")
        relations: dict[tuple[str, str, str], WikidataRelation] = {}
        for binding in bindings:
            if not isinstance(binding, dict):
                raise WorldSourceError("Wikidata binding is invalid")
            try:
                company_qid = _qid(str(binding["company"]["value"]))
                target_qid = _qid(str(binding["target"]["value"]))
                relation_type = str(binding["relation"]["value"])
                company_label = str(binding["companyLabel"]["value"])
                target_label = str(binding["targetLabel"]["value"])
            except (KeyError, TypeError, ValueError) as exc:
                raise WorldSourceError("Wikidata binding fields are invalid") from exc
            if company_qid not in qids or relation_type not in TARGET_TYPES:
                raise WorldSourceError("Wikidata returned an unexpected relation")
            row = WikidataRelation(
                company_qid=company_qid,
                company_label=company_label,
                relation_type=relation_type,
                target_qid=target_qid,
                target_label=target_label,
                target_type=TARGET_TYPES[relation_type],
            )
            relations[(company_qid, relation_type, target_qid)] = row
        return source, tuple(relations[key] for key in sorted(relations))


def _qid(uri: str) -> str:
    qid = uri.rsplit("/", 1)[-1]
    if not QID_PATTERN.fullmatch(qid):
        raise ValueError("not a Wikidata QID")
    return qid
