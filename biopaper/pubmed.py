"""PubMed search through the free NCBI E-utilities API."""

from __future__ import annotations

import calendar
import json
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from itertools import zip_longest

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .constants import PUBMED_API_URL
from .models import Paper

MIN_INTERVAL = 0.35  # NCBI allows 3 requests/second without an API key


class PubMedError(Exception):
    """A PubMed problem with a message suitable for the user."""


@dataclass(frozen=True)
class SearchResult:
    total: int
    papers: list[Paper]


_MONTHS = {name: f"{number:02}" for number, name in enumerate(calendar.month_abbr) if name}
_throttle_lock = threading.Lock()
_last_request = 0.0


def _wait_turn() -> None:
    """Space out requests across all sessions of this process."""
    global _last_request
    with _throttle_lock:
        delay = _last_request + MIN_INTERVAL - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        _last_request = time.monotonic()


def _session() -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=1,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=None,  # both endpoints are read-only, so POST is safe to repeat
    )
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def _post(session: requests.Session, endpoint: str, params: dict, api_key: str) -> bytes:
    data = {"db": "pubmed", "tool": "biopaper-digest", **params}
    if api_key:
        data["api_key"] = api_key
    _wait_turn()
    try:
        response = session.post(PUBMED_API_URL + endpoint, data=data, timeout=30)
        response.raise_for_status()
    except requests.HTTPError as error:
        status = error.response.status_code
        hint = " Check your NCBI API key." if api_key and status == 400 else ""
        raise PubMedError(f"PubMed returned an error (HTTP {status}).{hint}") from None
    except requests.RequestException:
        raise PubMedError("Could not reach PubMed. Please try again in a moment.") from None
    return response.content


def search(
    query: str,
    start: date,
    end: date,
    max_results: int = 20,
    sort: str = "pub_date",
    api_key: str = "",
) -> SearchResult:
    """Return papers matching `query` published between `start` and `end`."""
    _check_dates(start, end)
    session = _session()
    total, ids = _find_ids(session, query, start, end, max_results, sort, api_key)
    return SearchResult(total, _fetch(session, ids, api_key))


def find_candidates(
    queries: list[str], start: date, end: date, max_results: int, api_key: str = ""
) -> list[Paper]:
    """Best matches of several queries, merged without duplicates.

    Takes papers from each query in turn, so every query contributes. A query that
    fails is skipped unless all of them fail.
    """
    _check_dates(start, end)
    session = _session()
    found, failure = [], None
    for query in queries:
        try:
            _, ids = _find_ids(session, query, start, end, max_results, "relevance", api_key)
            found.append(ids)
        except PubMedError as error:
            failure = error
    if failure and not found:
        raise failure
    merged = dict.fromkeys(i for row in zip_longest(*found) for i in row if i)
    return _fetch(session, list(merged)[:max_results], api_key)


def _check_dates(start: date, end: date) -> None:
    if start > end:
        raise PubMedError("The start date must be before the end date.")


def _find_ids(
    session: requests.Session,
    query: str,
    start: date,
    end: date,
    max_results: int,
    sort: str,
    api_key: str,
) -> tuple[int, list[str]]:
    """Total number of matches, and the PubMed IDs of the first `max_results`."""
    if not query.strip():
        raise PubMedError("Enter a search query first.")
    raw = _post(
        session,
        "esearch.fcgi",
        {
            "term": query,
            "retmode": "json",
            "retmax": max_results,
            "sort": sort,
            "datetype": "pdat",
            "mindate": start.strftime("%Y/%m/%d"),
            "maxdate": end.strftime("%Y/%m/%d"),
        },
        api_key,
    )
    try:
        result = json.loads(raw, strict=False)["esearchresult"]
        if "ERROR" in result:
            raise PubMedError(f"PubMed could not run this query: {result['ERROR']}")
        return int(result["count"]), result["idlist"]
    except (ValueError, KeyError, TypeError):
        raise PubMedError("PubMed sent an unexpected response. Please try again.") from None


def _fetch(session: requests.Session, ids: list[str], api_key: str) -> list[Paper]:
    """The papers with these PubMed IDs, in the same order."""
    if not ids:
        return []
    xml = _post(session, "efetch.fcgi", {"id": ",".join(ids), "retmode": "xml"}, api_key)
    by_id = {paper.pmid: paper for paper in parse_articles(xml)}
    return [by_id[i] for i in ids if i in by_id]


def parse_articles(xml: bytes) -> list[Paper]:
    """Convert EFetch XML to papers."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        raise PubMedError("PubMed sent an unreadable response. Please try again.") from None
    return [_parse_article(node) for node in root.iter("PubmedArticle")]


def _text(node: ET.Element | None) -> str:
    """All text inside a node, including nested tags such as <i> and <sup>."""
    return " ".join("".join(node.itertext()).split()) if node is not None else ""


def _parse_article(node: ET.Element) -> Paper:
    article = node.find("MedlineCitation/Article")
    sections = []
    for part in article.findall("Abstract/AbstractText"):
        body, label = _text(part), part.get("Label")
        if body:
            sections.append(f"{label}: {body}" if label else body)
    return Paper(
        title=_text(article.find("ArticleTitle")) or "Untitled",
        text="\n\n".join(sections),
        source="abstract",
        authors=tuple(filter(None, map(_author, article.findall("AuthorList/Author")))),
        journal=_text(article.find("Journal/ISOAbbreviation"))
        or _text(article.find("Journal/Title")),
        published=_published(article),
        pmid=_text(node.find("MedlineCitation/PMID")),
    )


def _author(node: ET.Element) -> str:
    group = _text(node.find("CollectiveName"))
    return group or f"{_text(node.find('LastName'))} {_text(node.find('Initials'))}".strip()


def _published(article: ET.Element) -> str:
    """Prefer the electronic date: print issues can be dated months in the future."""
    node = article.find("ArticleDate")
    if node is None:
        node = article.find("Journal/JournalIssue/PubDate")
    if node is None:
        return ""
    if medline := _text(node.find("MedlineDate")):
        return medline
    parts = [_text(node.find(tag)) for tag in ("Year", "Month", "Day")]
    return "-".join(_MONTHS.get(part, part.zfill(2)) for part in parts if part)
