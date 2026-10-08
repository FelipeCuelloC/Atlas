from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest

from atlas_finance.desktop.app import start_desktop_server
from atlas_finance.jobs import (
    JOB_CATALOG,
    JobBusy,
    JobManager,
    JobNotFound,
    JobsDisabled,
    JobSpec,
    JobStep,
)
from atlas_finance.market_monitor import build_monitor, expected_session


def _python(code: str) -> tuple[str, ...]:
    return ("{python}", "-c", code)


def _catalog() -> dict[str, JobSpec]:
    def spec(job_id: str, *steps: JobStep) -> JobSpec:
        return JobSpec(job_id, job_id.title(), "test job", steps, False, "nothing", 1)

    return {
        "ok": spec(
            "ok",
            JobStep("one", _python("print('first step')")),
            JobStep("two", _python("import sys; print('runtime', sys.argv[1])") + ("{runtime}",)),
        ),
        "fails": spec(
            "fails",
            JobStep("boom", _python("import sys; print('about to fail'); sys.exit(7)")),
            JobStep("never", _python("print('unreachable')")),
        ),
        "slow": spec("slow", JobStep("wait", _python("import time; time.sleep(3)"))),
    }


def _manager(tmp_path: Path, **overrides: object) -> JobManager:
    options: dict[str, object] = {
        "source_root": tmp_path,
        "enabled": True,
        "catalog": _catalog(),
        "python": Path(sys.executable),
    }
    options.update(overrides)
    return JobManager(tmp_path / "runtime", **options)  # type: ignore[arg-type]


def _wait(manager: JobManager, run_id: str) -> dict[str, object]:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        run = next(item for item in manager.history() if item["run_id"] == run_id)
        if run["status"] != "running":
            return run
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_job_runs_every_step_and_keeps_the_output(tmp_path: Path) -> None:
    manager = _manager(tmp_path)

    started = manager.start("ok")
    finished = _wait(manager, str(started["run_id"]))
    log = manager.log_tail(str(started["run_id"]))

    assert started["status"] == "running" and "owner_pid" not in started
    assert finished["status"] == "succeeded" and finished["exit_code"] == 0
    assert [step["status"] for step in finished["steps"]] == ["ok", "ok"]
    assert "first step" in log["log"] and str(tmp_path / "runtime") in log["log"]
    activity = manager.activity()
    assert activity["state"] == "idle" and activity["running"] is None
    assert activity["last_finished"]["run_id"] == started["run_id"]
    assert activity["live_trading"] is False


def test_failed_step_stops_the_job_and_reports_its_exit_code(tmp_path: Path) -> None:
    manager = _manager(tmp_path)

    finished = _wait(manager, str(manager.start("fails")["run_id"]))

    assert finished["status"] == "failed" and finished["exit_code"] == 7
    assert [step["status"] for step in finished["steps"]] == ["failed", "skipped"]
    assert "unreachable" not in manager.log_tail(str(finished["run_id"]))["log"]


def test_only_one_job_runs_at_a_time(tmp_path: Path) -> None:
    manager = _manager(tmp_path)

    slow = manager.start("slow")
    assert manager.activity()["state"] == "running"
    with pytest.raises(JobBusy):
        manager.start("ok")
    # A second server on the same runtime sees the same lock.
    with pytest.raises(JobBusy):
        _manager(tmp_path).start("ok")
    _wait(manager, str(slow["run_id"]))

    assert manager.start("ok")["status"] == "running"


def test_job_left_running_by_a_dead_window_is_marked_interrupted(tmp_path: Path) -> None:
    manager = _manager(tmp_path)
    directory = manager.jobs_root / "job-orphan"
    directory.mkdir(parents=True)
    record = {
        "run_id": "job-orphan",
        "job_id": "ok",
        "label": "Ok",
        "status": "running",
        "started_at": datetime.now(UTC).isoformat(),
        "finished_at": None,
        "exit_code": None,
        "owner_pid": 2**22 + 12345,  # nothing lives there
        "step_index": 0,
        "steps": [{"label": "one", "status": "running", "exit_code": None}],
    }
    (directory / "job.json").write_text(json.dumps(record), encoding="utf-8")
    manager.lock_path.write_text(
        json.dumps({"run_id": "job-orphan", "owner_pid": record["owner_pid"]}), encoding="utf-8"
    )

    activity = manager.activity()

    assert activity["state"] == "idle"
    assert activity["recent"][0]["status"] == "interrupted"
    assert not manager.lock_path.exists()


def test_requests_outside_the_catalogue_are_refused(tmp_path: Path) -> None:
    manager = _manager(tmp_path)
    with pytest.raises(JobNotFound):
        manager.start("rm -rf")
    with pytest.raises(JobNotFound):
        manager.log_tail("..")
    with pytest.raises(JobsDisabled):
        _manager(tmp_path, enabled=False).start("ok")
    with pytest.raises(JobsDisabled):
        JobManager(tmp_path / "runtime", source_root=tmp_path, enabled=True).start("prices")


def test_real_catalogue_never_offers_owner_identity_actions() -> None:
    forbidden = ("quarantine", "retire", "operator", "approve", "kill-switch", "pilot-review")
    for spec in JOB_CATALOG.values():
        for step in spec.steps:
            command = " ".join(step.argv)
            assert not any(word in command for word in forbidden), command
            assert step.argv[0] in {"{python}", "{powershell}"}


def _subcommands(job_id: str) -> list[str]:
    return [step.argv[5] for step in JOB_CATALOG[job_id].steps]


def test_tes_jobs_and_their_steps() -> None:
    assert _subcommands("tes-update") == ["tes-update"]
    assert _subcommands("tes-build") == ["tes-analytics", "tes-catalog-build"]
    assert _subcommands("tes-monitor") == ["tes-monitor"]
    assert _subcommands("tes-export") == ["tes-export"]
    assert _subcommands("tes-weekly") == [
        "tes-update",
        "tes-analytics",
        "tes-catalog-build",
        "tes-forecast-resolve",
        "tes-monitor",
        "tes-export",
    ]
    assert JOB_CATALOG["tes-update"].network and JOB_CATALOG["tes-weekly"].network
    assert not JOB_CATALOG["tes-build"].network
    # A stale-data refusal must fail the job, so nothing may bypass it.
    for spec in JOB_CATALOG.values():
        for step in spec.steps:
            assert "--allow-stale" not in step.argv
    # The five legacy jobs stay in the catalogue.
    assert {"prices", "ops", "phase4", "cycle", "world"} <= set(JOB_CATALOG)


def test_forecast_issuance_is_not_a_job() -> None:
    assert "tes-forecast-add" not in JOB_CATALOG
    for spec in JOB_CATALOG.values():
        for step in spec.steps:
            assert "tes-forecast-add" not in " ".join(step.argv)
    assert not any("forecast" in job_id for job_id in JOB_CATALOG)


def test_activity_marks_frozen_and_groups(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from atlas_finance import project_focus

    manager = JobManager(
        tmp_path / "runtime", source_root=tmp_path, enabled=True, python=Path(sys.executable)
    )
    monkeypatch.setattr(
        project_focus, "load_focus", lambda: project_focus.Focus(True, "2026-10-04", "2026-11-29")
    )
    rows = {row["job_id"]: row for row in manager.activity()["catalog"]}
    assert {j for j, row in rows.items() if row["frozen"]} == project_focus.FROZEN_JOBS
    assert {j for j, row in rows.items() if row["group"] == "tes"} == {
        "tes-update",
        "tes-build",
        "tes-monitor",
        "tes-export",
        "tes-weekly",
    }
    assert all(rows[j]["group"] == "legacy" for j in project_focus.FROZEN_JOBS)
    monkeypatch.setattr(
        project_focus, "load_focus", lambda: project_focus.Focus(False, "2026-10-04", "2026-11-29")
    )
    assert not any(row["frozen"] for row in manager.activity()["catalog"])

    def broken() -> object:
        raise project_focus.FocusError("invalida")

    monkeypatch.setattr(project_focus, "load_focus", broken)
    failed_closed = {row["job_id"]: row["frozen"] for row in manager.activity()["catalog"]}
    assert failed_closed["prices"] is True and failed_closed["tes-weekly"] is False


def test_tes_jobs_start_while_the_freeze_is_active(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas_finance import project_focus

    monkeypatch.setattr(
        project_focus, "load_focus", lambda: project_focus.Focus(True, "2026-10-04", "2026-11-29")
    )
    harmless = JobSpec(
        "tes-update", "TES", "test", (JobStep("one", _python("print('tes')")),), False, "-", 1
    )
    manager = _manager(tmp_path, catalog={"tes-update": harmless})
    assert "tes-update" not in project_focus.FROZEN_JOBS
    finished = _wait(manager, str(manager.start("tes-update")["run_id"]))
    assert finished["status"] == "succeeded"
    # The real ids are all outside the frozen set, so the same gate lets them through.
    for job_id in ("tes-update", "tes-build", "tes-monitor", "tes-export", "tes-weekly"):
        assert job_id not in project_focus.FROZEN_JOBS
    # Legacy jobs stay blocked, and before anything is written.
    with pytest.raises(JobsDisabled, match="congelado"):
        _manager(tmp_path).start("prices")


def _dist(root: Path) -> Path:
    dist = root / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>Atlas</title>", encoding="utf-8")
    return dist


def _post(url: str, **headers: str) -> tuple[int, dict[str, object]]:
    request = urllib.request.Request(url, data=b"", method="POST", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def test_post_launches_only_for_the_terminal_itself(tmp_path: Path) -> None:
    desktop = start_desktop_server(tmp_path / "runtime", _dist(tmp_path), jobs_source=tmp_path)
    origin = desktop.url.rstrip("/")
    url = desktop.url + "api/jobs/prices/run"
    try:
        no_origin = _post(url, **{"X-Atlas-Action": "run"})
        foreign = _post(url, Origin="http://evil.example", **{"X-Atlas-Action": "run"})
        no_header = _post(url, Origin=origin)
        # Trusted request, but this checkout has no .venv, so nothing can be launched.
        trusted = _post(url, Origin=origin, **{"X-Atlas-Action": "run"})
        with urllib.request.urlopen(desktop.url + "api/activity", timeout=5) as response:
            activity = json.load(response)
    finally:
        desktop.stop()

    assert no_origin[0] == 403 and foreign[0] == 403 and no_header[0] == 403
    assert trusted[0] == 403 and trusted[1]["error"]["code"] == "jobs_disabled"
    assert activity["jobs_enabled"] is False and activity["state"] == "idle"
    assert {job["job_id"] for job in activity["catalog"]} == set(JOB_CATALOG)


def _warehouse(path: Path, bars: dict[str, list[tuple[date, float]]]) -> None:
    path.parent.mkdir(parents=True)
    with duckdb.connect(str(path)) as connection:
        connection.execute(
            "CREATE TABLE market_prices_eod_latest (symbol VARCHAR, date DATE, close DOUBLE,"
            " adjusted_close DOUBLE, volume BIGINT)"
        )
        for symbol, rows in bars.items():
            connection.executemany(
                "INSERT INTO market_prices_eod_latest VALUES (?, ?, ?, ?, ?)",
                [(symbol, day, close, close, 1_000) for day, close in rows],
            )


def test_monitor_reports_returns_and_stale_prices(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime"
    watchlist = tmp_path / "watchlist.json"
    watchlist.write_text(json.dumps({"tickers": ["AAA", "BBB", "CCC"]}), encoding="utf-8")
    # Friday 2026-10-02 closed at 20:00 UTC; the observation is Saturday morning.
    now = datetime(2026, 10, 3, 6, 0, tzinfo=UTC)
    _warehouse(
        runtime / "data" / "atlas.duckdb",
        {
            "AAA": [
                (date(2026, 9, 30), 100.0),
                (date(2026, 10, 1), 110.0),
                (date(2026, 10, 2), 99.0),
            ],
            "BBB": [(date(2026, 9, 28), 50.0), (date(2026, 9, 29), 55.0)],
        },
    )

    monitor = build_monitor(runtime, watchlist, now=now)

    rows = {row["symbol"]: row for row in monitor["rows"]}
    assert expected_session(now) == date(2026, 10, 2)
    assert monitor["expected_session"] == "2026-10-02" and monitor["warehouse"] == "ok"
    assert rows["AAA"]["sessions_behind"] == 0
    assert rows["AAA"]["chg_1d"] == pytest.approx(-0.1)
    assert rows["AAA"]["chg_5d"] is None and rows["AAA"]["spark"] == [100.0, 110.0, 99.0]
    assert rows["BBB"]["sessions_behind"] == 3 and rows["BBB"]["chg_1d"] == pytest.approx(0.1)
    assert rows["CCC"]["last_date"] is None and rows["CCC"]["close"] is None
    stale = monitor["attention"][0]
    assert stale["code"] == "prices_stale" and stale["severity"] == "critical"
    assert stale["job"] == "prices" and "BBB" in stale["message"] and "CCC" in stale["message"]
    assert any(item["code"] == "no_quant" for item in monitor["attention"])
    assert monitor["recommendation"] is None and monitor["live_trading"] is False


def test_monitor_without_a_warehouse_asks_for_data(tmp_path: Path) -> None:
    watchlist = tmp_path / "watchlist.json"
    watchlist.write_text(json.dumps({"tickers": ["AAA"]}), encoding="utf-8")

    monitor = build_monitor(tmp_path / "runtime", watchlist, now=datetime(2026, 10, 3, tzinfo=UTC))

    assert monitor["warehouse"] == "missing"
    assert monitor["attention"][0]["code"] == "no_data"
