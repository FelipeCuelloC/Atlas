from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from atlas_finance.cli import main
from atlas_finance.connectors.sec import (
    COMPANY_FACTS_URL,
    SUBMISSIONS_URL,
    TICKER_INDEX_URL,
    SecClient,
)

FIXTURES = Path(__file__).parent / "fixtures" / "sec"


def test_company_command_runs_from_verified_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    responses = {
        TICKER_INDEX_URL: (FIXTURES / "tickers.json").read_bytes(),
        SUBMISSIONS_URL.format(cik=1234567): (FIXTURES / "submissions.json").read_bytes(),
        COMPANY_FACTS_URL.format(cik=1234567): (FIXTURES / "companyfacts.json").read_bytes(),
    }
    client = SecClient(
        tmp_path,
        user_agent="Atlas Tests tests@example.com",
        transport=lambda url, _headers, _timeout: responses[url],
        minimum_interval_seconds=0,
    )
    client.fetch_company_bundle("ATLS")
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        ["atlas", "--runtime", str(tmp_path), "company", "ATLS", "--offline"],
    )

    with pytest.raises(SystemExit) as exit_info:
        main()

    assert exit_info.value.code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "success"
    assert output["ticker"] == "ATLS"
    assert Path(output["report"]).exists()

    monkeypatch.setattr(sys, "argv", ["atlas", "--runtime", str(tmp_path), "status"])
    with pytest.raises(SystemExit) as status_exit:
        main()

    assert status_exit.value.code == 0
    status = json.loads(capsys.readouterr().out)
    assert status["status"] == "ready"
    assert status["research_runs"] == []
    assert status["company_dossiers"][0]["ticker"] == "ATLS"
    assert len(status["company_dossiers"][0]["source_hashes"]) == 3
