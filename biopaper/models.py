"""Data models shared by the whole app.

`Paper` is our input. `PaperSummary` is what the LLM must return: its JSON schema
is sent to the provider, so field descriptions here are part of the prompt.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .constants import PUBMED_ARTICLE_URL

NOT_REPORTED = "Not reported"


@dataclass(frozen=True)
class Paper:
    """A paper to summarize, from PubMed or an uploaded PDF."""

    title: str
    text: str  # abstract or full PDF text; empty if PubMed has no abstract
    source: Literal["abstract", "pdf"]
    authors: tuple[str, ...] = ()
    journal: str = ""
    published: str = ""
    pmid: str = ""
    note: str = ""  # shown to the user, e.g. pages with no readable text

    @property
    def url(self) -> str:
        return f"{PUBMED_ARTICLE_URL}{self.pmid}/" if self.pmid else ""

    @property
    def source_label(self) -> str:
        return "From abstract" if self.source == "abstract" else "From full PDF"

    @property
    def content_id(self) -> str:
        return hashlib.sha256(f"{self.title}\0{self.text}".encode()).hexdigest()


class CitedValue(BaseModel):
    value: str = Field(description="Value exactly as printed in the paper, including units or %.")
    quote: str = Field(
        description="Short passage copied verbatim from the paper that contains the value."
    )


class MetricValue(BaseModel):
    value: str = Field(description="Value exactly as printed, e.g. '99.2%'. Never calculated.")
    confidence_interval: str | None = Field(
        description="Confidence interval as printed, e.g. '95% CI 98.1-99.7'. Null if not reported."
    )
    quote: str = Field(
        description="Passage copied verbatim from the paper that contains the value and, "
        "if reported, its confidence interval."
    )


class MetricSet(BaseModel):
    condition: str = Field(
        description="Condition, test or subgroup these metrics apply to, e.g. 'Trisomy 21'."
    )
    sensitivity: MetricValue | None = Field(description="Null if not reported.")
    specificity: MetricValue | None = Field(description="Null if not reported.")
    ppv: MetricValue | None = Field(description="Positive predictive value. Null if not reported.")
    npv: MetricValue | None = Field(description="Negative predictive value. Null if not reported.")


class StudyDesign(BaseModel):
    design: str = Field(description="Study type, e.g. 'Retrospective cohort'.")
    sample_size: CitedValue | None = Field(description="Sample size (N). Null if not reported.")
    population: Literal["selected", "unselected", "mixed", "not_reported"] = Field(
        description="'selected' = enrolled for elevated risk or another selecting criterion; "
        "'unselected' = general or average-risk population."
    )
    population_details: str = Field(description="One sentence on who was studied.")
    follow_up: CitedValue | None = Field(
        description="Follow-up completeness or attrition rate. Null if not reported."
    )


class PaperSummary(BaseModel):
    study_design: StudyDesign
    metrics: list[MetricSet] = Field(
        description="One entry per condition or subgroup. Empty if the paper reports none of "
        "sensitivity, specificity, PPV or NPV."
    )
    caveats: list[str] = Field(
        description="1 or 2 bullets on potential sample size or selection biases."
    )
    takeaways: list[str] = Field(
        description="Exactly 3 brief plain-language bullets for clinicians and genetic counselors."
    )

    # Checked here, not in the JSON schema: providers differ on array-length keywords.
    @field_validator("caveats")
    @classmethod
    def _check_caveats(cls, value: list[str]) -> list[str]:
        if not 1 <= len(value) <= 2:
            raise ValueError("caveats must contain 1 or 2 items")
        return value

    @field_validator("takeaways")
    @classmethod
    def _check_takeaways(cls, value: list[str]) -> list[str]:
        if len(value) != 3:
            raise ValueError("takeaways must contain exactly 3 items")
        return value


class ScopeCheck(BaseModel):
    """Decided before the query is written, in the same LLM call."""

    in_scope: bool = Field(
        description="True if the text is a genuine biomedical research question or topic."
    )


class PubMedQuery(ScopeCheck):
    query: str = Field(
        description="PubMed boolean query, without any date filter. Empty if not in scope."
    )


class PubMedQueries(ScopeCheck):
    queries: list[str] = Field(
        description="2 or 3 different PubMed boolean queries, without any date filter. "
        "Empty if not in scope."
    )

    @field_validator("queries")
    @classmethod
    def _clean_queries(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(query.strip() for query in value if query.strip()))

    @model_validator(mode="after")
    def _check_queries(self) -> PubMedQueries:
        if self.in_scope and not 1 <= len(self.queries) <= 3:
            raise ValueError("queries must contain 1 to 3 items")
        return self


class Ranking(BaseModel):
    ranking: list[int] = Field(description="Paper numbers, most relevant first, without repeats.")


METRIC_LABELS = {
    "sensitivity": "Sensitivity",
    "specificity": "Specificity",
    "ppv": "PPV",
    "npv": "NPV",
}
