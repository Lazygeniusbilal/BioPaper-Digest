"""The LLM tasks (build queries, rank papers, summarize a paper) and the quote check."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable

from . import prompts
from .constants import RERANK_CANDIDATES
from .llm import LLMError, generate
from .models import (
    CitedValue,
    MetricValue,
    Paper,
    PaperSummary,
    PubMedQueries,
    PubMedQuery,
    Ranking,
)

# generate() with provider, model and key already filled in: (system, user, schema) -> instance
Generate = Callable[..., object]

OUT_OF_SCOPE = (
    "This app only searches biomedical research. Please ask a relevant question, for example: "
    "How accurate is cell-free DNA testing for fetal RhD?"
)
MIN_QUOTE_LENGTH = 10  # a bare number would match almost anywhere


def make_generator(provider: str, model: str, api_key: str) -> Generate:
    return lambda system, user, schema: generate(provider, model, api_key, system, user, schema)


def build_query(question: str, llm: Generate) -> str:
    """Turn a plain-language question into a PubMed query. Irrelevant ones raise LLMError."""
    user = prompts.QUERY_USER.format(question=question.strip())
    answer = llm(prompts.QUERY_SYSTEM, user, PubMedQuery)
    if not answer.in_scope:
        raise LLMError(OUT_OF_SCOPE)
    query = answer.query.strip()
    if not query:
        raise LLMError("Could not turn this question into a search. Try rewording it.")
    return query


def build_queries(question: str, llm: Generate) -> list[str]:
    """Turn a question into several PubMed queries, to find more candidates for `rerank`."""
    user = prompts.QUERY_USER.format(question=question.strip())
    answer = llm(prompts.QUERIES_SYSTEM, user, PubMedQueries)
    if not answer.in_scope:
        raise LLMError(OUT_OF_SCOPE)
    return answer.queries


def best_matches(question: str, papers: list[Paper], limit: int, llm: Generate) -> list[Paper]:
    """The `limit` papers that best answer the question, best first."""
    if len(papers) > RERANK_CANDIDATES:
        papers = shortlist(question, papers, RERANK_CANDIDATES, llm)
    return rerank(question, papers, limit, llm)


def shortlist(question: str, papers: list[Paper], limit: int, llm: Generate) -> list[Paper]:
    """The `limit` most promising papers, judged by title only."""
    listing = "\n".join(f"{number}. {paper.title}" for number, paper in enumerate(papers, 1))
    user = prompts.SHORTLIST_USER.format(question=question.strip(), papers=listing, limit=limit)
    return _in_order(papers, llm(prompts.SHORTLIST_SYSTEM, user, Ranking).ranking, limit)


def rerank(question: str, papers: list[Paper], limit: int, llm: Generate) -> list[Paper]:
    """The `limit` papers that best answer the question, judged by abstract."""
    if len(papers) < 2:
        return papers[:limit]
    listing = "\n\n".join(
        prompts.RERANK_PAPER.format(
            number=number, title=paper.title, text=paper.text or "(No abstract available.)"
        )
        for number, paper in enumerate(papers, 1)
    )
    user = prompts.RERANK_USER.format(
        question=question.strip(), papers=listing, limit=min(limit, len(papers))
    )
    return _in_order(papers, llm(prompts.RERANK_SYSTEM, user, Ranking).ranking, limit)


def _in_order(papers: list[Paper], answer: list[int], limit: int) -> list[Paper]:
    """Apply the model's ranking. If it named too few papers, fill up in the order given."""
    ranked = [number - 1 for number in dict.fromkeys(answer) if 1 <= number <= len(papers)]
    if not ranked:
        raise LLMError("The model did not return a usable ranking.")
    order = dict.fromkeys([*ranked, *range(len(papers))])
    return [papers[index] for index in order][:limit]


def summarize(paper: Paper, llm: Generate) -> PaperSummary:
    user = prompts.SUMMARY_USER.format(
        scope=prompts.SCOPE[paper.source], title=paper.title, text=paper.text
    )
    return llm(prompts.SUMMARY_SYSTEM, user, PaperSummary)


def is_verified(item: CitedValue | MetricValue, paper: Paper) -> bool:
    """True if the quote is really in the paper and contains the reported numbers.

    This catches invented numbers. It cannot tell whether a real number was given
    the wrong label, so important figures still need a human check.
    """
    quote = _squash(item.quote)
    if len(quote) < MIN_QUOTE_LENGTH or quote not in _squash(paper.text):
        return False
    interval = getattr(item, "confidence_interval", None) or ""
    reported = _numbers(item.value)
    return bool(reported) and (reported | _numbers(interval)) <= _numbers(item.quote)


def _clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\u00ad", "")
    text = re.sub(r"(?<=\d)·(?=\d)", ".", text)  # Lancet-style decimal point
    return re.sub(r"[\u2010-\u2015\u2212]", "-", text)


def _squash(text: str) -> str:
    """Drop whitespace, hyphens and case, which PDF line breaks change."""
    return re.sub(r"[\s-]+", "", _clean(text)).casefold()


def _numbers(text: str) -> set[float]:
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", _clean(text))
    return {float(number) for number in re.findall(r"\d+(?:\.\d+)?", text)}
