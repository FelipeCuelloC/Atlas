from __future__ import annotations

import io
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from atlas_finance.connectors.gdelt import GDELT_DAILY_INDEX, GdeltClient
from atlas_finance.connectors.un_comtrade import UnComtradeClient
from atlas_finance.connectors.wikidata import WikidataClient
from atlas_finance.connectors.world_bank import WorldBankClient
from atlas_finance.connectors.world_common import WorldSourceError


def encoded(payload: object) -> bytes:
    return json.dumps(payload).encode("utf-8")


def test_world_bank_indicator_is_archived_and_normalized(tmp_path: Path) -> None:
    response = [
        {"page": 1, "pages": 1, "total": 1},
        [
            {
                "country": {"id": "US", "value": "United States"},
                "countryiso3code": "USA",
                "indicator": {"id": "NY.GDP.MKTP.CD", "value": "GDP (current US$)"},
                "date": "2024",
                "value": 29_184_890_000_000,
                "unit": "USD",
                "obs_status": "",
            }
        ],
    ]
    calls: list[str] = []

    def transport(url: str, timeout: float, headers: dict[str, str]) -> bytes:
        calls.append(url)
        assert timeout == 30.0
        assert headers["User-Agent"].startswith("Atlas/")
        return encoded(response)

    client = WorldBankClient(tmp_path, transport=transport)
    source, rows = client.fetch_indicator(
        country_codes=("US",),
        indicator_code="NY.GDP.MKTP.CD",
        start_year=2024,
        end_year=2024,
    )
    cached_source, cached_rows = client.fetch_indicator(
        country_codes=("US",),
        indicator_code="NY.GDP.MKTP.CD",
        start_year=2024,
        end_year=2024,
        offline=True,
    )

    assert len(calls) == 1
    assert rows == cached_rows
    assert source.source_hash == cached_source.source_hash
    assert rows[0].country_iso3 == "USA"
    assert rows[0].value == 29_184_890_000_000


def test_comtrade_flow_requires_exact_requested_grain(tmp_path: Path) -> None:
    payload = {
        "count": 1,
        "data": [
            {
                "period": "2024",
                "reporterCode": 842,
                "partnerCode": 156,
                "flowCode": "M",
                "cmdCode": "8542",
                "classificationCode": "H6",
                "primaryValue": 7_500_000_000.0,
                "cifvalue": 7_500_000_000.0,
                "fobvalue": 7_000_000_000.0,
                "isReported": True,
                "isAggregate": True,
                "legacyEstimationFlag": 0,
            }
        ],
        "error": "",
    }

    client = UnComtradeClient(tmp_path, transport=lambda *_: encoded(payload))
    source, flow = client.fetch_flow(
        period=2024,
        reporter_code=842,
        partner_code=156,
        commodity_code="8542",
    )

    assert source.provider == "un_comtrade"
    assert flow.primary_value_usd == 7_500_000_000.0
    assert flow.is_reported is True


def test_wikidata_relations_are_deduplicated_and_typed(tmp_path: Path) -> None:
    binding = {
        "company": {"value": "http://www.wikidata.org/entity/Q312"},
        "companyLabel": {"value": "Apple Inc."},
        "relation": {"value": "industry"},
        "target": {"value": "http://www.wikidata.org/entity/Q11650"},
        "targetLabel": {"value": "electronics"},
    }
    payload = {"results": {"bindings": [binding, binding]}}
    requested: list[str] = []

    def transport(url: str, *_: object) -> bytes:
        requested.append(url)
        return encoded(payload)

    source, relations = WikidataClient(tmp_path, transport=transport).fetch_company_relations(
        ("Q312",)
    )

    assert len(requested) == 1
    assert "query=" in requested[0]
    assert source.license == "CC0-1.0"
    assert len(relations) == 1
    assert relations[0].target_type == "industry"


def test_gdelt_filters_target_countries_and_preserves_source_metrics(tmp_path: Path) -> None:
    archive_url = "https://data.gdeltproject.org/events/20260823.export.CSV.zip"
    listing = b'<a href="20260823.export.CSV.zip">daily export</a>'
    included = _gdelt_row(
        event_id="100",
        actor1_country="USA",
        actor2_country="CHN",
        goldstein="-8.0",
        sources="4",
    )
    excluded = _gdelt_row(
        event_id="101",
        actor1_country="FRA",
        actor2_country="DEU",
        goldstein="-9.0",
        sources="10",
    )
    archive = _zip_tsv([included, excluded])

    def transport(url: str, *_: object) -> bytes:
        if url == GDELT_DAILY_INDEX:
            return listing
        if url == archive_url:
            return archive
        raise AssertionError(url)

    index_source, archive_source, events = GdeltClient(
        tmp_path, transport=transport
    ).fetch_latest_events(country_codes=("USA", "CHN"))

    assert index_source.source_type == "daily_event_index"
    assert archive_source.source_type == "daily_event_export_archive"
    assert [event.global_event_id for event in events] == ["100"]
    assert events[0].severity == 0.8
    assert events[0].event_type == "reported_fight"
    assert events[0].source_url == "https://example.test/article"


def test_gdelt_cross_border_mode_rejects_single_country_event(tmp_path: Path) -> None:
    listing = b'<a href="20260823.export.CSV.zip">daily export</a>'
    domestic = _gdelt_row(
        event_id="100",
        actor1_country="USA",
        actor2_country="USA",
        goldstein="-8.0",
        sources="4",
    )

    def transport(url: str, *_: object) -> bytes:
        return listing if url == GDELT_DAILY_INDEX else _zip_tsv([domestic])

    _, _, events = GdeltClient(tmp_path, transport=transport).fetch_latest_events(
        country_codes=("USA",),
        cross_border_only=True,
    )

    assert events == ()


def test_offline_cache_rejects_tampered_payload(tmp_path: Path) -> None:
    client = WorldBankClient(tmp_path, transport=lambda *_: encoded([{}, []]))
    source, _ = client.fetch_indicator(
        country_codes=("US",),
        indicator_code="NY.GDP.MKTP.CD",
        start_year=2024,
        end_year=2024,
    )
    source.payload_path.write_text("tampered", encoding="utf-8")

    with pytest.raises(WorldSourceError, match="hash mismatch"):
        client.fetch_indicator(
            country_codes=("US",),
            indicator_code="NY.GDP.MKTP.CD",
            start_year=2024,
            end_year=2024,
            offline=True,
        )


def _gdelt_row(
    *,
    event_id: str,
    actor1_country: str,
    actor2_country: str,
    goldstein: str,
    sources: str,
) -> list[str]:
    row = [""] * 58
    row[0] = event_id
    row[1] = "20260823"
    row[6] = "ACTOR ONE"
    row[7] = actor1_country
    row[16] = "ACTOR TWO"
    row[17] = actor2_country
    row[26] = "190"
    row[28] = "19"
    row[29] = "4"
    row[30] = goldstein
    row[31] = "8"
    row[32] = sources
    row[33] = "5"
    row[34] = "-4.5"
    row[50] = "Washington, United States"
    row[51] = actor1_country
    row[56] = "20260823054500"
    row[57] = "https://example.test/article"
    return row


def _zip_tsv(rows: list[list[str]]) -> bytes:
    stream = io.BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        archive.writestr("events.export.CSV", "\n".join("\t".join(row) for row in rows))
    return stream.getvalue()
