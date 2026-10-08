"""Analysis catalogue: sealed, hash-chained instances of each TES data product.

Layout: ``<runtime>/fixed-income/catalog/<product>/<as_of>/<instance_id>/artifact.json`` (plus
extra files for the weekly monitor) and the ledger ``fixed-income/ledgers/catalog.jsonl``.
An instance is never edited: unchanged inputs write nothing and a changed input for the same
``as_of`` creates a new instance whose ``supersedes`` points to the previous one.
"""

from __future__ import annotations

import json
import re
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.analytics import ANALYTICS_VERSION
from atlas_finance.fixed_income.catalog.builders import (
    BUILDER_IDS,
    BUILDERS,
    exactness_map,
    relevant_flags,
)
from atlas_finance.fixed_income.catalog.chain import (
    CatalogLedgerError,
    append_record,
    catalog_ledger_path,
    hash_of,
    read_catalog_ledger,
    sha256_bytes,
)
from atlas_finance.fixed_income.catalog.source import Analytics, load_analytics
from atlas_finance.project_focus import DISCLAIMER
from atlas_finance.runtime import config_root

CODE_VERSION = f"tes-catalog-1.0+{ANALYTICS_VERSION}"
POLICY = "tes_catalog_sealed_instances_no_selection_no_orders_v1"
VINTAGE_DEFAULT = "current_known_versions"
_ID_RE = re.compile(r"^[0-9a-f]{16}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_PRODUCT_RE = re.compile(r"^[a-z][a-z0-9-]{1,40}$")
_REQUIRED = (
    "product_id",
    "title",
    "question",
    "method_ref",
    "inputs",
    "cadence",
    "builder",
    "exactness",
    "attribution_ids",
    "public",
)

__all__ = [
    "CODE_VERSION",
    "CatalogLedgerError",
    "InstanceNotFound",
    "build_catalog",
    "instance_dir",
    "instance_id_for",
    "list_instances",
    "load_registry",
    "read_instance",
    "seal_instance",
    "verify_catalog",
]


class InstanceNotFound(FixedIncomeError):
    """Product or instance does not exist (the API maps this to 404)."""


# ---------------------------------------------------------------------------- registry


def _registry_doc(path: Path | None = None) -> dict:
    target = Path(path) if path else config_root() / "tes_catalog.json"
    try:
        doc = json.loads(target.read_text(encoding="utf-8"))
        if doc["schema_version"] != 1:
            raise ValueError("schema_version no compatible")
        seen = set()
        for product in doc["products"]:
            missing = [k for k in _REQUIRED if k not in product]
            if missing:
                raise ValueError(f"{product.get('product_id')}: faltan {missing}")
            if not _PRODUCT_RE.match(product["product_id"]) or product["product_id"] in seen:
                raise ValueError(f"product_id invalido o repetido: {product['product_id']}")
            if product["builder"] not in BUILDER_IDS or product["builder"] not in doc["builders"]:
                raise ValueError(f"constructor fuera del conjunto cerrado: {product['builder']}")
            seen.add(product["product_id"])
        return doc
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise FixedIncomeError(f"Registro del catalogo TES invalido: {exc}") from exc


def load_registry(path: Path | None = None) -> list[dict]:
    return [dict(p) for p in _registry_doc(path)["products"]]


def _product(product_id: str) -> dict:
    for product in load_registry():
        if product["product_id"] == product_id:
            return product
    raise InstanceNotFound(f"Producto desconocido: {product_id!r}")


# ---------------------------------------------------------------------------- sealing


def _attribution(product: dict, doc: dict, analytics: Analytics) -> list[str]:
    snapshot_texts = [str(t) for t in analytics.snapshot.get("attribution") or []]
    texts = doc.get("attributions", {})
    out: list[str] = []
    for attribution_id in product["attribution_ids"]:
        if attribution_id == "banrep":
            found = [t for t in snapshot_texts if "banco de la rep" in t.lower()]
        elif attribution_id == "dane":
            found = [t for t in snapshot_texts if "estad" in t.lower() and "dane" in t.lower()]
        else:
            found = []
        text = found[0] if found else texts.get(attribution_id)
        if text and text not in out:
            out.append(text)
    return out


def _inputs(analytics: Analytics, product: dict) -> list[dict]:
    wanted = set(product["inputs"])
    return [i for i in analytics.snapshot.get("inputs") or [] if i.get("series") in wanted]


def _dumps(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=1).encode("utf-8")


def _find_current(records: list[dict], product_id: str, as_of: str) -> dict | None:
    same = [
        r
        for r in records
        if r.get("kind") == "instance" and r["product_id"] == product_id and r["as_of"] == as_of
    ]
    return same[-1] if same else None


def _relative(product_id: str, as_of: str, instance_id: str) -> str:
    return (Path("fixed-income") / "catalog" / product_id / as_of / instance_id).as_posix()


def instance_id_for(product_id: str, analytics_build_id: str, data: dict) -> str:
    """Deterministic id from (product, analytics build, data hash)."""
    return hash_of({"product": product_id, "analytics_build_id": analytics_build_id, "data": data})[
        :16
    ]


def seal_instance(
    runtime: Path,
    product: dict,
    analytics: Analytics,
    data: dict,
    *,
    extra_files: dict[str, bytes] | None = None,
    inputs: list[dict] | None = None,
    flags: list[str] | None = None,
    now: datetime | None = None,
) -> tuple[dict, bool]:
    """Write one instance if it does not exist yet. Returns ``(envelope, created)``."""
    runtime = Path(runtime)
    doc = _registry_doc()
    product_id = product["product_id"]
    as_of = analytics.as_of
    instance_id = instance_id_for(product_id, analytics.build_id, data)
    ledger = catalog_ledger_path(runtime)
    records = read_catalog_ledger(ledger)
    final = runtime / _relative(product_id, as_of, instance_id)
    previous = _find_current(records, product_id, as_of)
    already = next(
        (
            r
            for r in records
            if r.get("instance_id") == instance_id and r["product_id"] == product_id
        ),
        None,
    )
    if final.joinpath("artifact.json").is_file():
        envelope = json.loads(final.joinpath("artifact.json").read_text(encoding="utf-8"))
        if already is None:  # sealed on disk but the process died before the ledger append
            _append(ledger, envelope, final, product_id, now)
        return envelope, False

    built_at = (now or datetime.now(UTC)).isoformat()
    envelope: dict = {
        "schema": f"tes.{product_id}.v1",
        "product_id": product_id,
        "instance_id": instance_id,
        "as_of": as_of,
        "built_at": built_at,
        "code_version": CODE_VERSION,
        "analytics_build_id": analytics.build_id,
        "vintage": analytics.snapshot.get("vintage", VINTAGE_DEFAULT),
        "inputs": inputs if inputs is not None else _inputs(analytics, product),
        "conventions": analytics.snapshot.get("conventions", {}),
        "exactness": exactness_map(data, product),
        "data": data,
        "flags": flags
        if flags is not None
        else relevant_flags(list(analytics.snapshot.get("flags") or []), data, product),
        "attribution": _attribution(product, doc, analytics),
        "disclaimer": analytics.snapshot.get("disclaimer") or DISCLAIMER,
        "supersedes": previous["instance_id"] if previous else None,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }
    if extra_files:
        envelope["files"] = {name: sha256_bytes(blob) for name, blob in sorted(extra_files.items())}
    envelope["sha256"] = hash_of(envelope)

    parent = final.parent
    parent.mkdir(parents=True, exist_ok=True)
    tmp = parent / f".tmp-{instance_id}-{uuid.uuid4().hex[:8]}"
    tmp.mkdir()
    try:
        files = {**(extra_files or {}), "artifact.json": _dumps(envelope)}
        for name, blob in files.items():
            with (tmp / name).open("xb") as handle:
                handle.write(blob)
        try:
            tmp.rename(final)
        except OSError:
            if not final.joinpath("artifact.json").is_file():
                raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    envelope = json.loads(final.joinpath("artifact.json").read_text(encoding="utf-8"))
    _append(ledger, envelope, final, product_id, now)
    return envelope, True


def _append(ledger: Path, envelope: dict, folder: Path, product_id: str, now) -> None:
    files = {}
    for entry in sorted(folder.iterdir()):
        if entry.name in {"artifact.json", *(envelope.get("files") or {})}:
            files[entry.name] = sha256_bytes(entry.read_bytes())
    append_record(
        ledger,
        {
            "kind": "instance",
            "product_id": product_id,
            "as_of": envelope["as_of"],
            "instance_id": envelope["instance_id"],
            "analytics_build_id": envelope["analytics_build_id"],
            "sha256": envelope["sha256"],
            "supersedes": envelope["supersedes"],
            "built_at": envelope["built_at"],
            "files": files,
            "path": _relative(product_id, envelope["as_of"], envelope["instance_id"]),
        },
        reader=read_catalog_ledger,
        error=CatalogLedgerError,
        policy=POLICY,
        now=now,
    )


# ---------------------------------------------------------------------------- public API


def build_catalog(runtime: Path, *, now: datetime | None = None) -> dict:
    """One instance per data product from the latest sealed analytics; idempotent."""
    runtime = Path(runtime)
    analytics = load_analytics(runtime)
    if analytics is None:
        return {
            "status": "no_data",
            "as_of": None,
            "analytics_build_id": None,
            "created": [],
            "unchanged": [],
            "skipped": [],
            "instances": {},
        }
    created: list[dict] = []
    unchanged: list[dict] = []
    skipped: list[str] = []
    instances: dict[str, str] = {}
    for product in load_registry():
        builder = BUILDERS.get(product["builder"])
        if builder is None:  # "monitor" is sealed by publish.build_monitor
            skipped.append(product["product_id"])
            continue
        data = builder(analytics, runtime)
        envelope, was_created = seal_instance(runtime, product, analytics, data, now=now)
        entry = {
            "product_id": product["product_id"],
            "instance_id": envelope["instance_id"],
            "supersedes": envelope["supersedes"],
        }
        (created if was_created else unchanged).append(entry)
        instances[product["product_id"]] = envelope["instance_id"]
    return {
        "status": "ok",
        "as_of": analytics.as_of,
        "analytics_build_id": analytics.build_id,
        "created": created,
        "unchanged": unchanged,
        "skipped": skipped,
        "instances": instances,
    }


def list_instances(runtime: Path) -> list[dict]:
    """Registry rows, each with ``instances`` (newest first)."""
    runtime = Path(runtime)
    try:
        records = [
            r
            for r in read_catalog_ledger(catalog_ledger_path(runtime))
            if r.get("kind") == "instance"
        ]
        error = None
    except CatalogLedgerError as exc:
        records, error = [], str(exc)
    superseded = {r["supersedes"]: r["instance_id"] for r in records if r.get("supersedes")}
    out = []
    for product in load_registry():
        rows = [
            {
                "instance_id": r["instance_id"],
                "as_of": r["as_of"],
                "built_at": r["built_at"],
                "sha256": r["sha256"],
                "superseded_by": superseded.get(r["instance_id"]),
            }
            for r in records
            if r["product_id"] == product["product_id"]
        ]
        rows.sort(key=lambda r: (r["as_of"], r["built_at"]), reverse=True)
        row = {**product, "instances": rows}
        if error:
            row["ledger_error"] = error
        out.append(row)
    return out


def instance_dir(runtime: Path, product_id: str, instance_id: str) -> Path:
    """Directory of a recorded instance; raises ``InstanceNotFound`` for anything else."""
    if not _PRODUCT_RE.match(str(product_id)) or not _ID_RE.match(str(instance_id)):
        raise InstanceNotFound("Identificador de producto o instancia no valido")
    _product(product_id)
    records = read_catalog_ledger(catalog_ledger_path(Path(runtime)))
    record = next(
        (
            r
            for r in records
            if r.get("kind") == "instance"
            and r["product_id"] == product_id
            and r["instance_id"] == instance_id
        ),
        None,
    )
    if record is None or not _DATE_RE.match(str(record["as_of"])):
        raise InstanceNotFound(f"No existe la instancia {product_id}/{instance_id}")
    root = (Path(runtime) / "fixed-income" / "catalog").resolve()
    folder = (root / product_id / record["as_of"] / instance_id).resolve()
    if root not in folder.parents:
        raise InstanceNotFound("Ruta fuera del catalogo")
    return folder


def read_instance(runtime: Path, product_id: str, instance_id: str) -> dict:
    folder = instance_dir(runtime, product_id, instance_id)
    try:
        envelope = json.loads((folder / "artifact.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise FixedIncomeError(f"Instancia ilegible: {product_id}/{instance_id}") from exc
    body = {k: v for k, v in envelope.items() if k != "sha256"}
    if envelope.get("sha256") != hash_of(body):
        raise FixedIncomeError(f"La instancia {product_id}/{instance_id} no coincide con su hash")
    return envelope


def verify_catalog(runtime: Path) -> dict:
    """Re-hash every artifact and sealed file and verify the ledger chain."""
    runtime = Path(runtime)
    errors: list[str] = []
    try:
        records = read_catalog_ledger(catalog_ledger_path(runtime))
    except CatalogLedgerError as exc:
        return {"ok": False, "errors": [str(exc)], "checked": 0}
    known = set()
    for record in records:
        if record.get("kind") != "instance":
            errors.append(f"registro {record.get('sequence')}: tipo desconocido")
            continue
        label = f"{record['product_id']}/{record['instance_id']}"
        known.add(label)
        folder = runtime / record["path"]
        try:
            envelope = json.loads((folder / "artifact.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            errors.append(f"{label}: artifact.json ausente o ilegible")
            continue
        body = {k: v for k, v in envelope.items() if k != "sha256"}
        if envelope.get("sha256") != hash_of(body):
            errors.append(f"{label}: el contenido no coincide con su sha256")
        if envelope.get("sha256") != record["sha256"]:
            errors.append(f"{label}: el sha256 difiere del registro del libro")
        if (envelope.get("instance_id"), envelope.get("product_id"), envelope.get("as_of")) != (
            record["instance_id"],
            record["product_id"],
            record["as_of"],
        ):
            errors.append(f"{label}: identidad del sobre distinta a la del libro")
        for name, digest in record.get("files", {}).items():
            try:
                actual = sha256_bytes((folder / name).read_bytes())
            except OSError:
                errors.append(f"{label}: falta {name}")
                continue
            if actual != digest:
                errors.append(f"{label}: {name} fue modificado")
        sidecar = folder / "raster.json"
        if sidecar.is_file():
            try:
                raster = json.loads(sidecar.read_text(encoding="utf-8"))
                for key, name in (("png", "card.png"), ("pdf", "monitor.pdf")):
                    entry = raster.get(key)
                    if entry and sha256_bytes((folder / name).read_bytes()) != entry["sha256"]:
                        errors.append(f"{label}: {name} no coincide con raster.json")
            except (OSError, ValueError, KeyError, TypeError):
                errors.append(f"{label}: raster.json ilegible")
    base = runtime / "fixed-income" / "catalog"
    if base.is_dir():
        for artifact in base.glob("*/*/*/artifact.json"):
            label = f"{artifact.parents[2].name}/{artifact.parent.name}"
            if label not in known:
                errors.append(f"{label}: instancia en disco sin registro en el libro")
    return {"ok": not errors, "errors": errors, "checked": len(known)}
