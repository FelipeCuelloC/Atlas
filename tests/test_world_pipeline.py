from __future__ import annotations

import io
import json
import urllib.parse
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from atlas_finance.world.pipeline import run_world_intelligence

RUN_TIME = datetime(2026, 8, 23, 6, 0, tzinfo=UTC)


def test_world_pipeline_materializes_audited_graph_and_offline_replay(tmp_path: Path) -> None:
    config_path = tmp_path / "world.json"
    config_path.write_text(json.dumps(_config()), encoding="utf-8")
    calls: list[tuple[str, str]] = []
    transports = {
        "world_bank": _world_bank_transport(calls),
        "wikidata": _wikidata_transport(calls),
        "un_comtrade": _comtrade_transport(calls),
        "gdelt": _gdelt_transport(calls),
    }

    outcome = run_world_intelligence(
        tmp_path,
        config_path=config_path,
        observed_at=RUN_TIME,
        transports=transports,
    )

    assert outcome.summary["research_ready"] is True
    assert outcome.summary["investment_ready"] is False
    assert outcome.summary["live_trading"] is False
    assert outcome.summary["orders_sent"] == 0
    assert outcome.summary["counts"]["events"] == 1
    assert outcome.summary["counts"]["trade_flows"] == 1
    assert outcome.summary["counts"]["exposures"] > 0
    assert {provider for provider, _ in calls} == {
        "world_bank",
        "wikidata",
        "un_comtrade",
        "gdelt",
    }
    for filename in (
        "sources.csv",
        "entities.csv",
        "relations.csv",
        "events.csv",
        "event_links.csv",
        "macro_observations.csv",
        "trade_flows.csv",
        "exposures.csv",
        "exposure_paths.csv",
        "entity_risk_summary.csv",
        "audit.json",
        "manifest.json",
        "report.html",
    ):
        assert (outcome.artifact_dir / filename).is_file()
    audit = json.loads((outcome.artifact_dir / "audit.json").read_text(encoding="utf-8"))
    assert audit["blocking_checks_passed"] is True
    assert all(check["passed"] for check in audit["checks"])
    event_export = (outcome.artifact_dir / "events.csv").read_text(encoding="utf-8")
    assert "reported_fight" in event_export
    assert "human verification required" in event_export

    before_replay = len(calls)
    replay = run_world_intelligence(
        tmp_path,
        config_path=config_path,
        offline=True,
        observed_at=RUN_TIME + timedelta(minutes=1),
        transports={
            key: lambda *_: (_ for _ in ()).throw(AssertionError("network called"))
            for key in transports
        },
    )

    assert len(calls) == before_replay
    assert replay.summary["offline"] is True
    assert replay.summary["research_ready"] is True


def _config() -> dict[str, object]:
    return {
        "schema_version": 1,
        "policy": "research_only_temporal_world_graph_v1",
        "companies": [
            {"ticker": "AAPL", "name": "Apple", "qid": "Q312", "country_iso3": "USA"}
        ],
        "countries": [
            {
                "name": "United States",
                "iso2": "US",
                "iso3": "USA",
                "m49": 842,
                "gdelt": "USA",
                "qid": "Q30",
            },
            {
                "name": "China",
                "iso2": "CN",
                "iso3": "CHN",
                "m49": 156,
                "gdelt": "CHN",
                "qid": "Q148",
            },
        ],
        "world_bank": {
            "start_year": 2024,
            "end_year": 2024,
            "indicators": ["NY.GDP.MKTP.CD"],
        },
        "trade": {
            "period": 2024,
            "flows": [
                {
                    "reporter_iso3": "USA",
                    "partner_iso3": "CHN",
                    "commodity_code": "8542",
                    "commodity_name": "Integrated circuits",
                }
            ],
        },
        "gdelt": {
            "feed": "daily",
            "minimum_absolute_goldstein": 4.0,
            "maximum_event_age_days": 30,
            "minimum_sources": 2,
            "maximum_events": 20,
        },
        "exposure": {
            "maximum_depth": 4,
            "minimum_path_score": 0.001,
            "event_half_life_days": 45.0,
            "maximum_paths_per_entity": 12,
        },
    }


def _world_bank_transport(calls: list[tuple[str, str]]):
    payload = [
        {"page": 1, "pages": 1, "total": 2},
        [
            _world_bank_row("US", "USA", "United States", 29_000_000_000_000),
            _world_bank_row("CN", "CHN", "China", 18_000_000_000_000),
        ],
    ]

    def transport(url: str, *_: object) -> bytes:
        calls.append(("world_bank", url))
        return json.dumps(payload).encode()

    return transport


def _world_bank_row(iso2: str, iso3: str, name: str, value: float) -> dict[str, object]:
    return {
        "country": {"id": iso2, "value": name},
        "countryiso3code": iso3,
        "indicator": {"id": "NY.GDP.MKTP.CD", "value": "GDP"},
        "date": "2024",
        "value": value,
        "unit": "USD",
        "obs_status": "",
    }


def _wikidata_transport(calls: list[tuple[str, str]]):
    payload = {
        "results": {
            "bindings": [
                _wikidata_binding("chief_executive", "Q19837", "Tim Cook"),
                _wikidata_binding("country_of_origin", "Q30", "United States"),
            ]
        }
    }

    def transport(url: str, *_: object) -> bytes:
        calls.append(("wikidata", url))
        return json.dumps(payload).encode()

    return transport


def _wikidata_binding(relation: str, target: str, label: str) -> dict[str, object]:
    return {
        "company": {"value": "http://www.wikidata.org/entity/Q312"},
        "companyLabel": {"value": "Apple Inc."},
        "relation": {"value": relation},
        "target": {"value": f"http://www.wikidata.org/entity/{target}"},
        "targetLabel": {"value": label},
    }


def _comtrade_transport(calls: list[tuple[str, str]]):
    def transport(url: str, *_: object) -> bytes:
        calls.append(("un_comtrade", url))
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        partners = [int(value) for value in query["partnerCode"][0].split(",")]
        payload = {
            "count": len(partners),
            "data": [
                {
                    "period": "2024",
                    "reporterCode": 842,
                    "partnerCode": partner,
                    "flowCode": "M",
                    "cmdCode": "8542",
                    "classificationCode": "H6",
                    "primaryValue": (
                        1_000_000_000.0 if partner == 0 else 250_000_000.0
                    ),
                    "cifvalue": 1_000_000_000.0 if partner == 0 else 250_000_000.0,
                    "fobvalue": 950_000_000.0 if partner == 0 else 237_500_000.0,
                    "isReported": True,
                    "isAggregate": True,
                    "legacyEstimationFlag": 0,
                }
                for partner in partners
            ],
            "error": "",
        }
        return json.dumps(payload).encode()

    return transport


def _gdelt_transport(calls: list[tuple[str, str]]):
    listing = b'<a href="20260823.export.CSV.zip">daily export</a>'
    archive = _zip_tsv([_gdelt_row()])

    def transport(url: str, *_: object) -> bytes:
        calls.append(("gdelt", url))
        return listing if url.endswith("/events/") else archive

    return transport


def _gdelt_row() -> list[str]:
    row = [""] * 58
    row[0] = "200"
    row[1] = "20260823"
    row[6] = "UNITED STATES"
    row[7] = "USA"
    row[16] = "CHINA"
    row[17] = "CHN"
    row[26] = "190"
    row[28] = "19"
    row[29] = "4"
    row[30] = "-8.0"
    row[31] = "20"
    row[32] = "5"
    row[33] = "8"
    row[34] = "-5.0"
    row[50] = "Washington, United States"
    row[51] = "USA"
    row[56] = "20260823054500"
    row[57] = "https://example.test/article"
    return row


def _zip_tsv(rows: list[list[str]]) -> bytes:
    stream = io.BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        archive.writestr("events.export.CSV", "\n".join("\t".join(row) for row in rows))
    return stream.getvalue()
