from __future__ import annotations

from pathlib import Path

from atlas_finance.runtime import default_runtime_root, resolve_runtime_root


def test_runtime_root_respects_atlas_home(monkeypatch, tmp_path: Path) -> None:
    configured = tmp_path / "custom-atlas-home"
    monkeypatch.setenv("ATLAS_HOME", str(configured))

    assert default_runtime_root() == configured.resolve()


def test_explicit_runtime_overrides_environment(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path / "environment"))
    explicit = tmp_path / "explicit"

    assert resolve_runtime_root(str(explicit)) == explicit.resolve()
