"""Legacy CLI behavior is still tested, with its freeze explicitly disabled in tests only."""

import pytest


@pytest.fixture(autouse=True)
def legacy_cli_configuration(request, monkeypatch):
    legacy_modules = {"test_company_cli", "test_financials_pipeline", "test_research_pipeline"}
    if request.path.stem in legacy_modules:
        from atlas_finance import project_focus

        monkeypatch.setattr(
            project_focus,
            "load_focus",
            lambda: project_focus.Focus(False, "2026-10-04", "2026-11-29"),
        )
