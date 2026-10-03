from __future__ import annotations

import hashlib
import json
import mimetypes
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

WorldSourceTransport = Callable[[str, float, dict[str, str]], bytes]


class WorldSourceError(RuntimeError):
    """Raised when a world-intelligence source cannot be retrieved or verified."""


@dataclass(frozen=True)
class RetrievedWorldSource:
    provider: str
    source_type: str
    uri: str
    source_hash: str
    observed_at: datetime
    payload_path: Path
    media_type: str
    license: str

    @property
    def source_id(self) -> str:
        identity = "|".join((self.provider, self.source_type, self.uri, self.source_hash)).encode(
            "utf-8"
        )
        return f"source:{hashlib.sha256(identity).hexdigest()[:32]}"

    def read_bytes(self) -> bytes:
        payload = self.payload_path.read_bytes()
        if hashlib.sha256(payload).hexdigest() != self.source_hash:
            raise WorldSourceError("cached world-intelligence payload hash mismatch")
        return payload


def fetch_immutable_source(
    *,
    provider: str,
    source_type: str,
    uri: str,
    cache_root: Path,
    license_name: str,
    timeout: float = 30.0,
    offline: bool = False,
    observed_at: datetime | None = None,
    transport: WorldSourceTransport | None = None,
    headers: dict[str, str] | None = None,
    suffix: str | None = None,
) -> RetrievedWorldSource:
    if not provider.strip() or not source_type.strip() or not uri.startswith("https://"):
        raise WorldSourceError("world source provider, type and HTTPS URI are required")
    query_key = hashlib.sha256(uri.encode("utf-8")).hexdigest()[:24]
    query_root = cache_root.resolve() / provider / query_key
    if offline:
        return _load_cached(
            query_root=query_root,
            expected_uri=uri,
            expected_provider=provider,
            expected_source_type=source_type,
        )
    instant = (observed_at or datetime.now(UTC)).astimezone(UTC)
    sender = transport or _urlopen_transport
    request_headers = {
        "Accept": "application/json, text/plain, application/zip, text/csv, */*",
        "User-Agent": "Atlas/0.17 research-only world-intelligence",
        **(headers or {}),
    }
    try:
        payload = sender(uri, timeout, request_headers)
    except (OSError, urllib.error.URLError, urllib.error.HTTPError) as exc:
        raise WorldSourceError(f"{provider} source request failed: {exc}") from exc
    if not payload:
        raise WorldSourceError(f"{provider} returned an empty payload")
    source_hash = hashlib.sha256(payload).hexdigest()
    inferred_suffix = suffix or Path(urllib.request.url2pathname(uri.split("?", 1)[0])).suffix
    if not inferred_suffix:
        inferred_suffix = ".bin"
    if len(inferred_suffix) > 12 or not inferred_suffix.startswith("."):
        inferred_suffix = ".bin"
    media_type = mimetypes.guess_type(f"source{inferred_suffix}")[0] or "application/octet-stream"
    query_root.mkdir(parents=True, exist_ok=True)
    payload_path = query_root / f"{source_hash}{inferred_suffix.lower()}"
    if payload_path.exists() and payload_path.read_bytes() != payload:
        raise WorldSourceError("immutable source hash collision detected")
    payload_path.write_bytes(payload)
    metadata = {
        "schema_version": 1,
        "provider": provider,
        "source_type": source_type,
        "uri": uri,
        "source_hash": source_hash,
        "observed_at": instant.isoformat(),
        "payload_file": payload_path.name,
        "media_type": media_type,
        "license": license_name,
    }
    metadata_path = query_root / f"{source_hash}.metadata.json"
    metadata_path.write_text(
        json.dumps(metadata, indent=2, sort_keys=True, ensure_ascii=False),
        encoding="utf-8",
    )
    return RetrievedWorldSource(
        provider=provider,
        source_type=source_type,
        uri=uri,
        source_hash=source_hash,
        observed_at=instant,
        payload_path=payload_path,
        media_type=media_type,
        license=license_name,
    )


def parse_json_payload(source: RetrievedWorldSource) -> object:
    try:
        return json.loads(source.read_bytes().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WorldSourceError(f"{source.provider} returned invalid JSON") from exc


def _load_cached(
    *,
    query_root: Path,
    expected_uri: str,
    expected_provider: str,
    expected_source_type: str,
) -> RetrievedWorldSource:
    if not query_root.is_dir():
        raise WorldSourceError(f"no verified offline cache exists for {expected_provider}")
    candidates: list[tuple[datetime, RetrievedWorldSource]] = []
    for metadata_path in query_root.glob("*.metadata.json"):
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            observed_at = datetime.fromisoformat(str(metadata["observed_at"]))
            payload_path = (query_root / str(metadata["payload_file"])).resolve()
            payload_path.relative_to(query_root.resolve())
            source = RetrievedWorldSource(
                provider=str(metadata["provider"]),
                source_type=str(metadata["source_type"]),
                uri=str(metadata["uri"]),
                source_hash=str(metadata["source_hash"]),
                observed_at=observed_at.astimezone(UTC),
                payload_path=payload_path,
                media_type=str(metadata["media_type"]),
                license=str(metadata["license"]),
            )
        except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError):
            continue
        if (
            source.provider != expected_provider
            or source.source_type != expected_source_type
            or source.uri != expected_uri
            or not source.payload_path.is_file()
        ):
            continue
        source.read_bytes()
        candidates.append((source.observed_at, source))
    if not candidates:
        raise WorldSourceError(f"verified offline cache is unavailable for {expected_provider}")
    return max(candidates, key=lambda item: (item[0], item[1].source_hash))[1]


def _urlopen_transport(url: str, timeout: float, headers: dict[str, str]) -> bytes:
    request = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()
