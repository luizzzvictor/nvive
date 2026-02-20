# ⚖️ STF Decision OCR & Parser

Batch OCR pipeline for scanned decisions from Brazil's **Supremo Tribunal Federal** (STF).

Upload scanned PDFs → auto-detect which need OCR → extract text or produce searchable PDFs.

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Tesseract](https://img.shields.io/badge/tesseract-5.x-green)
![Streamlit](https://img.shields.io/badge/streamlit-1.30%2B-red)

## Features

- **Triage** — auto-classifies PDFs as `TEXT` / `SCAN` / `MIXED` before any OCR runs
- **Searchable PDF** — preserves original layout with invisible text layer (OCRmyPDF)
- **Plain text** — cleaned, reflowed text output with STF-specific parser
- **Batch processing** — upload dozens of PDFs, download results as ZIP
- **Streamlit UI** — progress bars, stats, side-by-side raw/clean preview

## Pipeline

```
PDF → Triage (pdftotext) → Scanned?  ──┬── Searchable PDF (OCRmyPDF)
                                       │
                                       ├── Plain Text:
                                       │    │
                                       │    ├─ PDF → images (poppler, 300 DPI)
                                       │    ├─ Preprocess (grayscale + sharpen)
                                       │    ├─ Tesseract OCR (pt-BR)
                                       │    ├─ Strip garbled headers & margin noise
                                       │    ├─ Rejoin hyphenated / split words
                                       │    ├─ Fix OCR errors (§, etc.)
                                       │    ├─ Paragraph reflow
                                       │    └─ Whitespace normalisation
                                       │
                             Text PDF?  ──── Skip (no OCR needed)
```

## Requirements

### System packages

```bash
# Ubuntu/Debian
sudo apt-get install -y tesseract-ocr tesseract-ocr-por poppler-utils ocrmypdf
```

### Python packages

```bash
pip install -r requirements.txt
```

## Usage

### Streamlit app

```bash
streamlit run stf_ocr/app.py
```

Then open `http://localhost:8501` in your browser.

### Python API

```python
from stf_ocr.triage import triage_pdf
from stf_ocr.ocr import ocr_pdf, ocr_to_searchable_pdf
from stf_ocr.parser import clean

# 1. Check if a PDF needs OCR
result = triage_pdf("decision.pdf")
print(result.pdf_type)       # PdfType.SCAN / TEXT / MIXED
print(result.needs_ocr)      # True / False
print(result.ocr_page_numbers)  # [1, 2, 3, ...]

# 2a. Searchable PDF (preserves original layout)
ocr_to_searchable_pdf("decision.pdf", "decision_searchable.pdf", lang="por")

# 2b. Plain text extraction + cleaning
raw = ocr_pdf("decision.pdf", lang="por")
text = clean(raw)
```

### CLI (one-liner)

```bash
# Searchable PDF
ocrmypdf -l por --force-ocr --deskew --clean input.pdf output_searchable.pdf

# Plain text
python3 -c "
from stf_ocr.ocr import ocr_pdf
from stf_ocr.parser import clean
print(clean(ocr_pdf('input.pdf')))
" > output.txt
```

## Project structure

```
stf_ocr/
├── __init__.py
├── app.py        # Streamlit UI
├── ocr.py        # Tesseract OCR engine + OCRmyPDF wrapper
├── parser.py     # STF-specific text cleaner / post-processor
└── triage.py     # PDF classification (text vs scanned vs mixed)
```

## Supported STF case classes

The parser recognises headers for: ADI, ADC, ADPF, RE, ARE, HC, RHC, MS, RMS, MI, Rcl, IF, ACO, AO, SS, SL, Pet, Inq, AP, AC, STA, ADO, AgR, ED, and others.

## License

MIT
