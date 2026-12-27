"""Reading uploads and writing the Word file."""
import io
import threading
import zipfile

from docx import Document
from docx.shared import Pt, RGBColor, Inches
from PIL import Image, ImageOps

from .schemas import Job, Research, Resume

MAX_SIDE, MAX_PIXELS, MAX_UNPACKED = 2000, 60_000_000, 100_000_000
ONE_PHOTO = threading.Lock()  # a big photo needs a lot of memory while it's being shrunk


def open_docx(data: bytes):
    """Word files are zip files, and a tiny one can unpack to gigabytes."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(f.file_size for f in z.infolist()) > MAX_UNPACKED:
            raise ValueError("The Word file is too large when unpacked")
    return Document(io.BytesIO(data))


def read_docx(data: bytes) -> str:
    doc = open_docx(data)
    lines = [p.text for p in doc.paragraphs]
    for table in doc.tables:  # many resume templates put content in tables
        for row in table.rows:
            lines.append(" | ".join(dict.fromkeys(c.text.strip() for c in row.cells if c.text.strip())))
    return "\n".join(x for x in lines if x.strip())


def prepare_photo(data: bytes) -> bytes:
    """Turn a phone photo upright, shrink it, and drop hidden data such as its location."""
    with ONE_PHOTO:
        img = Image.open(io.BytesIO(data))
        if img.width * img.height > (MAX_PIXELS if img.format == "JPEG" else MAX_PIXELS // 5):
            raise ValueError("The photo has too many pixels")
        img.draft("RGB", (MAX_SIDE, MAX_SIDE))  # opens a big JPEG at a smaller size
        if img.mode == "P":  # colours from a list can't be blended
            img = img.convert("RGBA" if "transparency" in img.info else "RGB")
        img.thumbnail((MAX_SIDE, MAX_SIDE))  # first, so only one full-size copy is ever in memory
        img = ImageOps.exif_transpose(img).convert("RGB")
        out = io.BytesIO()
        img.save(out, "JPEG", quality=90)
        return out.getvalue()


def _new_document():
    doc = Document()
    for s in doc.sections:
        s.left_margin = s.right_margin = Inches(0.8)
        s.top_margin = s.bottom_margin = Inches(0.7)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(10.5)
    normal.paragraph_format.space_after = Pt(2)
    for name, size in (("Title", 20), ("Heading 1", 12.5)):
        st = doc.styles[name]
        st.font.name, st.font.size = "Calibri", Pt(size)
        st.font.color.rgb = RGBColor(0x1F, 0x2A, 0x44)
    doc.styles["Heading 1"].paragraph_format.space_before = Pt(10)
    return doc


def _save(doc) -> bytes:
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def write_brief(job: Job, research: Research, missing: list[str]) -> bytes:
    """Interview notes: the company, project talking points and gaps to prepare for."""
    doc = _new_document()

    def item(title, *lines):
        doc.add_paragraph().add_run(title).bold = True
        for x in lines:
            if x:
                doc.add_paragraph(x)

    doc.add_paragraph(f"Interview brief: {job.title}", style="Title")
    doc.add_heading(job.company or "The company", 1)
    doc.add_paragraph(research.company_summary)
    if research.project_matches:
        doc.add_heading("Your projects to talk about", 1)
        for m in research.project_matches:
            item(f"{m.project_name} and their {m.company_work}", m.connection, f"You could say: {m.talking_point}",
                 f"Source: {m.source_url}" if m.source_url else "No confirmed source. Check before using.")
    if research.company_work:
        doc.add_heading("What they build", 1)
        for w in research.company_work:
            item(w.name, w.what_it_is, w.relevance_to_role,
                 f"Source: {w.source_url}" if w.source_url else "No confirmed source. Check before using.")
    for title, lines in (("What matters in this role", research.role_insights),
                         ("Required skills your resume doesn't show", missing)):
        if lines:
            doc.add_heading(title, 1)
            for x in lines:
                doc.add_paragraph(x, style="List Bullet")
    return _save(doc)


def write_letter(resume: Resume, job: Job, text: str) -> bytes:
    """The letter on one page, with the person's details at the top."""
    doc = _new_document()
    doc.styles["Normal"].font.size, doc.styles["Normal"].paragraph_format.space_after = Pt(11), Pt(9)
    doc.add_paragraph(resume.name, style="Title")
    if contact := " | ".join(x for x in [resume.email, resume.phone, *resume.links] if x):
        doc.add_paragraph(contact)
    if about := ", ".join(x for x in (job.title, job.company) if x):
        doc.add_paragraph().add_run(about).bold = True
    for part in text.split("\n"):
        if part.strip():
            doc.add_paragraph(part.strip())
    return _save(doc)


def write_docx(resume: Resume) -> bytes:
    """One column, real headings, no tables: easy for hiring software to read."""
    doc = _new_document()

    def line(bold: str, rest: str = ""):
        p = doc.add_paragraph()
        p.paragraph_format.keep_with_next = True
        p.add_run(bold).bold = True
        if rest:
            p.add_run(rest)

    def bullets(items):
        for b in items:
            doc.add_paragraph(b, style="List Bullet")

    doc.add_paragraph(resume.name, style="Title")
    contact = " | ".join(x for x in [resume.email, resume.phone, *resume.links] if x)
    if contact:
        doc.add_paragraph(contact)
    if resume.summary:
        doc.add_heading("Summary", 1)
        doc.add_paragraph(resume.summary)
    if resume.skills:
        doc.add_heading("Skills", 1)
        doc.add_paragraph(", ".join(resume.skills))
    if resume.experience:
        doc.add_heading("Experience", 1)
        for e in resume.experience:
            line(e.role, "".join(f" | {x}" for x in (e.company, e.dates) if x))
            bullets(e.bullets)
    if resume.projects:
        doc.add_heading("Projects", 1)
        for p in resume.projects:
            line(p.name, "".join(f" | {x}" for x in (", ".join(p.tech), p.dates) if x))
            bullets(p.bullets)
    if resume.education:
        doc.add_heading("Education", 1)
        for ed in resume.education:
            line(ed.degree, "".join(f" | {x}" for x in (ed.school, ed.dates) if x))
            if ed.details:
                doc.add_paragraph(ed.details)
    if resume.extras:
        doc.add_heading("Certifications and awards", 1)
        bullets(resume.extras)
    return _save(doc)
