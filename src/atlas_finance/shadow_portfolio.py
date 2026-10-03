from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from atlas_finance.market_calendar import MarketCalendarError, due_market_dates
from atlas_finance.quant.forward_validation import (
    ForwardValidationError,
    read_forward_records,
)
from atlas_finance.storage import Warehouse

SHADOW_POLICY = "paper_only_no_broker_no_orders"


class ShadowPortfolioError(RuntimeError):
    """Raised when the paper-only portfolio cannot be updated safely."""


@dataclass(frozen=True)
class ShadowPortfolioConfig:
    schema_version: int
    policy: str
    initial_notional_usd: float
    entry_fee_bps: float
    buy_slippage_bps: float
    minimum_positions: int
    maximum_position_weight: float
    allow_short: bool
    allow_leverage: bool
    currency: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class ShadowPortfolioOutcome:
    run_id: str
    artifact_dir: Path
    payload: dict[str, object]
    events_appended: tuple[dict[str, object], ...]


def load_shadow_portfolio_config(path: Path) -> ShadowPortfolioConfig:
    expected = {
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
        if not isinstance(payload, dict):
            raise TypeError("root must be an object")
        unknown = set(payload) - expected
        missing = expected - set(payload)
        if unknown:
            raise ValueError(f"unknown fields: {', '.join(sorted(unknown))}")
        if missing:
            raise ValueError(f"missing fields: {', '.join(sorted(missing))}")
        config = ShadowPortfolioConfig(
            schema_version=int(payload["schema_version"]),
            policy=str(payload["policy"]),
            initial_notional_usd=float(payload["initial_notional_usd"]),
            entry_fee_bps=float(payload["entry_fee_bps"]),
            buy_slippage_bps=float(payload["buy_slippage_bps"]),
            minimum_positions=int(payload["minimum_positions"]),
            maximum_position_weight=float(payload["maximum_position_weight"]),
            allow_short=bool(payload["allow_short"]),
            allow_leverage=bool(payload["allow_leverage"]),
            currency=str(payload["currency"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise ShadowPortfolioError(f"invalid shadow-portfolio config {path}: {exc}") from exc
    _validate_config(config)
    return config


def update_shadow_portfolios(
    runtime_root: Path,
    *,
    as_of: date,
    config_path: Path,
    now: datetime | None = None,
) -> ShadowPortfolioOutcome:
    runtime_root = runtime_root.resolve()
    observed_at = now or datetime.now(UTC)
    if observed_at.tzinfo is None:
        raise ShadowPortfolioError("now must be timezone-aware")
    observed_at = observed_at.astimezone(UTC)
    config = load_shadow_portfolio_config(config_path)
    forward_path = runtime_root / "state" / "quant_forward_validation.jsonl"
    try:
        forecasts = read_forward_records(forward_path)
    except (ForwardValidationError, OSError) as exc:
        raise ShadowPortfolioError(f"cannot trust the forward ledger: {exc}") from exc
    ledger_path = runtime_root / "state" / "shadow_portfolio.jsonl"
    events = _load_event_ledger(ledger_path)
    proposed = list(events)
    appended: list[dict[str, object]] = []
    warehouse = Warehouse(
        runtime_root / "data" / "atlas.duckdb", read_only=True, observed_before=observed_at
    )
    if forecasts and not warehouse.path.is_file():
        raise ShadowPortfolioError("the analytical warehouse is unavailable")
    from atlas_finance.forward_quarantine import ForwardQuarantineError, quarantined_forecasts
    from atlas_finance.paper_lifecycle import (
        CLOSE_EVENT,
        PaperLifecycleError,
        eligible_dates_by_forecast,
        planned_closure,
        sibling_lifecycle_config,
    )

    try:
        quarantined = quarantined_forecasts(runtime_root, forecasts)
        lifecycle = sibling_lifecycle_config(config_path)
        eligible_by_forecast = (
            eligible_dates_by_forecast(runtime_root, events) if lifecycle is not None else {}
        )
    except (ForwardQuarantineError, PaperLifecycleError, RuntimeError, ValueError) as exc:
        raise ShadowPortfolioError(f"cannot trust quarantine or lifecycle evidence: {exc}") from exc

    for forecast in forecasts:
        forecast_id = str(forecast["forecast_id"])
        if forecast_id in quarantined:
            # Sealed, visible and excluded: an owner-signed quarantine never opens an account.
            continue
        _validate_forecast(forecast, config=config)
        account_id = _account_id(forecast_id)
        account_events = [event for event in proposed if event["account_id"] == account_id]
        if any(event["event_type"] == CLOSE_EVENT for event in account_events):
            continue
        opened = next(
            (event for event in account_events if event["event_type"] == "account_opened"),
            None,
        )
        if opened is None:
            opened = _new_event(
                proposed,
                event_type="account_opened",
                account_id=account_id,
                forecast_id=forecast_id,
                occurred_as_of=date.fromisoformat(str(forecast["issued_as_of"])),
                payload={
                    "initial_notional_usd": config.initial_notional_usd,
                    "currency": config.currency,
                    "strategy_id": forecast["strategy_id"],
                    "source_decision_date": forecast["source_decision_date"],
                    "target_holdings": forecast["holdings"],
                },
            )
            proposed.append(opened)
            appended.append(opened)
            account_events.append(opened)

        filled = next(
            (event for event in account_events if event["event_type"] == "entry_simulated"),
            None,
        )
        issued_as_of = date.fromisoformat(str(forecast["issued_as_of"]))
        symbols = [str(holding["symbol"]) for holding in forecast["holdings"]]
        histories = _price_histories(warehouse, symbols=symbols, as_of=as_of)
        if filled is None:
            entry_date = _common_date(histories, after=issued_as_of, latest=False)
            if entry_date is not None:
                fill_payload = _build_fill_payload(
                    forecast,
                    histories=histories,
                    entry_date=entry_date,
                    config=config,
                )
                filled = _new_event(
                    proposed,
                    event_type="entry_simulated",
                    account_id=account_id,
                    forecast_id=forecast_id,
                    occurred_as_of=entry_date,
                    payload=fill_payload,
                )
                proposed.append(filled)
                appended.append(filled)
                account_events.append(filled)

        if filled is not None and lifecycle is not None:
            entry_date = date.fromisoformat(str(filled["occurred_as_of"]))
            try:
                due_dates = due_market_dates(after=entry_date, as_of=as_of, now=observed_at)
            except MarketCalendarError as exc:
                raise ShadowPortfolioError(f"cannot evaluate account lifecycle: {exc}") from exc
            closure = planned_closure(
                eligible_dates=eligible_by_forecast.get(forecast_id, set()),
                due_dates=due_dates,
                config=lifecycle,
            )
            if closure is not None:
                closed = _new_event(
                    proposed,
                    event_type=CLOSE_EVENT,
                    account_id=account_id,
                    forecast_id=forecast_id,
                    occurred_as_of=as_of,
                    payload={**closure, "lifecycle_policy": lifecycle.policy},
                )
                proposed.append(closed)
                appended.append(closed)
                continue

        if filled is not None:
            entry_date = date.fromisoformat(str(filled["occurred_as_of"]))
            valuation_date = _common_date(histories, after=entry_date, latest=True, inclusive=True)
            if valuation_date is not None:
                valuation_payload = _build_valuation_payload(
                    filled,
                    histories=histories,
                    valuation_date=valuation_date,
                    config=config,
                )
                same_cut = [
                    event
                    for event in account_events
                    if event["event_type"] == "valuation"
                    and event["occurred_as_of"] == as_of.isoformat()
                ]
                valuation_identity = _hash_json(valuation_payload)
                if same_cut and not any(
                    event["payload"].get("valuation_identity") == valuation_identity
                    for event in same_cut
                    if isinstance(event["payload"], dict)
                ):
                    raise ShadowPortfolioError(
                        "a different shadow valuation already exists for this as-of date"
                    )
                if not same_cut:
                    valuation_payload["valuation_identity"] = valuation_identity
                    valued = _new_event(
                        proposed,
                        event_type="valuation",
                        account_id=account_id,
                        forecast_id=forecast_id,
                        occurred_as_of=as_of,
                        payload=valuation_payload,
                    )
                    proposed.append(valued)
                    appended.append(valued)

    accounts = reconcile_shadow_events(proposed, config=config)
    if appended:
        _commit_event_ledger(ledger_path, events, appended)
    chain_tip = proposed[-1]["event_hash"] if proposed else None
    run_id = f"shadow-{observed_at.strftime('%Y%m%dT%H%M%S%fZ')}-{str(chain_tip or 'empty')[:8]}"
    active = sum(account["status"] == "active" for account in accounts)
    pending = sum(account["status"] == "awaiting_entry" for account in accounts)
    closed_accounts = sum(account["status"] == "closed" for account in accounts)
    payload: dict[str, object] = {
        "schema_version": 1,
        "run_id": run_id,
        "status": "tracking" if accounts else "empty",
        "policy": config.policy,
        "as_of": as_of.isoformat(),
        "generated_at": observed_at.isoformat(),
        "forecasts_seen": len(forecasts),
        "accounts": len(accounts),
        "active_accounts": active,
        "awaiting_entry_accounts": pending,
        "closed_accounts": closed_accounts,
        "quarantined_forecasts": len(quarantined),
        "ledger_events": len(proposed),
        "events_appended": len(appended),
        "chain_verified": True,
        "chain_tip": chain_tip,
        "initial_notional_usd": config.initial_notional_usd,
        "entry_fee_bps": config.entry_fee_bps,
        "buy_slippage_bps": config.buy_slippage_bps,
        "currency": config.currency,
        "broker_connected": False,
        "credentials_used": False,
        "orders_sent": 0,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    artifact_dir = runtime_root / "artifacts" / "shadow" / run_id
    artifact_dir.mkdir(parents=True, exist_ok=False)
    _write_json(artifact_dir / "summary.json", payload)
    _write_json(artifact_dir / "accounts.json", accounts)
    _write_json(artifact_dir / "events_appended.json", appended)
    audit = _audit_shadow(payload, accounts=accounts)
    _write_json(artifact_dir / "audit.json", audit)
    _write_json(artifact_dir / "config.json", config.to_dict())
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
    return ShadowPortfolioOutcome(run_id, artifact_dir, payload, tuple(appended))


def reconcile_shadow_events(
    events: list[dict[str, object]], *, config: ShadowPortfolioConfig
) -> list[dict[str, object]]:
    accounts: dict[str, dict[str, object]] = {}
    for event in events:
        account_id = str(event["account_id"])
        event_type = str(event["event_type"])
        payload = event["payload"]
        if not isinstance(payload, dict):
            raise ShadowPortfolioError("shadow event payload must be an object")
        if event_type == "account_opened":
            if account_id in accounts:
                raise ShadowPortfolioError("shadow account was opened more than once")
            accounts[account_id] = {
                "account_id": account_id,
                "forecast_id": event["forecast_id"],
                "status": "awaiting_entry",
                "opened_as_of": event["occurred_as_of"],
                "entry_date": None,
                "valuation_date": None,
                "initial_notional_usd": payload["initial_notional_usd"],
                "cash_usd": payload["initial_notional_usd"],
                "positions": [],
                "nav_usd": payload["initial_notional_usd"],
                "total_return": 0.0,
                "currency": payload["currency"],
                "closed_as_of": None,
                "close_reason": None,
                "reconciled": True,
                "broker_connected": False,
                "orders_sent": 0,
                "investment_ready": False,
                "live_trading": False,
            }
            continue
        account = accounts.get(account_id)
        if account is None:
            raise ShadowPortfolioError("shadow event precedes account opening")
        if account["status"] == "closed":
            raise ShadowPortfolioError("shadow event follows account closure")
        if event_type == "account_closed":
            if payload.get("reason") not in {"matured", "expired_incomplete", "retired_by_owner"}:
                raise ShadowPortfolioError("shadow account closure reason is invalid")
            account.update(
                {
                    "status": "closed",
                    "closed_as_of": payload.get("close_date"),
                    "close_reason": payload["reason"],
                }
            )
            continue
        if event_type == "entry_simulated":
            if account["status"] != "awaiting_entry":
                raise ShadowPortfolioError("shadow account has duplicate simulated entry")
            fills = payload.get("fills")
            if not isinstance(fills, list) or not fills:
                raise ShadowPortfolioError("simulated entry has no fills")
            gross = sum(float(fill["gross_notional_usd"]) for fill in fills)
            fees = sum(float(fill["fee_usd"]) for fill in fills)
            expected_cash = config.initial_notional_usd - gross - fees
            if not math.isclose(expected_cash, float(payload["cash_after_usd"]), abs_tol=1e-8):
                raise ShadowPortfolioError("simulated entry cash does not reconcile")
            account.update(
                {
                    "status": "active",
                    "entry_date": event["occurred_as_of"],
                    "cash_usd": float(payload["cash_after_usd"]),
                    "positions": fills,
                }
            )
            continue
        if event_type == "valuation":
            positions = account["positions"]
            marks = payload.get("marks")
            if account["status"] != "active" or not isinstance(positions, list):
                raise ShadowPortfolioError("valuation precedes simulated entry")
            if not isinstance(marks, list):
                raise ShadowPortfolioError("valuation marks must be an array")
            mark_by_symbol = {str(mark["symbol"]): mark for mark in marks}
            position_value = 0.0
            for position in positions:
                mark = mark_by_symbol.get(str(position["symbol"]))
                if mark is None:
                    raise ShadowPortfolioError("valuation is missing a position mark")
                position_value += float(position["units"]) * float(mark["price"])
            expected_nav = float(account["cash_usd"]) + position_value
            if not math.isclose(expected_nav, float(payload["nav_usd"]), abs_tol=1e-7):
                raise ShadowPortfolioError("shadow NAV does not reconcile")
            expected_return = expected_nav / config.initial_notional_usd - 1.0
            if not math.isclose(expected_return, float(payload["total_return"]), abs_tol=1e-10):
                raise ShadowPortfolioError("shadow total return does not reconcile")
            account.update(
                {
                    "valuation_date": payload["valuation_date"],
                    "nav_usd": expected_nav,
                    "total_return": expected_return,
                }
            )
            continue
        raise ShadowPortfolioError(f"unknown shadow event type: {event_type}")
    return [accounts[key] for key in sorted(accounts)]


def _price_histories(
    warehouse: Warehouse, *, symbols: list[str], as_of: date
) -> dict[str, dict[date, dict[str, object]]]:
    histories: dict[str, dict[date, dict[str, object]]] = {}
    for symbol in symbols:
        frame = warehouse.load_market_prices(symbol, as_of=as_of.isoformat())
        rows: dict[date, dict[str, object]] = {}
        for row in frame.iter_rows(named=True):
            day = row["date"]
            price = row["adjusted_close"]
            if not isinstance(day, date) or price is None or float(price) <= 0:
                continue
            if str(row["currency"]) != "USD":
                raise ShadowPortfolioError(f"unsupported market currency for {symbol}")
            rows[day] = {
                "symbol": symbol,
                "date": day,
                "price": float(price),
                "source_hash": str(row["source_hash"]),
                "provider": str(row["provider"]),
            }
        histories[symbol] = rows
    return histories


def _common_date(
    histories: dict[str, dict[date, dict[str, object]]],
    *,
    after: date,
    latest: bool,
    inclusive: bool = False,
) -> date | None:
    if not histories or any(not rows for rows in histories.values()):
        return None
    common = set.intersection(*(set(rows) for rows in histories.values()))
    eligible = [day for day in common if day >= after if inclusive or day > after]
    if not eligible:
        return None
    return max(eligible) if latest else min(eligible)


def _build_fill_payload(
    forecast: dict[str, object],
    *,
    histories: dict[str, dict[date, dict[str, object]]],
    entry_date: date,
    config: ShadowPortfolioConfig,
) -> dict[str, object]:
    holdings = forecast["holdings"]
    assert isinstance(holdings, list)
    fee_rate = config.entry_fee_bps / 10_000.0
    slippage_rate = config.buy_slippage_bps / 10_000.0
    investable = config.initial_notional_usd / (1.0 + fee_rate)
    fills: list[dict[str, object]] = []
    for holding in holdings:
        assert isinstance(holding, dict)
        symbol = str(holding["symbol"])
        weight = float(holding["target_weight"])
        mark = histories[symbol][entry_date]
        reference_price = float(mark["price"])
        fill_price = reference_price * (1.0 + slippage_rate)
        gross = investable * weight
        fee = gross * fee_rate
        fills.append(
            {
                "symbol": symbol,
                "target_weight": weight,
                "units": gross / fill_price,
                "reference_price": reference_price,
                "simulated_fill_price": fill_price,
                "gross_notional_usd": gross,
                "fee_usd": fee,
                "source_hash": mark["source_hash"],
                "provider": mark["provider"],
            }
        )
    gross_total = sum(float(fill["gross_notional_usd"]) for fill in fills)
    fee_total = sum(float(fill["fee_usd"]) for fill in fills)
    return {
        "entry_date": entry_date.isoformat(),
        "fills": fills,
        "gross_notional_usd": gross_total,
        "fees_usd": fee_total,
        "cash_after_usd": config.initial_notional_usd - gross_total - fee_total,
        "entry_fee_bps": config.entry_fee_bps,
        "buy_slippage_bps": config.buy_slippage_bps,
        "source_fingerprint": _hash_json([(fill["symbol"], fill["source_hash"]) for fill in fills]),
        "broker_connected": False,
        "orders_sent": 0,
    }


def _build_valuation_payload(
    entry_event: dict[str, object],
    *,
    histories: dict[str, dict[date, dict[str, object]]],
    valuation_date: date,
    config: ShadowPortfolioConfig,
) -> dict[str, object]:
    payload = entry_event["payload"]
    assert isinstance(payload, dict)
    fills = payload["fills"]
    assert isinstance(fills, list)
    marks: list[dict[str, object]] = []
    position_value = 0.0
    for fill in fills:
        assert isinstance(fill, dict)
        symbol = str(fill["symbol"])
        mark = histories[symbol][valuation_date]
        value = float(fill["units"]) * float(mark["price"])
        position_value += value
        marks.append(
            {
                "symbol": symbol,
                "price": mark["price"],
                "market_value_usd": value,
                "source_hash": mark["source_hash"],
                "provider": mark["provider"],
            }
        )
    cash = float(payload["cash_after_usd"])
    nav = cash + position_value
    return {
        "valuation_date": valuation_date.isoformat(),
        "marks": marks,
        "cash_usd": cash,
        "positions_value_usd": position_value,
        "nav_usd": nav,
        "total_return": nav / config.initial_notional_usd - 1.0,
        "source_fingerprint": _hash_json([(mark["symbol"], mark["source_hash"]) for mark in marks]),
        "broker_connected": False,
        "orders_sent": 0,
    }


def _validate_forecast(forecast: dict[str, object], *, config: ShadowPortfolioConfig) -> None:
    holdings = forecast.get("holdings")
    if not isinstance(holdings, list) or len(holdings) < config.minimum_positions:
        raise ShadowPortfolioError("forward forecast has insufficient shadow positions")
    weights: list[float] = []
    symbols: set[str] = set()
    for holding in holdings:
        if not isinstance(holding, dict):
            raise ShadowPortfolioError("forward holding must be an object")
        symbol = str(holding.get("symbol", ""))
        weight = float(holding.get("target_weight", 0.0))
        if not symbol or symbol in symbols:
            raise ShadowPortfolioError("forward holdings contain an invalid or duplicate symbol")
        if weight <= 0 or weight > config.maximum_position_weight:
            raise ShadowPortfolioError("forward holding violates the shadow weight limit")
        symbols.add(symbol)
        weights.append(weight)
    total = sum(weights)
    if total > 1.0 + 1e-9:
        raise ShadowPortfolioError("forward holdings imply leverage")
    if forecast.get("live_trading") is not False or forecast.get("recommendation") is not None:
        raise ShadowPortfolioError("forward forecast violates research-only invariants")


def _new_event(
    existing: list[dict[str, object]],
    *,
    event_type: str,
    account_id: str,
    forecast_id: str,
    occurred_as_of: date,
    payload: dict[str, object],
) -> dict[str, object]:
    previous_hash = str(existing[-1]["event_hash"]) if existing else None
    identity = {
        "event_type": event_type,
        "account_id": account_id,
        "forecast_id": forecast_id,
        "occurred_as_of": occurred_as_of.isoformat(),
        "payload": payload,
    }
    event: dict[str, object] = {
        "schema_version": 1,
        "sequence": len(existing) + 1,
        "event_id": f"shadow-event-{_hash_json(identity)[:16]}",
        **identity,
        "previous_event_hash": previous_hash,
        "policy": SHADOW_POLICY,
        "broker_connected": False,
        "credentials_used": False,
        "orders_sent": 0,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    event["event_hash"] = _event_hash(event)
    return event


def _load_event_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    events: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            raise ShadowPortfolioError(f"blank line in shadow ledger at {line_number}")
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ShadowPortfolioError(f"invalid shadow JSON at line {line_number}") from exc
        if not isinstance(event, dict) or event.get("sequence") != line_number:
            raise ShadowPortfolioError("shadow ledger sequence is not contiguous")
        if event.get("previous_event_hash") != previous_hash:
            raise ShadowPortfolioError("shadow ledger chain link is invalid")
        if event.get("event_hash") != _event_hash(event):
            raise ShadowPortfolioError("shadow ledger event hash is invalid")
        if event.get("policy") != SHADOW_POLICY:
            raise ShadowPortfolioError("shadow ledger policy is invalid")
        if (
            event.get("broker_connected") is not False
            or event.get("credentials_used") is not False
            or event.get("orders_sent") != 0
            or event.get("live_trading") is not False
        ):
            raise ShadowPortfolioError("shadow ledger violates no-broker invariants")
        previous_hash = str(event["event_hash"])
        events.append(event)
    if len({event["event_id"] for event in events}) != len(events):
        raise ShadowPortfolioError("shadow ledger contains duplicate event identifiers")
    return events


def _commit_event_ledger(
    path: Path,
    previous: list[dict[str, object]],
    appended: list[dict[str, object]],
) -> None:
    from atlas_finance.ledger_io import append_chained_records

    append_chained_records(
        path,
        previous=previous,
        appended=appended,
        reader=_load_event_ledger,
        hash_key="event_hash",
        error_type=ShadowPortfolioError,
    )


def _audit_shadow(
    summary: dict[str, object], *, accounts: list[dict[str, object]]
) -> dict[str, object]:
    checks = [
        _check("paper_only_policy", summary["policy"] == SHADOW_POLICY),
        _check("broker_disconnected", summary["broker_connected"] is False),
        _check("credentials_absent", summary["credentials_used"] is False),
        _check("orders_never_sent", summary["orders_sent"] == 0),
        _check("ledger_chain_verified", summary["chain_verified"] is True),
        _check("accounts_reconciled", all(account["reconciled"] is True for account in accounts)),
        _check("investment_not_enabled", summary["investment_ready"] is False),
        _check("live_trading_disabled", summary["live_trading"] is False),
    ]
    return {
        "schema_version": 1,
        "status": "complete",
        "blocking_checks_passed": all(check["passed"] for check in checks),
        "checks": checks,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }


def _check(identifier: str, passed: bool) -> dict[str, object]:
    return {"id": identifier, "passed": passed, "blocking": True}


def _account_id(forecast_id: str) -> str:
    return f"shadow-{hashlib.sha256(forecast_id.encode()).hexdigest()[:16]}"


def _event_hash(event: dict[str, object]) -> str:
    return _hash_json({key: value for key, value in event.items() if key != "event_hash"})


def _hash_json(payload: object) -> str:
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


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


def _validate_config(config: ShadowPortfolioConfig) -> None:
    if config.schema_version != 1:
        raise ShadowPortfolioError("shadow schema_version must be 1")
    if config.policy != SHADOW_POLICY:
        raise ShadowPortfolioError(f"shadow policy must be {SHADOW_POLICY}")
    if not math.isfinite(config.initial_notional_usd) or config.initial_notional_usd <= 0:
        raise ShadowPortfolioError("initial_notional_usd must be positive")
    if not 0 <= config.entry_fee_bps <= 100:
        raise ShadowPortfolioError("entry_fee_bps must be between 0 and 100")
    if not 0 <= config.buy_slippage_bps <= 100:
        raise ShadowPortfolioError("buy_slippage_bps must be between 0 and 100")
    if config.minimum_positions < 1 or config.minimum_positions > 50:
        raise ShadowPortfolioError("minimum_positions must be between 1 and 50")
    if not 0 < config.maximum_position_weight <= 1:
        raise ShadowPortfolioError("maximum_position_weight must be in (0, 1]")
    if config.allow_short or config.allow_leverage:
        raise ShadowPortfolioError("shorting and leverage are forbidden in v0.9")
    if config.currency != "USD":
        raise ShadowPortfolioError("v0.9 supports USD only")
