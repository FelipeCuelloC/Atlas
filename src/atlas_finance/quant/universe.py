from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

SYMBOL_PATTERN = re.compile(r"[A-Z0-9.-]{1,10}")
MEMBERSHIP_MODES = {"current_snapshot_backfill", "point_in_time_membership"}
RESEARCH_POLICY = "diagnostic_only_no_investment_claim"


class UniverseConfigError(ValueError):
    """Raised when a universe membership contract is ambiguous or unsafe."""


@dataclass(frozen=True)
class UniverseMembership:
    symbol: str
    valid_from: date | None
    valid_to: date | None
    observed_at: date
    source_reference: str

    def to_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "valid_from": self.valid_from.isoformat() if self.valid_from else None,
            "valid_to": self.valid_to.isoformat() if self.valid_to else None,
            "observed_at": self.observed_at.isoformat(),
            "source_reference": self.source_reference,
        }


@dataclass(frozen=True)
class UniverseContract:
    schema_version: int
    universe_id: str
    label: str
    membership_mode: str
    survivorship_controlled: bool
    delistings_included: bool
    research_policy: str
    memberships: tuple[UniverseMembership, ...]

    @property
    def symbols(self) -> tuple[str, ...]:
        return tuple(sorted({membership.symbol for membership in self.memberships}))

    @property
    def contract_sha256(self) -> str:
        canonical = json.dumps(
            self.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    @property
    def backfilled_current_snapshot(self) -> bool:
        return self.membership_mode == "current_snapshot_backfill"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "universe_id": self.universe_id,
            "label": self.label,
            "membership_mode": self.membership_mode,
            "survivorship_controlled": self.survivorship_controlled,
            "delistings_included": self.delistings_included,
            "research_policy": self.research_policy,
            "memberships": [membership.to_dict() for membership in self.memberships],
        }

    def summary(self) -> dict[str, object]:
        return {
            "universe_id": self.universe_id,
            "label": self.label,
            "membership_mode": self.membership_mode,
            "membership_records": len(self.memberships),
            "symbols": len(self.symbols),
            "survivorship_controlled": self.survivorship_controlled,
            "delistings_included": self.delistings_included,
            "backfilled_current_snapshot": self.backfilled_current_snapshot,
            "contract_sha256": self.contract_sha256,
            "research_policy": self.research_policy,
            "recommendation": None,
            "investment_ready": False,
        }


def load_universe_contract(path: Path) -> UniverseContract:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        memberships = tuple(_parse_membership(item) for item in payload["memberships"])
        contract = UniverseContract(
            schema_version=int(payload["schema_version"]),
            universe_id=str(payload["universe_id"]),
            label=str(payload["label"]),
            membership_mode=str(payload["membership_mode"]),
            survivorship_controlled=bool(payload["survivorship_controlled"]),
            delistings_included=bool(payload["delistings_included"]),
            research_policy=str(payload["research_policy"]),
            memberships=memberships,
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise UniverseConfigError(f"invalid universe contract {path}: {exc}") from exc
    _validate_contract(contract)
    return contract


def apply_universe_membership(
    features: pl.DataFrame, *, contract: UniverseContract
) -> pl.DataFrame:
    required = {"date", "symbol"}
    missing = sorted(required.difference(features.columns))
    if missing:
        raise UniverseConfigError(f"features are missing universe keys: {missing}")
    feature_symbols = {str(value).upper() for value in features["symbol"].unique().to_list()}
    unknown = sorted(feature_symbols.difference(contract.symbols))
    if unknown:
        raise UniverseConfigError(
            f"market dataset contains symbols outside the contract: {unknown}"
        )

    memberships_by_symbol: dict[str, list[UniverseMembership]] = {}
    for membership in contract.memberships:
        memberships_by_symbol.setdefault(membership.symbol, []).append(membership)

    rows: list[dict[str, object]] = []
    keys = features.select("date", "symbol").unique().sort(["symbol", "date"])
    for row in keys.iter_rows(named=True):
        symbol = str(row["symbol"]).upper()
        current_date = row["date"]
        records = memberships_by_symbol.get(symbol, [])
        matched = _membership_on(records, current_date, contract.membership_mode)
        rows.append(
            {
                "date": current_date,
                "symbol": symbol,
                "universe_eligible": matched is not None,
                "universe_membership_mode": contract.membership_mode,
                "universe_membership_evidence": (
                    "backfilled_current_snapshot"
                    if matched is not None and contract.backfilled_current_snapshot
                    else (
                        matched.source_reference
                        if matched is not None
                        else "outside_membership_interval"
                    )
                ),
                "universe_valid_from": matched.valid_from if matched is not None else None,
                "universe_valid_to": matched.valid_to if matched is not None else None,
                "universe_observed_at": matched.observed_at if matched is not None else None,
            }
        )
    metadata = pl.DataFrame(
        rows,
        schema={
            "date": pl.Date,
            "symbol": pl.String,
            "universe_eligible": pl.Boolean,
            "universe_membership_mode": pl.String,
            "universe_membership_evidence": pl.String,
            "universe_valid_from": pl.Date,
            "universe_valid_to": pl.Date,
            "universe_observed_at": pl.Date,
        },
    )
    return features.join(metadata, on=["date", "symbol"], how="left").sort(["symbol", "date"])


def _parse_membership(payload: dict[str, object]) -> UniverseMembership:
    return UniverseMembership(
        symbol=str(payload["symbol"]).strip().upper(),
        valid_from=_optional_date(payload.get("valid_from")),
        valid_to=_optional_date(payload.get("valid_to")),
        observed_at=date.fromisoformat(str(payload["observed_at"])),
        source_reference=str(payload["source_reference"]).strip(),
    )


def _optional_date(value: object) -> date | None:
    return None if value is None else date.fromisoformat(str(value))


def _validate_contract(contract: UniverseContract) -> None:
    if contract.schema_version != 1:
        raise UniverseConfigError("only universe schema_version 1 is supported")
    if not re.fullmatch(r"[a-z0-9_-]{3,80}", contract.universe_id):
        raise UniverseConfigError("universe_id must be a safe lowercase identifier")
    if contract.membership_mode not in MEMBERSHIP_MODES:
        raise UniverseConfigError(f"unsupported membership_mode: {contract.membership_mode}")
    if contract.research_policy != RESEARCH_POLICY:
        raise UniverseConfigError(f"research_policy must be {RESEARCH_POLICY}")
    if not contract.memberships:
        raise UniverseConfigError("universe contract requires membership records")
    for membership in contract.memberships:
        if not SYMBOL_PATTERN.fullmatch(membership.symbol):
            raise UniverseConfigError(f"invalid membership symbol: {membership.symbol}")
        if not membership.source_reference:
            raise UniverseConfigError(f"membership {membership.symbol} requires source_reference")
        if (
            membership.valid_from
            and membership.valid_to
            and membership.valid_from > membership.valid_to
        ):
            raise UniverseConfigError(f"membership interval is reversed for {membership.symbol}")
        if contract.membership_mode == "point_in_time_membership" and membership.valid_from is None:
            raise UniverseConfigError(
                f"point-in-time membership requires valid_from for {membership.symbol}"
            )
    if contract.backfilled_current_snapshot:
        if contract.survivorship_controlled or contract.delistings_included:
            raise UniverseConfigError(
                "a current snapshot backfill cannot claim survivorship or delisting control"
            )
        has_dated_interval = any(
            item.valid_from is not None or item.valid_to is not None
            for item in contract.memberships
        )
        if has_dated_interval:
            raise UniverseConfigError(
                "current snapshot backfill must use open membership intervals"
            )
    if contract.survivorship_controlled and not contract.delistings_included:
        raise UniverseConfigError("survivorship control requires delistings_included=true")

    by_symbol: dict[str, list[UniverseMembership]] = {}
    for membership in contract.memberships:
        by_symbol.setdefault(membership.symbol, []).append(membership)
    for symbol, records in by_symbol.items():
        ordered = sorted(records, key=lambda item: item.valid_from or date.min)
        for previous, current in zip(ordered, ordered[1:], strict=False):
            previous_end = previous.valid_to or date.max
            current_start = current.valid_from or date.min
            if current_start <= previous_end:
                raise UniverseConfigError(f"overlapping membership intervals for {symbol}")


def _membership_on(
    records: list[UniverseMembership], current_date: date, mode: str
) -> UniverseMembership | None:
    if mode == "current_snapshot_backfill":
        return records[0] if records else None
    return next(
        (
            membership
            for membership in records
            if (membership.valid_from is None or membership.valid_from <= current_date)
            and (membership.valid_to is None or current_date <= membership.valid_to)
        ),
        None,
    )
