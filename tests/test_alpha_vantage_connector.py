from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import polars as pl
import pytest

from atlas_finance.connectors.alpha_vantage import (
    ADJUSTED_FUNCTION,
    ADJUSTED_PRICE_BASIS,
    API_URL,
    AlphaVantageClient,
    MarketDataConfigurationError,
    MarketDataResponseError,
    MarketDataTransportError,
    MarketSnapshot,
    parse_daily_csv,
)
from atlas_finance.market_quality import validate_market_price_bundle

FIXTURES = Path(__file__).parent / "fixtures" / "market"


def _daily_csv() -> bytes:
    return (FIXTURES / "alpha_vantage_daily.csv").read_bytes()


def _adjusted_daily_csv() -> bytes:
    return (FIXTURES / "alpha_vantage_daily_adjusted.csv").read_bytes()


def _snapshot(raw: bytes) -> MarketSnapshot:
    return MarketSnapshot(
        raw=raw,
        url="https://example.test/daily.csv",
        observed_at="2025-01-09T12:00:00+00:00",
        sha256=hashlib.sha256(raw).hexdigest(),
        path=FIXTURES / "market.csv",
        cache_hit=False,
    )


def test_daily_prices_are_sorted_and_secret_is_not_persisted(tmp_path: Path) -> None:
    secret = "private-test-key"
    calls: list[str] = []

    def transport(url: str, headers: dict[str, str], timeout: float) -> bytes:
        calls.append(url)
        assert f"apikey={secret}" in url
        assert "application/json" in headers["Accept"]
        assert headers["User-Agent"].startswith("Atlas/")
        assert timeout == 4.0
        return _daily_csv()

    client = AlphaVantageClient(tmp_path, api_key=secret, transport=transport, timeout=4.0)
    bundle = client.fetch_daily("aapl")

    assert bundle.symbol == "AAPL"
    assert bundle.prices.get_column("date").is_sorted()
    assert bundle.prices.get_column("close").to_list() == [100.0, 101.0, 103.0, 105.0, 107.0]
    assert secret not in bundle.snapshot.url
    assert bundle.snapshot.url.startswith(API_URL)
    metadata = bundle.snapshot.path.parent / "latest.meta.json"
    assert secret not in metadata.read_text("utf-8")
    assert len(calls) == 1


def test_daily_json_response_is_normalized(tmp_path: Path) -> None:
    raw = (FIXTURES / "alpha_vantage_daily.json").read_bytes()
    bundle = AlphaVantageClient(
        tmp_path,
        api_key="test-key",
        outputsize="compact",
        transport=lambda *_: raw,
    ).fetch_daily("IBM")

    assert bundle.prices.height == 3
    assert bundle.prices.get_column("close").to_list() == [222.0, 224.0, 225.5]
    assert bundle.snapshot.path.suffix == ".json"
    assert "outputsize=compact" in bundle.snapshot.url


def test_adjusted_daily_prices_identify_dividends_and_splits(tmp_path: Path) -> None:
    calls: list[str] = []

    def transport(url: str, *_args: object) -> bytes:
        calls.append(url)
        return _adjusted_daily_csv()

    bundle = AlphaVantageClient(
        tmp_path,
        api_key="test-key",
        adjusted=True,
        transport=transport,
    ).fetch_daily("AAPL")
    quality = validate_market_price_bundle(bundle)

    assert bundle.price_basis == ADJUSTED_PRICE_BASIS
    assert bundle.prices.get_column("adjusted_close").null_count() == 0
    assert quality.is_valid
    assert quality.corporate_actions_identified
    assert quality.dividend_events == 1
    assert quality.split_events == 1
    assert f"function={ADJUSTED_FUNCTION}" in calls[0]
    assert "apikey" not in bundle.snapshot.url


def test_adjusted_daily_json_schema_is_normalized(tmp_path: Path) -> None:
    raw = json.dumps(
        {
            "Time Series (Daily)": {
                "2025-01-08": {
                    "1. open": "100",
                    "2. high": "102",
                    "3. low": "99",
                    "4. close": "101",
                    "5. adjusted close": "25.25",
                    "6. volume": "4000",
                    "7. dividend amount": "0.25",
                    "8. split coefficient": "4.0",
                }
            }
        }
    ).encode()

    bundle = AlphaVantageClient(
        tmp_path,
        api_key="test-key",
        adjusted=True,
        transport=lambda *_: raw,
    ).fetch_daily("AAPL")

    assert bundle.prices.get_column("adjusted_close").to_list() == [25.25]
    assert bundle.prices.get_column("dividend_amount").to_list() == [0.25]
    assert bundle.prices.get_column("split_coefficient").to_list() == [4.0]


def test_verified_cache_supports_offline_reuse_without_a_key(tmp_path: Path) -> None:
    seeded = AlphaVantageClient(
        tmp_path,
        api_key="test-key",
        transport=lambda *_: _daily_csv(),
    ).fetch_daily("AAPL")
    offline = AlphaVantageClient(tmp_path, api_key=None).fetch_daily("AAPL", offline=True)

    assert seeded.snapshot.sha256 == offline.snapshot.sha256
    assert offline.snapshot.cache_hit is True


def test_live_market_request_requires_api_key(tmp_path: Path) -> None:
    client = AlphaVantageClient(tmp_path, api_key=None, transport=lambda *_: _daily_csv())

    with pytest.raises(MarketDataConfigurationError, match="ALPHA_VANTAGE_API_KEY"):
        client.fetch_daily("AAPL")


def test_transport_errors_do_not_expose_api_key(tmp_path: Path) -> None:
    secret = "do-not-print-this-key"

    def failing_transport(url: str, *_args: object) -> bytes:
        raise OSError(url)

    client = AlphaVantageClient(tmp_path, api_key=secret, transport=failing_transport)

    with pytest.raises(MarketDataTransportError) as error:
        client.fetch_daily("AAPL")

    assert secret not in str(error.value)


def test_provider_error_json_is_not_treated_as_csv(tmp_path: Path) -> None:
    error = (FIXTURES / "alpha_vantage_error.json").read_bytes()
    client = AlphaVantageClient(
        tmp_path,
        api_key="test-key",
        transport=lambda *_: error,
    )

    with pytest.raises(MarketDataResponseError, match="rate limit"):
        client.fetch_daily("AAPL")


def test_market_cache_rejects_tampered_csv(tmp_path: Path) -> None:
    snapshot = (
        AlphaVantageClient(
            tmp_path,
            api_key="test-key",
            transport=lambda *_: _daily_csv(),
        )
        .fetch_daily("AAPL")
        .snapshot
    )
    snapshot.path.write_text("timestamp,open,high,low,close,volume\n", encoding="utf-8")

    with pytest.raises(MarketDataResponseError, match="hash verification"):
        AlphaVantageClient(tmp_path, api_key=None).fetch_daily("AAPL", offline=True)


def test_market_quality_reports_lineage_and_temporal_failures(tmp_path: Path) -> None:
    bundle = AlphaVantageClient(
        tmp_path,
        api_key="test-key",
        transport=lambda *_: _daily_csv(),
    ).fetch_daily("AAPL")
    observed_at = "2025-01-09T12:00:00+00:00"
    bundle = replace(
        bundle,
        snapshot=replace(bundle.snapshot, observed_at=observed_at),
        prices=bundle.prices.with_columns(pl.lit(observed_at).alias("observed_at")),
    )
    valid = validate_market_price_bundle(
        bundle,
        now=datetime(2025, 1, 9, 12, tzinfo=UTC),
    )
    future_prices = bundle.prices.with_columns(
        pl.when(pl.col("date") == pl.col("date").max())
        .then(pl.lit(datetime(2030, 1, 2).date()))
        .otherwise(pl.col("date"))
        .alias("date")
    )
    invalid = validate_market_price_bundle(
        replace(bundle, prices=future_prices),
        now=datetime(2025, 1, 9, 12, tzinfo=UTC),
    )
    future_snapshot = validate_market_price_bundle(
        replace(
            bundle,
            snapshot=replace(bundle.snapshot, observed_at="2030-01-02T12:00:00+00:00"),
        ),
        now=datetime(2025, 1, 9, 12, tzinfo=UTC),
    )

    assert valid.is_valid
    assert valid.rows == 5
    assert valid.source_hash_valid
    assert not valid.corporate_actions_identified
    assert not invalid.is_valid
    assert invalid.future_rows == 1
    assert not future_snapshot.is_valid
    assert future_snapshot.snapshot_future_dated


def test_market_cache_rejects_invalid_observation_time(tmp_path: Path) -> None:
    bundle = AlphaVantageClient(
        tmp_path,
        api_key="test-key",
        transport=lambda *_: _daily_csv(),
    ).fetch_daily("AAPL")
    metadata_path = bundle.snapshot.path.parent / "latest.meta.json"
    metadata = json.loads(metadata_path.read_text("utf-8"))
    metadata["observed_at"] = "not-a-time"
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

    with pytest.raises(MarketDataResponseError, match="invalid observed_at"):
        AlphaVantageClient(tmp_path, api_key=None).fetch_daily("AAPL", offline=False)


def test_market_cache_freshness_uses_observation_time(tmp_path: Path) -> None:
    calls = 0

    def transport(*_args: object) -> bytes:
        nonlocal calls
        calls += 1
        return _daily_csv()

    client = AlphaVantageClient(tmp_path, api_key="test-key", transport=transport)
    client.fetch_daily("AAPL")
    client.fetch_daily("AAPL")

    assert calls == 1


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b"\xff", "non-UTF-8"),
        (b"timestamp,open,close\n2025-01-02,1,1\n", "missing required"),
        (
            b"timestamp,open,high,low,close,volume\n02/01/2025,1,1,1,1,1\n",
            "invalid value",
        ),
        (
            b"timestamp,open,high,low,close,volume\n2025-01-02,nope,1,1,1,1\n",
            "invalid value",
        ),
        (b"timestamp,open,high,low,close,volume\n", "no daily price rows"),
        (
            b"timestamp,open,high,low,close,volume\n2025-01-02,1,1,1,1,1.5\n",
            "invalid value",
        ),
    ],
)
def test_daily_csv_parser_fails_closed_on_malformed_input(raw: bytes, message: str) -> None:
    with pytest.raises(MarketDataResponseError, match=message):
        parse_daily_csv("AAPL", _snapshot(raw))


def test_daily_csv_parser_ignores_unknown_provider_columns() -> None:
    raw = (
        b"timestamp,open,high,low,close,volume,unknown\n"
        b"2025-01-02,1,2,0.5,1.5,100,provider-extension\n"
    )

    prices = parse_daily_csv("AAPL", _snapshot(raw))

    assert prices.height == 1
    assert "unknown" not in prices.columns
