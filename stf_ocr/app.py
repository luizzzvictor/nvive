"""Streamlit app – STF Decision OCR & Parser.

Two-step workflow:
  1. TRIAGE  – upload PDFs, auto-detect which need OCR
  2. OCR     – process the scanned ones, clean/parse, download results
"""

import io
import tempfile
import zipfile
from pathlib import Path

import streamlit as st

import sys
from pathlib import Path

# Ensure repo root is on sys.path (needed for Streamlit Cloud)
_repo_root = str(Path(__file__).resolve().parent.parent)
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from stf_ocr.ocr import ocr_pdf, ocr_to_searchable_pdf
from stf_ocr.parser import clean
from stf_ocr.triage import triage_pdf, TriageResult, PdfType


def _escape_html(text: str) -> str:
    return (
        text
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br>")
    )

# ── Page config ──────────────────────────────────────────────────────────────
st.set_page_config(page_title="STF OCR", page_icon="⚖️", layout="wide")

st.markdown("""
<style>
    h1, h2, h3 { font-family: 'Georgia', serif; }
    .result-box {
        background: #1a1d23; border: 1px solid #2d333b; border-radius: 8px;
        padding: 1rem; font-family: 'Courier New', monospace; font-size: 0.85rem;
        white-space: pre-wrap; max-height: 500px; overflow-y: auto; color: #c9d1d9;
    }
    .stat-card {
        background: #161b22; border: 1px solid #30363d; border-radius: 8px;
        padding: 0.75rem 1rem; text-align: center;
    }
    .stat-card h3 { margin: 0; font-size: 1.5rem; }
    .stat-card p  { margin: 0; color: #8b949e; font-size: 0.8rem; }
    .scan  { color: #f85149; }
    .text  { color: #3fb950; }
    .mixed { color: #d29922; }
</style>
""", unsafe_allow_html=True)

# ── Header ───────────────────────────────────────────────────────────────────
st.title("⚖️ STF Decision OCR & Parser")
st.caption("Batch OCR for scanned decisions from the Supremo Tribunal Federal • Tesseract + pt-BR")

# ── Sidebar ─────────────────────────────────────────────────────────────────
with st.sidebar:
    st.header("⚙️ Settings")
    dpi = st.select_slider("Render DPI", options=[150, 200, 250, 300, 400], value=300)
    lang = st.text_input("Tesseract lang", value="por")
    output_mode = st.radio(
        "Output format",
        ["Searchable PDF", "Plain text (TXT)", "Both"],
        index=0,
        help=(
            "**Searchable PDF** — original layout preserved with invisible text layer (OCRmyPDF).\n\n"
            "**Plain text** — extracted & cleaned text file.\n\n"
            "**Both** — get both formats."
        ),
    )
    st.divider()
    char_threshold = st.number_input(
        "Min chars/page (text threshold)", min_value=10, max_value=500,
        value=100, step=10,
        help="Pages with fewer alpha chars than this are classified as scanned.",
    )
    st.divider()
    st.markdown(
        "**Workflow**\n\n"
        "1\ufe0f⃣ **Upload** — drop PDFs\n\n"
        "2\ufe0f⃣ **Triage** — auto-detect text vs scanned\n\n"
        "3\ufe0f⃣ **OCR** — process scanned files\n\n"
        "4\ufe0f⃣ **Download** — get clean text\n"
    )

# ── Session state init ──────────────────────────────────────────────────────
if "triage_results" not in st.session_state:
    st.session_state.triage_results = None
    st.session_state.tmp_paths = {}   # filename -> temp path
    st.session_state.ocr_results = {}  # filename -> {raw, clean, ...}
    st.session_state.triage_done = False
    st.session_state.ocr_done = False

# ── Upload ──────────────────────────────────────────────────────────────────
st.subheader("1\ufe0f⃣  Upload")
uploaded_files = st.file_uploader(
    "Upload STF decision PDFs",
    type=["pdf"],
    accept_multiple_files=True,
    help="Scanned or text-native PDF decisions from the STF.",
)

if not uploaded_files:
    st.info("↑ Upload one or more PDFs to begin.")
    st.stop()

# Persist uploaded files to disk for pdftotext / pdf2image
_current_names = {f.name for f in uploaded_files}
# Clean stale files
for fname in list(st.session_state.tmp_paths.keys()):
    if fname not in _current_names:
        Path(st.session_state.tmp_paths[fname]).unlink(missing_ok=True)
        del st.session_state.tmp_paths[fname]
# Write new files
for uf in uploaded_files:
    if uf.name not in st.session_state.tmp_paths:
        tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
        tmp.write(uf.read())
        tmp.close()
        st.session_state.tmp_paths[uf.name] = tmp.name
    else:
        uf.read()  # consume buffer so Streamlit doesn't complain


# ====================================================================
# STEP 2: TRIAGE
# ====================================================================
st.divider()
st.subheader("2\ufe0f⃣  Triage")

if st.button("🔍  Analyze documents", type="secondary", use_container_width=True):
    results: list[TriageResult] = []
    bar = st.progress(0, text="Analyzing...")
    for i, uf in enumerate(uploaded_files):
        path = st.session_state.tmp_paths[uf.name]
        r = triage_pdf(path, uf.name)
        results.append(r)
        bar.progress((i + 1) / len(uploaded_files), text=f"Analyzed {i+1}/{len(uploaded_files)}")
    bar.progress(1.0, text="✅ Triage complete")
    st.session_state.triage_results = results
    st.session_state.triage_done = True
    st.session_state.ocr_done = False
    st.session_state.ocr_results = {}

if not st.session_state.triage_done:
    st.info("Click **Analyze documents** to classify which PDFs need OCR.")
    st.stop()

# Display triage results
triage: list[TriageResult] = st.session_state.triage_results
n_scan = sum(1 for r in triage if r.pdf_type == PdfType.SCAN)
n_text = sum(1 for r in triage if r.pdf_type == PdfType.TEXT)
n_mixed = sum(1 for r in triage if r.pdf_type == PdfType.MIXED)
n_need_ocr = sum(1 for r in triage if r.needs_ocr)
total_ocr_pages = sum(len(r.ocr_page_numbers) for r in triage)
total_pages = sum(r.total_pages for r in triage)

# Summary cards
c1, c2, c3, c4, c5 = st.columns(5)
with c1:
    st.markdown(f'<div class="stat-card"><h3>{len(triage)}</h3><p>Total PDFs</p></div>', unsafe_allow_html=True)
with c2:
    st.markdown(f'<div class="stat-card"><h3 class="scan">{n_scan}</h3><p>Scanned (full OCR)</p></div>', unsafe_allow_html=True)
with c3:
    st.markdown(f'<div class="stat-card"><h3 class="mixed">{n_mixed}</h3><p>Mixed (partial OCR)</p></div>', unsafe_allow_html=True)
with c4:
    st.markdown(f'<div class="stat-card"><h3 class="text">{n_text}</h3><p>Text (no OCR)</p></div>', unsafe_allow_html=True)
with c5:
    st.markdown(f'<div class="stat-card"><h3>{total_ocr_pages}/{total_pages}</h3><p>Pages needing OCR</p></div>', unsafe_allow_html=True)

# Detailed table
TYPE_ICON = {PdfType.SCAN: "🔴", PdfType.TEXT: "🟢", PdfType.MIXED: "🟡"}
TYPE_LABEL = {PdfType.SCAN: "Scanned", PdfType.TEXT: "Text", PdfType.MIXED: "Mixed"}

with st.expander(f"📋 Detailed results ({len(triage)} files)", expanded=True):
    for r in triage:
        icon = TYPE_ICON[r.pdf_type]
        label = TYPE_LABEL[r.pdf_type]
        ocr_pgs = r.ocr_page_numbers
        col_name, col_type, col_pages, col_avg, col_detail = st.columns([3, 1.2, 1, 1, 3])
        with col_name:
            st.markdown(f"**{r.filename}**")
        with col_type:
            st.markdown(f"{icon} {label}")
        with col_pages:
            st.markdown(f"{r.total_pages} pg")
        with col_avg:
            st.markdown(f"{r.avg_chars_per_page:.0f} ch/pg")
        with col_detail:
            if r.pdf_type == PdfType.TEXT:
                st.markdown("✅ No OCR needed")
            elif r.pdf_type == PdfType.SCAN:
                st.markdown(f"→ All {r.total_pages} pages need OCR")
            else:
                st.markdown(f"→ OCR pages: {', '.join(map(str, ocr_pgs))}")

# ====================================================================
# STEP 3: OCR & PARSE
# ====================================================================
if n_need_ocr == 0:
    st.divider()
    st.success("✅ All documents have selectable text. No OCR needed!")

    # Still offer text extraction for text PDFs
    if st.button("⬇️  Extract text from text-native PDFs", use_container_width=True):
        import subprocess
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for r in triage:
                path = st.session_state.tmp_paths[r.filename]
                result = subprocess.run(
                    ["pdftotext", "-layout", path, "-"],
                    capture_output=True, text=True,
                )
                zf.writestr(f"{Path(r.filename).stem}.txt", result.stdout)
        st.download_button(
            "⬇ Download extracted text (ZIP)",
            zip_buf.getvalue(),
            file_name="stf_text_extracted.zip",
            mime="application/zip",
        )
    st.stop()

st.divider()
st.subheader("3\ufe0f⃣  OCR & Parse")

ocr_targets = [r for r in triage if r.needs_ocr]
st.info(f"📤 **{len(ocr_targets)}** document(s) need OCR ({total_ocr_pages} pages total). "
        f"**{n_text}** text-native PDF(s) will be skipped.")

want_pdf = output_mode in ("Searchable PDF", "Both")
want_txt = output_mode in ("Plain text (TXT)", "Both")
# Always produce text for preview, even in PDF-only mode
want_txt_preview = True

if st.button("▶️  Run OCR on scanned documents", type="primary", use_container_width=True):
    import time as _time

    progress_container = st.container()
    overall_bar = progress_container.progress(0, text="Processing...")
    results_map: dict[str, dict] = {}

    for file_idx, tr in enumerate(ocr_targets):
        fname = tr.filename
        tmp_path = st.session_state.tmp_paths[fname]
        entry: dict = {"pages": tr.total_pages}

        with progress_container:
            st.markdown(f"**📄 {fname}** — {tr.total_pages} pages")
            t_start = _time.time()

            # ---- Searchable PDF (OCRmyPDF) ----
            if want_pdf:
                pdf_status = st.progress(0, text="Generating searchable PDF (OCRmyPDF)...")
                out_pdf = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
                out_pdf.close()
                try:
                    ocr_to_searchable_pdf(
                        tmp_path, out_pdf.name, lang=lang, dpi=dpi, force=True,
                    )
                    entry["searchable_pdf"] = Path(out_pdf.name).read_bytes()
                    pdf_status.progress(1.0, text="Searchable PDF ✓")
                except Exception as e:
                    pdf_status.progress(1.0, text=f"PDF generation failed: {e}")
                    entry["searchable_pdf"] = None

            # ---- Plain text (Tesseract + parser) ----
            # Always extract text: needed for TXT output and/or UI preview
            if want_txt or want_txt_preview:
                page_bar = st.progress(0, text=f"OCR to text at {dpi} DPI...")

                def _on_page(num, total, elapsed, chars, _pb=page_bar):
                    _pb.progress(num / total, text=f"OCR: page {num}/{total} ({elapsed:.1f}s, {chars} chars)")

                raw_text = ocr_pdf(tmp_path, lang=lang, dpi=dpi, on_page=_on_page)
                page_bar.progress(1.0, text="OCR complete ✓")
                cleaned = clean(raw_text)
                entry["raw"] = raw_text
                entry["clean"] = cleaned

            entry["time"] = _time.time() - t_start

        results_map[fname] = entry
        overall_bar.progress(
            (file_idx + 1) / len(ocr_targets),
            text=f"Processed {file_idx + 1}/{len(ocr_targets)} files",
        )

    st.session_state.ocr_results = results_map
    st.session_state.ocr_done = True
    overall_bar.progress(1.0, text="✅ All scanned documents processed!")

# ── Display results from session state (persists across reruns) ───────────
if st.session_state.ocr_done and st.session_state.ocr_results:
    results_map = st.session_state.ocr_results

    st.divider()
    st.subheader("4️⃣  Results")

    for file_idx, (fname, data) in enumerate(results_map.items()):
        st.divider()
        st.markdown(f"#### 📄 {fname}")

        n_pages = data["pages"]
        has_pdf = data.get("searchable_pdf") is not None
        has_txt = "clean" in data

        # Stats row
        stat_cols = []
        stat_cols.append((f"{n_pages}", "Pages"))
        if has_pdf:
            size_kb = len(data["searchable_pdf"]) / 1024
            stat_cols.append((f"{size_kb:,.0f} KB", "Searchable PDF"))
        if has_txt:
            raw_text = data["raw"]
            cleaned = data["clean"]
            stat_cols.append((f"{len(raw_text):,}", "Raw chars"))
            stat_cols.append((f"{len(cleaned):,}", "Clean chars"))
            pct = 100 - (100 * len(cleaned) // max(len(raw_text), 1))
            stat_cols.append((f"{pct}%", "Noise removed"))

        cols = st.columns(len(stat_cols))
        for col, (val, label) in zip(cols, stat_cols):
            with col:
                st.markdown(f'<div class="stat-card"><h3>{val}</h3><p>{label}</p></div>', unsafe_allow_html=True)

        # Text preview (always shown when available)
        if has_txt:
            tab_clean, tab_raw = st.tabs(["✅ Cleaned", "📝 Raw OCR"])
            with tab_clean:
                st.markdown(f'<div class="result-box">{_escape_html(cleaned)}</div>', unsafe_allow_html=True)
            with tab_raw:
                st.markdown(f'<div class="result-box">{_escape_html(raw_text)}</div>', unsafe_allow_html=True)

        # Download buttons — only for formats the user requested
        dl_buttons = []
        if has_pdf:
            dl_buttons.append(("pdf", "⬇ Searchable PDF", data["searchable_pdf"],
                               f"{Path(fname).stem}_searchable.pdf", "application/pdf"))
        if has_txt and want_txt:
            dl_buttons.append(("clean", "⬇ Clean TXT", data["clean"],
                               f"{Path(fname).stem}_clean.txt", "text/plain"))
            dl_buttons.append(("raw", "⬇ Raw OCR", data["raw"],
                               f"{Path(fname).stem}_raw.txt", "text/plain"))

        if dl_buttons:
            dl_cols = st.columns(len(dl_buttons))
            for col, (key_sfx, label, content, filename, mime) in zip(dl_cols, dl_buttons):
                with col:
                    st.download_button(
                        label, content, file_name=filename,
                        mime=mime, key=f"dl_{key_sfx}_{file_idx}",
                    )

    # Batch ZIP
    if len(results_map) >= 1:
        st.divider()
        st.subheader("📦 Batch Download")
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for fname, data in results_map.items():
                stem = Path(fname).stem
                if data.get("searchable_pdf") and want_pdf:
                    zf.writestr(f"{stem}_searchable.pdf", data["searchable_pdf"])
                if "clean" in data and want_txt:
                    zf.writestr(f"{stem}_clean.txt", data["clean"])
                    zf.writestr(f"{stem}_raw.txt", data["raw"])
        st.download_button(
            "⬇ Download all results (ZIP)",
            zip_buf.getvalue(),
            file_name="stf_ocr_results.zip",
            mime="application/zip",
        )


