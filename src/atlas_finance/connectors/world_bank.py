from __future__ import annotations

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

WORLD_BANK_ENDPOINT = "https://api.worldbank.org/v2"


@dataclass(frozen=True)
class WorldBankObservation:
    country_iso3: str
    country_name: str
    indicator_code: str
    indicator_name: str
    period: str
    value: float
    unit: str
    source_note: str | None


class WorldBankClient:
    def __init__(
        self,
        cache_root: Path,
        *,
        timeout: float = 30.0,
        transport: WorldSourceTransport | None = None,
    ) -> None:
        self.cache_root = cache_root
        self.timeout = timeout
        self.transport = transport

    def fetch_indicator(
        self,
        *,
        country_codes: tuple[str, ...],
        indicator_code: str,
        start_year: int,
        end_year: int,
        offline: bool = False,
        observed_at: datetime | None = None,
    ) -> tuple[RetrievedWorldSource, tuple[WorldBankObservation, ...]]:
        countries = ";".join(sorted({code.upper() for code in country_codes}))
        if not countries or not indicator_code.strip() or start_year > end_year:
            raise WorldSourceError("World Bank indicator query is invalid")
        query = urllib.parse.urlencode(
            {
                "format": "json",
                "date": f"{start_year}:{end_year}",
                "per_page": "1000",
            }
        )
        uri = (
            f"{WORLD_BANK_ENDPOINT}/country/{countries}/indicator/"
            f"{urllib.parse.quote(indicator_code)}?{query}"
        )
        source = fetch_immutable_source(
            provider="world_bank",
            source_type="indicator_response",
            uri=uri,
            cache_root=self.cache_root,
            license_name="CC-BY-4.0",
            timeout=self.timeout,
            offline=offline,
            observed_at=observed_at,
            transport=self.transport,
            suffix=".json",
        )
        payload = parse_json_payload(source)
        if not isinstance(payload, list) or len(payload) != 2 or not isinstance(payload[1], list):
            raise WorldSourceError("World Bank response schema is invalid")
        rows: list[WorldBankObservation] = []
        for item in payload[1]:
            if not isinstance(item, dict) or item.get("value") is None:
                continue
            country = item.get("country")
            indicator = item.get("indicator")
            if not isinstance(country, dict) or not isinstance(indicator, dict):
                raise WorldSourceError("World Bank observation dimensions are invalid")
            try:
                rows.append(
                    WorldBankObservation(
                        country_iso3=str(item["countryiso3code"]).upper(),
                        country_name=str(country["value"]),
                        indicator_code=str(indicator["id"]),
                        indicator_name=str(indicator["value"]),
                        period=str(item["date"]),
                        value=float(item["value"]),
                        unit=str(item.get("unit") or "source_native"),
                        source_note=(
                            str(item["obs_status"]) if item.get("obs_status") else None
                        ),
                    )
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise WorldSourceError("World Bank observation is invalid") from exc
        rows.sort(key=lambda row: (row.country_iso3, row.indicator_code, row.period))
        return source, tuple(rows)
