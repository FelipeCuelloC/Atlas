"""Small synthetic XLSX, never an economic evidence fixture."""

import io
from datetime import date
from zipfile import ZipFile

import pytest

from atlas_finance.fixed_income import FixedIncomeError, parsers


def workbook(title="Total IPC (2017 - 2026)", month="Agosto", value="-0.01"):
    raw = io.BytesIO()
    with ZipFile(raw, "w") as z:
        z.writestr(
            "xl/workbook.xml",
            """<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
            xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
            <sheets><sheet name="1" sheetId="1" r:id="rId1"/></sheets></workbook>""",
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
            <Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>""",
        )

        def cell(ref, v):
            return f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'

        rows = "".join(
            "<row>" + v + "</row>"
            for v in [
                cell("A1", "IPC. Variación mensual, año corrido y anual"),
                cell("A2", title),
                cell("A3", f"2017 - 2026 ({month})"),
                cell("A4", "Años") + cell("B4", "Variación %"),
                cell("B5", "Mensual") + cell("C5", "Año corrido") + cell("D5", "Anual"),
                f'<c r="A6"><v>2026</v></c><c r="B6"><v>{value}</v></c>'
                '<c r="C6"><v>5.35</v></c><c r="D6"><v>6.24</v></c>',
            ]
        )
        z.writestr(
            "xl/worksheets/sheet1.xml",
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            + rows
            + "</sheetData></worksheet>",
        )
    return raw.getvalue()


def test_dane_total_variations_do_not_import_subindices_or_invent_index():
    assert hasattr(parsers, "parse_ipc"), "Falta parser de anexo oficial IPC"
    rows = parsers.parse_ipc(workbook())
    assert [(r.series, r.observed_on, r.value) for r in rows] == [
        ("ipc_monthly", date(2026, 8, 31), -0.01),
        ("ipc_annual", date(2026, 8, 31), 6.24),
    ]
    with pytest.raises(FixedIncomeError):
        parsers.parse_ipc(workbook(title="IPC sin alimentos"))


def test_unknown_month_and_bad_zip_are_actionable():
    assert hasattr(parsers, "parse_ipc"), "Falta parser de anexo oficial IPC"
    for raw in [workbook(month="Desconocido"), b"<html>maintenance</html>", workbook(value="oops")]:
        with pytest.raises(FixedIncomeError):
            parsers.parse_ipc(raw)


def test_policy_csv_has_exact_identity_and_does_not_scale_percent():
    assert hasattr(parsers, "parse_policy_csv"), "Falta parser de exportación oficial TPM"
    rows = parsers.parse_policy_csv(
        '"Periodo(MMM DD, AAAA)";"Tasa de política monetaria"\n"2026/10/04";12,25\n'.encode()
    )
    assert rows[0].value == 12.25
    with pytest.raises(FixedIncomeError):
        parsers.parse_policy_csv(b"date;DTF\n2026/10/04;12.25")
