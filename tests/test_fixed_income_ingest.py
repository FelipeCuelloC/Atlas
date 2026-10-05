import importlib
import json
from datetime import UTC, datetime

import pytest

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.store import FixedIncomeStore


def engine():
    assert importlib.util.find_spec("atlas_finance.fixed_income.ingest") is not None
    return importlib.import_module("atlas_finance.fixed_income.ingest")


def test_archive_skips_legacy_links_before_permission_check(tmp_path):
    from test_fixed_income_dane import workbook

    module = engine()
    current_year = datetime.now(UTC).year
    calls = []

    def fetcher(sid, url):
        calls.append(url)
        if url == module.IPC_HISTORY:
            return (
                '<a href="/files/investigaciones/anex-IPC-ago2008.xlsx">old</a>'
                f'<a href="/files/operaciones/IPC/ene{current_year}/'
                f'anex-IPC-ene{current_year}.xlsx">current</a>'
            ).encode()
        if sid == "ipc":
            return workbook(month="Enero")
        raise FixedIncomeError("synthetic unavailable")

    result = module.update(tmp_path, fetcher=fetcher)
    assert any(b["source_id"] == "ipc" for b in result["batches"])
    assert not any("2008" in url for url in calls)


def test_manual_export_replay_is_offline_and_has_full_provenance(tmp_path):
    module = engine()
    url = "https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/59/tasas_interes_politica_monetaria"
    raw = '"Periodo(MMM DD, AAAA)";"Tasa de política monetaria"\n"2026/10/04";12,25\n'.encode()
    now = datetime(2026, 10, 4, 20, tzinfo=UTC)
    first = module.import_source(tmp_path, "policy", url, raw, "policy_csv", now)
    again = module.replay(tmp_path, now)
    assert first["inserted"] is True
    assert again["batches_replayed"] == 1
    rows = FixedIncomeStore(tmp_path).observations()
    assert len(rows) == 1
    assert rows[0]["source_url"] == url
    assert rows[0]["first_seen"] == "2026-10-04T20:00:00+00:00"
    assert rows[0]["published_at"] is None
    assert len(rows[0]["raw_sha256"]) == 64


def test_blocked_source_and_future_data_do_not_write(tmp_path):
    module = engine()
    for sid, url, raw, fmt in [
        ("auctions", "https://www.minhacienda.gov.co/informes-tes-2026", b"PDF", "pdf"),
        (
            "policy",
            "https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/59/tasas_interes_politica_monetaria",
            '"Periodo(MMM DD, AAAA)";"Tasa de política monetaria"\n"2026/10/05";12,25\n'.encode(),
            "policy_csv",
        ),
    ]:
        with pytest.raises(FixedIncomeError):
            module.import_source(
                tmp_path, sid, url, raw, fmt, datetime(2026, 10, 4, 20, tzinfo=UTC)
            )
    assert not (tmp_path / "fixed-income").exists()


def test_offline_replay_does_not_invent_consultation_or_hide_network_error(tmp_path):
    module = engine()
    url = "https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/59/tasas_interes_politica_monetaria"
    raw = '"Periodo(MMM DD, AAAA)";"Tasa de política monetaria"\n"2026/10/04";12,25\n'.encode()
    module.import_source(
        tmp_path, "policy", url, raw, "policy_csv", datetime(2026, 10, 4, 15, tzinfo=UTC)
    )
    s = FixedIncomeStore(tmp_path)
    s.record_error("policy", datetime(2026, 10, 4, 16, tzinfo=UTC), "HTTP 404")
    before = s.receipts()
    module.replay(tmp_path, datetime(2026, 10, 4, 17, tzinfo=UTC))
    assert s.receipts() == before
    assert s.receipts()[0]["status"] == "error"


def test_source_failure_is_visible_and_success_does_not_erase_receipt(tmp_path):
    module = engine()

    def failure(sid, url):
        raise FixedIncomeError("HTTP 500: servicio oficial no disponible")

    result = module.update(tmp_path, fetcher=failure)
    assert result["status"] == "partial"
    assert result["errors"]
    assert FixedIncomeStore(tmp_path).receipts()[0]["status"] == "error"


def test_banrep_calendar_uses_explicit_dates_and_preserves_unknown_hours():
    assert importlib.util.find_spec("atlas_finance.fixed_income.calendar") is not None
    calendar = importlib.import_module("atlas_finance.fixed_income.calendar")
    events = [
        {
            "eid": "123",
            "title": "Decisión sobre la tasa de interés de intervención",
            "start": "2026-10-30",
            "url": "/es/noticias/calendario-actividades-junta-directiva/evento",
        }
    ]
    options = {"timeZone": "America/Bogota", "events": events}
    settings = {"fullCalendarView": [{"calendar_options": json.dumps(options)}]}
    raw = (
        '<script type="application/json" data-drupal-selector="drupal-settings-json">'
        + json.dumps(settings)
        + "</script>"
    ).encode()
    parsed = calendar.parse_banrep_calendar(raw)
    assert parsed[0]["event_date"] == "2026-10-30"
    assert parsed[0]["event_time"] is None
    assert parsed[0]["timezone"] == "America/Bogota"
    assert parsed[0]["kind"] == "policy_decision"
    with pytest.raises(FixedIncomeError):
        calendar.parse_banrep_calendar(b"<html>captcha</html>")


def test_redirect_to_nonreviewed_domain_is_rejected_before_following():
    module = engine()
    guard = module.SourceRedirect("ipc")
    with pytest.raises(FixedIncomeError):
        guard.redirect_request(None, None, 302, "redirect", {}, "https://evil.test/file.xlsx")


def test_manifest_future_second_file_fails_before_any_database_write(tmp_path):
    module = engine()
    url = "https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/59/tasas_interes_politica_monetaria"
    good = tmp_path / "good.csv"
    bad = tmp_path / "future.csv"
    good.write_bytes(
        '"Periodo(MMM DD, AAAA)";"Tasa de política monetaria"\n"2020/01/01";12\n'.encode()
    )
    bad.write_bytes(
        '"Periodo(MMM DD, AAAA)";"Tasa de política monetaria"\n"2099/01/01";12\n'.encode()
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "files": [
                    {
                        "source_id": "policy",
                        "source_url": url,
                        "path": p.name,
                        "format": "policy_csv",
                    }
                    for p in [good, bad]
                ],
            }
        )
    )
    root = tmp_path / "runtime"
    with pytest.raises(FixedIncomeError):
        module.import_manifest(root, manifest)
    assert not root.exists()


def test_manifest_never_reads_secret_paths_even_if_given_official_url(tmp_path):
    module = engine()
    secret = tmp_path / "secrets" / "private.csv"
    secret.parent.mkdir()
    secret.write_text("Must never be read")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "files": [
                    {
                        "source_id": "policy",
                        "source_url": "https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/59/tasas_interes_politica_monetaria",
                        "path": "secrets/private.csv",
                        "format": "policy_csv",
                    }
                ],
            }
        )
    )
    with pytest.raises(FixedIncomeError, match="ruta"):
        module.import_manifest(tmp_path / "runtime", manifest)
