"""Whether hiring software can read a finished resume file.

These systems copy the raw text out of a file, in the order it was stored. A page can look perfect and still come out
with letters missing, columns mixed together or the phone number nowhere."""
import io
import re
import unicodedata

import pymupdf

from .files import open_docx
from .schemas import Resume

HEADINGS = {
    "experience": r"experience|employment|work history|internships?",
    "education": r"education|academics?|qualifications?",
    "skills": r"skills|technologies|tech stack|competenc(?:y|ies)|expertise",
    "projects": r"projects?|portfolio",
}


def raw_text(name: str, data: bytes) -> tuple[str, int]:
    """The text as simple software sees it, and the number of pages (0 when a file doesn't say)."""
    if name.lower().endswith(".pdf"):
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            return "\n".join(page.get_text("text", sort=False) for page in doc), len(doc)
    doc = open_docx(data)
    # Text boxes, headers and footers are left out on purpose: much hiring software skips them too.
    rows = [p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in dict.fromkeys(r.cells)]
    return "\n".join(rows), 0


def _plain(text: str) -> str:
    """Lower-case letters and digits only, so line breaks, hyphens and joined letters (such as the fi in "find") don't matter."""
    return "".join(c for c in unicodedata.normalize("NFKC", text).lower() if c.isalnum())


def check_file(name: str, data: bytes, resume: Resume, before: Resume | None = None) -> list[dict]:
    """What a program finds in the file. Each finding says whether it's fine, in words for the person.

    before is the resume as it was uploaded: a line too long for its space keeps its old words, which isn't a fault."""
    text, pages = raw_text(name, data)
    whole, out = _plain(text), []

    def say(ok: bool, good: str, bad: str):
        out.append({"ok": ok, "text": good if ok else bad})

    if len(whole) < 80:
        return [{"ok": False, "text": "Almost no text can be copied out of this file, so hiring software would see an empty page"}]
    contact = {"name": _plain(resume.name), "email": _plain(resume.email), "phone number": re.sub(r"\D", "", resume.phone)}
    digits = re.sub(r"\D", "", text)
    lost = [k for k, v in contact.items() if v and v not in (digits if k == "phone number" else whole)]
    there = [k for k, v in contact.items() if v]
    if there:
        say(not lost, f"Your {_join(there)} can be read", f"Your {_join(lost)} can’t be read, so an employer may not be able to reach you")
    if not contact["email"]:
        say(False, "", "There’s no email address on this resume")
    every = lambda r: [b for x in [*r.experience, *r.projects] for b in x.bullets if len(_plain(b)) > 12]
    lines = every(resume)
    kept = [b for b in every(before) if b not in lines and _plain(b) in whole] if before else []
    broken = [b for b in lines if _plain(b) not in whole][len(kept):]
    if lines:
        say(len(broken) <= len(lines) // 10, "Your lines come out whole and in order",
            f"{len(broken)} of your {len(lines)} lines come out broken or mixed with other text, which columns often cause")
    lost = [s for s in resume.skills if _plain(s) and _plain(s) not in whole]
    if resume.skills:
        say(not lost, f"All {len(resume.skills)} skills can be read", f"These skills can’t be read: {', '.join(lost[:6])}")
    needed = [k for k, there in (("experience", resume.experience), ("education", resume.education), ("skills", resume.skills), ("projects", resume.projects)) if there]
    rows = [r.strip().lower() for r in text.splitlines() if 0 < len(r.strip()) < 45]
    none = [k for k in needed if not any(re.search(rf"\b(?:{HEADINGS[k]})\b", r) for r in rows)]
    if needed and (len(none) < len(needed) or text.isascii()):  # headings in other languages can't be judged
        say(not none, "Your section headings are ones software knows", f"No clear heading was found for {_join(none)}, so that part may be filed wrongly")
    odd = sum(c == "\ufffd" or unicodedata.category(c) == "Co" for c in text)
    if odd > 12:
        say(False, "", f"{odd} symbols come out as unreadable characters")
    if pages:
        say(pages <= 2, f"{pages} page{'s' if pages > 1 else ''} long", f"{pages} pages long. One or two is usual for most jobs")
    return out


def _join(items: list[str]) -> str:
    return "".join(items) if len(items) < 2 else f"{', '.join(items[:-1])} and {items[-1]}"
