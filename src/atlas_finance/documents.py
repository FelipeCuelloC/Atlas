from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

from atlas_finance.connectors.sec import RecentFiling, SecClient, SecDataError

DOCUMENT_FAMILIES = ("10-K", "10-Q", "8-K")
BLOCK_TAGS = {
    "address",
    "article",
    "br",
    "caption",
    "div",
    "footer",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "li",
    "p",
    "section",
    "table",
    "td",
    "th",
    "tr",
}
SKIP_TAGS = {"head", "script", "style", "noscript", "ix:header", "ix:hidden"}
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta"}
SECTION_PATTERN = re.compile(
    r"^(?P<section>(?:part\s+[ivx]+)|(?:item\s+\d+[a-z]?(?:\.\d+)?))\b",
    re.IGNORECASE,
)
WHITESPACE_PATTERN = re.compile(r"[ \t\f\v]+")
WORD_PATTERN = re.compile(r"\S+")


@dataclass(frozen=True)
class DocumentRecord:
    document_id: str
    ticker: str
    cik: int
    accession_number: str
    form: str
    filing_date: str
    report_date: str
    document_url: str
    source_hash: str
    observed_at: str
    cache_hit: bool
    local_snapshot: str
    characters: int
    fragments: int
    truncated: bool


@dataclass(frozen=True)
class EvidenceFragment:
    fragment_id: str
    document_id: str
    ticker: str
    cik: int
    accession_number: str
    form: str
    filing_date: str
    report_date: str
    document_url: str
    source_hash: str
    observed_at: str
    section: str
    chunk_index: int
    char_start: int
    char_end: int
    text: str
    evidence_label: str
    confidence: str


@dataclass(frozen=True)
class DocumentEvidencePackage:
    documents: tuple[DocumentRecord, ...]
    fragments: tuple[EvidenceFragment, ...]
    missing_families: tuple[str, ...]


def build_document_evidence(
    runtime_root: Path,
    *,
    ticker: str,
    cik: int,
    filings: tuple[RecentFiling, ...],
    client: SecClient,
    as_of: date,
    refresh: bool = False,
    offline: bool = False,
    chunk_words: int = 180,
    overlap_words: int = 30,
    max_fragments_per_document: int = 600,
) -> DocumentEvidencePackage:
    if chunk_words < 50 or overlap_words < 0 or overlap_words >= chunk_words:
        raise ValueError("document chunk settings are invalid")
    selected, missing = select_research_filings(filings, as_of=as_of)
    documents: list[DocumentRecord] = []
    fragments: list[EvidenceFragment] = []
    for filing in selected:
        if not filing.document_url:
            continue
        snapshot = client.get_document(
            filing.document_url,
            cache_key=(
                f"{cik:010d}-{filing.accession_number}-"
                f"{filing.primary_document or 'primary'}"
            ),
            refresh=refresh,
            offline=offline,
        )
        raw = snapshot.path.read_bytes()
        text = extract_html_text(raw)
        if len(text) < 200:
            raise SecDataError(
                f"SEC filing {filing.accession_number} produced insufficient extractable text"
            )
        document_id = _stable_id("DOCUMENT", cik, filing.accession_number, snapshot.sha256)
        document_fragments, truncated = chunk_document_text(
            text,
            document_id=document_id,
            ticker=ticker,
            cik=cik,
            filing=filing,
            source_hash=snapshot.sha256,
            observed_at=snapshot.observed_at,
            chunk_words=chunk_words,
            overlap_words=overlap_words,
            max_fragments=max_fragments_per_document,
        )
        documents.append(
            DocumentRecord(
                document_id=document_id,
                ticker=ticker,
                cik=cik,
                accession_number=filing.accession_number,
                form=filing.form,
                filing_date=filing.filing_date,
                report_date=filing.report_date or "",
                document_url=filing.document_url,
                source_hash=snapshot.sha256,
                observed_at=snapshot.observed_at,
                cache_hit=snapshot.cache_hit,
                local_snapshot=str(snapshot.path.relative_to(runtime_root.resolve())),
                characters=len(text),
                fragments=len(document_fragments),
                truncated=truncated,
            )
        )
        fragments.extend(document_fragments)
    return DocumentEvidencePackage(
        documents=tuple(documents),
        fragments=tuple(fragments),
        missing_families=missing,
    )


def select_research_filings(
    filings: tuple[RecentFiling, ...], *, as_of: date
) -> tuple[tuple[RecentFiling, ...], tuple[str, ...]]:
    eligible = [
        filing
        for filing in filings
        if date.fromisoformat(filing.filing_date) <= as_of and filing.document_url
    ]
    selected: list[RecentFiling] = []
    missing: list[str] = []
    for family in DOCUMENT_FAMILIES:
        exact = [filing for filing in eligible if filing.form == family]
        amended = [filing for filing in eligible if filing.form == f"{family}/A"]
        candidates = exact or amended
        if not candidates:
            missing.append(family)
            continue
        selected.append(
            max(candidates, key=lambda filing: (filing.filing_date, filing.accession_number))
        )
    return tuple(selected), tuple(missing)


def extract_html_text(raw: bytes) -> str:
    try:
        source = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        source = raw.decode("latin-1")
    parser = _VisibleTextParser()
    try:
        parser.feed(source)
        parser.close()
    except (ValueError, AssertionError) as exc:
        raise SecDataError("SEC filing HTML could not be parsed safely") from exc
    lines = []
    for raw_line in "".join(parser.parts).splitlines():
        line = WHITESPACE_PATTERN.sub(" ", raw_line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def chunk_document_text(
    text: str,
    *,
    document_id: str,
    ticker: str,
    cik: int,
    filing: RecentFiling,
    source_hash: str,
    observed_at: str,
    chunk_words: int,
    overlap_words: int,
    max_fragments: int,
) -> tuple[list[EvidenceFragment], bool]:
    section_words: list[tuple[str, list[tuple[str, int, int]]]] = []
    current_section = "unclassified"
    cursor = 0
    for line in text.splitlines():
        line_start = text.find(line, cursor)
        cursor = line_start + len(line) + 1
        section_match = SECTION_PATTERN.match(line)
        if section_match and len(line) <= 240:
            current_section = line[:160]
        words = [
            (match.group(0), line_start + match.start(), line_start + match.end())
            for match in WORD_PATTERN.finditer(line)
        ]
        if not words:
            continue
        if section_words and section_words[-1][0] == current_section:
            section_words[-1][1].extend(words)
        else:
            section_words.append((current_section, words))

    fragments: list[EvidenceFragment] = []
    step = chunk_words - overlap_words
    for section, words in section_words:
        for start in range(0, len(words), step):
            selection = words[start : start + chunk_words]
            chunk_index = len(fragments)
            fragment_text = " ".join(word[0] for word in selection)
            fragments.append(
                EvidenceFragment(
                    fragment_id=_stable_id(
                        "FRAGMENT", document_id, chunk_index, selection[0][1], selection[-1][2]
                    ),
                    document_id=document_id,
                    ticker=ticker,
                    cik=cik,
                    accession_number=filing.accession_number,
                    form=filing.form,
                    filing_date=filing.filing_date,
                    report_date=filing.report_date or "",
                    document_url=filing.document_url or "",
                    source_hash=source_hash,
                    observed_at=observed_at,
                    section=section,
                    chunk_index=chunk_index,
                    char_start=selection[0][1],
                    char_end=selection[-1][2],
                    text=fragment_text,
                    evidence_label="fact_source_reported",
                    confidence="high",
                )
            )
            if len(fragments) >= max_fragments:
                return fragments, True
            if start + chunk_words >= len(words):
                break
    return fragments, False


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_stack: list[bool] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lowered = tag.lower()
        if lowered in VOID_TAGS:
            if lowered in BLOCK_TAGS and not self._is_skipping:
                self.parts.append("\n")
            return
        attributes = {key.lower(): (value or "").lower() for key, value in attrs}
        style = attributes.get("style", "").replace(" ", "")
        hidden = (
            lowered in SKIP_TAGS
            or "display:none" in style
            or "visibility:hidden" in style
            or "hidden" in attributes
        )
        self._skip_stack.append((self._skip_stack[-1] if self._skip_stack else False) or hidden)
        if lowered in BLOCK_TAGS and not self._is_skipping:
            self.parts.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in BLOCK_TAGS and not self._is_skipping:
            self.parts.append("\n")
        if self._skip_stack:
            self._skip_stack.pop()

    def handle_data(self, data: str) -> None:
        if not self._is_skipping:
            self.parts.append(data)

    @property
    def _is_skipping(self) -> bool:
        return self._skip_stack[-1] if self._skip_stack else False


def _stable_id(*parts: object) -> str:
    payload = "|".join(str(part) for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
