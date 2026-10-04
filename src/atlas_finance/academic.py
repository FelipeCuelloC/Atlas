"""Academic provenance; cataloguing never certifies an investment method."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]{0,79}\Z")
MODULES = {"monitor", "company", "quant", "lab", "world", "economic-brain", "phase4", "jobs"}
EDITORIAL = {"unknown", "current", "corrected", "retracted", "concern"}
PUBLICATIONS = {"peer_reviewed", "working_paper", "author_manuscript", "review", "standard"}


class AcademicError(ValueError):
    """A catalog field or reference is invalid; never infer missing validation."""


def require_id(value: object, field: str = "paper_id") -> str:
    if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
        raise AcademicError(
            f"{field}: use un identificador de letras minúsculas, números y guiones"
        )
    return value


def _read(path: Path, key: str) -> dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise AcademicError(f"No se pudo leer el catálogo {path.name}: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise AcademicError("schema_version: se requiere la versión 1")
    if not isinstance(payload.get(key), list):
        raise AcademicError(f"{key}: se requiere una lista")
    return payload


def load_catalog(path: Path) -> dict[str, object]:
    payload = _read(path, "papers")
    seen: set[str] = set()
    for paper in payload["papers"]:
        if not isinstance(paper, dict):
            raise AcademicError("paper: ficha inválida")
        paper_id = require_id(paper.get("paper_id"))
        if paper_id in seen:
            raise AcademicError(f"paper_id: duplicado {paper_id}")
        seen.add(paper_id)
        for field in ("title", "identifier"):
            if not isinstance(paper.get(field), str) or not paper[field].strip():
                raise AcademicError(f"{paper_id}.{field}: obligatorio")
        authors = paper.get("authors")
        if (
            not isinstance(authors, list)
            or not authors
            or any(not isinstance(author, str) or not author.strip() for author in authors)
        ):
            raise AcademicError(f"{paper_id}.authors: lista de autores obligatoria")
        year = paper.get("year")
        if type(year) is not int or not 1800 <= year <= 2100:
            raise AcademicError(f"{paper_id}.year: año inválido")
        source = paper.get("source_url")
        if not isinstance(source, str) or urlsplit(source).scheme != "https":
            raise AcademicError(f"{paper_id}.source_url: se requiere una fuente HTTPS")
        if paper.get("publication_type") not in PUBLICATIONS:
            raise AcademicError(f"{paper_id}.publication_type: tipo editorial inválido")
        if paper.get("editorial_status") not in EDITORIAL:
            raise AcademicError(f"{paper_id}.editorial_status: estado desconocido")
        if paper["editorial_status"] != "unknown" and not paper.get("editorial_source"):
            raise AcademicError(
                f"{paper_id}.editorial_source: falta evidencia del estado editorial"
            )
        claims = paper.get("claims")
        if not isinstance(claims, list):
            raise AcademicError(f"{paper_id}.claims: se requiere una lista")
        claim_ids: set[str] = set()
        for claim in claims:
            if not isinstance(claim, dict) or not isinstance(claim.get("text"), str):
                raise AcademicError(f"{paper_id}.claim: afirmación inválida")
            claim_id = require_id(claim.get("claim_id"), "claim_id")
            if claim_id in claim_ids:
                raise AcademicError(f"{paper_id}.claim_id: duplicado")
            claim_ids.add(claim_id)
    return payload


def load_methods(path: Path, catalog: dict[str, object]) -> dict[str, object]:
    payload = _read(path, "methods")
    papers = {paper["paper_id"]: paper for paper in catalog["papers"]}
    seen: set[str] = set()
    for method in payload["methods"]:
        if not isinstance(method, dict):
            raise AcademicError("method: ficha inválida")
        method_id = require_id(method.get("method_id"), "method_id")
        if method_id in seen:
            raise AcademicError(f"method_id: duplicado {method_id}")
        seen.add(method_id)
        if method.get("module") not in MODULES:
            raise AcademicError(f"{method_id}.module: área inválida")
        for field in ("name", "claim", "implementation_status", "validation_status"):
            if not isinstance(method.get(field), str) or not method[field].strip():
                raise AcademicError(f"{method_id}.{field}: obligatorio")
        for field in ("assumptions", "limits", "references"):
            if not isinstance(method.get(field), list):
                raise AcademicError(f"{method_id}.{field}: lista obligatoria")
        for reference in method["references"]:
            if not isinstance(reference, dict):
                raise AcademicError(f"{method_id}.reference: vínculo inválido")
            paper = papers.get(reference.get("paper_id"))
            if paper is None:
                raise AcademicError(f"{method_id}.paper_id: referencia inexistente")
            if reference.get("claim_id") not in {c["claim_id"] for c in paper["claims"]}:
                raise AcademicError(f"{method_id}.claim_id: afirmación inexistente")
            if reference.get("relation") not in {"supports", "limits", "contradicts"}:
                raise AcademicError(f"{method_id}.relation: vínculo inválido")
            if reference["relation"] == "supports" and paper["editorial_status"] == "retracted":
                raise AcademicError(f"{method_id}: retracted paper no puede fundamentar el método")
            page = reference.get("page")
            if page is not None and (type(page) is not int or page < 1):
                raise AcademicError(f"{method_id}.page: página inválida")
            version = reference.get("version_hash")
            if (page is None) != (version is None) or (
                version is not None
                and (not isinstance(version, str) or not re.fullmatch(r"[a-f0-9]{64}", version))
            ):
                raise AcademicError(
                    f"{method_id}.version_hash: cita exige página y versión SHA-256"
                )
    return payload


def methods_for_module(methods: dict[str, object], module: str) -> list[dict[str, object]]:
    return [method for method in methods["methods"] if method["module"] == module]
