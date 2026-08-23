from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass

from atlas_finance.documents import EvidenceFragment

TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
GENERIC_QUESTION_TERMS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "based",
    "be",
    "by",
    "comparative",
    "compare",
    "complete",
    "conflict",
    "conflicting",
    "current",
    "do",
    "does",
    "filing",
    "for",
    "from",
    "has",
    "have",
    "how",
    "in",
    "include",
    "into",
    "is",
    "latest",
    "model",
    "not",
    "normalized",
    "of",
    "on",
    "or",
    "period",
    "quarterly",
    "report",
    "reported",
    "sec",
    "starter",
    "target",
    "the",
    "this",
    "to",
    "value",
    "verify",
    "what",
    "when",
    "where",
    "which",
    "why",
    "with",
    "yet",
    "annual",
}
FINANCIAL_QUERY_TERMS = {
    "asset",
    "capital",
    "cash",
    "debt",
    "earning",
    "eps",
    "equity",
    "expense",
    "flow",
    "income",
    "liability",
    "margin",
    "operating",
    "revenue",
    "sale",
    "share",
    "outstanding",
}


@dataclass(frozen=True)
class FragmentRelevance:
    fragment_id: str
    score: int
    matched_terms: tuple[str, ...]
    section_matches: tuple[str, ...]
    phrase_match: bool
    financial_statement_context: bool


@dataclass(frozen=True)
class EvidenceRelevanceAssessment:
    policy: str
    status: str
    question_terms: tuple[str, ...]
    matched_question_terms: tuple[str, ...]
    question_term_coverage: float
    best_score: int
    minimum_score: int
    minimum_question_term_coverage: float
    eligible_fragments: int
    selected_fragments: tuple[FragmentRelevance, ...]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def select_relevant_evidence(
    question: str,
    fragments: tuple[EvidenceFragment, ...],
    limit: int,
    *,
    minimum_score: int = 4,
    minimum_question_term_coverage: float = 0.25,
) -> tuple[tuple[EvidenceFragment, ...], EvidenceRelevanceAssessment]:
    if not 1 <= limit <= 20:
        raise ValueError("relevance selection limit must be between 1 and 20")
    if minimum_score < 1:
        raise ValueError("minimum relevance score must be positive")
    if not 0 < minimum_question_term_coverage <= 1:
        raise ValueError("minimum question-term coverage must be in (0, 1]")
    question_terms = _question_terms(question)
    if not question_terms:
        return (), _assessment(
            question_terms=(),
            selected=(),
            minimum_score=minimum_score,
            minimum_coverage=minimum_question_term_coverage,
            status="insufficient_no_specific_question_terms",
        )

    ranked: list[tuple[int, int, int, EvidenceFragment, FragmentRelevance]] = []
    seen: set[str] = set()
    for index, fragment in enumerate(fragments):
        if fragment.fragment_id in seen:
            continue
        seen.add(fragment.fragment_id)
        text_tokens = _tokens(fragment.text)
        section_tokens = _tokens(fragment.section)
        text_counts = Counter(text_tokens)
        section_counts = Counter(section_tokens)
        matched = tuple(term for term in question_terms if text_counts[term] > 0)
        section_matched = tuple(term for term in question_terms if section_counts[term] > 0)
        phrase_match = _contains_phrase(text_tokens, question_terms) or _contains_phrase(
            section_tokens, question_terms
        )
        financial_statement_context = bool(
            set(question_terms) & FINANCIAL_QUERY_TERMS
            and "financial" in section_counts
            and "statement" in section_counts
        )
        score = (
            sum(min(text_counts[term], 3) * 2 for term in matched)
            + sum(min(section_counts[term], 2) * 3 for term in section_matched)
            + len(matched) * 2
            + (6 if phrase_match and len(question_terms) > 1 else 0)
            + (8 if financial_statement_context else 0)
        )
        if score <= 0:
            continue
        detail = FragmentRelevance(
            fragment_id=fragment.fragment_id,
            score=score,
            matched_terms=matched,
            section_matches=section_matched,
            phrase_match=phrase_match,
            financial_statement_context=financial_statement_context,
        )
        ranked.append((-score, -len(matched), index, fragment, detail))
    ranked.sort(key=lambda item: (item[0], item[1], item[2]))
    chosen = ranked[:limit]
    selected_fragments = tuple(item[3] for item in chosen)
    selected_details = tuple(item[4] for item in chosen)
    matched_union = {
        term
        for detail in selected_details
        for term in detail.matched_terms + detail.section_matches
    }
    best_score = selected_details[0].score if selected_details else 0
    coverage = len(matched_union) / len(question_terms)
    status = (
        "adequate"
        if best_score >= minimum_score and coverage >= minimum_question_term_coverage
        else "insufficient_relevance"
    )
    return selected_fragments, EvidenceRelevanceAssessment(
        policy="exact_canonical_token_relevance_v1",
        status=status,
        question_terms=question_terms,
        matched_question_terms=tuple(term for term in question_terms if term in matched_union),
        question_term_coverage=round(coverage, 6),
        best_score=best_score,
        minimum_score=minimum_score,
        minimum_question_term_coverage=minimum_question_term_coverage,
        eligible_fragments=len(ranked),
        selected_fragments=selected_details,
    )


def _assessment(
    *,
    question_terms: tuple[str, ...],
    selected: tuple[FragmentRelevance, ...],
    minimum_score: int,
    minimum_coverage: float,
    status: str,
) -> EvidenceRelevanceAssessment:
    return EvidenceRelevanceAssessment(
        policy="exact_canonical_token_relevance_v1",
        status=status,
        question_terms=question_terms,
        matched_question_terms=(),
        question_term_coverage=0.0,
        best_score=0,
        minimum_score=minimum_score,
        minimum_question_term_coverage=minimum_coverage,
        eligible_fragments=0,
        selected_fragments=selected,
    )


def _question_terms(question: str) -> tuple[str, ...]:
    terms: list[str] = []
    seen: set[str] = set()
    for token in _tokens(question):
        if token.isdigit() or token in GENERIC_QUESTION_TERMS or token in seen:
            continue
        seen.add(token)
        terms.append(token)
    return tuple(terms)


def _tokens(text: str) -> tuple[str, ...]:
    return tuple(_canonical(token) for token in TOKEN_PATTERN.findall(text.casefold()))


def _canonical(token: str) -> str:
    if token.endswith("ies") and len(token) > 4:
        return token[:-3] + "y"
    if token.endswith("s") and not token.endswith("ss") and len(token) > 4:
        return token[:-1]
    return token


def _contains_phrase(tokens: tuple[str, ...], phrase: tuple[str, ...]) -> bool:
    if len(phrase) < 2 or len(tokens) < len(phrase):
        return False
    width = len(phrase)
    return any(tokens[index : index + width] == phrase for index in range(len(tokens) - width + 1))
