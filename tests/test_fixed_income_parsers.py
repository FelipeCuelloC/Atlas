"""Synthetic fixtures only: no prospective evidence and no external requests."""

import importlib
from datetime import date

import pytest


def parser():
    # Missing implementation fails as an explicit behavior gap in the first RED run.
    assert importlib.util.find_spec("atlas_finance.fixed_income") is not None
    return importlib.import_module("atlas_finance.fixed_income.parsers")


def tes_csv(rows='"2026/09/25";12,42;13,2;13,75;3,1\n'):
    return (
        '"Periodo(MMM DD, AAAA)";'
        '"Tasa de interés Cero Cupón, Títulos de Tesorería (TES), pesos - 1 año";'
        '"Tasa de interés Cero Cupón, Títulos de Tesorería (TES), pesos - 5 años";'
        '"Tasa de interés Cero Cupón, Títulos de Tesorería (TES), pesos - 10 años";'
        '"Tasa de interés Cero Cupón, Títulos de Tesorería (TES), UVR - 1 año"\n' + rows
    ).encode("utf-8")


def test_tes_export_keeps_percent_units_and_excludes_uvr():
    result = parser().parse_tes(tes_csv())
    assert [(r.series, r.observed_on, r.value, r.unit) for r in result] == [
        ("tes_cop_1y", date(2026, 9, 25), 12.42, "percent"),
        ("tes_cop_5y", date(2026, 9, 25), 13.2, "percent"),
        ("tes_cop_10y", date(2026, 9, 25), 13.75, "percent"),
    ]


def test_missing_tes_point_is_not_zero_or_carried_forward():
    result = parser().parse_tes(tes_csv('"2026/09/25";12,42;;13,75;3,1\n'))
    assert [r.series for r in result] == ["tes_cop_1y", "tes_cop_10y"]


@pytest.mark.parametrize("raw", [b"<html>Error</html>", b"date;1y;5y;10y\n2026/09/25;1;2;3"])
def test_tes_rejects_ambiguous_headers_and_html(raw):
    with pytest.raises(ValueError):
        parser().parse_tes(raw)


def test_policy_sdmx_requires_correct_series_unit_and_status():
    raw = b"""<GenericData xmlns:g="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/data/generic">
    <g:Series><g:SeriesKey><g:Value id="REFERENCE_AREA" value="CO"/>
    <g:Value id="UNIT_MEASURE" value="PA"/><g:Value id="FREQ" value="D"/>
    <g:Value id="SUBJECT" value="IRCBR01"/></g:SeriesKey>
    <g:Obs><g:ObsDimension value="2026-10-01"/><g:ObsValue value="12.25"/>
    <g:Attributes><g:Value id="OBS_STATUS" value="A"/><g:Value id="UNIT_MULT" value="0"/>
    </g:Attributes></g:Obs></g:Series></GenericData>"""
    result = parser().parse_policy_xml(raw)
    assert [(r.series, r.value, r.observed_on) for r in result] == [
        ("policy_rate", 12.25, date(2026, 10, 1))
    ]
    with pytest.raises(ValueError):
        parser().parse_policy_xml(raw.replace(b'value="PA"', b'value="USD"'))


def test_changed_policy_html_is_not_silently_accepted():
    with pytest.raises(ValueError):
        parser().parse_policy_xml(b"<html>maintenance</html>")
