from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from atlas_finance.cli import main
from atlas_finance.connectors.alpha_vantage import AlphaVantageClient
from atlas_finance.connectors.tiingo import TiingoClient

FIXTURE = Path(__file__).parent / "fixtures" / "market" / "alpha_vantage_daily.csv"
ADJUSTED_FIXTURE = (
    Path(__file__).parent / "fixtures" / "market" / "alpha_vantage_daily_adjusted.csv"
)
TIINGO_FIXTURE = Path(__file__).parent / "fixtures" / "market" / "tiingo_eod.json"


def test_prices_command_defaults_to_free_tiingo_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    TiingoClient(
        tmp_path,
        api_key="test-token",
        transport=lambda *_: TIINGO_FIXTURE.read_bytes(),
    ).fetch_daily("AAPL")
    monkeypatch.delenv("TIINGO_API_KEY", raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        ["atlas", "--runtime", str(tmp_path), "prices", "AAPL", "--offline"],
    )

    with pytest.raises(SystemExit) as exit_info:
        main()

    assert exit_info.value.code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["summary"]["provider"] == "tiingo"
    assert output["summary"]["corporate_actions_identified"] is True


def test_prices_command_runs_from_verified_cache_without_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    AlphaVantageClient(
        tmp_path,
        api_key="test-key",
        transport=lambda *_: FIXTURE.read_bytes(),
    ).fetch_daily("AAPL")
    monkeypatch.delenv("ALPHA_VANTAGE_API_KEY", raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "atlas",
            "--runtime",
            str(tmp_path),
            "prices",
            "AAPL",
            "--provider",
            "alpha-vantage",
            "--offline",
        ],
    )

    with pytest.raises(SystemExit) as exit_info:
        main()

    assert exit_info.value.code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "success"
    assert output["symbol"] == "AAPL"
    assert Path(output["artifacts"]).exists()


def test_prices_command_reuses_adjusted_cache_with_action_lineage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    AlphaVantageClient(
        tmp_path,
        api_key="test-key",
        adjusted=True,
        transport=lambda *_: ADJUSTED_FIXTURE.read_bytes(),
    ).fetch_daily("AAPL")
    monkeypatch.delenv("ALPHA_VANTAGE_API_KEY", raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "atlas",
            "--runtime",
            str(tmp_path),
            "prices",
            "AAPL",
            "--provider",
            "alpha-vantage",
            "--offline",
            "--adjusted",
        ],
    )

    with pytest.raises(SystemExit) as exit_info:
        main()

    assert exit_info.value.code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["summary"]["corporate_actions_identified"] is True
    assert output["summary"]["dividend_events"] == 1
    assert output["summary"]["split_events"] == 1
