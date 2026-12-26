"""Text extraction from uploaded PDF manuscripts."""

from __future__ import annotations

import io

import pdfplumber

from .models import Paper

WORD_GAP = 0.15  # as a share of font size; a fixed gap loses spaces in small journal fonts
MIN_CHARACTERS = 200  # less than this means a scan or an empty document


class PDFError(Exception):
    """A PDF problem with a message suitable for the user."""


def read_pdf(data: bytes, filename: str) -> Paper:
    """Extract the text of every page. Scanned PDFs are rejected: there is no OCR."""
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            pages = [_page_text(page) for page in pdf.pages]
    except Exception:  # pdfplumber raises many types for damaged or locked files
        raise PDFError("This PDF could not be opened. It may be damaged or locked.") from None

    if sum(map(len, pages)) < MIN_CHARACTERS:
        raise PDFError("No readable text found. Scanned PDFs need OCR before uploading.")

    empty = [str(number) for number, text in enumerate(pages, 1) if not text]
    return Paper(
        title=filename.rsplit(".", 1)[0],
        text="\n\n".join(filter(None, pages)),
        source="pdf",
        note=f"No readable text on page(s) {', '.join(empty)}." if empty else "",
    )


def _page_text(page) -> str:
    """Read words in the PDF's own order.

    `page.extract_text()` merges side-by-side columns line by line, which scrambles
    typical two-column journal pages.
    """
    lines: list[list[str]] = []
    previous = None
    for word in page.extract_words(use_text_flow=True, x_tolerance_ratio=WORD_GAP):
        same_line = (
            previous is not None
            and abs(word["top"] - previous["top"]) < 5
            and word["x0"] >= previous["x0"]
        )
        if same_line:
            lines[-1].append(word["text"])
        else:
            lines.append([word["text"]])
        previous = word
    page.close()  # free cached layout data; long papers add up
    return "\n".join(" ".join(line) for line in lines)
