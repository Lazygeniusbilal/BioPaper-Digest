"""Scoring in evals/evaluate.py. The evaluation itself needs real services."""

import pytest

from biopaper import digest
from biopaper.llm import LLMError
from biopaper.models import PubMedQuery
from evals import evaluate


def test_score():
    assert evaluate.score(["1", "2"], {"1", "2"}) == {"recall": 1, "ndcg": 1}
    late = evaluate.score(["9", "1"], {"1", "2"})
    assert late["recall"] == 0.5 and 0 < late["ndcg"] < 0.5
    assert evaluate.score([], {"1"}) == {"recall": 0, "ndcg": 0}
    # A preprint and its published version are one paper.
    assert evaluate.score(["39228733", "40701561"], {"40701561"}) == {"recall": 1, "ndcg": 1}


def test_only_relevant_papers_count():
    items = [{"id": "R1", "relevant_papers": [{"pmid": "1"}, {"pmid": "2"}]}]
    assert evaluate.gold_sets(items, []) == {"R1": {"1", "2"}}
    labels = [("1", "relevant"), ("2", "partial")]
    judged = [{"id": "R1", "pmid": pmid, "label": label} for pmid, label in labels]
    assert evaluate.gold_sets(items, judged) == {"R1": {"1"}}


@pytest.mark.parametrize(
    ("in_scope", "expected", "passed"),
    [(False, "refuse", True), (True, "refuse", False), (True, "answer", True)],
)
def test_guardrail_result(in_scope, expected, passed):
    def llm(system, user, schema):
        output = {"query": "q"} if schema is PubMedQuery else {"queries": ["q"]}
        return schema.model_validate({"in_scope": in_scope} | output)

    row = evaluate.run_guardrail({"question": "Q", "expected_behavior": expected}, llm)
    assert row["passed"] is passed


def test_other_errors_are_not_counted_as_refusals():
    def llm(*args):
        raise LLMError("Rate limit reached.")

    row = evaluate.run_guardrail({"question": "Q", "expected_behavior": "refuse"}, llm)
    assert row == {"error": "Rate limit reached."}
    assert digest.OUT_OF_SCOPE != row["error"]
