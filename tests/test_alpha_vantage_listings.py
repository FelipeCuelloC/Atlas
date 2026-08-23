from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from atlas_finance.connectors.alpha_vantage_listings import (
    AlphaVantageListingClient,
    ListingSnapshot,
    parse_listing_csv,
)
from atlas_finance.connectors.market_data import (
    MarketDataConfigurationError,
    MarketDataResponseError,
)


def _csv(status: str) -> bytes:
    delisting = "2020-03-20" if status == "delisted" else "null"
    return (
        "symbol,name,exchange,assetType,ipoDate,delistingDate,status\n"
        f"AAA,Alpha Corp,NYSE,Stock,2012-01-03,{delisting},{status}\n"
    ).encode()


def test_listing_client_archives_hashes_and_never_persists_api_key(tmp_path: Path) -> None:
    seen: dict[str, object] = {}

    def transport(url: str, headers: dict[str, str], timeout: float) -> bytes:
        seen.update(url=url, headers=headers, timeout=timeout)
        return _csv("delisted")

    client = AlphaVantageListingClient(
        tmp_path, api_key="secret-listing-key", transport=transport
    )
    bundle = client.fetch(state="delisted", as_of_date=date(2026, 8, 22))

    assert bundle.listings.row(0, named=True)["delisting_date"] == date(2020, 3, 20)
    assert bundle.snapshot.path.exists()
    assert "secret-listing-key" in str(seen["url"])
    assert "secret-listing-key" not in bundle.snapshot.url
    assert "secret-listing-key" not in bundle.snapshot.path.read_text("utf-8")
    metadata = bundle.snapshot.path.parent / "latest.meta.json"
    assert "secret-listing-key" not in metadata.read_text("utf-8")

    offline = AlphaVantageListingClient(tmp_path, api_key=None).fetch(
        state="delisted", as_of_date=date(2026, 8, 22), offline=True
    )
    assert offline.snapshot.cache_hit is True
    assert offline.snapshot.sha256 == bundle.snapshot.sha256


def test_listing_client_requires_key_when_cache_is_absent(tmp_path: Path) -> None:
    client = AlphaVantageListingClient(tmp_path, api_key=None)

    with pytest.raises(MarketDataConfigurationError, match="ALPHA_VANTAGE_API_KEY"):
        client.fetch(state="active", as_of_date=date(2026, 8, 22))


def test_listing_parser_rejects_status_conflict(tmp_path: Path) -> None:
    snapshot = ListingSnapshot(
        raw=_csv("active"),
        state="delisted",
        as_of_date=date(2026, 8, 22),
        observed_at="2026-08-22T12:00:00+00:00",
        sha256="a" * 64,
        path=tmp_path / "fixture.csv",
        url="https://example.invalid/listings",
        cache_hit=True,
    )

    with pytest.raises(MarketDataResponseError, match="status conflicts"):
        parse_listing_csv(snapshot)


def test_listing_parser_rejects_delisted_row_without_date(tmp_path: Path) -> None:
    raw = (
        b"symbol,name,exchange,assetType,ipoDate,delistingDate,status\n"
        b"AAA,Alpha Corp,NYSE,Stock,2012-01-03,null,delisted\n"
    )
    snapshot = ListingSnapshot(
        raw=raw,
        state="delisted",
        as_of_date=date(2026, 8, 22),
        observed_at="2026-08-22T12:00:00+00:00",
        sha256="a" * 64,
        path=tmp_path / "fixture.csv",
        url="https://example.invalid/listings",
        cache_hit=True,
    )

    with pytest.raises(MarketDataResponseError, match="lacks a delisting date"):
        parse_listing_csv(snapshot)
