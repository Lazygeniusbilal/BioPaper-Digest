"""Schema, LLM wrapper, quote check and exports."""

import csv
import io
import json
import zipfile
from dataclasses import replace

import pytest
from conftest import summary_dict

from biopaper import digest, llm
from biopaper.export import Result, export_file, to_csv, to_markdown
from biopaper.models import MetricValue, PaperSummary, PubMedQueries, PubMedQuery, Ranking


def test_schema_is_strict_everywhere():
    schema = llm.strict_schema(PaperSummary)
    text = json.dumps(schema)
    assert "$ref" not in text and "$defs" not in text and '"default"' not in text

    def walk(node):
        if isinstance(node, dict):
            if "properties" in node:
                assert node["additionalProperties"] is False
                assert node["required"] == list(node["properties"])
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(schema)


def use_fake_provider(monkeypatch, *answers):
    answers = list(answers)

    def call(*args):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setitem(llm.PROVIDERS, "Fake", llm.Provider(call, ("m",), ""))
    return answers


def test_invalid_output_is_retried_once(monkeypatch):
    short = summary_dict() | {"takeaways": ["Only one."]}
    use_fake_provider(monkeypatch, json.dumps(short), json.dumps(summary_dict()))
    assert len(llm.generate("Fake", "m", "k", "", "", PaperSummary).takeaways) == 3

    use_fake_provider(monkeypatch, llm.InvalidOutput("cut off."), "not json")
    with pytest.raises(llm.LLMError, match="valid answer"):
        llm.generate("Fake", "m", "k", "", "", PaperSummary)


def test_queries_may_only_be_empty_when_out_of_scope():
    assert PubMedQueries(in_scope=False, queries=[]).queries == []
    assert PubMedQueries(in_scope=True, queries=[" a ", "a", ""]).queries == ["a"]
    for queries in ([], ["a", "b", "c", "d"]):
        with pytest.raises(ValueError, match="1 to 3"):
            PubMedQueries(in_scope=True, queries=queries)


def test_missing_key_never_calls_provider(monkeypatch):
    left = use_fake_provider(monkeypatch, "unused")
    with pytest.raises(llm.LLMError, match="API key"):
        llm.generate("Fake", "m", " ", "", "", PubMedQuery)
    assert left == ["unused"]


def test_quote_check_flags_invented_number(paper, summary):
    row = summary.metrics[0]
    assert digest.is_verified(row.sensitivity, paper)  # hyphen vs en dash is fine
    assert not digest.is_verified(row.specificity, paper)
    assert digest.is_verified(summary.study_design.sample_size, paper)


@pytest.mark.parametrize(
    ("value", "interval", "quote", "text", "expected"),
    [
        ("99.2%", None, "sensitivity of 99.2%", "a sensi-\ntivity of\n99.2% was", True),
        ("99.2%", None, "sensitivity of 99·2%", "a sensitivity of 99·2% was", True),
        ("99.2%", None, "sensitivity of 99.2%", "a sensitivity of 98.2% was", False),
        ("99.2%", "90-95", "sensitivity of 99.2%", "a sensitivity of 99.2% was", False),
        ("9.2%", None, "sensitivity of 99.2%", "a sensitivity of 99.2% was", False),
        ("99.2%", None, "99.2%", "a sensitivity of 99.2% was", False),
        ("high", None, "sensitivity was high", "sensitivity was high", False),
    ],
)
def test_quote_check_cases(paper, value, interval, quote, text, expected):
    item = MetricValue(value=value, confidence_interval=interval, quote=quote)
    assert digest.is_verified(item, replace(paper, text=text)) is expected


def test_paper_text_with_braces_reaches_prompt(paper, summary):
    seen = []
    digest.summarize(replace(paper, text="{x} {title}"), lambda s, u, m: seen.append(u) or summary)
    assert "{x} {title}" in seen[0]


def test_rerank_repairs_the_models_answer(paper):
    papers = [replace(paper, title=f"T{n}", text="{x}" if n > 1 else "") for n in range(1, 6)]
    seen = []

    def rerank(answer, limit):
        llm = lambda s, u, m: seen.append(u) or Ranking(ranking=answer)  # noqa: E731
        return [p.title for p in digest.rerank("Why {me}?", papers, limit, llm)]

    assert rerank([4, 99, 4, 0, -1, 2], 4) == ["T4", "T2", "T1", "T3"]
    assert "Why {me}?" in seen[0] and "{x}" in seen[0] and "No abstract" in seen[0]
    with pytest.raises(llm.LLMError, match="ranking"):
        rerank([99], 4)


def test_only_long_lists_are_shortlisted_by_title(paper):
    papers = [replace(paper, title=f"T{n}", text=f"abstract {n}") for n in range(1, 151)]
    seen = []

    def llm(system, user, schema):
        seen.append(user)
        return Ranking(ranking=[140, 1] if len(seen) == 1 else [1])

    assert digest.best_matches("Why {me}?", papers, 2, llm)[0].title == "T140"
    assert "150. T150" in seen[0] and "abstract" not in seen[0]
    assert seen[1].count("<paper ") == 100 and "abstract 140" in seen[1]

    seen.clear()
    digest.best_matches("Why?", papers[:100], 2, llm)
    assert len(seen) == 1 and seen[0].count("<paper ") == 100


def test_markdown_export(paper, summary):
    text = to_markdown([Result(paper, summary, "m")])
    assert r"A \<trial\> \| of \*cfDNA\*" in text
    assert "https://pubmed.ncbi.nlm.nih.gov/1/" in text
    row = next(line for line in text.splitlines() if line.startswith("| Trisomy 21"))
    assert "99.2% (95% CI 98.1-99.7)" in row
    assert r"97.5% \[unverified\]" in row
    assert row.count("Not reported") == 2


def test_csv_export(paper, summary):
    none = summary.model_copy(update={"metrics": []})
    risky = replace(paper, title="=HYPERLINK(1)")
    rows = list(
        csv.DictReader(io.StringIO(to_csv([Result(paper, summary, "m"), Result(risky, none, "m")])))
    )
    assert len(rows) == 2
    assert rows[0]["sensitivity_verified"] == "yes"
    assert rows[0]["specificity_verified"] == "no"
    assert rows[1]["title"] == "'=HYPERLINK(1)"
    assert rows[1]["sensitivity"] == "Not reported"


@pytest.mark.parametrize("kind", ["md", "csv"])
def test_separate_export_is_a_zip_with_one_file_per_paper(paper, summary, kind):
    unsafe = replace(paper, title="../../Étude: a/b")
    untitled = replace(paper, title="胎儿")
    results = [Result(p, summary, "m") for p in (unsafe, unsafe, untitled)]
    content, name, mime = export_file(results, kind, separate=True)
    assert (name, mime) == (f"biopaper-digest-{kind}.zip", "application/zip")
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        assert archive.namelist() == [
            f"01-tude-a-b.{kind}", f"02-tude-a-b.{kind}", f"03-paper.{kind}"
        ]
        for result, file in zip(results, archive.namelist()):
            assert archive.read(file) == export_file([result], kind)[0]
