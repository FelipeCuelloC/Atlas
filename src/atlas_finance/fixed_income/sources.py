from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.runtime import config_root

POLICY_SDMX = (
    "https://totoro.banrep.gov.co/nsi-jax-ws/rest/data/ESTAT,DF_CBR_DAILY_HIST,1.0/all/ALL/"
)
IPC_HISTORY = (
    "https://www.dane.gov.co/index.php/estadisticas-por-tema/precios-y-costos/"
    "indice-de-precios-al-consumidor-ipc/ipc-historico"
)
IPC_TECHNICAL = (
    "https://www.dane.gov.co/index.php/estadisticas-por-tema/precios-y-costos/"
    "indice-de-precios-al-consumidor-ipc/ipc-informacion-tecnica"
)
SOURCE_IDS = {
    "tes",
    "policy",
    "ipc",
    "auctions",
    "banrep_calendar",
    "dane_calendar",
    "auction_calendar",
}


def load_sources(path: Path | None = None) -> dict[str, dict]:
    try:
        payload = json.loads(
            (path or config_root() / "fixed_income_sources.json").read_text(encoding="utf-8")
        )
        if payload["schema_version"] != 1:
            raise ValueError("versión no compatible")
        date.fromisoformat(payload["reviewed_on"])
        rows = payload["sources"]
        result = {r["source_id"]: r | {"reviewed_on": payload["reviewed_on"]} for r in rows}
        if set(result) != SOURCE_IDS or len(result) != len(rows):
            raise ValueError("familias faltantes o duplicadas")
        for r in rows:
            for key in ("url", "terms_url", "origin", "publisher", "rights_basis", "format"):
                if not isinstance(r[key], str) or not r[key]:
                    raise ValueError(f"falta {key}")
            if r["status"] not in {"available", "restricted", "not_found"}:
                raise ValueError("estado no reconocido")
            if not isinstance(r.get("auto", True), bool):
                raise ValueError("auto debe ser booleano")
        return result
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise FixedIncomeError(
            f"Registro de fuentes inválido; revisar configuración: {exc}"
        ) from exc


def require_source(source_id: str, url: str, registry=None) -> dict:
    source = (registry or load_sources()).get(source_id)
    if not source or source["status"] != "available":
        raise FixedIncomeError(
            f"{source_id}: permiso/formato pendiente; descarga e ingesta bloqueadas"
        )
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise FixedIncomeError("URL de fuente no permitida") from exc
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or parsed.fragment
        or port not in (None, 443)
        or "%" in parsed.path
        or ".." in parsed.path
    ):
        raise FixedIncomeError("URL de fuente no permitida")
    allowed = url.rstrip("/") == source["url"].rstrip("/")
    if source_id == "ipc":
        allowed = (
            allowed
            or url == IPC_TECHNICAL
            or bool(
                re.fullmatch(
                    r"https://www\.dane\.gov\.co/files/operaciones/IPC/"
                    r"(?:ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)\d{4}/"
                    r"anex-IPC-(?:Indices-)?"
                    r"(?:ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)\d{4}\.xlsx",
                    url,
                )
            )
        )
    if source_id == "policy":
        allowed = allowed or url.startswith(POLICY_SDMX + "?")
    if not allowed:
        raise FixedIncomeError(f"URL no corresponde a fuente revisada {source_id}")
    return source
