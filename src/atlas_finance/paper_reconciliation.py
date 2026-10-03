from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

RECONCILIATION_POLICY = "independent_paper_reconciliation_v1"
EXPECTED_SHADOW_POLICY = "paper_only_no_broker_no_orders"


class PaperReconciliationError(RuntimeError):
    """Raised when independent paper reconciliation cannot trust its inputs."""


@dataclass(frozen=True)
class PaperReconciliationConfig:
    schema_version: int
    policy: str
    money_absolute_tolerance_usd: float
    return_absolute_tolerance: float

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class PaperReconciliationOutcome:
    run_id: str
    artifact_dir: Path
    summary: dict[str, object]
    discrepancies: tuple[dict[str, object], ...]


@dataclass(frozen=True)
class _ShadowRules:
    initial_notional_usd: float
    entry_fee_bps: float
    buy_slippage_bps: float
    minimum_positions: int
    maximum_position_weight: float
    currency: str


def reconcile_paper_accounts(
    runtime_root: Path,
    *,
    shadow_config_path: Path,
    reconciliation_config_path: Path,
    shadow_run_id: str | None = None,
    now: datetime | None = None,
) -> PaperReconciliationOutcome:
    runtime_root = runtime_root.resolve()
    raw_now = now or datetime.now(UTC)
    if raw_now.tzinfo is None:
        raise PaperReconciliationError("now must be timezone-aware")
    observed_at = raw_now.astimezone(UTC)
    config = load_reconciliation_config(reconciliation_config_path)
    rules = _load_shadow_rules(shadow_config_path)
    events = _read_shadow_events(runtime_root / "state" / "shadow_portfolio.jsonl")
    reconstructed = _reconstruct_accounts(events, rules=rules, config=config)
    source_dir = _select_shadow_artifact(runtime_root, shadow_run_id=shadow_run_id)
    reported: list[dict[str, object]] = []
    source_summary: dict[str, object] | None = None
    source_integrity = source_dir is None and not events
    if source_dir is not None:
        source_summary, reported = _read_verified_shadow_artifact(source_dir)
        source_integrity = True
    discrepancies = _compare_accounts(
        reconstructed,
        reported,
        money_tolerance=config.money_absolute_tolerance_usd,
        return_tolerance=config.return_absolute_tolerance,
    )
    if events and source_dir is None:
        discrepancies.append(
            {
                "code": "shadow_artifact_missing",
                "account_id": None,
                "field": None,
                "expected": "verified shadow artifact",
                "actual": None,
            }
        )
    blocking_checks_passed = source_integrity and not discrepancies
    event_tip = str(events[-1]["event_hash"]) if events else None
    run_id = (
        f"paper-reconcile-{observed_at.strftime('%Y%m%dT%H%M%S%fZ')}-"
        f"{str(event_tip or 'empty')[:8]}"
    )
    summary: dict[str, object] = {
        "schema_version": 1,
        "run_id": run_id,
        "status": "reconciled" if blocking_checks_passed else "failed",
        "policy": config.policy,
        "generated_at": observed_at.isoformat(),
        "source_shadow_run_id": source_dir.name if source_dir else None,
        "source_shadow_as_of": source_summary.get("as_of") if source_summary else None,
        "source_artifact_integrity_verified": source_integrity,
        "shadow_chain_verified": True,
        "shadow_event_tip": event_tip,
        "events_replayed": len(events),
        "reported_accounts": len(reported),
        "reconstructed_accounts": len(reconstructed),
        "discrepancies": len(discrepancies),
        "blocking_checks_passed": blocking_checks_passed,
        "reconciler_implementation": "independent_event_replay",
        "broker_connected": False,
        "credentials_used": False,
        "orders_sent": 0,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    artifact_dir = runtime_root / "artifacts" / "paper_reconciliation" / run_id
    artifact_dir.mkdir(parents=True, exist_ok=False)
    _write_json(artifact_dir / "summary.json", summary)
    _write_json(artifact_dir / "reconstructed_accounts.json", reconstructed)
    _write_json(artifact_dir / "reported_accounts.json", reported)
    _write_json(artifact_dir / "discrepancies.json", discrepancies)
    _write_json(artifact_dir / "config.json", config.to_dict())
    audit = {
        "schema_version": 1,
        "status": "complete",
        "blocking_checks_passed": blocking_checks_passed,
        "checks": [
            _check("source_artifact_integrity", source_integrity),
            _check("shadow_chain_verified", True),
            _check("independent_replay_matches_report", not discrepancies),
            _check("broker_disconnected", True),
            _check("orders_absent", True),
            _check("live_trading_disabled", True),
        ],
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(artifact_dir / "audit.json", audit)
    manifest = {
        "schema_version": 1,
        "run_id": run_id,
        "artifact_sha256": {
            path.name: _file_sha256(path)
            for path in sorted(artifact_dir.iterdir())
            if path.is_file()
        },
        "broker_connected": False,
        "orders_sent": 0,
        "investment_ready": False,
        "live_trading": False,
    }
    _write_json(artifact_dir / "manifest.json", manifest)
    return PaperReconciliationOutcome(
        run_id, artifact_dir, summary, tuple(discrepancies)
    )


def load_reconciliation_config(path: Path) -> PaperReconciliationConfig:
    expected = {
        "schema_version",
        "policy",
        "money_absolute_tolerance_usd",
        "return_absolute_tolerance",
    }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or set(payload) != expected:
            raise ValueError("fields do not match the reconciliation schema")
        config = PaperReconciliationConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            money_absolute_tolerance_usd=float(
                payload["money_absolute_tolerance_usd"]
            ),
            return_absolute_tolerance=float(payload["return_absolute_tolerance"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise PaperReconciliationError(f"invalid reconciliation config {path}: {exc}") from exc
    if config.schema_version != 1 or config.policy != RECONCILIATION_POLICY:
        raise PaperReconciliationError("reconciliation schema or policy is invalid")
    if not 0 < config.money_absolute_tolerance_usd <= 0.01:
        raise PaperReconciliationError("money tolerance must be positive and at most one cent")
    if not 0 < config.return_absolute_tolerance <= 1e-6:
        raise PaperReconciliationError("return tolerance is outside the safe range")
    return config


def _load_shadow_rules(path: Path) -> _ShadowRules:
    required = {
        "schema_version",
        "policy",
        "initial_notional_usd",
        "entry_fee_bps",
        "buy_slippage_bps",
        "minimum_positions",
        "maximum_position_weight",
        "allow_short",
        "allow_leverage",
        "currency",
    }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or set(payload) != required:
            raise ValueError("fields do not match the shadow schema")
        if payload["policy"] != EXPECTED_SHADOW_POLICY:
            raise ValueError("shadow policy is not paper-only")
        if payload["allow_short"] is not False or payload["allow_leverage"] is not False:
            raise ValueError("shorting and leverage must remain disabled")
        rules = _ShadowRules(
            initial_notional_usd=float(payload["initial_notional_usd"]),
            entry_fee_bps=float(payload["entry_fee_bps"]),
            buy_slippage_bps=float(payload["buy_slippage_bps"]),
            minimum_positions=int(payload["minimum_positions"]),
            maximum_position_weight=float(payload["maximum_position_weight"]),
            currency=str(payload["currency"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise PaperReconciliationError(f"invalid shadow rules {path}: {exc}") from exc
    return rules


def _read_shadow_events(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    events: list[dict[str, object]] = []
    previous_hash: str | None = None
    identifiers: set[str] = set()
    for line_number, line in enumerate(path.read_text("utf-8").splitlines(), start=1):
        if not line.strip():
            raise PaperReconciliationError("blank line in shadow ledger")
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PaperReconciliationError("invalid shadow ledger JSON") from exc
        if not isinstance(event, dict):
            raise PaperReconciliationError("shadow event is not an object")
        if event.get("sequence") != line_number:
            raise PaperReconciliationError("shadow sequence is not contiguous")
        if event.get("previous_event_hash") != previous_hash:
            raise PaperReconciliationError("shadow chain link is invalid")
        if event.get("event_hash") != _event_hash(event):
            raise PaperReconciliationError("shadow event hash is invalid")
        if event.get("policy") != EXPECTED_SHADOW_POLICY:
            raise PaperReconciliationError("shadow policy is invalid")
        if any(
            (
                event.get("broker_connected") is not False,
                event.get("credentials_used") is not False,
                event.get("orders_sent") != 0,
                event.get("live_trading") is not False,
            )
        ):
            raise PaperReconciliationError("shadow no-broker invariant is violated")
        identifier = str(event.get("event_id", ""))
        if not identifier or identifier in identifiers:
            raise PaperReconciliationError("shadow event identifier is invalid or duplicated")
        identifiers.add(identifier)
        previous_hash = str(event["event_hash"])
        events.append(event)
    return events


def _reconstruct_accounts(
    events: list[dict[str, object]],
    *,
    rules: _ShadowRules,
    config: PaperReconciliationConfig,
) -> list[dict[str, object]]:
    accounts: dict[str, dict[str, object]] = {}
    for event in events:
        account_id = str(event.get("account_id", ""))
        forecast_id = str(event.get("forecast_id", ""))
        event_type = str(event.get("event_type", ""))
        payload = event.get("payload")
        if not account_id or not forecast_id or not isinstance(payload, dict):
            raise PaperReconciliationError("shadow event identity or payload is invalid")
        if event_type == "account_opened":
            if account_id in accounts:
                raise PaperReconciliationError("account was opened twice")
            initial = float(payload.get("initial_notional_usd", -1))
            if not _close(initial, rules.initial_notional_usd, config.money_absolute_tolerance_usd):
                raise PaperReconciliationError("account opening notional differs from policy")
            if payload.get("currency") != rules.currency:
                raise PaperReconciliationError("account opening currency differs from policy")
            accounts[account_id] = {
                "account_id": account_id,
                "forecast_id": forecast_id,
                "status": "awaiting_entry",
                "opened_as_of": event["occurred_as_of"],
                "entry_date": None,
                "valuation_date": None,
                "initial_notional_usd": initial,
                "cash_usd": initial,
                "positions": [],
                "nav_usd": initial,
                "total_return": 0.0,
                "currency": rules.currency,
                "reconciled": True,
                "broker_connected": False,
                "orders_sent": 0,
                "investment_ready": False,
                "live_trading": False,
            }
            continue
        account = accounts.get(account_id)
        if account is None or account["forecast_id"] != forecast_id:
            raise PaperReconciliationError("event has no matching opened account")
        if account["status"] == "closed":
            raise PaperReconciliationError("event follows account closure")
        if event_type == "account_closed":
            # Independent rule: closure only changes status; cash, positions and NAV stay frozen.
            if payload.get("reason") not in ("matured", "expired_incomplete", "retired_by_owner"):
                raise PaperReconciliationError("account closure reason is invalid")
            account["status"] = "closed"
            continue
        if event_type == "entry_simulated":
            _apply_entry(account, event=event, payload=payload, rules=rules, config=config)
        elif event_type == "valuation":
            _apply_valuation(account, payload=payload, rules=rules, config=config)
        else:
            raise PaperReconciliationError(f"unknown shadow event type: {event_type}")
    return [accounts[key] for key in sorted(accounts)]


def _apply_entry(
    account: dict[str, object],
    *,
    event: dict[str, object],
    payload: dict[str, object],
    rules: _ShadowRules,
    config: PaperReconciliationConfig,
) -> None:
    if account["status"] != "awaiting_entry":
        raise PaperReconciliationError("duplicate simulated entry")
    fills = payload.get("fills")
    if not isinstance(fills, list) or len(fills) < rules.minimum_positions:
        raise PaperReconciliationError("simulated entry has insufficient fills")
    symbols: set[str] = set()
    gross = 0.0
    fees = 0.0
    weights = 0.0
    for fill in fills:
        if not isinstance(fill, dict):
            raise PaperReconciliationError("simulated fill is invalid")
        symbol = str(fill.get("symbol", ""))
        weight = float(fill.get("target_weight", 0))
        units = float(fill.get("units", 0))
        reference_price = float(fill.get("reference_price", 0))
        fill_price = float(fill.get("simulated_fill_price", 0))
        fill_gross = float(fill.get("gross_notional_usd", -1))
        fill_fee = float(fill.get("fee_usd", -1))
        if not symbol or symbol in symbols or units <= 0 or reference_price <= 0:
            raise PaperReconciliationError("simulated fill identity or quantity is invalid")
        if not 0 < weight <= rules.maximum_position_weight:
            raise PaperReconciliationError("simulated fill violates position limit")
        expected_price = reference_price * (1 + rules.buy_slippage_bps / 10_000)
        if not _close(fill_price, expected_price, config.money_absolute_tolerance_usd):
            raise PaperReconciliationError("simulated fill slippage does not reconcile")
        if not _close(fill_gross, units * fill_price, config.money_absolute_tolerance_usd):
            raise PaperReconciliationError("simulated fill notional does not reconcile")
        expected_fee = fill_gross * rules.entry_fee_bps / 10_000
        if not _close(fill_fee, expected_fee, config.money_absolute_tolerance_usd):
            raise PaperReconciliationError("simulated fill fee does not reconcile")
        symbols.add(symbol)
        weights += weight
        gross += fill_gross
        fees += fill_fee
    if weights > 1 + 1e-9:
        raise PaperReconciliationError("simulated entry implies leverage")
    for field, actual in (("gross_notional_usd", gross), ("fees_usd", fees)):
        if not _close(float(payload.get(field, -1)), actual, config.money_absolute_tolerance_usd):
            raise PaperReconciliationError(f"simulated entry {field} does not reconcile")
    cash = rules.initial_notional_usd - gross - fees
    if not _close(
        float(payload.get("cash_after_usd", -1)),
        cash,
        config.money_absolute_tolerance_usd,
    ):
        raise PaperReconciliationError("simulated entry cash does not reconcile")
    account.update(
        {
            "status": "active",
            "entry_date": event["occurred_as_of"],
            "cash_usd": float(payload["cash_after_usd"]),
            "positions": fills,
        }
    )


def _apply_valuation(
    account: dict[str, object],
    *,
    payload: dict[str, object],
    rules: _ShadowRules,
    config: PaperReconciliationConfig,
) -> None:
    positions = account["positions"]
    marks = payload.get("marks")
    if account["status"] != "active" or not isinstance(positions, list):
        raise PaperReconciliationError("valuation precedes simulated entry")
    if not isinstance(marks, list):
        raise PaperReconciliationError("valuation marks are invalid")
    mark_by_symbol: dict[str, dict[str, object]] = {}
    for mark in marks:
        if not isinstance(mark, dict):
            raise PaperReconciliationError("valuation mark is invalid")
        symbol = str(mark.get("symbol", ""))
        if not symbol or symbol in mark_by_symbol:
            raise PaperReconciliationError("valuation mark is duplicated")
        mark_by_symbol[symbol] = mark
    if set(mark_by_symbol) != {str(position["symbol"]) for position in positions}:
        raise PaperReconciliationError("valuation symbols differ from open positions")
    position_value = 0.0
    for position in positions:
        mark = mark_by_symbol[str(position["symbol"])]
        price = float(mark.get("price", 0))
        value = float(position["units"]) * price
        if price <= 0 or not _close(
            float(mark.get("market_value_usd", -1)),
            value,
            config.money_absolute_tolerance_usd,
        ):
            raise PaperReconciliationError("valuation mark does not reconcile")
        position_value += value
    if not _close(
        float(payload.get("positions_value_usd", -1)),
        position_value,
        config.money_absolute_tolerance_usd,
    ):
        raise PaperReconciliationError("valuation position total does not reconcile")
    cash = float(account["cash_usd"])
    if not _close(
        float(payload.get("cash_usd", -1)), cash, config.money_absolute_tolerance_usd
    ):
        raise PaperReconciliationError("valuation cash does not reconcile")
    nav = cash + position_value
    total_return = nav / rules.initial_notional_usd - 1
    if not _close(
        float(payload.get("nav_usd", -1)), nav, config.money_absolute_tolerance_usd
    ):
        raise PaperReconciliationError("valuation NAV does not reconcile")
    if not _close(
        float(payload.get("total_return", -1)),
        total_return,
        config.return_absolute_tolerance,
    ):
        raise PaperReconciliationError("valuation return does not reconcile")
    account.update(
        {
            "valuation_date": payload["valuation_date"],
            "nav_usd": nav,
            "total_return": total_return,
        }
    )


def _select_shadow_artifact(runtime_root: Path, *, shadow_run_id: str | None) -> Path | None:
    root = runtime_root / "artifacts" / "shadow"
    if shadow_run_id:
        candidate = root / shadow_run_id
        if not candidate.is_dir():
            raise PaperReconciliationError(f"shadow artifact does not exist: {shadow_run_id}")
        return candidate
    candidates = sorted(path for path in root.glob("shadow-*") if path.is_dir())
    return candidates[-1] if candidates else None


def _read_verified_shadow_artifact(
    directory: Path,
) -> tuple[dict[str, object], list[dict[str, object]]]:
    manifest = _read_json(directory / "manifest.json")
    if not isinstance(manifest, dict):
        raise PaperReconciliationError("shadow manifest root is invalid")
    hashes = manifest.get("artifact_sha256")
    if not isinstance(hashes, dict):
        raise PaperReconciliationError("shadow manifest has no checksums")
    for name, expected in hashes.items():
        path = directory / str(name)
        if not path.is_file() or _file_sha256(path) != expected:
            raise PaperReconciliationError(f"shadow artifact checksum failed: {name}")
    summary = _read_json(directory / "summary.json")
    accounts = _read_json(directory / "accounts.json")
    if not isinstance(summary, dict):
        raise PaperReconciliationError("shadow summary root is invalid")
    if not isinstance(accounts, list) or not all(isinstance(row, dict) for row in accounts):
        raise PaperReconciliationError("shadow reported accounts are invalid")
    return summary, accounts


def _compare_accounts(
    expected: list[dict[str, object]],
    actual: list[dict[str, object]],
    *,
    money_tolerance: float,
    return_tolerance: float,
) -> list[dict[str, object]]:
    discrepancies: list[dict[str, object]] = []
    expected_by_id = {str(row["account_id"]): row for row in expected}
    actual_by_id = {str(row["account_id"]): row for row in actual}
    for account_id in sorted(set(expected_by_id) | set(actual_by_id)):
        expected_row = expected_by_id.get(account_id)
        actual_row = actual_by_id.get(account_id)
        if expected_row is None or actual_row is None:
            discrepancies.append(
                {
                    "code": "account_set_mismatch",
                    "account_id": account_id,
                    "field": None,
                    "expected": expected_row is not None,
                    "actual": actual_row is not None,
                }
            )
            continue
        for field in ("forecast_id", "status", "entry_date", "valuation_date", "currency"):
            if expected_row.get(field) != actual_row.get(field):
                discrepancies.append(
                    _difference(account_id, field, expected_row.get(field), actual_row.get(field))
                )
        for field in ("initial_notional_usd", "cash_usd", "nav_usd"):
            if not _numeric_equal(
                expected_row.get(field), actual_row.get(field), money_tolerance
            ):
                discrepancies.append(
                    _difference(account_id, field, expected_row.get(field), actual_row.get(field))
                )
        if not _numeric_equal(
            expected_row.get("total_return"),
            actual_row.get("total_return"),
            return_tolerance,
        ):
            discrepancies.append(
                _difference(
                    account_id,
                    "total_return",
                    expected_row.get("total_return"),
                    actual_row.get("total_return"),
                )
            )
        if _hash_json(expected_row.get("positions")) != _hash_json(actual_row.get("positions")):
            discrepancies.append(
                _difference(
                    account_id,
                    "positions",
                    _hash_json(expected_row.get("positions")),
                    _hash_json(actual_row.get("positions")),
                )
            )
    return discrepancies


def _difference(
    account_id: str, field: str | None, expected: object, actual: object
) -> dict[str, object]:
    return {
        "code": "reported_account_mismatch",
        "account_id": account_id,
        "field": field,
        "expected": expected,
        "actual": actual,
    }


def _numeric_equal(expected: object, actual: object, tolerance: float) -> bool:
    try:
        return _close(float(expected), float(actual), tolerance)
    except (TypeError, ValueError):
        return False


def _close(left: float, right: float, tolerance: float) -> bool:
    return math.isfinite(left) and math.isfinite(right) and math.isclose(
        left, right, rel_tol=0, abs_tol=tolerance
    )


def _event_hash(event: dict[str, object]) -> str:
    return _hash_json({key: value for key, value in event.items() if key != "event_hash"})


def _hash_json(payload: object) -> str:
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _read_json(path: Path) -> dict[str, object] | list[dict[str, object]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PaperReconciliationError(f"cannot read JSON artifact {path}: {exc}") from exc
    if not isinstance(payload, (dict, list)):
        raise PaperReconciliationError(f"JSON artifact has invalid root: {path}")
    return payload


def _check(identifier: str, passed: bool) -> dict[str, object]:
    return {"id": identifier, "passed": passed, "blocking": True}


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )
