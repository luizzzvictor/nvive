"""OCR engine for scanned STF (Supremo Tribunal Federal) decision PDFs.

Converts each page to an image and runs Tesseract with Portuguese lang pack.
"""

import time
from pathlib import Path
from typing import Callable

import pytesseract
from pdf2image import convert_from_path
from PIL import ImageFilter, ImageOps


def preprocess(img):
    """Light preprocessing to improve OCR on scanned legal docs."""
    img = ImageOps.grayscale(img)
    img = img.filter(ImageFilter.SHARPEN)
    return img


def ocr_pdf(
    pdf_path: str | Path,
    lang: str = "por",
    dpi: int = 300,
    on_page: Callable[[int, int, float, int], None] | None = None,
) -> str:
    """Convert each page of a PDF to an image and run Tesseract OCR.

    Args:
        pdf_path: Path to the PDF file.
        lang: Tesseract language code.
        dpi: Resolution to render pages.
        on_page: Optional callback(page_num, total, elapsed_secs, char_count).

    Returns:
        Raw OCR text with page separators.
    """
    pages = convert_from_path(str(pdf_path), dpi=dpi)
    total = len(pages)
    all_text = []

    for i, page in enumerate(pages, 1):
        t0 = time.time()
        processed = preprocess(page)
        text = pytesseract.image_to_string(
            processed,
            lang=lang,
            config="--psm 6",
        )
        elapsed = time.time() - t0
        all_text.append(f"--- PAGE {i} ---\n{text}")
        if on_page:
            on_page(i, total, elapsed, len(text))

    return "\n\n".join(all_text)


def ocr_to_searchable_pdf(
    pdf_path: str | Path,
    output_path: str | Path,
    lang: str = "por",
    dpi: int = 300,
    force: bool = True,
) -> Path:
    """Produce a searchable PDF with invisible text layer using OCRmyPDF.

    The output looks identical to the original scan but has selectable,
    searchable text embedded.

    Uses the ocrmypdf CLI (subprocess) rather than the Python API because
    the API has a known issue where the text layer is silently dropped
    on certain PDFs.

    Args:
        pdf_path: Input scanned PDF.
        output_path: Where to write the searchable PDF.
        lang: Tesseract language code.
        dpi: Resolution for rasterization when needed.
        force: If True, re-OCR pages that already have text.

    Returns:
        Path to the output file.
    """
    import subprocess

    cmd = [
        "ocrmypdf",
        "-l", lang,
        "--deskew",
        "--clean",
    ]
    if force:
        cmd.append("--force-ocr")
    else:
        cmd.append("--skip-text")
    cmd += [str(pdf_path), str(output_path)]

    result = subprocess.run(
        cmd, capture_output=True, text=True, timeout=600,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"ocrmypdf failed (code {result.returncode}): {result.stderr[-500:]}"
        )
    return Path(output_path)
