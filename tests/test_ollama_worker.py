from __future__ import annotations

import json

import pytest

from atlas_finance.connectors.sec import RecentFiling
from atlas_finance.documents import chunk_document_text
from atlas_finance.ollama_worker import OllamaWorkerError, draft_evidence_brief


def _fragments():
    filing = RecentFiling(
        cik=1234567,
        accession_number="0001234567-25-000001",
        filing_date="2025-02-01",
        report_date="2024-12-31",
        acceptance_datetime=None,
        form="10-K",
        primary_document="atlas.htm",
        description=None,
        document_url="https://www.sec.gov/Archives/atlas.htm",
        source_url="https://data.sec.gov/submissions/atlas.json",
        source_hash="a" * 64,
        observed_at="2025-02-01T12:00:00+00:00",
    )
    text = "Item 1A. Risk Factors\n" + " ".join(f"risk{index}" for index in range(300))
    fragments, _ = chunk_document_text(
        text,
        document_id="doc-1",
        ticker="ATLS",
        cik=1234567,
        filing=filing,
        source_hash="b" * 64,
        observed_at="2025-02-01T12:00:00+00:00",
        chunk_words=100,
        overlap_words=20,
        max_fragments=10,
    )
    return tuple(fragments)


def test_local_ollama_draft_requires_citations_and_is_marked_unreviewed() -> None:
    fragments = _fragments()
    response = {
        "message": {
            "content": json.dumps(
                {
                    "overview": "Draft based only on supplied filing excerpts.",
                    "observations": [
                        {
                            "text": "The filing contains a risk discussion.",
                            "fragment_ids": [fragments[0].fragment_id],
                        }
                    ],
                    "questions": ["Which risk changed most since the prior filing?"],
                }
            )
        }
    }

    draft = draft_evidence_brief(
        ticker="ATLS",
        fragments=fragments,
        model="qwen3:4b",
        transport=lambda _url, _body, _timeout: json.dumps(response).encode(),
    )

    assert draft.status == "draft_unreviewed"
    assert draft.model == "qwen3:4b"
    assert draft.observations[0].fragment_ids == (fragments[0].fragment_id,)
    assert "verify" in draft.disclaimer.lower()


def test_ollama_draft_rejects_unknown_citation() -> None:
    response = {
        "message": {
            "content": json.dumps(
                {
                    "overview": "Draft",
                    "observations": [{"text": "Claim", "fragment_ids": ["invented"]}],
                    "questions": [],
                }
            )
        }
    }

    with pytest.raises(OllamaWorkerError, match="unknown citation"):
        draft_evidence_brief(
            ticker="ATLS",
            fragments=_fragments(),
            model="qwen3:4b",
            transport=lambda _url, _body, _timeout: json.dumps(response).encode(),
        )


def test_ollama_prompt_keeps_the_bounded_research_question() -> None:
    fragments = _fragments()
    captured: dict[str, object] = {}

    def transport(_url: str, body: bytes, _timeout: float) -> bytes:
        payload = json.loads(body)
        captured.update(json.loads(payload["messages"][1]["content"]))
        response = {
            "message": {
                "content": json.dumps(
                    {
                        "overview": "Bounded draft.",
                        "observations": [
                            {
                                "text": "A cited observation.",
                                "fragment_ids": [fragments[0].fragment_id],
                            }
                        ],
                        "questions": [],
                    }
                )
            }
        }
        return json.dumps(response).encode()

    draft_evidence_brief(
        ticker="ATLS",
        fragments=fragments,
        model="qwen3:4b",
        research_question="  What changed in the risk section?  ",
        transport=transport,
    )

    assert captured["research_question"] == "What changed in the risk section?"
    assert len(captured["evidence"]) == len(fragments)


def test_ollama_worker_refuses_remote_endpoint() -> None:
    with pytest.raises(OllamaWorkerError, match="local HTTP"):
        draft_evidence_brief(
            ticker="ATLS",
            fragments=_fragments(),
            model="qwen3:4b",
            endpoint="https://example.com",
        )


def test_ollama_worker_reports_truncated_structured_output() -> None:
    response = {
        "done_reason": "length",
        "message": {"content": '{"overview":"cut off"'},
    }

    with pytest.raises(OllamaWorkerError, match=r"incomplete JSON \(done_reason=length\)"):
        draft_evidence_brief(
            ticker="ATLS",
            fragments=_fragments(),
            model="qwen3:4b",
            transport=lambda _url, _body, _timeout: json.dumps(response).encode(),
        )
