"""Put approved changes into the person's own file and leave its design alone."""
import copy
import io
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from docx.oxml.ns import qn
from docx.text.run import Run

from .files import open_docx
from .schemas import Project, Resume

SECTION = re.compile(
    r"((professional|technical|work|key|core|relevant|academic|personal|selected|other|career|top|side)\s+)*"
    r"(summary|profile|objective|about( me)?|skills?( summary| set)?|experience|employment( history)?|internships?|education|"
    r"projects?|certifications?|certificates|awards?|honou?rs|achievements?|accomplishments|publications|languages|"
    r"interests|activities|leadership|volunteer(ing)?|courses|coursework|hobbies|contact|links|"
    r"extracurriculars?|positions? of responsibility)"
    r"(\s*(and|&|/|,)\s*[\w ]{3,30})?\s*:?", re.I)


def key(text: str) -> str:
    """Letters and digits only, so spacing, dashes and line breaks don't matter when finding a line."""
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def is_heading(text: str) -> bool:
    text = text.strip()
    if re.fullmatch(r"(\S ){3,}\S", text):  # S K I L L S
        text = text.replace(" ", "")
    return len(text) < 50 and SECTION.fullmatch(text) is not None


# ---------- What changed ----------

@dataclass
class Changes:
    texts: list[tuple[str, str]] = field(default_factory=list)
    skills: list[str] | None = None
    order: list[str] = field(default_factory=list)  # every project, in the final order
    added: dict[str, Project] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def compare(read: Resume, final: Resume) -> Changes:
    """The differences between the resume as it was read from the file and the final one."""
    c = Changes()

    def pair(what, old, new):
        if old.strip() == new.strip():
            return
        if old.strip() and new.strip():
            c.texts.append((old, new))
        else:
            c.notes.append(f"{what} was {'added' if new.strip() else 'removed'} in the app, but not in your file")

    def pairs(what, old, new):
        if len(old) == len(new):
            for a, b in zip(old, new):
                pair(what, a, b)
        else:
            for line in [x for x in new if x not in old]:
                c.notes.append(f"A new line in {what} has no place in your file: “{line}”")
            for line in [x for x in old if x not in new]:
                c.notes.append(f"A line you removed from {what} is still in your file: “{line}”")

    for name in ("name", "email", "phone", "summary"):
        pair(f"Your {name}", getattr(read, name), getattr(final, name))
    if len(read.experience) == len(final.experience):
        for a, b in zip(read.experience, final.experience):
            pairs(a.company or a.role, a.bullets, b.bullets)
    old = {p.name: p for p in read.projects}
    for p in final.projects:
        if p.name in old:
            pairs(p.name, old[p.name].bullets, p.bullets)
        else:
            c.added[p.name] = p
    pairs("your achievements", read.extras, final.extras)
    if read.links != final.links:
        c.notes.append("Your links were changed in the app, but not in your file")
    if read.skills != final.skills:
        c.skills = final.skills
    c.order = [p.name for p in final.projects]
    return c


def reorder_list(line: str, skills: list[str]) -> str | None:
    """"Languages: SQL, Python" with its items in the new order, or None when the line isn't a list of skills."""
    label, rest = re.fullmatch(r"(\s*[^:,]{1,40}:\s*)?(.*?)\s*", line, re.S).groups()
    sep = max((r",(?![^()]*\))", r"\|", "•", "·", ";"), key=lambda s: len(re.findall(s, rest)))
    items = [x.strip() for x in re.split(sep, rest)]
    simple = lambda s: re.sub(r"[^a-z0-9+#]", "", s.casefold())
    rank = {simple(s): i for i, s in enumerate(skills)}
    if len(items) < 2 or sum(simple(x) in rank for x in items) < len(items) / 2:
        return None
    end = "." if items[-1].endswith(".") else ""
    items[-1] = items[-1].rstrip(".")
    glue = re.search(rf"\s*(?:{sep})\s*", rest)[0]
    glue = re.sub(r"\s+", " ", glue)
    return (label or "") + glue.join(sorted(items, key=lambda x: rank.get(simple(x), len(rank)))) + end


def _find_project_titles(lines: list[str], names: list[str]) -> tuple[dict[str, int], int]:
    """Where each project starts, and where the last one ends."""
    start = next((i for i, x in enumerate(lines) if is_heading(x) and "project" in x.casefold().replace(" ", "")), -1)
    at = {}
    for name in names:
        i = next((i for i in range(start + 1, len(lines)) if key(name) and key(lines[i]).startswith(key(name))), None)
        if i is None:
            return {}, 0
        at[name] = i
    if len(set(at.values())) < len(at) or not at:
        return {}, 0
    last = max(at.values())
    return at, next((i for i in range(last + 1, len(lines)) if is_heading(lines[i])), len(lines))


def _words(text: str) -> list[str]:
    return re.findall(r"\S+|\s+", text)


def _align(old: list[str], new: list[str]):
    """For each new word, the position of the same word in the old text, or None."""
    out = [None] * len(new)
    for a, b, n in SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks():
        for i in range(n):
            out[b + i] = a + i
    return out


# ---------- Word ----------

def _runs(p):
    return p.xpath("./w:r | ./w:hyperlink/w:r | ./w:ins/w:r")


def _text(p) -> str:
    return "".join(Run(r, None).text for r in _runs(p))


def _locate(full: str, part: str) -> tuple[int, int] | None:
    """Where part sits inside full, ignoring spacing and punctuation."""
    letters = [(c, i) for i, ch in enumerate(full) for c in key(ch)]
    at = "".join(c for c, _ in letters).find(key(part)) if key(part) else -1
    if at < 0:
        return None
    a, b = letters[at][1], letters[at + len(key(part)) - 1][1] + 1
    part = part.strip()
    while b < len(full) and not part[-1].isalnum() and not full[b].isalnum() and not full[b].isspace():
        b += 1
    if a and not part[0].isalnum() and full[a - 1] == part[0]:
        a -= 1
    return a, b


def _put(p, a: int, b: int, pieces: list[tuple[str, int | None]]):
    """Replace characters a to b of a paragraph. Each piece copies the look of the character it names."""
    runs = _runs(p)
    owner = [i for i, r in enumerate(runs) for _ in Run(r, None).text]
    main = Counter(owner[a:b]).most_common(1)[0][0]
    touched = sorted(set(owner[a:b]))
    full = _text(p)
    first, last = owner.index(touched[0]), len(owner) - owner[::-1].index(touched[-1])
    out = [(full[first:a], touched[0])] if a > first else []
    out += [(t, main if at is None else owner[at]) for t, at in pieces]
    if b < last:
        out.append((full[b:last], touched[-1]))
    merged = []
    for t, o in out:
        if merged and merged[-1][1] == o:
            merged[-1][0] += t
        else:
            merged.append([t, o])
    if any(runs[i].getparent() is not p for i in touched):  # inside a link: keep every run where it is
        text = Counter()
        text = {i: "" for i in touched}
        now = touched[0]
        for t, o in merged:
            now = max(now, o)
            text[now if now in text else touched[-1]] += t
        for i in touched:
            Run(runs[i], None).text = text[i]
        return
    before = runs[touched[0]]
    for t, o in merged:
        r = copy.deepcopy(runs[o])
        Run(r, None).text = t
        before.addprevious(r)
    for i in touched:
        p.remove(runs[i])


def _rewrite(p, old: str, new: str) -> bool:
    full = _text(p)
    span = _locate(full, old)
    if not span:
        return False
    a, b = span
    was, now = _words(full[a:b]), _words(new.strip())
    starts = [a + sum(map(len, was[:i])) for i in range(len(was))]
    _put(p, a, b, [(w, None if at is None else starts[at]) for w, at in zip(now, _align(was, now))])
    return True


def _drop(e):
    e.getparent().remove(e)


def _fill(block, old: Project, shown: list[str], new: Project):
    """Turn a copy of one project's lines into another project."""
    paras = [p for e in block for p in ([e] if e.tag == qn("w:p") else e.iter(qn("w:p")))]
    for p in paras:
        for link in p.findall(qn("w:hyperlink")):  # they point to the other project
            p.remove(link)
    bullets, named = [], False
    for p in paras:
        full = _text(p)
        if not full.strip():
            continue
        if any(key(b) and key(b) in key(full) for b in shown):
            bullets.append(p)
            continue
        spans = []
        if not named and (at := _locate(full, old.name)):
            spans.append((*at, new.name))
            named = True
        tech = [at for t in old.tech if (at := _locate(full, t))]
        if tech and len(tech) >= len(old.tech) / 2:
            spans.append((min(x[0] for x in tech), max(x[1] for x in tech), ", ".join(new.tech)))
        if old.dates and (at := _locate(full, old.dates)):
            spans.append((*at, new.dates))
        if not spans:
            _drop(p)  # a line about the other project
            continue
        spans.sort()
        pieces = []
        for i, (a, b, text) in enumerate(spans):
            if text:
                gap = re.search(r"[^\w)]*$", full[:a])[0] if i else ""
                pieces += [(gap, a), (text, a)]
        _put(p, 0, len(full), [x for x in pieces if x[0]] or [(" ", 0)])
    if not bullets:
        return
    model = copy.deepcopy(bullets[-1])
    for i, text in enumerate(new.bullets):
        if i < len(bullets):
            p = bullets[i]
        else:
            p = copy.deepcopy(model)
            bullets[-1].addnext(p)
            bullets.append(p)
        full = _text(p)
        lead = re.match(r"[^\w(“\"]*", full)[0]
        _put(p, len(lead), len(full), [(text, None)])
    for p in bullets[len(new.bullets):]:
        _drop(p)


def _arrange_docx(paras, c: Changes, read: Resume, final: Resume):
    names = [p.name for p in read.projects]
    if c.order == names:
        return
    lines = [_text(p) for p in paras]
    at, end = _find_project_titles(lines, names)
    first = sorted(at, key=at.get)
    tops = [paras[at[n]] for n in first]
    parent = tops[0].getparent() if tops else None
    if not tops or any(t.getparent() is not parent for t in tops) or (end < len(paras) and paras[end].getparent() is not parent):
        c.notes.append("Your projects are as they were in your file, because the app couldn't tell where each one starts and ends")
        return
    children = [e for e in parent if e.tag != qn("w:sectPr")]
    stops = [children.index(t) for t in tops] + [children.index(paras[end]) if end < len(paras) else len(children)]
    empty = lambda e: e.tag == qn("w:p") and not _text(e).strip() and not e.xpath(".//w:drawing | .//w:pict")
    blocks, gaps = {}, []
    for name, a, b in zip(first, stops, stops[1:]):
        part = children[a:b]
        cut = len(part)
        while cut > 1 and empty(part[cut - 1]):
            cut -= 1
        blocks[name], gap = part[:cut], part[cut:]
        gaps.append(gap)
    model = first[-1]
    shown = next(p for p in final.projects if p.name == model).bullets if model in c.order else \
        next(p for p in read.projects if p.name == model).bullets
    pattern = copy.deepcopy(blocks[model])
    for name, project in c.added.items():
        holder = parent.makeelement(parent.tag, {})
        holder.extend(copy.deepcopy(pattern))
        _fill(list(holder), next(p for p in read.projects if p.name == model), shown, project)
        blocks[name] = list(holder)
    anchor = children[stops[0]].getprevious()
    flow = []
    for i, name in enumerate(c.order):
        between = gaps[min(i, len(gaps) - 2)] if len(gaps) > 1 else []
        flow += [*blocks[name], *(gaps[-1] if i == len(c.order) - 1 else copy.deepcopy(between))]
    for e in children[stops[0]:stops[-1]]:
        parent.remove(e)
    where = 0 if anchor is None else list(parent).index(anchor) + 1
    for i, e in enumerate(flow):
        parent.insert(where + i, e)


def _keep_docx(data: bytes, c: Changes, read: Resume, final: Resume) -> bytes:
    doc = open_docx(data)
    parts = [doc.element.body] + [x._element for s in doc.sections for x in (s.header, s.footer) if not x.is_linked_to_previous]
    every = [p for part in parts for p in part.iter(qn("w:p"))]
    # Text boxes are stored twice, the second time for old versions of Word.
    spare = [p for p in every if any(True for _ in p.iterancestors("{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"))]
    main = [p for p in every if p not in spare]
    for old, new in c.texts:
        same = [p for p in main if key(_text(p)) == key(old)] or [p for p in main if key(old) in key(_text(p))]
        if not same:
            c.notes.append(f"This line couldn't be found in your file, so it wasn't changed: “{old}”")
            continue
        was = key(_text(same[0]))
        _rewrite(same[0], old, new)
        for p in spare:
            if key(_text(p)) == was:
                _rewrite(p, old, new)
    if c.skills:
        inside = done = False
        for p in main:
            line = _text(p)
            if is_heading(line):
                inside = "skill" in line.casefold().replace(" ", "")
            elif inside and (new := reorder_list(line, c.skills)):
                done = True
                if new.strip() != line.strip():
                    _rewrite(p, line, new)
        if not done:
            c.notes.append("Your skills are in their original order, because they aren't written as a list the app can sort")
    _arrange_docx([p for p in main if p.getparent() is not None], c, read, final)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def keep_layout(name: str, data: bytes, read: Resume, final: Resume) -> tuple[bytes, list[str]]:
    """The person's own file with the approved changes, and notes on anything that couldn't be placed."""
    c = compare(read, final)
    if name.lower().endswith(".pdf"):
        from .pdf_layout import keep_pdf
        return keep_pdf(data, c, read), c.notes
    return _keep_docx(data, c, read, final), c.notes
