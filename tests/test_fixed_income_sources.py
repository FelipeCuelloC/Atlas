import importlib

import pytest

from atlas_finance.fixed_income import FixedIncomeError


def sources():
    assert importlib.util.find_spec("atlas_finance.fixed_income.sources") is not None
    return importlib.import_module("atlas_finance.fixed_income.sources")


def test_restricted_source_is_denied_even_for_local_file():
    with pytest.raises(FixedIncomeError, match="permiso"):
        sources().require_source("auctions", "https://www.minhacienda.gov.co/informes-tes-2026")


def test_data_urls_require_exact_reviewed_source_not_just_official_hostname():
    module = sources()
    module.require_source(
        "ipc", "https://www.dane.gov.co/files/operaciones/IPC/ago2026/anex-IPC-ago2026.xlsx"
    )
    for url in [
        "http://www.dane.gov.co/files/operaciones/IPC/ago2026/anex-IPC-ago2026.xlsx",
        "https://www.dane.gov.co.evil.test/files/operaciones/IPC/ago2026/anex-IPC-ago2026.xlsx",
        "https://user:password@www.dane.gov.co/files/operaciones/IPC/ago2026/anex-IPC-ago2026.xlsx",
        "https://www.dane.gov.co/files/personal.xlsx",
        "https://www.dane.gov.co:invalid/files/personal.xlsx",
        "https://www.dane.gov.co/files/operaciones/IPC/ago2026/../../personal.xlsx",
    ]:
        with pytest.raises(FixedIncomeError):
            module.require_source("ipc", url)


def test_changed_terms_revision_rejects_incompatible_registry(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"schema_version":99,"sources":[]}')
    with pytest.raises(FixedIncomeError):
        sources().load_sources(path)
