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

COMTRADE_PREVIEW_ENDPOINT = "https://comtradeapi.un.org/public/v1/preview/C/A/HS"


@dataclass(frozen=True)
class ComtradeFlow:
    period: str
    reporter_code: int
    partner_code: int
    flow_code: str
    commodity_code: str
    classification_code: str
    primary_value_usd: float
    cif_value_usd: float | None
    fob_value_usd: float | None
    is_reported: bool
    is_aggregate: bool
    estimation_flag: int | None


class UnComtradeClient:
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

    def fetch_flow(
        self,
        *,
        period: int,
        reporter_code: int,
        partner_code: int,
        commodity_code: str,
        flow_code: str = "M",
        offline: bool = False,
        observed_at: datetime | None = None,
    ) -> tuple[RetrievedWorldSource, ComtradeFlow]:
        source, flows = self.fetch_flows(
            period=period,
            reporter_code=reporter_code,
            partner_codes=(partner_code,),
            commodity_codes=(commodity_code,),
            flow_code=flow_code,
            offline=offline,
            observed_at=observed_at,
        )
        if len(flows) != 1:
            raise WorldSourceError("UN Comtrade preview must resolve to one aggregate row")
        return source, flows[0]

    def fetch_flows(
        self,
        *,
        period: int,
        reporter_code: int,
        partner_codes: tuple[int, ...],
        commodity_codes: tuple[str, ...],
        flow_code: str = "M",
        offline: bool = False,
        observed_at: datetime | None = None,
    ) -> tuple[RetrievedWorldSource, tuple[ComtradeFlow, ...]]:
        partners = tuple(sorted(set(partner_codes)))
        commodities = tuple(sorted(set(commodity_codes)))
        if (
            period < 1962
            or reporter_code <= 0
            or not partners
            or any(partner < 0 for partner in partners)
        ):
            raise WorldSourceError("UN Comtrade query dimensions are invalid")
        if (
            flow_code not in {"M", "X"}
            or not commodities
            or any(not commodity.strip() for commodity in commodities)
        ):
            raise WorldSourceError("UN Comtrade flow or commodity is invalid")
        query = urllib.parse.urlencode(
            {
                "period": period,
                "reporterCode": reporter_code,
                "cmdCode": ",".join(commodities),
                "flowCode": flow_code,
                "partnerCode": ",".join(str(partner) for partner in partners),
                "partner2Code": 0,
                "customsCode": "C00",
                "motCode": 0,
                "maxRecords": 500,
            }
        )
        uri = f"{COMTRADE_PREVIEW_ENDPOINT}?{query}"
        source = fetch_immutable_source(
            provider="un_comtrade",
            source_type="annual_trade_preview",
            uri=uri,
            cache_root=self.cache_root,
            license_name="UN-Comtrade-terms",
            timeout=self.timeout,
            offline=offline,
            observed_at=observed_at,
            transport=self.transport,
            suffix=".json",
        )
        payload = parse_json_payload(source)
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise WorldSourceError("UN Comtrade response schema is invalid")
        rows = payload["data"]
        parsed: dict[tuple[int, str], ComtradeFlow] = {}
        for row in rows:
            if not isinstance(row, dict):
                raise WorldSourceError("UN Comtrade aggregate row is invalid")
            try:
                flow = ComtradeFlow(
                    period=str(row["period"]),
                    reporter_code=int(row["reporterCode"]),
                    partner_code=int(row["partnerCode"]),
                    flow_code=str(row["flowCode"]),
                    commodity_code=str(row["cmdCode"]),
                    classification_code=str(row["classificationCode"]),
                    primary_value_usd=float(row["primaryValue"]),
                    cif_value_usd=_optional_float(row.get("cifvalue")),
                    fob_value_usd=_optional_float(row.get("fobvalue")),
                    is_reported=bool(row.get("isReported")),
                    is_aggregate=bool(row.get("isAggregate")),
                    estimation_flag=(
                        int(row["legacyEstimationFlag"])
                        if row.get("legacyEstimationFlag") is not None
                        else None
                    ),
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise WorldSourceError("UN Comtrade aggregate row is invalid") from exc
            key = (flow.partner_code, flow.commodity_code)
            if (
                flow.reporter_code != reporter_code
                or flow.partner_code not in partners
                or flow.period != str(period)
                or flow.commodity_code not in commodities
                or flow.flow_code != flow_code
                or flow.primary_value_usd < 0
                or key in parsed
            ):
                raise WorldSourceError("UN Comtrade response does not match the requested grain")
            parsed[key] = flow
        return source, tuple(parsed[key] for key in sorted(parsed))


def _optional_float(value: object) -> float | None:
    return float(value) if value is not None else None
