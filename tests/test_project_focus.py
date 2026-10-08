from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from atlas_finance import project_focus


def config(tmp_path, enabled=True):
    path = tmp_path / "project_focus.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "freeze_legacy": enabled,
                "started_on": "2026-10-04",
                "review_on": "2026-11-29",
            }
        )
    )
    return path


def test_freeze_has_no_automatic_expiry(tmp_path):
    focus = project_focus.load_focus(config(tmp_path))
    assert focus.freeze_legacy is True
    assert focus.payload()["live_trading"] is False
    assert focus.payload()["recommendation"] is None
    assert focus.payload()["investment_ready"] is False


@pytest.mark.parametrize(
    "command",
    [
        "company",
        "financials",
        "research",
        "daily",
        "world-run",
        "world-agents",
        "lab-run",
        "lifecycle-run",
    ],
)
def test_frozen_commands_rejected(tmp_path, command):
    focus = project_focus.load_focus(config(tmp_path))
    with pytest.raises(project_focus.FocusError, match="congelado"):
        project_focus.ensure_command_allowed(command, focus)


def test_disabled_flag_preserves_legacy_command(tmp_path):
    project_focus.ensure_command_allowed(
        "company", project_focus.load_focus(config(tmp_path, False))
    )


def test_missing_and_invalid_configuration_fail_closed(tmp_path):
    with pytest.raises(project_focus.FocusError):
        project_focus.load_focus(tmp_path / "missing.json")
    path = config(tmp_path)
    path.write_text('{"schema_version":1,"freeze_legacy":"false"}')
    with pytest.raises(project_focus.FocusError):
        project_focus.load_focus(path)


def test_cli_rejects_before_creating_runtime(tmp_path, monkeypatch, capsys):
    from atlas_finance.cli import main

    focus = project_focus.load_focus(config(tmp_path))
    monkeypatch.setattr(project_focus, "load_focus", lambda: focus)
    runtime = tmp_path / "untouched"
    monkeypatch.setattr(sys, "argv", ["atlas", "--runtime", str(runtime), "company", "AAPL"])
    with pytest.raises(SystemExit) as result:
        main()
    assert result.value.code == 2
    assert "congelado" in capsys.readouterr().out
    assert not runtime.exists()


def test_frozen_desktop_never_spawns_worker(tmp_path, monkeypatch):
    from atlas_finance.desktop.app import start_lab_worker

    focus = project_focus.Focus(True, "2026-10-04", "2026-11-29")
    monkeypatch.setattr(project_focus, "load_focus", lambda: focus)
    monkeypatch.setattr("subprocess.Popen", lambda *a, **kw: pytest.fail("worker spawned"))
    assert start_lab_worker(tmp_path / "runtime", tmp_path) is None
    assert not (tmp_path / "runtime").exists()


@pytest.mark.parametrize("job_id", ["cycle", "prices", "world", "ops", "phase4"])
def test_frozen_job_rejected_before_writes(tmp_path, monkeypatch, job_id):
    from atlas_finance.jobs import JobManager, JobsDisabled

    monkeypatch.setattr(
        project_focus, "load_focus", lambda: project_focus.Focus(True, "2026-10-04", "2026-11-29")
    )
    manager = JobManager(
        tmp_path / "runtime", source_root=tmp_path, enabled=True, python=Path(sys.executable)
    )
    with pytest.raises(JobsDisabled, match="congelado"):
        manager.start(job_id)
    assert not (tmp_path / "runtime").exists()


def test_focus_api_is_read_only_and_invalid_policy_is_actionable(tmp_path, monkeypatch):
    from atlas_finance.frontend_data import AtlasReadModel
    from atlas_finance.local_api import AtlasApiRouter

    router = AtlasApiRouter(AtlasReadModel(tmp_path / "runtime"))
    monkeypatch.setattr(
        project_focus, "load_focus", lambda: project_focus.Focus(True, "2026-10-04", "2026-11-29")
    )
    response = router.dispatch("/api/project-focus")
    assert response.status == 200
    assert response.payload["freeze_legacy"] is True
    assert not (tmp_path / "runtime").exists()

    def invalid():
        raise project_focus.FocusError("configuración inválida")

    monkeypatch.setattr(project_focus, "load_focus", invalid)
    response = router.dispatch("/api/project-focus")
    assert response.status == 503
    assert response.payload["error"]["code"] == "focus_error"


@pytest.mark.parametrize("command", ["research-ops", "quant-run", "phase4-run", "reference-run"])
def test_legacy_writer_cannot_reach_frozen_substeps(tmp_path, command):
    with pytest.raises(project_focus.FocusError, match="congelado"):
        project_focus.ensure_command_allowed(command, project_focus.load_focus(config(tmp_path)))


def test_legacy_download_script_checks_policy_before_loading_credentials():
    from atlas_finance.runtime import repository_root

    text = (repository_root() / "scripts/run-stage2-free-data.ps1").read_text(encoding="utf-8")
    assert text.index("Assert-AtlasProjectFocus") < text.index("local-secrets.ps1")
    assert text.index("Assert-AtlasProjectFocus") < text.index("Import-AtlasLocalSecrets")


def test_payload_statuses_follow_the_runtime_files(tmp_path):
    focus = project_focus.load_focus(config(tmp_path))
    legacy = focus.payload()
    assert legacy["monitor_status"] == "pending_official_sources"
    assert legacy["postmaker_status"] == "pending_monitor"
    runtime = tmp_path / "rt"
    base = runtime / "fixed-income"
    empty = focus.payload(runtime)
    assert (empty["monitor_status"], empty["postmaker_status"]) == (
        "pending_official_sources",
        "pending_monitor",
    )
    assert not runtime.exists()
    (base / "analytics").mkdir(parents=True)
    (base / "analytics" / "latest.json").write_text("{}")
    assert focus.payload(runtime)["monitor_status"] == "analytics_ready"
    monitor = base / "catalog" / "monitor-semanal" / "2026-09-25" / "abc"
    monitor.mkdir(parents=True)
    (monitor / "artifact.json").write_text("{}")
    ready = focus.payload(runtime)
    assert (ready["monitor_status"], ready["postmaker_status"]) == (
        "monitor_ready",
        "pending_export",
    )
    (base / "export" / "colpulse").mkdir(parents=True)
    (base / "export" / "colpulse" / "manifest.json").write_text("{}")
    assert focus.payload(runtime)["postmaker_status"] == "export_ready"
    assert focus.payload(runtime)["freeze_legacy"] is True
