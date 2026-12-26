import io

import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from biopaper.models import Paper, PaperSummary

ABSTRACT = (
    "RESULTS: We enrolled 1,234 pregnancies from the general population. For trisomy 21, "
    "sensitivity was 99.2% (95% CI 98.1–99.7) and specificity was 99.9%."
)


def summary_dict() -> dict:
    return {
        "study_design": {
            "design": "Prospective cohort",
            "sample_size": {"value": "1,234", "quote": "We enrolled 1,234 pregnancies"},
            "population": "unselected",
            "population_details": "General population.",
            "follow_up": None,
        },
        "metrics": [
            {
                "condition": "Trisomy 21",
                "sensitivity": {
                    "value": "99.2%",
                    "confidence_interval": "95% CI 98.1-99.7",
                    "quote": "sensitivity was 99.2% (95% CI 98.1-99.7)",
                },
                "specificity": {
                    "value": "97.5%",  # invented: the text says 99.9%
                    "confidence_interval": None,
                    "quote": "specificity was 99.9%",
                },
                "ppv": None,
                "npv": None,
            }
        ],
        "caveats": ["Single centre."],
        "takeaways": ["One.", "Two.", "Three."],
    }


@pytest.fixture
def summary() -> PaperSummary:
    return PaperSummary.model_validate(summary_dict())


@pytest.fixture
def paper() -> Paper:
    return Paper(
        "A <trial> | of *cfDNA*", ABSTRACT, "abstract", ("Doe J", "Roe R"), "BJOG", "2026-12-08", "1"
    )


def make_pdf(*pages) -> bytes:
    """Each page is a list of (x, y, text)."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    for page in pages:
        for x, y, text in page:
            pdf.drawString(x, y, text)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()
