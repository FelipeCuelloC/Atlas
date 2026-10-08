from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from hashlib import sha256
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
    parse_tes_uvr,
    xlsx_sheet,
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
    "tes_uvr_csv": ("tes", parse_tes_uvr),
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
        try:
            require_source(self.source_id, newurl)
        except FixedIncomeError as exc:
            raise FixedIncomeError(
                f"{exc}; redirección rechazada hacia {newurl} (HTTP {code}); revisar destino"
            ) from exc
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


TES_COP = "Títulos de Tesorería (TES), pesos - "
TES_UVR = "Títulos de Tesorería (TES), UVR - "


def sniff(raw: bytes) -> list[tuple[str, str]]:
    """(source_id, format_id) pairs a dropped file qualifies for; empty when unrecognised."""
    if raw[:2] == b"PK":
        for sheet, fmt in (("IndicesIPC", "ipc_index_xlsx"), ("1", "ipc_xlsx")):
            try:
                xlsx_sheet(raw, sheet)
                return [("ipc", fmt)]
            except FixedIncomeError:
                continue
        return []
    try:
        head = raw.decode("utf-8-sig").split("\n", 1)[0].strip().split(";")
    except UnicodeError:
        return []
    head = [h.strip().strip('"') for h in head]
    if not head or head[0] != "Periodo(MMM DD, AAAA)":
        return []
    if head == ["Periodo(MMM DD, AAAA)", "Tasa de política monetaria"]:
        return [("policy", "policy_csv")]
    found = []
    if any(TES_COP in h for h in head):
        found.append(("tes", "tes_csv"))
    if any(TES_UVR in h for h in head):
        found.append(("tes", "tes_uvr_csv"))
    return found


def import_inbox(runtime: Path, now=None) -> dict:
    """Import manual exports dropped in <runtime>/fixed-income/inbox/.

    Each file goes through import_source (and so require_source) with the registered
    reviewed URL of its family. Processed files move to inbox/processed/<sha256>_<name>;
    unrecognised files stay in place. Re-dropping identical bytes is a no-op for the
    store: a (raw sha, source, parser) batch that already exists is not imported again."""
    inbox = runtime / "fixed-income" / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    registry = load_sources()
    stamp = now or datetime.now(UTC)
    store = FixedIncomeStore(runtime)
    imported, skipped, errors = [], [], []
    for path in sorted(p for p in inbox.iterdir() if p.is_file()):
        name = path.name
        if name.startswith(".") or "secrets" in name.lower():
            skipped.append({"file": name, "reason": "nombre protegido; no se lee"})
            continue
        try:
            if path.stat().st_size > MAX_BYTES:
                raise FixedIncomeError("Original local supera 16 MiB")
            raw = path.read_bytes()
        except (OSError, FixedIncomeError) as exc:
            errors.append({"file": name, "error": str(exc)})
            continue
        targets = sniff(raw)
        if not targets:
            skipped.append({"file": name, "reason": "formato no reconocido; archivo sin tocar"})
            continue
        digest = sha256(raw).hexdigest()
        known = {(b["source_id"], b["parser"], b["raw_sha256"]) for b in store.batches()}
        failed = False
        for sid, fmt in targets:
            if (sid, fmt + ":" + PARSER_VERSION, digest) in known:
                imported.append(
                    {
                        "file": name,
                        "source_id": sid,
                        "format": fmt,
                        "inserted": False,
                        "already_imported": True,
                    }
                )
                continue
            try:
                result = import_source(runtime, sid, registry[sid]["url"], raw, fmt, stamp)
                imported.append(
                    {
                        "file": name,
                        "source_id": sid,
                        "format": fmt,
                        "inserted": result["inserted"],
                        "already_imported": False,
                        "batch_id": result["batch_id"],
                        "observations": result["observations"],
                    }
                )
            except FixedIncomeError as exc:
                failed = True
                errors.append({"file": name, "source_id": sid, "format": fmt, "error": str(exc)})
        if not failed:
            target = inbox / "processed" / f"{digest}_{name}"
            try:
                target.parent.mkdir(exist_ok=True)
                os.replace(path, target)
            except OSError as exc:
                errors.append({"file": name, "error": f"importado, pero no se pudo mover: {exc}"})
    return {"imported": imported, "skipped": skipped, "errors": errors}


class _Skipped(Exception):
    """Control flow only: the source is disabled with auto=false."""


def update(runtime: Path, fetcher=fetch) -> dict:
    registry = load_sources()
    errors, results, degraded = [], [], []

    def skip(sid):
        """`auto: false` sources are not fetched and leave no error receipt."""
        if registry[sid].get("auto", True):
            return False
        if not any(d["source_id"] == sid for d in degraded):
            degraded.append({"source_id": sid, "reason": "auto_disabled"})
        return True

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
    if not skip("policy"):
        get_and_import("policy", url, "policy_sdmx")
    try:
        if skip("ipc"):
            raise _Skipped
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
    except _Skipped:
        pass
    except (FixedIncomeError, UnicodeError, OSError) as exc:
        FixedIncomeStore(runtime).record_error("ipc", datetime.now(UTC), str(exc))
        errors.append({"source_id": "ipc", "error": str(exc)})
    if not skip("banrep_calendar"):
        get_and_import(
            "banrep_calendar", registry["banrep_calendar"]["url"], "banrep_calendar_html"
        )
    try:
        if skip("ipc"):
            raise _Skipped
        links = AnnexLinks()
        links.feed(fetcher("ipc", IPC_TECHNICAL).decode("utf-8"))
        urls = sorted({u for u in links.urls if "anex-IPC-Indices-" in u})
        if len(urls) != 1:
            raise FixedIncomeError("Página técnica DANE sin un índice IPC inequívoco")
        require_source("ipc", urls[0])
        get_and_import("ipc", urls[0], "ipc_index_xlsx")
    except _Skipped:
        pass
    except (FixedIncomeError, UnicodeError, OSError) as exc:
        FixedIncomeStore(runtime).record_error("ipc", datetime.now(UTC), str(exc))
        errors.append({"source_id": "ipc", "error": str(exc)})
    if not skip("dane_calendar"):
        get_and_import("dane_calendar", registry["dane_calendar"]["url"], "dane_calendar_html")
    # The family receipt reflects the entire run: index success cannot conceal
    # a failed IPC variations annex. Individual attempt receipts stay immutable.
    for sid in sorted({e["source_id"] for e in errors}):
        detail = " | ".join(e["error"] for e in errors if e["source_id"] == sid)
        FixedIncomeStore(runtime).record_error(sid, datetime.now(UTC), detail)
    for sid in sorted({e["source_id"] for e in errors}):
        degraded.append(
            {
                "source_id": sid,
                "reason": "error",
                "detail": " | ".join(e["error"] for e in errors if e["source_id"] == sid)[:300],
            }
        )
    return {
        "status": "partial" if errors else "updated_with_documented_gaps",
        "batches": results,
        "errors": errors,
        "degraded": degraded,
        "gaps": [
            "TES requiere exportación CSV oficial e importación explícita",
            "Subastas y su calendario bloqueados por permiso pendiente",
        ],
    }
