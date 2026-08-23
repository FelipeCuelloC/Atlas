from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import date
from pathlib import Path

import pytest

from atlas_finance.connectors.market_data import MarketDataResponseError
from atlas_finance.connectors.tiingo_directory import (
    DirectorySnapshot,
    MetadataSnapshot,
    SearchSnapshot,
    TiingoDirectoryClient,
    TiingoMetadataClient,
    TiingoSearchClient,
    build_historical_cohort,
    parse_exact_search,
    parse_supported_tickers_zip,
    verified_cohort_to_listing_frames,
    verify_ticker_metadata,
)


def _directory_zip() -> bytes:
    csv_text = (
        "ticker,exchange,assetType,priceCurrency,startDate,endDate\n"
        "AAA,NYSE,Stock,USD,2010-01-04,2026-08-21\n"
        "BBB,NASDAQ,Stock,USD,2011-02-01,2019-06-03\n"
        "CCC,NASDAQ,Stock,USD,2014-01-02,2026-08-21\n"
        "ETF1,NYSE ARCA,ETF,USD,2010-01-04,2026-08-21\n"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("supported_tickers.csv", csv_text)
    return buffer.getvalue()


def test_public_directory_is_archived_and_historical_cohort_is_deterministic(
    tmp_path: Path,
) -> None:
    client = TiingoDirectoryClient(
        tmp_path, transport=lambda _url, _headers, _timeout: _directory_zip()
    )
    bundle = client.fetch()

    assert bundle.feed_as_of == date(2026, 8, 21)
    first = build_historical_cohort(
        bundle, formation_date=date(2012, 1, 3), sample_size=2, seed="fixture-v1"
    )
    second = build_historical_cohort(
        bundle, formation_date=date(2012, 1, 3), sample_size=2, seed="fixture-v1"
    )
    assert first.equals(second)
    assert set(first["symbol"].to_list()) == {"AAA", "BBB"}
    assert "ETF1" not in first["symbol"].to_list()
    assert "CCC" not in first["symbol"].to_list()
    offline = TiingoDirectoryClient(tmp_path).fetch(offline=True)
    assert offline.snapshot.cache_hit is True
    assert offline.snapshot.sha256 == bundle.snapshot.sha256


def test_offline_directory_accepts_filename_hashed_official_archive(tmp_path: Path) -> None:
    raw = _directory_zip()
    digest = hashlib.sha256(raw).hexdigest()
    imported = tmp_path / "raw" / "listings" / "tiingo" / f"{digest}.zip"
    imported.parent.mkdir(parents=True)
    imported.write_bytes(raw)

    bundle = TiingoDirectoryClient(tmp_path).fetch(offline=True)

    assert bundle.snapshot.path == imported
    assert bundle.snapshot.sha256 == digest
    assert bundle.snapshot.url.endswith("supported_tickers.zip")
    assert bundle.feed_as_of == date(2026, 8, 21)


def test_search_verifier_never_persists_token_and_maps_active_status(tmp_path: Path) -> None:
    secret = "private-tiingo-token"

    def transport(url: str, headers: dict[str, str], _timeout: float) -> bytes:
        assert headers["Authorization"] == f"Token {secret}"
        return json.dumps(
            [
                {
                    "ticker": "BBB",
                    "name": "Beta Corp",
                    "assetType": "Stock",
                    "countryCode": "US",
                    "isActive": False,
                    "permaTicker": "US0000000002",
                    "openFIGIComposite": "BBG000000002",
                }
            ]
        ).encode()

    client = TiingoSearchClient(tmp_path, api_key=secret, transport=transport)
    result, snapshot = client.fetch_exact("BBB")

    assert result["is_active"] is False
    assert secret not in snapshot.url
    assert secret not in snapshot.path.read_text("utf-8")
    assert secret not in (snapshot.path.parent / "latest.meta.json").read_text("utf-8")
    offline, cached = TiingoSearchClient(tmp_path, api_key=None).fetch_exact(
        "BBB", offline=True
    )
    assert offline == result
    assert cached.cache_hit is True


def test_exact_eod_metadata_verifies_an_old_delisting_and_never_persists_token(
    tmp_path: Path,
) -> None:
    secret = "private-tiingo-token"

    def transport(_url: str, headers: dict[str, str], _timeout: float) -> bytes:
        assert headers["Authorization"] == f"Token {secret}"
        return json.dumps(
            {
                "ticker": "OLD",
                "name": "Old Corp",
                "description": "DELISTED - acquired by Fixture Inc.",
                "startDate": "2001-01-02",
                "endDate": "2019-06-03",
                "exchangeCode": "NYSE",
            }
        ).encode()

    result, snapshot = TiingoMetadataClient(
        tmp_path, api_key=secret, transport=transport
    ).fetch_exact("OLD", feed_as_of=date(2026, 8, 21))

    assert result["is_active"] is False
    assert result["delisted_marker"] is True
    assert result["metadata_end_date"] == date(2019, 6, 3)
    assert secret not in snapshot.url
    assert secret not in snapshot.path.read_text("utf-8")
    offline, cached = TiingoMetadataClient(tmp_path, api_key=None).fetch_exact(
        "OLD", feed_as_of=date(2026, 8, 21), offline=True
    )
    assert offline == result
    assert cached.cache_hit is True


def test_metadata_classifies_old_ended_coverage_without_overstating_marker(
    tmp_path: Path,
) -> None:
    raw = json.dumps(
        {
            "ticker": "OLD",
            "name": "Old Corp",
            "description": "ambiguous coverage",
            "startDate": "2001-01-02",
            "endDate": "2019-06-03",
            "exchangeCode": "NYSE",
        }
    ).encode()
    snapshot = MetadataSnapshot(
        raw,
        "OLD",
        "2026-08-22T12:00:00+00:00",
        "d" * 64,
        tmp_path / "OLD.json",
        "https://example.invalid/OLD",
        True,
    )

    result = verify_ticker_metadata(snapshot, feed_as_of=date(2026, 8, 21))

    assert result["is_active"] is False
    assert result["delisted_marker"] is False
    assert result["status_evidence"] == "exact_metadata_ended_coverage_older_than_30_days"


def test_metadata_rejects_recently_ended_ambiguous_coverage(tmp_path: Path) -> None:
    raw = json.dumps(
        {
            "ticker": "OLD",
            "name": "Old Corp",
            "description": "ambiguous coverage",
            "startDate": "2001-01-02",
            "endDate": "2026-08-20",
            "exchangeCode": "NYSE",
        }
    ).encode()
    snapshot = MetadataSnapshot(
        raw,
        "OLD",
        "2026-08-22T12:00:00+00:00",
        "d" * 64,
        tmp_path / "OLD-recent.json",
        "https://example.invalid/OLD",
        True,
    )

    with pytest.raises(MarketDataResponseError, match="too recent"):
        verify_ticker_metadata(snapshot, feed_as_of=date(2026, 8, 21))


def test_verified_cohort_requires_search_status_before_claiming_delisting(
    tmp_path: Path,
) -> None:
    snapshot = DirectorySnapshot(
        raw=_directory_zip(),
        observed_at="2026-08-22T12:00:00+00:00",
        sha256="d" * 64,
        path=tmp_path / "directory.zip",
        url="https://example.invalid/directory.zip",
        cache_hit=True,
    )
    bundle = type("Bundle", (), {})()
    bundle.listings = parse_supported_tickers_zip(snapshot)
    cohort = build_historical_cohort(
        bundle, formation_date=date(2012, 1, 3), sample_size=2, seed="fixture-v1"
    )
    verifications = []
    for symbol, active in (("AAA", True), ("BBB", False)):
        raw = json.dumps(
            [
                {
                    "ticker": symbol,
                    "name": f"{symbol} Corp",
                    "assetType": "Stock",
                    "countryCode": "US",
                    "isActive": active,
                }
            ]
        ).encode()
        search = SearchSnapshot(
            raw=raw,
            ticker=symbol,
            observed_at="2026-08-22T12:01:00+00:00",
            sha256=("a" if active else "b") * 64,
            path=tmp_path / f"{symbol}.json",
            url=f"https://example.invalid/{symbol}",
            cache_hit=True,
        )
        verifications.append(parse_exact_search(search))

    active, delisted = verified_cohort_to_listing_frames(cohort, verifications)

    assert active["symbol"].to_list() == ["AAA"]
    assert delisted["symbol"].to_list() == ["BBB"]
    assert delisted["delisting_date"].to_list() == [date(2019, 6, 3)]
