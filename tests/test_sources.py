"""PubMed and PDF input."""

import io
import json
from datetime import date
from pathlib import Path

import pytest
from conftest import make_pdf
from reportlab.pdfgen import canvas

from biopaper import pubmed
from biopaper.pdf import PDFError, read_pdf

XML = (Path(__file__).parent / "fixtures/pubmed.xml").read_bytes()


def wrap(article: str) -> bytes:
    return (
        "<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>7</PMID>"
        f"<Article>{article}</Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"
    ).encode()


def test_parses_real_articles():
    first, *rest = pubmed.parse_articles(XML)
    assert len(rest) == 2
    assert first.pmid == "43154831"
    assert first.url == "https://pubmed.ncbi.nlm.nih.gov/43154831/"
    assert first.authors[0] == "Mazza G"
    assert first.published == "2026-12-08"  # not the print issue, dated 2027
    assert "Student's t-tests" in first.text  # text inside <i> is kept
    assert first.text.startswith("OBJECTIVE: ") and "RESULTS: Of the 96" in first.text


def test_missing_abstract_date_and_collective_author():
    (paper,) = pubmed.parse_articles(
        wrap(
            "<ArticleTitle>T</ArticleTitle><AuthorList><Author><CollectiveName>The Group"
            "</CollectiveName></Author></AuthorList>"
        )
    )
    assert (paper.text, paper.published, paper.authors) == ("", "", ("The Group",))


def test_search_sends_dates_and_keeps_pubmed_order(monkeypatch):
    calls = []

    def fake_post(session, endpoint, params, api_key):
        calls.append(params)
        ids = ["43102118", "43154831"]
        return (
            json.dumps({"esearchresult": {"count": "87", "idlist": ids}}).encode()
            if endpoint.startswith("esearch")
            else XML
        )

    monkeypatch.setattr(pubmed, "_post", fake_post)
    result = pubmed.search("nipt", date(2026, 9, 1), date(2026, 12, 1))
    assert (calls[0]["mindate"], calls[0]["maxdate"]) == ("2026/09/01", "2026/12/01")
    assert calls[0]["datetype"] == "pdat"
    assert result.total == 87
    assert [p.pmid for p in result.papers] == ["43102118", "43154831"]


def test_candidates_are_merged_in_turn_and_bad_queries_skipped(monkeypatch):
    found = {"a": ["1", "2", "3"], "b": ["2", "4"], "bad": None}
    fetched = []

    def fake_post(session, endpoint, params, api_key):
        if endpoint.startswith("efetch"):
            fetched.append(params["id"])
            return XML
        assert params["sort"] == "relevance"
        ids = found[params["term"]]
        result = {"count": "3", "idlist": ids} if ids else {"ERROR": "bad"}
        return json.dumps({"esearchresult": result}).encode()

    monkeypatch.setattr(pubmed, "_post", fake_post)
    days = date(2026, 1, 1), date(2026, 1, 2)
    pubmed.find_candidates(["a", "bad", "b"], *days, 3)
    assert fetched == ["1,2,4"]
    with pytest.raises(pubmed.PubMedError):
        pubmed.find_candidates(["bad"], *days, 3)


@pytest.mark.parametrize("payload", [b"<html>", b'{"esearchresult": {"ERROR": "bad"}}'])
def test_search_errors_are_readable(monkeypatch, payload):
    monkeypatch.setattr(pubmed, "_post", lambda *a: payload)
    with pytest.raises(pubmed.PubMedError):
        pubmed.search("x", date(2026, 1, 1), date(2026, 1, 2))


def test_two_column_pdf_is_read_column_by_column():
    left = [(50, 700 - 20 * i, f"left{i} alpha beta gamma delta") for i in range(6)]
    right = [(320, 700 - 20 * i, f"right{i} epsilon zeta eta theta") for i in range(6)]
    paper = read_pdf(make_pdf(left + right), "My paper.pdf")
    assert paper.title == "My paper"
    assert paper.text.index("left5") < paper.text.index("right0")


def test_tightly_set_small_text_keeps_its_spaces():
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    for i in range(8):
        text = pdf.beginText(50, 700 - 12 * i)
        text.setFont("Times-Roman", 9)
        text.setWordSpace(-0.4)  # gaps of about 1.9 points, as in real journals
        text.textLine("sensitivity was reported for all cases")
        pdf.drawText(text)
    pdf.save()
    assert "sensitivity was reported for all" in read_pdf(buffer.getvalue(), "a.pdf").text


def test_print_date_uses_month_numbers():
    issue = "<Journal><JournalIssue><PubDate>{}</PubDate></JournalIssue></Journal>"
    for xml, expected in (
        ("<Year>2026</Year><Month>Dec</Month>", "2026-12"),
        ("<Year>2026</Year><Month>Dec</Month><Day>5</Day>", "2026-12-05"),
        ("<MedlineDate>2026 Nov-Dec</MedlineDate>", "2026 Nov-Dec"),
    ):
        (paper,) = pubmed.parse_articles(wrap(issue.format(xml)))
        assert paper.published == expected


def test_unreadable_pages_are_reported():
    text = [(50, 700 - 20 * i, "some readable words on this page") for i in range(10)]
    assert "2" in read_pdf(make_pdf(text, []), "a.pdf").note


@pytest.mark.parametrize("data", [make_pdf([]), b"not a pdf"])
def test_scanned_or_broken_pdf_is_rejected(data):
    with pytest.raises(PDFError):
        read_pdf(data, "a.pdf")
