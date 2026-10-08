from __future__ import annotations

import calendar
import csv
import io
import re
import unicodedata
from datetime import date, datetime
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.quality import Observation


def number(value: str) -> float:
    try:
        return float(value.strip().replace(",", "."))
    except (ValueError, AttributeError) as exc:
        raise FixedIncomeError(f"Número inválido: {value!r}") from exc


def parse_tes(raw: bytes) -> list[Observation]:
    try:
        table = csv.reader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";")
        headers = next(table)
        if headers[0] != "Periodo(MMM DD, AAAA)":
            raise FixedIncomeError("Exportación TES: cabecera de fecha no reconocida")
        prefix = "Tasa de interés Cero Cupón, Títulos de Tesorería (TES), pesos - "
        names = {1: prefix + "1 año", 5: prefix + "5 años", 10: prefix + "10 años"}
        columns = {}
        for term, name in names.items():
            if headers.count(name) != 1:
                raise FixedIncomeError(f"Exportación TES: falta columna COP {term} años")
            columns[term] = headers.index(name)
        result = []
        for line, values in enumerate(table, 2):
            if not values:
                continue
            if len(values) != len(headers):
                raise FixedIncomeError(f"Exportación TES: fila {line} incompleta")
            day = datetime.strptime(values[0], "%Y/%m/%d").date()
            for term, column in columns.items():
                if values[column].strip():
                    result.append(Observation(f"tes_cop_{term}y", day, number(values[column])))
        return result
    except (UnicodeError, StopIteration, ValueError, csv.Error) as exc:
        raise FixedIncomeError(f"No se puede leer CSV TES oficial: {exc}") from exc


def parse_tes_uvr(raw: bytes) -> list[Observation]:
    """UVR columns of the same Banrep export. Separate from parse_tes so stored
    tes_csv batches keep replaying byte-for-byte under PARSER_VERSION h1-v1."""
    try:
        table = csv.reader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";")
        headers = next(table)
        if headers[0] != "Periodo(MMM DD, AAAA)":
            raise FixedIncomeError("Exportación TES: cabecera de fecha no reconocida")
        prefix = "Tasa de interés Cero Cupón, Títulos de Tesorería (TES), UVR - "
        names = {1: prefix + "1 año", 5: prefix + "5 años", 10: prefix + "10 años"}
        columns = {}
        for term, name in names.items():
            if headers.count(name) != 1:
                raise FixedIncomeError(f"Exportación TES: falta columna UVR {term} años")
            columns[term] = headers.index(name)
        result = []
        for line, values in enumerate(table, 2):
            if not values:
                continue
            if len(values) != len(headers):
                raise FixedIncomeError(f"Exportación TES: fila {line} incompleta")
            day = datetime.strptime(values[0], "%Y/%m/%d").date()
            for term, column in columns.items():
                if values[column].strip():
                    result.append(Observation(f"tes_uvr_{term}y", day, number(values[column])))
        return result
    except (UnicodeError, StopIteration, ValueError, csv.Error) as exc:
        raise FixedIncomeError(f"No se puede leer CSV TES oficial (UVR): {exc}") from exc


def xml_root(raw: bytes):
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise FixedIncomeError("XML con entidades no permitido")
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        raise FixedIncomeError("XML oficial inválido; comprobar servicio y formato") from exc


def parse_policy_xml(raw: bytes) -> list[Observation]:
    root = xml_root(raw)
    ns = {"g": "http://www.sdmx.org/resources/sdmxml/schemas/v2_1/data/generic"}
    result = []
    for series in root.findall(".//g:Series", ns):
        key = {v.get("id"): v.get("value") for v in series.findall("g:SeriesKey/g:Value", ns)}
        required = {"REFERENCE_AREA": "CO", "UNIT_MEASURE": "PA", "FREQ": "D", "SUBJECT": "IRCBR01"}
        if any(key.get(k) != v for k, v in required.items()):
            raise FixedIncomeError("SDMX TPM: dimensiones o unidades no reconocidas")
        attributes = {
            v.get("id"): v.get("value") for v in series.findall("g:Attributes/g:Value", ns)
        }
        for obs in series.findall("g:Obs", ns):
            attrs = attributes | {
                v.get("id"): v.get("value") for v in obs.findall("g:Attributes/g:Value", ns)
            }
            if attrs.get("UNIT_MULT") != "0" or attrs.get("OBS_STATUS") != "A":
                raise FixedIncomeError("SDMX TPM: escala/estado no acreditados")
            day, value = obs.find("g:ObsDimension", ns), obs.find("g:ObsValue", ns)
            if day is None or value is None:
                raise FixedIncomeError("SDMX TPM: observación incompleta")
            try:
                result.append(
                    Observation(
                        "policy_rate",
                        datetime.strptime(day.attrib["value"], "%Y-%m-%d").date(),
                        number(value.attrib["value"]),
                    )
                )
            except (KeyError, ValueError) as exc:
                raise FixedIncomeError("SDMX TPM: observación inválida") from exc
    if not result:
        raise FixedIncomeError("SDMX TPM sin observaciones; no aceptar páginas de error")
    return result


def parse_policy_csv(raw: bytes) -> list[Observation]:
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";")
        if next(reader) != ["Periodo(MMM DD, AAAA)", "Tasa de política monetaria"]:
            raise FixedIncomeError("TPM: exportación CSV de otra serie o cabecera modificada")
        result = []
        for row in reader:
            if len(row) != 2 or not row[1].strip():
                raise FixedIncomeError("TPM: fila incompleta")
            result.append(
                Observation(
                    "policy_rate", datetime.strptime(row[0], "%Y/%m/%d").date(), number(row[1])
                )
            )
        return result
    except (StopIteration, UnicodeError, ValueError) as exc:
        raise FixedIncomeError(f"TPM: CSV oficial inválido: {exc}") from exc


def text(value) -> str:
    normalized = unicodedata.normalize("NFKD", str(value))
    return " ".join("".join(c for c in normalized if not unicodedata.combining(c)).lower().split())


def xlsx_sheet(raw: bytes, sheet_name: str) -> list[dict[str, str]]:
    """Bounded OOXML value reader. No formulas evaluated, macros or external links."""
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    try:
        with ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            if len(entries) > 500 or sum(e.file_size for e in entries) > 48 * 1024 * 1024:
                raise FixedIncomeError("XLSX excede el límite descomprimido")
            if len({e.filename for e in entries}) != len(entries):
                raise FixedIncomeError("XLSX con entradas duplicadas")
            shared = []
            if "xl/sharedStrings.xml" in archive.namelist():
                shared = [
                    "".join(si.itertext())
                    for si in xml_root(archive.read("xl/sharedStrings.xml")).findall("s:si", ns)
                ]
            sheets = xml_root(archive.read("xl/workbook.xml")).findall("s:sheets/s:sheet", ns)
            selected = [s for s in sheets if s.attrib.get("name") == sheet_name]
            if len(selected) != 1:
                raise FixedIncomeError(f"XLSX sin hoja oficial {sheet_name}")
            rid = selected[0].attrib[
                "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
            ]
            relations = xml_root(archive.read("xl/_rels/workbook.xml.rels"))
            target = next(r.attrib["Target"] for r in relations if r.attrib.get("Id") == rid)
            path = target.lstrip("/") if target.startswith("/") else "xl/" + target
            if ".." in path or not path.startswith("xl/worksheets/"):
                raise FixedIncomeError("XLSX relación de hoja no permitida")
            result = []
            for row in xml_root(archive.read(path)).findall("s:sheetData/s:row", ns):
                values = {}
                for cell in row.findall("s:c", ns):
                    column = re.sub(r"\d", "", cell.attrib["r"])
                    value = cell.find("s:v", ns)
                    if cell.attrib.get("t") == "inlineStr":
                        value = "".join(cell.find("s:is", ns).itertext())
                    elif value is not None:
                        value = value.text or ""
                        if cell.attrib.get("t") == "s":
                            value = shared[int(value)]
                    else:
                        value = ""
                    values[column] = value
                result.append(values)
            return result
    except (BadZipFile, KeyError, IndexError, StopIteration, ValueError, AttributeError) as exc:
        raise FixedIncomeError(f"Anexo XLSX inválido o cambió su estructura: {exc}") from exc


MONTHS = {
    name: index
    for index, name in enumerate(
        [
            "enero",
            "febrero",
            "marzo",
            "abril",
            "mayo",
            "junio",
            "julio",
            "agosto",
            "septiembre",
            "octubre",
            "noviembre",
            "diciembre",
        ],
        1,
    )
}


def parse_ipc_index(raw: bytes) -> list[Observation]:
    rows = xlsx_sheet(raw, "IndicesIPC")
    cells = [text(v) for row in rows for v in row.values()]
    if "total, indice de precios al consumidor (ipc)" not in cells:
        raise FixedIncomeError("Índice IPC: identidad total nacional no acreditada")
    if "base diciembre de 2018 = 100,00" not in cells:
        raise FixedIncomeError("Índice IPC: base diciembre2018=100 no acreditada")
    headers = [r for r in rows if text(r.get("A", "")) == "mes"]
    if len(headers) != 1:
        raise FixedIncomeError("Índice IPC: cabecera Mes no inequívoca")
    years = {k: int(v) for k, v in headers[0].items() if k != "A" and re.fullmatch(r"\d{4}", v)}
    if not years or len(set(years.values())) != len(years):
        raise FixedIncomeError("Índice IPC: años faltantes o duplicados")
    result = []
    seen = set()
    for row in rows:
        month = MONTHS.get(text(row.get("A", "")))
        if month is None:
            continue
        if month in seen:
            raise FixedIncomeError("Índice IPC: mes duplicado")
        seen.add(month)
        for column, year in years.items():
            value = row.get(column, "").strip()
            if value:
                day = date(year, month, calendar.monthrange(year, month)[1])
                result.append(Observation("ipc_index", day, number(value), "index_2018_100"))
    if not result:
        raise FixedIncomeError("Índice IPC sin observaciones")
    return sorted(result, key=lambda r: r.observed_on)


def parse_ipc(raw: bytes) -> list[Observation]:
    rows = xlsx_sheet(raw, "1")
    titles = [text(row.get("A", "")) for row in rows]
    if not any(t.startswith("total ipc (") for t in titles):
        raise FixedIncomeError("Anexo DANE no acredita IPC total nacional")
    periods = [re.fullmatch(r"\d{4} - \d{4} \((\w+)\)", t) for t in titles]
    month_names = [m.group(1) for m in periods if m]
    if len(month_names) != 1 or month_names[0] not in MONTHS:
        raise FixedIncomeError("Anexo IPC sin mes inequívoco")
    month = MONTHS[month_names[0]]
    if not any(
        [text(row.get(k, "")) for k in ("B", "C", "D")] == ["mensual", "ano corrido", "anual"]
        for row in rows
    ):
        raise FixedIncomeError("Anexo IPC: cabeceras de variaciones no reconocidas")
    result = []
    for row in rows:
        year_text = row.get("A", "")
        if re.fullmatch(r"\d{4}", year_text):
            year = int(year_text)
            day = date(year, month, calendar.monthrange(year, month)[1])
            result.extend(
                [
                    Observation("ipc_monthly", day, number(row.get("B", ""))),
                    Observation("ipc_annual", day, number(row.get("D", ""))),
                ]
            )
    if not result:
        raise FixedIncomeError("Anexo IPC sin valores totales")
    return result
