import io
from datetime import date
from zipfile import ZipFile

import pytest

from atlas_finance.fixed_income import FixedIncomeError, calendar, parsers
from atlas_finance.fixed_income.sources import require_source


def index_workbook(
    base="Base Diciembre de 2018 = 100,00", title="Total, Indice de Precios al Consumidor (IPC)"
):
    raw = io.BytesIO()
    with ZipFile(raw, "w") as archive:
        archive.writestr(
            "xl/workbook.xml",
            """<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
            xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
            <sheets><sheet name="IndicesIPC" r:id="r1"/></sheets></workbook>""",
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>',
        )

        def cell(ref, value):
            return f'<c r="{ref}" t="inlineStr"><is><t>{value}</t></is></c>'

        rows = [
            cell("A3", title),
            cell("A8", base),
            cell("A9", "Mes") + cell("B9", "2026"),
            cell("A10", "Agosto") + cell("B10", "160.42"),
            cell("A11", "Septiembre"),
        ]
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            + "".join("<row>" + r + "</row>" for r in rows)
            + "</sheetData></worksheet>",
        )
    return raw.getvalue()


def test_ipc_index_checks_identity_base_and_leaves_unpublished_month_empty():
    assert hasattr(parsers, "parse_ipc_index")
    rows = parsers.parse_ipc_index(index_workbook())
    assert [(r.observed_on, r.value, r.unit) for r in rows] == [
        (date(2026, 8, 31), 160.42, "index_2018_100")
    ]
    for raw in [index_workbook(base="Base 2008=100"), index_workbook(title="IPC sin alimentos")]:
        with pytest.raises(FixedIncomeError):
            parsers.parse_ipc_index(raw)


def test_month_calendar_uses_explicit_ipc_link_date_and_not_other_events():
    assert hasattr(calendar, "parse_dane_calendar")
    raw = (
        b'<a class="cal_titlelink" href="/index.php/calendario/icalrepeat.detail/2026/10/07/'
        b'10227/-/indice-de-precios-al-consumidor-ipc"><strong>'
        b'Indice de Precios al Consumidor (IPC)</strong></a><a class="cal_titlelink" '
        b'href="/index.php/calendario/icalrepeat.detail/2026/10/13/999/-/other">'
        b"Resultados del IPC sin alimentos ni regulados (IPC)</a>"
    )
    result = calendar.parse_dane_calendar(raw)
    assert len(result) == 1
    assert result[0]["event_date"] == "2026-10-07"
    assert result[0]["event_time"] is None
    assert result[0]["event_id"] == "dane_10227"
    with pytest.raises(FixedIncomeError):
        calendar.parse_dane_calendar(raw.replace(b"2026/10/07", b"2026/02/30"))


def test_reviewed_index_and_calendar_sources_are_permitted():
    require_source(
        "ipc", "https://www.dane.gov.co/files/operaciones/IPC/ago2026/anex-IPC-Indices-ago2026.xlsx"
    )
    require_source("dane_calendar", "https://www.dane.gov.co/index.php/calendario")


def test_loaded_index_and_official_next_release_are_reported_without_pending_gap(tmp_path):
    from datetime import UTC, datetime

    from atlas_finance.fixed_income.ingest import import_source
    from atlas_finance.fixed_income.status import fixed_income_status

    now = datetime(2026, 10, 4, tzinfo=UTC)
    import_source(
        tmp_path,
        "ipc",
        "https://www.dane.gov.co/files/operaciones/IPC/ago2026/anex-IPC-Indices-ago2026.xlsx",
        index_workbook(),
        "ipc_index_xlsx",
        now,
    )
    raw = (
        b'<a class="cal_titlelink" href="/index.php/calendario/icalrepeat.detail/2026/10/07/'
        b'10227/-/indice-de-precios-al-consumidor-ipc">Indice de Precios al Consumidor (IPC)</a>'
    )
    import_source(
        tmp_path,
        "dane_calendar",
        "https://www.dane.gov.co/index.php/calendario",
        raw,
        "dane_calendar_html",
        now,
    )
    state = fixed_income_status(tmp_path, date(2026, 10, 4))
    row = next(r for r in state["series"] if r["series"] == "ipc_index")
    assert row["freshness"] == "next_release_scheduled"
    assert not any("IPC" in gap for gap in state["gaps"])


def test_index_success_does_not_hide_failed_variations_in_same_update(tmp_path):
    from datetime import UTC, datetime

    from atlas_finance.fixed_income.ingest import IPC_HISTORY, IPC_TECHNICAL, update
    from atlas_finance.fixed_income.status import fixed_income_status

    year = datetime.now(UTC).year

    def fetcher(sid, url):
        if url == IPC_HISTORY:
            return (
                f'<a href="/files/operaciones/IPC/ene{year}/anex-IPC-ene{year}.xlsx">v</a>'
            ).encode()
        if url == IPC_TECHNICAL:
            return b'<a href="/files/operaciones/IPC/ago2026/anex-IPC-Indices-ago2026.xlsx">i</a>'
        if "anex-IPC-Indices-" in url:
            return index_workbook()
        raise FixedIncomeError("HTTP 500: synthetic source failure")

    result = update(tmp_path, fetcher)
    assert any(b["observations"] for b in result["batches"])
    source = next(s for s in fixed_income_status(tmp_path)["sources"] if s["source_id"] == "ipc")
    assert source["last_attempt_status"] == "error"
    assert "HTTP 500" in source["last_error"]
