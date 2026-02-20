"""PDF triage: detect which documents need OCR vs already have selectable text.

Uses pdftotext (poppler) to attempt text extraction per page, then classifies
each PDF as:
  - TEXT:   extractable text is sufficient (no OCR needed)
  - SCAN:   little/no extractable text (OCR required)
  - MIXED:  some pages have text, others are scanned (partial OCR)
"""

import subprocess
import tempfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class PdfType(Enum):
    TEXT = "text"
    SCAN = "scan"
    MIXED = "mixed"


@dataclass
class PageInfo:
    page_num: int
    char_count: int
    needs_ocr: bool


@dataclass
class TriageResult:
    filename: str
    total_pages: int
    pdf_type: PdfType
    pages: list[PageInfo] = field(default_factory=list)
    avg_chars_per_page: float = 0.0
    text_pages: int = 0
    scan_pages: int = 0
    error: str | None = None

    @property
    def needs_ocr(self) -> bool:
        return self.pdf_type in (PdfType.SCAN, PdfType.MIXED)

    @property
    def ocr_page_numbers(self) -> list[int]:
        """Page numbers (1-based) that need OCR."""
        return [p.page_num for p in self.pages if p.needs_ocr]


# Threshold: a page with fewer chars than this is considered scanned.
# STF decisions typically have 800-2000 chars/page of real text.
# pdftotext on a scanned page usually returns 0-50 chars (TOC stubs, metadata).
MIN_CHARS_PER_PAGE = 100


def _get_page_count(pdf_path: str) -> int:
    """Get total page count via pdfinfo."""
    result = subprocess.run(
        ["pdfinfo", pdf_path],
        capture_output=True, text=True, timeout=30,
    )
    for line in result.stdout.splitlines():
        if line.startswith("Pages:"):
            return int(line.split(":", 1)[1].strip())
    raise RuntimeError(f"Could not determine page count for {pdf_path}")


def _extract_page_text(pdf_path: str, page: int) -> str:
    """Extract text from a single page via pdftotext."""
    result = subprocess.run(
        ["pdftotext", "-f", str(page), "-l", str(page), pdf_path, "-"],
        capture_output=True, text=True, timeout=30,
    )
    return result.stdout


def triage_pdf(pdf_path: str | Path, filename: str | None = None) -> TriageResult:
    """Analyze a single PDF and classify it."""
    pdf_path = str(pdf_path)
    fname = filename or Path(pdf_path).name

    try:
        total_pages = _get_page_count(pdf_path)
    except Exception as e:
        return TriageResult(
            filename=fname, total_pages=0,
            pdf_type=PdfType.SCAN, error=str(e),
        )

    pages: list[PageInfo] = []
    total_chars = 0

    for p in range(1, total_pages + 1):
        try:
            text = _extract_page_text(pdf_path, p)
            # Only count actual alpha chars (ignore whitespace/control)
            alpha_chars = sum(1 for c in text if c.isalpha())
            needs_ocr = alpha_chars < MIN_CHARS_PER_PAGE
            pages.append(PageInfo(page_num=p, char_count=alpha_chars, needs_ocr=needs_ocr))
            total_chars += alpha_chars
        except Exception:
            pages.append(PageInfo(page_num=p, char_count=0, needs_ocr=True))

    text_pages = sum(1 for pg in pages if not pg.needs_ocr)
    scan_pages = sum(1 for pg in pages if pg.needs_ocr)
    avg_chars = total_chars / max(total_pages, 1)

    if scan_pages == 0:
        pdf_type = PdfType.TEXT
    elif text_pages == 0:
        pdf_type = PdfType.SCAN
    else:
        pdf_type = PdfType.MIXED

    return TriageResult(
        filename=fname,
        total_pages=total_pages,
        pdf_type=pdf_type,
        pages=pages,
        avg_chars_per_page=avg_chars,
        text_pages=text_pages,
        scan_pages=scan_pages,
    )


def triage_batch(pdf_paths: list[tuple[str, str]]) -> list[TriageResult]:
    """Triage a batch of PDFs.

    Args:
        pdf_paths: List of (file_path, display_name) tuples.

    Returns:
        List of TriageResult, one per file.
    """
    return [triage_pdf(path, name) for path, name in pdf_paths]
