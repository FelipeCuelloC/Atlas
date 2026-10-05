from __future__ import annotations

import json
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin
from urllib.request import HTTPRedirectHandler, Request, build_opener

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.calendar import parse_banrep_calendar, parse_dane_calendar
from atlas_finance.fixed_income.parsers import (
    parse_ipc,
    parse_ipc_index,
    parse_policy_csv,
    parse_policy_xml,
    parse_tes,
)
from atlas_finance.fixed_income.quality import validate
from atlas_finance.fixed_income.sources import (
    IPC_HISTORY,
    IPC_TECHNICAL,
    POLICY_SDMX,
    load_sources,
    require_source,
)
from atlas_finance.fixed_income.store import BOGOTA, FixedIncomeStore, normalized_hash

MAX_BYTES = 16 * 1024 * 1024
PARSERS = {
    "tes_csv": ("tes", parse_tes),
    "policy_csv": ("policy", parse_policy_csv),
    "policy_sdmx": ("policy", parse_policy_xml),
    "ipc_xlsx": ("ipc", parse_ipc),
    "ipc_index_xlsx": ("ipc", parse_ipc_index),
    "banrep_calendar_html": ("banrep_calendar", parse_banrep_calendar),
    "dane_calendar_html": ("dane_calendar", parse_dane_calendar),
}
PARSER_VERSION = "h1-v1"


class SourceRedirect(HTTPRedirectHandler):
    def __init__(self, source_id):
        self.source_id = source_id

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require_source(self.source_id, newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(source_id: str, url: str) -> bytes:
    require_source(source_id, url)
    request = Request(
        url,
        headers={
            "User-Agent": "Atlas/0.27 public-data research",
            "Accept": "application/xml,text/html,*/*",
        },
    )
    try:
        with build_opener(SourceRedirect(source_id)).open(request, timeout=25) as response:
            require_source(source_id, response.url)
            data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise FixedIncomeError("Fuente supera límite de 16 MiB; descarga rechazada")
            return data
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise FixedIncomeError(f"{source_id}: descarga oficial falló: {exc}") from exc


def import_source(runtime, source_id, url, raw, format_id, consulted_at=None):
    source = require_source(source_id, url)
    if len(raw) > MAX_BYTES:
        raise FixedIncomeError("Original supera límite de 16 MiB")
    spec = PARSERS.get(format_id)
    if not spec or spec[0] != source_id:
        raise FixedIncomeError("Formato no autorizado para esta fuente")
    values = spec[1](raw)
    rows, events = ([], values) if source_id.endswith("calendar") else (values, [])
    stamp = consulted_at or datetime.now(UTC)
    result = FixedIncomeStore(runtime).record(
        source_id,
        raw,
        url,
        format_id + ":" + PARSER_VERSION,
        rows,
        events,
        stamp,
        source_snapshot=source,
    )
    return result | {"source_id": source_id, "origin": source["origin"]}


class AnnexLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href", "")
            url = urljoin(IPC_HISTORY, href)
            if "anex-IPC-" in url and url.endswith(".xlsx"):
                self.urls.append(url)


def replay(runtime: Path, now=None) -> dict:
    store = FixedIncomeStore(runtime)
    store.verify()
    batches = store.batches()
    if not batches:
        raise FixedIncomeError("Sin originales para reproducción offline")
    for batch in batches:
        fmt = batch["parser"].split(":")[0]
        require_source(batch["source_id"], batch["source_url"])
        raw = (store.root / "raw" / batch["raw_sha256"] / "source.bin").read_bytes()
        spec = PARSERS.get(fmt)
        if not spec or spec[0] != batch["source_id"]:
            raise FixedIncomeError("Reproducción: formato de lote no compatible")
        values = spec[1](raw)
        rows, events = ([], values) if batch["source_id"].endswith("calendar") else (values, [])
        digest = normalized_hash(
            [[r.series, r.observed_on.isoformat(), float(r.value), r.unit] for r in rows], events
        )
        if digest != batch["normalized_sha256"]:
            raise FixedIncomeError("Reproducción difiere del lote conservado; revisar parser")
    return {"status": "replayed", "batches_replayed": len(batches), "network_requests": 0}


def import_manifest(runtime: Path, manifest: Path) -> dict:
    try:
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        if payload["schema_version"] != 1 or not isinstance(payload["files"], list):
            raise FixedIncomeError("Manifiesto de importación incompatible")
        entries = payload["files"]
        if not entries:
            raise FixedIncomeError("Manifiesto sin archivos oficiales")
        stamp = datetime.now(UTC)
        # Preflight all files and permissions before any batch is written.
        prepared = []
        for entry in entries:
            require_source(entry["source_id"], entry["source_url"])
            path = (manifest.parent / entry["path"]).resolve()
            if (
                not path.is_relative_to(manifest.parent.resolve())
                or "secrets" in {p.lower() for p in path.parts}
                or path.name.lower().startswith(".env")
            ):
                raise FixedIncomeError("ruta de importación fuera del directorio o protegida")
            if path.stat().st_size > MAX_BYTES:
                raise FixedIncomeError("Original local supera 16 MiB")
            raw = path.read_bytes()
            spec = PARSERS.get(entry["format"])
            if not spec or spec[0] != entry["source_id"]:
                raise FixedIncomeError("Formato no autorizado en manifiesto")
            parsed = spec[1](raw)
            if not entry["source_id"].endswith("calendar"):
                validate(parsed, entry["source_id"], stamp.astimezone(BOGOTA).date())
            prepared.append((entry, raw))
        results = [
            import_source(runtime, e["source_id"], e["source_url"], raw, e["format"], stamp)
            for e, raw in prepared
        ]
        return {"status": "imported", "batches": results, "network_requests": 0}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise FixedIncomeError(f"Importación local falló: {exc}") from exc


def update(runtime: Path, fetcher=fetch) -> dict:
    registry = load_sources()
    errors, results = [], []

    def get_and_import(sid, url, fmt):
        try:
            raw = fetcher(sid, url)
            result = import_source(runtime, sid, url, raw, fmt)
            results.append(result)
        except (FixedIncomeError, OSError) as exc:
            detail = str(exc)
            FixedIncomeStore(runtime).record_error(sid, datetime.now(UTC), detail)
            errors.append({"source_id": sid, "error": detail})

    year = datetime.now(UTC).astimezone(BOGOTA).year
    url = (
        POLICY_SDMX
        + "?"
        + urlencode(
            {
                "startPeriod": year,
                "endPeriod": year,
                "dimensionAtObservation": "TIME_PERIOD",
                "detail": "full",
            }
        )
    )
    get_and_import("policy", url, "policy_sdmx")
    try:
        page = fetcher("ipc", IPC_HISTORY)
        links = AnnexLinks()
        links.feed(page.decode("utf-8"))
        # Current-year annexes only, directly linked by the official archive.
        urls = sorted({u for u in links.urls if f"{year}.xlsx" in u})
        if not urls:
            raise FixedIncomeError("Archivo DANE sin anexos del año actual; comprobar publicación")
        for url in urls:
            require_source("ipc", url)
            get_and_import("ipc", url, "ipc_xlsx")
    except (FixedIncomeError, UnicodeError, OSError) as exc:
        FixedIncomeStore(runtime).record_error("ipc", datetime.now(UTC), str(exc))
        errors.append({"source_id": "ipc", "error": str(exc)})
    get_and_import("banrep_calendar", registry["banrep_calendar"]["url"], "banrep_calendar_html")
    try:
        links = AnnexLinks()
        links.feed(fetcher("ipc", IPC_TECHNICAL).decode("utf-8"))
        urls = sorted({u for u in links.urls if "anex-IPC-Indices-" in u})
        if len(urls) != 1:
            raise FixedIncomeError("Página técnica DANE sin un índice IPC inequívoco")
        require_source("ipc", urls[0])
        get_and_import("ipc", urls[0], "ipc_index_xlsx")
    except (FixedIncomeError, UnicodeError, OSError) as exc:
        FixedIncomeStore(runtime).record_error("ipc", datetime.now(UTC), str(exc))
        errors.append({"source_id": "ipc", "error": str(exc)})
    get_and_import("dane_calendar", registry["dane_calendar"]["url"], "dane_calendar_html")
    # The family receipt reflects the entire run: index success cannot conceal
    # a failed IPC variations annex. Individual attempt receipts stay immutable.
    for sid in sorted({e["source_id"] for e in errors}):
        detail = " | ".join(e["error"] for e in errors if e["source_id"] == sid)
        FixedIncomeStore(runtime).record_error(sid, datetime.now(UTC), detail)
    return {
        "status": "partial" if errors else "updated_with_documented_gaps",
        "batches": results,
        "errors": errors,
        "gaps": [
            "TES requiere exportación CSV oficial e importación explícita",
            "Subastas y su calendario bloqueados por permiso pendiente",
        ],
    }
