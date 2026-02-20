"""Post-processor / parser for raw Tesseract output of STF decisions.

Generalised for any class of STF decision:
  ADI, ADC, ADPF, RE, ARE, HC, MS, MI, Rcl, AgR, ED, etc.

Cleans:
  • Page delimiters & garbled "Supremo Tribunal Federal" stamp headers
  • Per-page case-id + page-number header lines
  • 8-digit margin index codes
  • OCR noise lines (stray symbols, margin bleed fragments)
  • Hyphenated line breaks  ("propos-\nta" → "proposta")
  • Soft word splits        ("omis\nsão" → "omissão")
  • Leading pipes / brackets from margin bleed
  • Inline margin annotation codes
  • Common Tesseract misreads ($ → §, Oo → o)
  • Paragraph reflow
  • Whitespace normalisation
"""

import re

# ============================================================================
# STF CASE ID PATTERN  (covers all known classes)
# ============================================================================

# Examples: "ADI 19-5-AL", "RE 123456", "HC 12345/DF", "ADPF 54"
_CASE_CLASSES = (
    r'ADI[An]?|ADC|ADPF|AO|RE|ARE|AI|AG|AgR|ED|'
    r'HC|RHC|MS|RMS|MI|MTP|Rcl|IF|ACO|SS|SL|Pet|Inq|AP|'
    r'AC|STA|ADO|TP|QO|MC|SE|CR'
)
RE_CASE_HEADER = re.compile(
    rf'^[,.; ]*(?:{_CASE_CLASSES})\s+\d+[\s\-/A-Za-z\u00C0-\u00ff0-9.,£$§()]*$',
    re.M,
)

# ============================================================================
# GARBLED "SUPREMO TRIBUNAL FEDERAL" STAMP
# ============================================================================
# Collected garbled words from real STF PDFs. Set lookup is fast and
# avoids regex false-positive issues.
_GARBLE_SET = {
    # "Supremo" garbles
    'Supsemo', 'Safremo', 'Sgpremo', 'Sepremo', 'Sapiens',
    'Tufeácino', 'upirerno', 'upreno', 'upueme', 'Taftemo',
    'Safreme', 'Sufremo', 'Suptemo',
    # "Tribunal" garbles
    'Setunal', 'Drtlienal', 'Daetunal', 'Goctuenal', 'etanol',
    'etienal', 'rtanal', 'cieercad', 'retunal', 'oetunal', 'Ttunal',
    'tunar', 'lena',
    # "Federal" garbles
    'Dedereod', 'Deaesad', 'Sredesnt', 'Sedisal', 'Sedesao',
    'Chedesad', 'Cdérad', 'Dederal', 'Dedesal', 'eder',
    'Sederaod', 'Fedesad', 'Federaod',
}


def _is_garbled_header(line: str) -> bool:
    """Detect garbled OCR of the 'Supremo Tribunal Federal' page stamp."""
    s = line.strip()
    if len(s) > 80:
        return False
    # Count how many garble tokens appear in the line
    words = re.findall(r'[A-Za-z\u00C0-\u00ff]+', s)
    hits = sum(1 for w in words if w in _GARBLE_SET or w.strip('"') in _GARBLE_SET)
    if hits >= 2:
        return True
    if hits >= 1 and len(s) < 40:
        return True
    return False


# ============================================================================
# 8-DIGIT MARGIN CODES
# ============================================================================
RE_MARGIN_CODE = re.compile(r'^\d{8}\b.*$', re.M)

# ============================================================================
# NOISE LINE DETECTION
# ============================================================================
# Short stray marks from the margin: pipes, brackets, 1-3 letter codes, etc.

def _is_noise_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    alpha = sum(c.isalpha() for c in s)
    # Very short, low alpha content
    if len(s) <= 6 and alpha <= 2:
        return True
    # Pure symbols
    if re.fullmatch(r'[^a-zA-Z\u00C0-\u00ff0-9]{1,30}', s):
        return True
    # Short gibberish (few letters, no digits)
    if len(s) < 15 and alpha < 4 and not any(c.isdigit() for c in s):
        return True
    # Margin code combos (2-4 char tokens that aren't real words)
    tokens = s.split()
    if len(tokens) <= 4 and all(len(t.rstrip('.,;:!?')) <= 4 for t in tokens) and len(s) < 25:
        # Check none of the tokens are common Portuguese short words
        _PT_SHORT = {
            'a', 'o', 'e', 'de', 'da', 'do', 'em', 'no', 'na', 'os', 'as',
            'um', 'se', 'ou', 'ao', 'por', 'com', 'que', 'dos', 'das', 'nos',
            'nas', 'nem', 'mas', 'sua', 'seu', 'art', 'lei', 'cf', 'stf',
            'nº', 'inc', 'sob', 'sem',
        }
        clean_tokens = [t.rstrip('.,;:!?').lower() for t in tokens]
        if not any(t in _PT_SHORT for t in clean_tokens if len(t) >= 2):
            return True
    return False


# ============================================================================
# SECTION HEADINGS (for paragraph reflow)
# ============================================================================
RE_SECTION = re.compile(
    r'^\s*(?:'
    r'EMENTA|AC[OÓ]RD[AÃ]O|RELAT[OÓ]RIO|VOTOS?|PEDIDOS?|'
    r'EM RESUMO|OS FATOS|DISPOSITIVOS|EXTRATO|DECIS[AÃ]O|'
    r'SECRETARIA|REQUERENTE|REQUERIDO|RELATOR|IMPETRANTE|'
    r'IMPETRADO|RECORRENTE|RECORRIDO|AGRAVANTE|AGRAVADO|'
    r'PACIENTE|COATOR|AUTOR|R[EÉ]U|INTERESSADO|LITISCONSORTE|'
    r'AMICUS CURIAE|ASSIST[EÊ]NCIA|PROCURADOR|'
    r'DO\s+"?FUMUS|DO\s+"?PERICULUM|PRELIMINAR|M[EÉ]RITO|'
    r'CONCLUS[AÃ]O|DISPOSITIVO|CERTID[AÃ]O|'
    r'[a-d]\)'
    r')\s*[.:\-]?\s',
    re.I,
)


# ============================================================================
# TRANSFORMS
# ============================================================================

def _strip_structural_noise(text: str) -> str:
    """Remove page seps, garbled stamps, case headers, margin codes."""
    text = re.sub(r'^--- PAGE \d+ ---$', '', text, flags=re.M)
    text = RE_MARGIN_CODE.sub('', text)
    text = RE_CASE_HEADER.sub('', text)
    lines = text.split('\n')
    lines = [l for l in lines if not _is_garbled_header(l)]
    lines = [l for l in lines if not _is_noise_line(l)]
    return '\n'.join(lines)


def _clean_margin_bleed(text: str) -> str:
    """Remove leading pipes/brackets and trailing margin marks."""
    lines = text.split('\n')
    cleaned = []
    for l in lines:
        # Leading pipes / brackets
        l = re.sub(r'^\s*[|>\[\]]\s*', '', l)
        # Trailing pipe
        l = re.sub(r'\s+\|\s*$', '', l)
        cleaned.append(l)
    return '\n'.join(cleaned)


def _rejoin_hyphenated(text: str) -> str:
    """Join hyphen-split words across lines: 'propos-\nta' → 'proposta'."""
    return re.sub(
        r'(\w+)-\n\s*([a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00e3\u00f5\u00e2\u00ea\u00f4\u00e7])',
        r'\1\2',
        text,
    )


def _rejoin_soft_splits(text: str) -> str:
    """Join words split across lines without a hyphen.

    'omis\nsão' → 'omissão' when line ends mid-word and next starts lowercase.
    """
    lines = text.split('\n')
    merged = []
    skip = False
    for i, line in enumerate(lines):
        if skip:
            skip = False
            continue
        s = line.rstrip()
        if i + 1 < len(lines) and s and s[-1].isalpha():
            nxt = lines[i + 1].lstrip()
            if (
                nxt
                and nxt[0].islower()
                and not s[-1] in '.,:;!?'
            ):
                end_word = s.split()[-1]
                if end_word.isalpha() and len(end_word) <= 8:
                    merged.append(s + nxt)
                    skip = True
                    continue
        merged.append(line)
    return '\n'.join(merged)


def _fix_ocr_errors(text: str) -> str:
    """Fix common Tesseract misreads in pt-BR legal text."""
    # $ → § (section sign)
    text = re.sub(r'\$\s*(\d)', '§ \\1', text)
    # Oo / oO artefact
    text = re.sub(r'\bOo\b', 'o', text)
    text = re.sub(r'\boO\b', 'o', text)
    # Stray leading apostrophe
    text = re.sub(r"^'\s", '', text, flags=re.M)
    return text


def _reflow_paragraphs(text: str) -> str:
    """Merge lines into paragraphs; break on blanks and section headings."""
    lines = text.split('\n')
    paragraphs: list[str] = []
    current: list[str] = []

    def flush():
        if current:
            paragraphs.append(' '.join(current))
            current.clear()

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if RE_SECTION.match(stripped):
            flush()
        if stripped.startswith('"') and not current:
            flush()
        current.append(stripped)

    flush()
    return '\n\n'.join(paragraphs)


def _strip_inline_margin_noise(text: str) -> str:
    """Remove short margin annotation codes that got merged inline.

    These are 2-4 char uppercase/symbol fragments from page margins that
    Tesseract reads as text: 'ME.', 'Rs,', 'VA', 'MET Btre,', 'nr 1', etc.
    """
    _INLINE_NOISE = re.compile(
        r'(?:^|(?<= ))'
        r'(?:ME\.?|Rs,?|VA|MET|Btre,?|Pai|Ee|DC/?|Mo\.?|CH|Ds eX|E es|'
        r'rag"|Lo|Etr|EGO|SIE|CEA|nr \d|ad|SA|Sa|st|eo|rom|fo|for|'
        r'Dor|TO|Ê|É É|OO|NA o DE so í;|vaiLor|'
        r'\|\.|MET Btre,|A Ê|f CH|o for|eo tar|rom rios)'
        r'(?= |$)',
        re.M,
    )
    text = _INLINE_NOISE.sub('', text)
    return text


def _strip_short_noise_paragraphs(text: str) -> str:
    """Remove paragraphs that are just residual noise after all cleaning."""
    paras = text.split('\n\n')
    cleaned = []
    for p in paras:
        s = p.strip()
        if not s:
            continue
        alpha = sum(c.isalpha() for c in s)
        # Paragraphs with <10 alpha chars and <30 total are noise
        if len(s) < 30 and alpha < 10:
            continue
        cleaned.append(s)
    return '\n\n'.join(cleaned)


def _fix_glued_words(text: str) -> str:
    """Fix words that got glued together by soft-split joining.

    E.g. 'pagarvencimentos' -> 'pagar vencimentos'
         'ALAGOASdO' -> 'ALAGOAS dO'
    Heuristic: lowercase letter followed immediately by uppercase letter
    mid-word (not at word boundary) -> insert space.
    """
    # lowercaseUppercase mid-word
    text = re.sub(r'([a-z\u00e0-\u00ff])([A-Z\u00c0-\u00df])', r'\1 \2', text)
    return text


def _normalize_whitespace(text: str) -> str:
    text = re.sub(r'  +', ' ', text)
    text = re.sub(r'\s+([.,;:!?])', r'\1', text)
    text = re.sub(r'([.,;:!?])([A-Za-z\u00C0-\u00ff])', r'\1 \2', text)
    text = re.sub(r'\(\s+', '(', text)
    text = re.sub(r'\s+\)', ')', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


# ============================================================================
# PUBLIC API
# ============================================================================

def clean(raw: str) -> str:
    """Full cleaning pipeline for raw OCR of an STF decision."""
    text = raw
    # Phase 1: structural noise
    text = _strip_structural_noise(text)
    text = _clean_margin_bleed(text)
    # Phase 2: word joins
    text = _rejoin_hyphenated(text)
    text = _rejoin_soft_splits(text)
    text = _fix_glued_words(text)
    # Phase 3: OCR error fixes
    text = _fix_ocr_errors(text)
    # Phase 4: paragraph reflow
    text = _reflow_paragraphs(text)
    # Phase 5: inline noise & final cleanup
    text = _strip_inline_margin_noise(text)
    text = _strip_short_noise_paragraphs(text)
    text = _normalize_whitespace(text)
    return text
