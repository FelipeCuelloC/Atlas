from __future__ import annotations

import csv
import io
import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from atlas_finance.connectors.world_common import (
    RetrievedWorldSource,
    WorldSourceError,
    WorldSourceTransport,
    fetch_immutable_source,
)

GDELT_LAST_UPDATE = "https://data.gdeltproject.org/gdeltv2/lastupdate.txt"
GDELT_DAILY_INDEX = "https://data.gdeltproject.org/events/"
GDELT_ARCHIVE_PATTERN = re.compile(r"([0-9]{14})\.export\.CSV\.zip$")
GDELT_DAILY_ARCHIVE_PATTERN = re.compile(r"([0-9]{8})\.export\.CSV\.zip")


@dataclass(frozen=True)
class GdeltEvent:
    global_event_id: str
    event_date: str
    actor1_name: str | None
    actor1_country: str | None
    actor2_name: str | None
    actor2_country: str | None
    event_code: str
    root_event_code: str
    quad_class: int
    goldstein_scale: float
    mentions: int
    sources: int
    articles: int
    average_tone: float
    action_location: str | None
    action_country: str | None
    date_added: str
    source_url: str | None
    severity: float
    confidence: float
    event_type: str


class GdeltClient:
    def __init__(
        self,
        cache_root: Path,
        *,
        timeout: float = 60.0,
        transport: WorldSourceTransport | None = None,
    ) -> None:
        self.cache_root = cache_root
        self.timeout = timeout
        self.transport = transport

    def fetch_latest_events(
        self,
        *,
        country_codes: tuple[str, ...],
        minimum_absolute_goldstein: float = 2.0,
        minimum_sources: int = 1,
        maximum_events: int = 250,
        maximum_event_age_days: int = 30,
        cross_border_only: bool = False,
        feed: str = "daily",
        offline: bool = False,
        observed_at: datetime | None = None,
    ) -> tuple[RetrievedWorldSource, RetrievedWorldSource, tuple[GdeltEvent, ...]]:
        countries = {code.upper() for code in country_codes}
        if not countries or not 0 <= minimum_absolute_goldstein <= 10:
            raise WorldSourceError("GDELT event filter is invalid")
        if minimum_sources < 1 or not 1 <= maximum_events <= 2_000:
            raise WorldSourceError("GDELT source or event limit is invalid")
        if not 1 <= maximum_event_age_days <= 365 or feed not in {"daily", "realtime"}:
            raise WorldSourceError("GDELT event window or feed is invalid")
        listing_uri = GDELT_DAILY_INDEX if feed == "daily" else GDELT_LAST_UPDATE
        listing = fetch_immutable_source(
            provider="gdelt",
            source_type=("daily_event_index" if feed == "daily" else "last_update_index"),
            uri=listing_uri,
            cache_root=self.cache_root,
            license_name="GDELT-terms",
            timeout=self.timeout,
            offline=offline,
            observed_at=observed_at,
            transport=self.transport,
            suffix=".html" if feed == "daily" else ".txt",
        )
        try:
            lines = listing.read_bytes().decode("utf-8").splitlines()
        except UnicodeDecodeError as exc:
            raise WorldSourceError("GDELT update index is not UTF-8") from exc
        if feed == "daily":
            daily_names = GDELT_DAILY_ARCHIVE_PATTERN.findall("\n".join(lines))
            if not daily_names:
                raise WorldSourceError("GDELT daily index has no export archive")
            latest_day = max(daily_names)
            archive_uri = f"{GDELT_DAILY_INDEX}{latest_day}.export.CSV.zip"
        else:
            listed_archive_uri = next(
                (
                    part
                    for line in lines
                    for part in line.split()
                    if part.startswith(("http://", "https://"))
                    and part.endswith(".export.CSV.zip")
                ),
                None,
            )
            if listed_archive_uri is None:
                raise WorldSourceError("GDELT update index has no export archive")
            archive_uri = listed_archive_uri.replace(
                "http://data.gdeltproject.org/", "https://data.gdeltproject.org/", 1
            )
            if GDELT_ARCHIVE_PATTERN.search(archive_uri) is None:
                raise WorldSourceError("GDELT update index has an invalid export archive")
        archive = fetch_immutable_source(
            provider="gdelt",
            source_type=(
                "daily_event_export_archive"
                if feed == "daily"
                else "event_export_archive"
            ),
            uri=archive_uri,
            cache_root=self.cache_root,
            license_name="GDELT-terms",
            timeout=self.timeout,
            offline=offline,
            observed_at=observed_at,
            transport=self.transport,
            suffix=".zip",
        )
        events = _parse_archive(
            archive,
            countries=countries,
            minimum_absolute_goldstein=minimum_absolute_goldstein,
            minimum_sources=minimum_sources,
            maximum_event_age_days=maximum_event_age_days,
            cross_border_only=cross_border_only,
        )
        selected = sorted(
            events,
            key=lambda row: (
                -row.severity,
                -row.confidence,
                -row.sources,
                row.global_event_id,
            ),
        )[:maximum_events]
        return listing, archive, tuple(selected)


def _parse_archive(
    source: RetrievedWorldSource,
    *,
    countries: set[str],
    minimum_absolute_goldstein: float,
    minimum_sources: int,
    maximum_event_age_days: int,
    cross_border_only: bool,
) -> list[GdeltEvent]:
    try:
        with ZipFile(io.BytesIO(source.read_bytes())) as archive:
            members = [name for name in archive.namelist() if not name.endswith("/")]
            if len(members) != 1:
                raise WorldSourceError("GDELT archive must contain exactly one export file")
            payload = archive.read(members[0]).decode("utf-8")
    except (BadZipFile, UnicodeDecodeError, OSError) as exc:
        raise WorldSourceError("GDELT event archive is invalid") from exc
    events: list[GdeltEvent] = []
    reader = csv.reader(io.StringIO(payload), delimiter="\t")
    for row in reader:
        if len(row) < 58:
            raise WorldSourceError("GDELT event row has fewer than 58 columns")
        try:
            goldstein = float(row[30])
            source_count = int(row[32])
            actor_countries = {row[7].upper(), row[17].upper()} - {""}
            event_countries = {row[7].upper(), row[17].upper(), row[51].upper()} - {""}
            event_date = datetime.strptime(row[1], "%Y%m%d").date()
            publication_date = datetime.strptime(row[56][:8], "%Y%m%d").date()
            if (
                not event_countries.intersection(countries)
                or abs(goldstein) < minimum_absolute_goldstein
                or source_count < minimum_sources
                or (cross_border_only and len(actor_countries) < 2)
                or not 0 <= (publication_date - event_date).days <= maximum_event_age_days
            ):
                continue
            mentions = int(row[31])
            articles = int(row[33])
            confidence = min(
                1.0,
                0.3
                + 0.12 * math.log1p(max(source_count, 0))
                + 0.05 * math.log1p(max(mentions, 0)),
            )
            events.append(
                GdeltEvent(
                    global_event_id=row[0],
                    event_date=_date(row[1]),
                    actor1_name=row[6].strip() or None,
                    actor1_country=row[7].strip().upper() or None,
                    actor2_name=row[16].strip() or None,
                    actor2_country=row[17].strip().upper() or None,
                    event_code=row[26],
                    root_event_code=row[28].zfill(2),
                    quad_class=int(row[29]),
                    goldstein_scale=goldstein,
                    mentions=mentions,
                    sources=source_count,
                    articles=articles,
                    average_tone=float(row[34]),
                    action_location=row[50].strip() or None,
                    action_country=row[51].strip().upper() or None,
                    date_added=_timestamp(row[56]),
                    source_url=row[57].strip() or None,
                    severity=min(1.0, abs(goldstein) / 10.0),
                    confidence=confidence,
                    event_type=_event_type(row[28]),
                )
            )
        except (TypeError, ValueError) as exc:
            raise WorldSourceError("GDELT event row contains invalid values") from exc
    return events


def gdelt_publication_time(archive_uri: str) -> datetime:
    match = GDELT_ARCHIVE_PATTERN.search(archive_uri)
    if match is None:
        raise WorldSourceError("GDELT archive name has no publication timestamp")
    return datetime.strptime(match.group(1), "%Y%m%d%H%M%S").replace(tzinfo=UTC)


def _date(value: str) -> str:
    return datetime.strptime(value, "%Y%m%d").date().isoformat()


def _timestamp(value: str) -> str:
    format_string = "%Y%m%d" if len(value) == 8 else "%Y%m%d%H%M%S"
    return datetime.strptime(value, format_string).replace(tzinfo=UTC).isoformat()


def _event_type(root_code: str) -> str:
    try:
        code = int(root_code)
    except ValueError as exc:
        raise WorldSourceError("GDELT root event code is invalid") from exc
    labels = {
        1: "reported_public_statement",
        2: "reported_appeal",
        3: "reported_cooperation_intent",
        4: "reported_consultation",
        5: "reported_diplomatic_cooperation",
        6: "reported_material_cooperation",
        7: "reported_aid",
        8: "reported_yield",
        9: "reported_investigation",
        10: "reported_demand",
        11: "reported_disapproval",
        12: "reported_rejection",
        13: "reported_threat",
        14: "reported_protest",
        15: "reported_force_posture",
        16: "reported_relation_reduction",
        17: "reported_coercion",
        18: "reported_assault",
        19: "reported_fight",
        20: "reported_mass_violence",
    }
    if code not in labels:
        raise WorldSourceError("GDELT root event code is outside the CAMEO range")
    return labels[code]
