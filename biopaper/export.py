"""Markdown and CSV export, as one file or a ZIP with one file per paper."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass
from typing import Literal

from .digest import is_verified
from .models import METRIC_LABELS, NOT_REPORTED, CitedValue, MetricValue, Paper, PaperSummary

DISCLAIMER = (
    "AI-generated summary. Not medical advice. Check figures against the original paper."
)
UNVERIFIED = "unverified"


@dataclass(frozen=True)
class Result:
    paper: Paper
    summary: PaperSummary
    model: str


def escape_md(text: str) -> str:
    """Show text literally, so paper content cannot inject links, images or formatting."""
    return re.sub(r"([\\`*_\[\]<>|$#~!])", r"\\\1", " ".join(text.split()))


def show(item: CitedValue | MetricValue | None, paper: Paper) -> str:
    """Plain-text value, with its interval and an 'unverified' flag where needed."""
    if item is None:
        return NOT_REPORTED
    interval = getattr(item, "confidence_interval", None)
    text = f"{item.value} ({interval})" if interval else item.value
    return text if is_verified(item, paper) else f"{text} [{UNVERIFIED}]"


def population(summary: PaperSummary) -> str:
    return summary.study_design.population.replace("_", " ").capitalize()


def summary_markdown(result: Result) -> str:
    """The body of one summary; also used by the app to display it."""
    paper, summary = result.paper, result.summary
    study = summary.study_design
    lines = [
        "### Study design & cohort",
        f"- **Design:** {escape_md(study.design)}",
        f"- **Sample size (N):** {escape_md(show(study.sample_size, paper))}",
        f"- **Population:** {population(summary)}. {escape_md(study.population_details)}",
        f"- **Follow-up / attrition:** {escape_md(show(study.follow_up, paper))}",
        "",
        "### Key metrics",
    ]
    if summary.metrics:
        lines += [
            "| Condition | " + " | ".join(METRIC_LABELS.values()) + " |",
            "|---" * (len(METRIC_LABELS) + 1) + "|",
        ]
        for row in summary.metrics:
            cells = [row.condition, *(show(getattr(row, key), paper) for key in METRIC_LABELS)]
            lines.append("| " + " | ".join(map(escape_md, cells)) + " |")
    else:
        lines.append("Sensitivity, specificity, PPV and NPV were not reported.")
    lines += ["", "### Methodological caveats"]
    lines += [f"- {escape_md(item)}" for item in summary.caveats]
    lines += ["", "### Clinical takeaway"]
    lines += [f"- {escape_md(item)}" for item in summary.takeaways]
    return "\n".join(lines)


def to_markdown(results: list[Result]) -> str:
    parts = ["# BioPaper Digest", f"_{DISCLAIMER}_"]
    for result in results:
        paper = result.paper
        details = [
            ", ".join(paper.authors),
            paper.journal,
            paper.published,
            f"{paper.source_label}, {result.model}",
            paper.note,
        ]
        parts.append(f"## {escape_md(paper.title)}")
        parts.append("  \n".join(escape_md(item) for item in details if item))
        if paper.url:
            parts.append(f"[PubMed {paper.pmid}]({paper.url})")
        parts.append(summary_markdown(result))
    return "\n\n".join(parts) + "\n"


def to_csv(results: list[Result]) -> str:
    """One row per paper and condition; papers without metrics get one row."""
    columns = ["title", "authors", "journal", "published", "pmid", "url", "source", "note"]
    columns += ["model", "design", "sample_size", "population", "population_details", "follow_up"]
    columns += ["condition"]
    for key in METRIC_LABELS:
        columns += [key, f"{key}_ci", f"{key}_verified", f"{key}_quote"]
    columns += ["caveats", "takeaways"]

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, columns, restval="")
    writer.writeheader()
    for result in results:
        paper, summary = result.paper, result.summary
        study = summary.study_design
        base = {
            "title": paper.title,
            "authors": "; ".join(paper.authors),
            "journal": paper.journal,
            "published": paper.published,
            "pmid": paper.pmid,
            "url": paper.url,
            "source": paper.source,
            "note": paper.note,
            "model": result.model,
            "design": study.design,
            "sample_size": show(study.sample_size, paper),
            "population": population(summary),
            "population_details": study.population_details,
            "follow_up": show(study.follow_up, paper),
            "caveats": " | ".join(summary.caveats),
            "takeaways": " | ".join(summary.takeaways),
        }
        for metrics in summary.metrics or [None]:
            row = dict(base)
            row["condition"] = metrics.condition if metrics else ""
            for key in METRIC_LABELS:
                item = getattr(metrics, key) if metrics else None
                row[key] = item.value if item else NOT_REPORTED
                if item:
                    row[f"{key}_ci"] = item.confidence_interval or NOT_REPORTED
                    row[f"{key}_verified"] = "yes" if is_verified(item, paper) else "no"
                    row[f"{key}_quote"] = item.quote
            writer.writerow({name: _safe_cell(value) for name, value in row.items()})
    return buffer.getvalue()


def export_file(
    results: list[Result], kind: Literal["md", "csv"], separate: bool = False
) -> tuple[bytes, str, str]:
    """The download as (content, file name, MIME type). `separate` gives a ZIP, one file each."""
    if separate:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for number, result in enumerate(results, 1):
                # A fixed default date keeps the bytes the same each time the page reruns.
                info = zipfile.ZipInfo(f"{number:02}-{_slug(result.paper.title)}.{kind}")
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16  # otherwise unreadable once unzipped on Unix
                archive.writestr(info, export_file([result], kind)[0])
        return buffer.getvalue(), f"biopaper-digest-{kind}.zip", "application/zip"
    if kind == "csv":  # the BOM lets Excel detect UTF-8
        return to_csv(results).encode("utf-8-sig"), "biopaper-digest.csv", "text/csv"
    return to_markdown(results).encode(), "biopaper-digest.md", "text/markdown"


def _slug(title: str) -> str:
    """A safe file name: titles are untrusted and may contain '/' or '..'."""
    return re.sub(r"[^a-z0-9]+", "-", title.lower())[:60].strip("-") or "paper"


def _safe_cell(value: str) -> str:
    """Stop spreadsheets from running text such as '=HYPERLINK(...)' as a formula."""
    return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value
