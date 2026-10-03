from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from atlas_finance.connectors.market_data import (
    ADJUSTED_PRICE_BASIS,
    MarketDataConfigurationError,
    MarketDataResponseError,
    MarketDataTransportError,
)
from atlas_finance.connectors.tiingo import API_ROOT, TiingoClient
from atlas_finance.market_quality import validate_market_price_bundle

FIXTURE = Path(__file__).parent / "fixtures" / "market" / "tiingo_eod.json"


def _eod_json() -> bytes:
    return FIXTURE.read_bytes()


def test_tiingo_eod_is_adjusted_sorted_and_never_persists_token(tmp_path: Path) -> None:
    secret = "private-tiingo-token"
    calls: list[str] = []

    def transport(url: str, headers: dict[str, str], timeout: float) -> bytes:
        calls.append(url)
        assert headers["Authorization"] == f"Token {secret}"
        assert headers["Accept"] == "application/json"
        assert headers["User-Agent"].startswith("Atlas/")
        assert timeout == 4.0
        return _eod_json()

    bundle = TiingoClient(
        tmp_path,
        api_key=secret,
        transport=transport,
        timeout=4.0,
        start_date=date(2014, 1, 1),
    ).fetch_daily("aapl")
    quality = validate_market_price_bundle(bundle)

    assert bundle.symbol == "AAPL"
    assert bundle.provider == "tiingo"
    assert bundle.price_basis == ADJUSTED_PRICE_BASIS
    assert bundle.prices.get_column("date").is_sorted()
    assert quality.is_valid
    assert quality.corporate_actions_identified
    assert quality.dividend_events == 1
    assert quality.split_events == 1
    assert bundle.snapshot.url.startswith(f"{API_ROOT}/AAPL/prices")
    assert "startDate=2014-01-01" in bundle.snapshot.url
    assert secret not in bundle.snapshot.url
    metadata = bundle.snapshot.path.parent / "latest.meta.json"
    assert secret not in metadata.read_text("utf-8")
    assert len(calls) == 1


def test_tiingo_verified_cache_supports_offline_reuse_without_token(tmp_path: Path) -> None:
    seeded = TiingoClient(
        tmp_path,
        api_key="test-token",
        transport=lambda *_: _eod_json(),
    ).fetch_daily("AAPL")
    offline = TiingoClient(tmp_path, api_key=None).fetch_daily("AAPL", offline=True)

    assert seeded.snapshot.sha256 == offline.snapshot.sha256
    assert offline.snapshot.cache_hit is True


def test_tiingo_live_request_requires_token(tmp_path: Path) -> None:
    client = TiingoClient(tmp_path, api_key=None, transport=lambda *_: _eod_json())

    with pytest.raises(MarketDataConfigurationError, match="TIINGO_API_KEY"):
        client.fetch_daily("AAPL")


def test_tiingo_transport_error_does_not_expose_token(tmp_path: Path) -> None:
    secret = "never-print-this-token"

    def failing_transport(url: str, *_args: object) -> bytes:
        raise OSError(f"failed {url}")

    with pytest.raises(MarketDataTransportError) as error:
        TiingoClient(tmp_path, api_key=secret, transport=failing_transport).fetch_daily("AAPL")

    assert secret not in str(error.value)


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"detail": "authentication failed"}, "authentication failed"),
        ({}, "error response"),
        ([{"date": "2025-01-02"}], "invalid value"),
        ([], "no daily price rows"),
    ],
)
def test_tiingo_rejects_provider_errors_and_invalid_rows(
    tmp_path: Path, payload: object, message: str
) -> None:
    client = TiingoClient(
        tmp_path,
        api_key="test-token",
        transport=lambda *_: json.dumps(payload).encode(),
    )

    with pytest.raises(MarketDataResponseError, match=message):
        client.fetch_daily("AAPL")


def test_tiingo_cache_rejects_tampered_snapshot(tmp_path: Path) -> None:
    snapshot = (
        TiingoClient(
            tmp_path,
            api_key="test-token",
            transport=lambda *_: _eod_json(),
        )
        .fetch_daily("AAPL")
        .snapshot
    )
    snapshot.path.write_text("[]", encoding="utf-8")

    with pytest.raises(MarketDataResponseError, match="hash verification"):
        TiingoClient(tmp_path, api_key=None).fetch_daily("AAPL", offline=True)
