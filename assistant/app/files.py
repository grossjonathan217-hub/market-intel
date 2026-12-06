"""Dateien erstellen und lesen – wie ein richtiger Assistent.

Erstellen: PDF, Word (.docx), PowerPoint (.pptx), Excel (.xlsx) sowie Text-Dateien (txt, md, csv, html, py, ...).
Lesen: Word, PowerPoint, Excel, CSV und Text-/Code-Dateien, die du im Chat schickst.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import os
import re

log = logging.getLogger(__name__)

OFFICE = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
}
TEXT_EXT = {"txt", "md", "csv", "json", "py", "js", "ts", "html", "css", "java", "c", "cpp", "xml", "yaml", "yml",
            "tex", "ini", "log", "sql", "sh", "kt", "swift", "rb", "go", "rs"}
MIME = {"pdf": "application/pdf", "docx": next(k for k, v in OFFICE.items() if v == "docx"),
        "pptx": next(k for k, v in OFFICE.items() if v == "pptx"),
        "xlsx": next(k for k, v in OFFICE.items() if v == "xlsx"), "html": "text/html", "csv": "text/csv"}
FONT_DIRS = ("/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu")


def kind_of(mime: str | None, filename: str | None) -> str | None:
    """Welche Art Datei ist das (zum Lesen)? None = nicht unterstützt."""
    if mime in OFFICE:
        return OFFICE[mime]
    ext = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    if ext in ("docx", "pptx", "xlsx"):
        return ext
    if ext in TEXT_EXT or (mime or "").startswith("text/") or mime in ("application/json", "application/xml"):
        return "text"
    return None


# --- Lesen ------------------------------------------------------------------------
def read_bytes(data: bytes, kind: str, limit: int = 60000) -> str:
    if kind == "docx":
        from docx import Document
        doc = Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for t in doc.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        text = "\n".join(parts)
    elif kind == "pptx":
        from pptx import Presentation
        prs = Presentation(io.BytesIO(data))
        parts = []
        for i, slide in enumerate(prs.slides, 1):
            texts = [sh.text_frame.text for sh in slide.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
            parts.append(f"--- Folie {i} ---\n" + "\n".join(texts))
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
                parts.append("Notizen: " + slide.notes_slide.notes_text_frame.text)
        text = "\n".join(parts)
    elif kind == "xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        parts = []
        for ws in wb.worksheets:
            parts.append(f"--- Tabelle {ws.title} ---")
            for row in ws.iter_rows(values_only=True):
                if any(v is not None for v in row):
                    parts.append(";".join("" if v is None else str(v) for v in row))
        text = "\n".join(parts)
    else:
        for enc in ("utf-8", "utf-16", "latin-1"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
    if len(text) > limit:
        text = text[:limit] + f"\n… (gekürzt, insgesamt {len(text)} Zeichen)"
    return text


# --- Erstellen ----------------------------------------------------------------------
SPEC = {
    "docx": '{"title": "...", "sections": [{"heading": "...", "paragraphs": ["..."], "bullets": ["..."]}]}',
    "pdf": '{"title": "...", "sections": [{"heading": "...", "paragraphs": ["..."], "bullets": ["..."]}]}',
    "pptx": '{"title": "...", "subtitle": "...", "slides": [{"title": "...", "bullets": ["..."], "notes": "Sprechtext"}]}',
    "xlsx": '{"sheets": [{"name": "...", "rows": [["Kopf1", "Kopf2"], ["Wert", 12.5], ["Summe", "=SUM(B2:B2)"]]}]}',
    "text": '{"filename": "name.ext", "content": "kompletter Dateiinhalt"}',
}


def spec_for(kind: str) -> str:
    return SPEC.get(kind, SPEC["text"])


def _safe_name(title: str, ext: str) -> str:
    base = re.sub(r"[^\w\-äöüÄÖÜß ]+", "", title).strip().replace(" ", "_")[:60] or "Datei"
    return f"{base}.{ext}"


def make_docx(spec: dict) -> bytes:
    from docx import Document
    doc = Document()
    doc.add_heading(spec.get("title") or "Dokument", 0)
    for sec in spec.get("sections") or []:
        if sec.get("heading"):
            doc.add_heading(sec["heading"], 1)
        for p in sec.get("paragraphs") or []:
            doc.add_paragraph(str(p))
        for b in sec.get("bullets") or []:
            doc.add_paragraph(str(b), style="List Bullet")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _font_path(bold: bool = False) -> str | None:
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for d in FONT_DIRS:
        if os.path.exists(os.path.join(d, name)):
            return os.path.join(d, name)
    return None


def make_pdf(spec: dict) -> bytes:
    from fpdf import FPDF
    pdf = FPDF()
    pdf.set_auto_page_break(True, 15)
    pdf.add_page()
    reg, bold = _font_path(), _font_path(True)
    if reg and bold:
        pdf.add_font("DV", "", reg)
        pdf.add_font("DV", "B", bold)
        fam = "DV"
    else:  # Notlösung ohne Unicode-Schrift
        fam = "Helvetica"

    def txt(s: str) -> str:
        return s if fam == "DV" else s.encode("latin-1", "replace").decode("latin-1")
    pdf.set_font(fam, "B", 20)
    pdf.multi_cell(0, 10, txt(spec.get("title") or "Dokument"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    for sec in spec.get("sections") or []:
        if sec.get("heading"):
            pdf.set_font(fam, "B", 14)
            pdf.ln(2)
            pdf.multi_cell(0, 8, txt(sec["heading"]), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font(fam, "", 11)
        for p in sec.get("paragraphs") or []:
            pdf.multi_cell(0, 6, txt(str(p)), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
        for b in sec.get("bullets") or []:
            pdf.multi_cell(0, 6, txt("•  " + str(b)), new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def make_pptx(spec: dict) -> bytes:
    from pptx import Presentation
    from pptx.util import Pt
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = spec.get("title") or "Präsentation"
    if len(s.placeholders) > 1:
        s.placeholders[1].text = spec.get("subtitle") or ""
    for sl in spec.get("slides") or []:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = sl.get("title") or ""
        body = slide.placeholders[1].text_frame
        bullets = [str(b) for b in sl.get("bullets") or []]
        body.text = bullets[0] if bullets else ""
        for b in bullets[1:]:
            para = body.add_paragraph()
            para.text = b
        for para in body.paragraphs:
            for run in para.runs:
                run.font.size = Pt(22 if len(bullets) <= 4 else 18)
        if sl.get("notes"):
            slide.notes_slide.notes_text_frame.text = str(sl["notes"])
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def make_xlsx(spec: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    wb.remove(wb.active)
    for sh in spec.get("sheets") or [{"name": "Tabelle", "rows": []}]:
        ws = wb.create_sheet((sh.get("name") or "Tabelle")[:31])
        for row in sh.get("rows") or []:
            ws.append(list(row))
        for cell in ws[1] if ws.max_row else []:
            cell.font = Font(bold=True)
        for col in ws.columns:
            width = max((len(str(c.value)) for c in col if c.value is not None), default=8)
            ws.column_dimensions[col[0].column_letter].width = min(max(width + 2, 8), 60)
        ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def render(kind: str, spec: dict, title: str) -> tuple[bytes, str, str]:
    """-> (Bytes, Dateiname, MIME)"""
    if kind == "docx":
        return make_docx(spec), _safe_name(spec.get("title") or title, "docx"), MIME["docx"]
    if kind == "pdf":
        return make_pdf(spec), _safe_name(spec.get("title") or title, "pdf"), MIME["pdf"]
    if kind == "pptx":
        return make_pptx(spec), _safe_name(spec.get("title") or title, "pptx"), MIME["pptx"]
    if kind == "xlsx":
        return make_xlsx(spec), _safe_name(title, "xlsx"), MIME["xlsx"]
    name = spec.get("filename") or _safe_name(title, kind if kind != "text" else "txt")
    ext = name.rsplit(".", 1)[-1].lower()
    return str(spec.get("content", "")).encode(), name, MIME.get(ext, "text/plain")


def parse_json(raw: str):
    try:
        return json.loads(raw)
    except ValueError:
        m = re.search(r"[\[{].*[\]}]", raw, re.S)
        return json.loads(m.group(0)) if m else {}


def table_to_csv(rows: list[list]) -> str:
    buf = io.StringIO()
    csv.writer(buf, delimiter=";").writerows(rows)
    return buf.getvalue()
