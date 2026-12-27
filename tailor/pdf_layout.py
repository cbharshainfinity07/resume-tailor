"""Change lines inside a PDF. Unchanged text keeps its own fonts and place, and stays real text."""
import base64
import os
import re
import threading
from collections import Counter
from dataclasses import dataclass
from functools import wraps
from pathlib import Path

import pymupdf

from .layout import Changes, _align, _find_project_titles, _words, is_heading, key, reorder_list
from .schemas import Resume

SIZES = (1, 0.98, 0.96, 0.94)  # how far a longer line may shrink before the original is kept
WINDOWS = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
# On Linux, free fonts with the same letter widths stand in for the Windows ones.
LINUX = Path("/usr/share/fonts/truetype")
STAND_INS = {"calibri": "crosextra/Carlito-{}.ttf", "cambria": "crosextra/Caladea-{}.ttf", "verdana": "dejavu/DejaVuSans{}.ttf",
             "arial": "liberation/LiberationSans-{}.ttf", "times": "liberation/LiberationSerif-{}.ttf",
             "georgia": "liberation/LiberationSerif-{}.ttf", "segoeui": "liberation/LiberationSans-{}.ttf"}
LOOKS = ("Regular", "Bold", "Italic", "BoldItalic")
MAX_PAGES, MAX_SIDE = 20, 3000
# Look-alikes for fonts whose copy inside the PDF lacks a letter: regular, bold, italic, bold italic.
FAMILIES = [
    (r"calibri|carlito", ("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf"), "sans"),
    (r"cambria|caladea", ("cambria.ttc", "cambriab.ttf", "cambriai.ttf", "cambriaz.ttf"), "serif"),
    (r"georgia", ("georgia.ttf", "georgiab.ttf", "georgiai.ttf", "georgiaz.ttf"), "serif"),
    (r"verdana", ("verdana.ttf", "verdanab.ttf", "verdanai.ttf", "verdanaz.ttf"), "sans"),
    (r"segoe", ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"), "sans"),
    # By name, because files often mark a sans font as a serif one.
    (r"sans(?!.*serif)|sansserif|helvet|arial|roboto|inter(?!state)|lato|montserrat|poppins|nunito|raleway|ubuntu|karla|rubik|dm ?sans|geist|futura|avenir|gill|tahoma|trebuchet|aptos|proxima|cmss|gotham",
     ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"), "sans"),
    (r"times|cmr|cmb|cmti|lmroman|nimbusrom|garamond|serif|charter|palatino|book", ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"), "serif"),
    (r"", ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"), "sans"),
]
WEB_LINE = re.compile(r"(\w+: )((?:[\w-]+\.)+\w+/\S+)")
ONE_AT_A_TIME = threading.RLock()  # PyMuPDF isn't safe to use from several threads
BUILT_IN = {"sans": ("helv", "hebo", "heit", "hebi"), "serif": ("tiro", "tibo", "tiit", "tibi")}


def _alone(fn):
    @wraps(fn)
    def go(data: bytes, *rest):
        with ONE_AT_A_TIME:
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                if doc.page_count > MAX_PAGES or not doc.needs_pass and any(max(p.rect.width, p.rect.height) > MAX_SIDE for p in doc):
                    raise ValueError(f"The PDF has more than {MAX_PAGES} pages, or very large ones")
            return fn(data, *rest)
    return go


def _font_file(names: tuple, look: int) -> Path | None:
    here = WINDOWS / names[look]
    if here.exists():
        return here
    there = STAND_INS.get(names[0].split(".")[0], "").format(LOOKS[look])
    if there.startswith("dejavu"):
        there = "dejavu/DejaVuSans-Bold.ttf" if look % 2 else "dejavu/DejaVuSans.ttf"
    return LINUX / there if there and (LINUX / there).exists() else None


@dataclass
class Line:
    chars: list  # (character, box, origin, span)
    text: str
    box: pymupdf.Rect


@dataclass
class Piece:
    """Part of a line that stays as it is, or a changed text."""
    line: int
    band: pymupdf.Rect | None = None  # a thin strip through the letters, which touches no other line
    words: list | None = None  # (x, y, text, font, size, colour)
    dy: float = 0


def _read(page) -> list[Line]:
    out = []
    for block in page.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)["blocks"]:
        for line in block.get("lines", []):
            chars = [(c["c"], pymupdf.Rect(c["bbox"]), c["origin"], s) for s in line["spans"] for c in s["chars"]]
            seen = [c for c in chars if not c[0].isspace()]
            if seen:
                box = pymupdf.Rect(min(c[1].x0 for c in seen), min(c[1].y0 for c in seen), max(c[1].x1 for c in seen), max(c[1].y1 for c in seen))
                out.append(Line(chars, "".join(c[0] for c in chars), box))
    return out


def _band(chars):
    seen = [c for c in chars if not c[0].isspace()]
    if not seen:
        return None
    size, y = max(c[3]["size"] for c in seen), seen[0][2][1]
    x0, x1 = min(c[1].x0 for c in seen), max(c[1].x1 for c in seen)
    edge = min(0.4, (x1 - x0) / 4)
    return pymupdf.Rect(x0 + edge, y - size * 0.35, x1 - edge, y - size * 0.15)


def _find(lines: list[Line], old: str):
    """The first and last character of a text that may run over several lines."""
    flat = [(k, i, j) for i, l in enumerate(lines) for j, c in enumerate(l.chars) for k in key(c[0])]
    at = "".join(f[0] for f in flat).find(key(old)) if key(old) else -1
    if at < 0:
        return None
    (_, i, a), (_, k, b) = flat[at], flat[at + len(key(old)) - 1]
    old, chars = old.strip(), lines[k].chars
    while b + 1 < len(chars) and not old[-1].isalnum() and not chars[b + 1][0].isalnum() and not chars[b + 1][0].isspace():
        b += 1
    if a and not old[0].isalnum() and lines[i].chars[a - 1][0] == old[0]:
        a -= 1
    return i, a, k, b


class _Marks:
    """The underlines and links on a page, so they can follow the words they belong to."""

    def __init__(self, page):
        self.lines = [(d["rect"], d.get("fill") or d.get("color")) for d in page.get_drawings()
                      if d["rect"].height < 2 and d["rect"].width > 4 and (d.get("fill") or d.get("color"))]
        self.links = [(l["from"], l["uri"]) for l in page.get_links() if l.get("kind") == pymupdf.LINK_URI]
        self.cut, self.cut_links = [], []  # the ones that belonged to replaced words

    def on(self, chars):
        """The underline (rectangle measured from the baseline, colour) and link of a word."""
        size, y = chars[0][3]["size"], chars[0][2][1]
        x = (chars[0][1].x0 + chars[-1][1].x1) / 2
        under = next(((r, c) for r, c in self.lines if r.x0 - 1 <= x <= r.x1 + 1 and -0.5 < (r.y0 + r.y1) / 2 - y < size * 0.35), None)
        link = next(((r, u) for r, u in self.links if r.x0 <= x <= r.x1 and r.y0 <= y - size * 0.3 <= r.y1), None)
        return under, link

    def forget(self, found):
        self.cut += [under[0] for under, _ in found if under and under[0] not in self.cut]
        self.cut_links += [link[0] for _, link in found if link and link[0] not in self.cut_links]


def _decorate(words):
    """Underlines and links for new words. Each word is (drawn word, underline, link, old baseline)."""
    out, runs = [], []
    for word, under, link, base in words:
        x, y, text, font, size, _ = word
        end = x + font.text_length(text, size)
        for kind, mark in (("under", under), ("link", link)):
            if not mark:
                continue
            last = next((r for r in reversed(runs) if r[0] == kind), None)
            if last and last[1] is mark and last[5] == y and last[6] is words:
                last[3] = end
            else:
                runs.append([kind, mark, x, end, base, y, words])
    for kind, (r, what), x0, x1, base, y, _ in runs:
        out.append((x0, y, pymupdf.Rect(x0, r.y0 - base, x1, r.y1 - base), None, 1 if kind == "under" else 2, what))
    return out


class _Fonts:
    def __init__(self, doc, page):
        self.marks = _Marks(page)
        self.doc, self.found, self.made = doc, {}, {}
        self.swapped = self.different = False
        for xref, *_, base, _name, _enc in (f[:6] for f in page.get_fonts(full=True)):
            self.found.setdefault(self.plain(base), xref)

    @staticmethod
    def plain(name: str) -> str:
        """One file can write a font as "Nimbus Sans Regular" in one place and "NimbusSans-Regular" in another."""
        return re.sub(r"[\s_-]", "", name.split("+")[-1]).lower()

    def own(self, span, sample):
        """The PDF's own font, if its letters can be looked up and measure the same as on the page."""
        name = span["font"].split("+")[-1]
        if name not in self.made:
            font = None
            try:
                data = self.doc.extract_font(self.found[self.plain(name)])[3]
                kind = "sans" if name.startswith("Helvetica") else "serif" if name.startswith("Times-") else ""
                if data:
                    font = pymupdf.Font(fontbuffer=data)
                elif kind:  # every PDF reader has these, so files don't include them
                    look = ("Bold" in name) + 2 * ("Italic" in name or "Oblique" in name)
                    font = pymupdf.Font(BUILT_IN[kind][look])
                for ch, box, _, s in sample if font else []:
                    if not ch.isspace() and s["font"] == span["font"] and (
                            not font.has_glyph(ord(ch)) or abs(font.text_length(ch, s["size"]) - box.width) > 0.06 * s["size"]):
                        font = None
                        break
            except Exception:  # damaged or unusual embedded fonts fail in many ways
                font = None
            self.made[name] = font
        return self.made[name]

    def similar(self, span):
        name, flags = span["font"].split("+")[-1].lower(), span["flags"]
        bold = bool(flags & 16) or bool(re.search(r"bold|black|semibold|demi", name))
        look = bold + 2 * (bool(flags & 2) or "italic" in name or "oblique" in name)
        for pattern, files, kind in FAMILIES:
            if re.search(pattern, name) and (pattern or not flags & 4):
                break
        else:
            _, files, kind = FAMILIES[-2]
        if (files[look], kind) not in self.made:
            path = _font_file(files, look)
            self.made[files[look], kind] = pymupdf.Font(fontfile=str(path)) if path else pymupdf.Font(BUILT_IN[kind][look])
        return self.made[files[look], kind]

    def pick(self, span, text, sample):
        font = self.own(span, sample)
        if font and all(font.has_glyph(ord(c)) for c in text if not c.isspace()):
            return font
        # The same family installed on this computer looks identical, so only a real substitute is worth mentioning.
        self.swapped = True
        self.different |= not WINDOWS.exists() or not re.search(r"calibri|cambria|georgia|verdana|segoe|timesnewroman|arial", span["font"].lower().replace(" ", ""))
        return self.similar(span)


def _right_edge(lines, left):
    """Where the column that starts at left ends."""
    right = [l.box for l in lines if l.box.x0 > left + 100]
    for x, count in Counter(round(b.x0) for b in right).items():
        near = [b.width for b in right if abs(b.x0 - x) < 2]
        if count >= 3 and sum(near) / len(near) > 80:  # a second column, not a row of dates
            right = [b for b in right if b.x0 < x - 2]
            return max(b.x1 for b in [l.box for l in lines if left - 25 < l.box.x0 < x - 2 and l.box.x1 < x])
    return max(l.box.x1 for l in lines if l.box.x0 > left - 25)


def _plain_spaces(doc):
    """Fonts often share one shape for a space and a non-breaking space. Hiring software needs the ordinary one."""
    for xref in range(1, doc.xref_length()):
        kind, value = doc.xref_get_key(xref, "ToUnicode")
        if kind == "xref":
            to = int(value.split()[0])
            was = doc.xref_stream(to)
            now = re.sub(rb"<00[aA]0>(?=\s*[\r\n])", b"<0020>", re.sub(rb"<00[aA][dD]>(?=\s*[\r\n])", b"<002d>", was))
            if now != was:
                doc.update_stream(to, now)


def _set(lines, where, new, fonts):
    """Lay out new text on the baselines of the old one. None when it doesn't fit."""
    i, a, k, b = where
    chars = [c for n in range(i, k + 1) for c in
             lines[n].chars[a if n == i else 0:b + 1 if n == k else None] + ([(" ", None, None, lines[n].chars[-1][3])] if n < k else [])]
    was = _words("".join(c[0] for c in chars))
    now = [w for w in _words(new.strip()) if not w.isspace()]
    starts, solid, at = [], [], 0
    for w in was:
        if not w.isspace():
            solid.append(w)
            starts.append(at)
        at += len(w)
    look = lambda s: (s["font"], round(s["size"], 1), s["color"])
    common = Counter(look(c[3]) for c in chars if not c[0].isspace()).most_common(1)[0][0]
    main = next(c[3] for c in chars if look(c[3]) == common)
    spans = [main if at is None else chars[starts[at]][3] for at in _align(solid, now)]
    letters = {}
    for w, s in zip(now, spans):
        letters[look(s)] = letters.get(look(s), "") + w
    swapped, fonts.swapped = fonts.swapped, False
    sample = [c for c in chars if c[1]]
    use = {look(s): fonts.pick(s, letters[look(s)], sample) for s in spans}
    if fonts.swapped:  # one family for the whole text looks better than a mix
        use = {look(s): fonts.similar(s) for s in spans}
    fonts.swapped |= swapped

    rows = []
    for n in range(i, k + 1):
        first = next(c for c in lines[n].chars[a if n == i else 0:] if not c[0].isspace())
        if rows and abs(rows[-1][1] - first[2][1]) < 2:  # the same visual line, split in two
            continue
        rows.append((first[2][0], first[2][1]))
    limit = _right_edge(lines, lines[i].box.x0)
    places = _align(solid, now)
    had = [(*fonts.marks.on(chars[at:at + len(w)]), chars[at][2][1]) for at, w in zip(starts, solid)]
    for scale in SIZES:
        out, row, x, right = [], 0, rows[0][0], None
        for w, s in zip(now, spans):
            font, size = use[look(s)], s["size"] * scale
            width, space = font.text_length(w, size), font.text_length(" ", size)
            while True:
                y = rows[row][1]
                beside = [l.box.x0 - 6 for n, l in enumerate(lines) if not i <= n <= k and l.box.x0 > rows[row][0] + 5 and l.box.y0 < y - 1 < l.box.y1]
                right = min([limit, *beside])
                if x + width <= right + 0.5 or x == rows[row][0]:
                    break
                row += 1
                if row == len(rows):
                    break
                x = rows[row][0]
            if row == len(rows) or x + width > right + 0.5:
                break
            out.append((x, y, w, font, size, s["color"]))
            x += width + space
        else:
            fonts.marks.forget([h[:2] for h in had])
            return out + _decorate([(word, *(had[at] if at is not None else (None, None, 0))) for word, at in zip(out, places)])
    return None


def _copy(doc, number, drop, art, everything=False):
    """A one-page copy without some of its text or drawings."""
    out = pymupdf.open()
    out.insert_pdf(doc, from_page=number, to_page=number, links=False, annots=False)
    page = out[0]
    if drop:
        for band in drop:
            page.add_redact_annot(band, fill=False)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    if art:
        for area in art:
            if not area.is_empty:
                page.add_redact_annot(area, fill=False)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_REMOVE if everything else pymupdf.PDF_REDACT_IMAGE_NONE,
                              graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED if everything else pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                              text=pymupdf.PDF_REDACT_TEXT_NONE)
    return out


def _outside(page, r):
    p = page.rect
    return [pymupdf.Rect(p.x0, p.y0, p.x1, r.y0), pymupdf.Rect(p.x0, r.y1, p.x1, p.y1),
            pymupdf.Rect(p.x0, r.y0, r.x0, r.y1), pymupdf.Rect(r.x1, r.y0, p.x1, r.y1)]


@dataclass
class Arranged:
    steps: list  # in reading order: (lines, area, move down by) for a project, or the words of a new one
    dropped: set  # lines of projects that were left out


class _Look:
    """How this PDF writes a project, taken from one that's already there."""

    def __init__(self, page, lines, own, project, bullets, fonts):
        self.lines, self.fonts, self.old = lines, fonts, project
        part = [lines[i] for i in sorted(own, key=lambda i: (round(lines[i].box.y1 / 4), lines[i].box.x0))]
        self.top = min(l.box.y0 for l in part)
        self.sample = [c for l in part for c in l.chars]
        spot = lambda text: _find(part, text)
        i, j, k, end = spot(project.name)
        self.name = part[i].chars[j]
        self.tech = self.date = self.gap = None
        if project.tech and (at := spot(project.tech[0])):
            self.tech = part[at[0]].chars[at[1]]
            if at[0] == k:
                self.gap = "".join(c[0] for c in part[k].chars[end + 1:at[1]])
        # How the tools are written: "A, B" after the name, or "A | B" at the right edge.
        self.sep, self.tech_end = ", ", None
        if self.tech and len(project.tech) > 1 and (then := _find(part[at[2]:], project.tech[1])):
            line = part[at[2]]
            between = "".join(c[0] for c in line.chars[at[3] + 1:then[1]]) if then[0] == 0 else ""
            if between.strip() and len(between) < 6:
                self.sep = between.replace("\xa0", " ")
            edge = _right_edge(lines, self.name[2][0])
            if line.box.x1 > edge - 3 and self.tech[1].x0 > part[k].chars[end][1].x1 + 15:
                self.tech_end = line.box.x1
        if project.dates and (at := spot(project.dates)):
            self.date = part[at[2]].chars[at[3]]
        spots = [at for b in bullets if (at := spot(b))]
        if not spots:
            raise ValueError("no bullet points to copy")
        rows = [[part[n].chars[at[1] if n == at[0] else 0:] for n in range(at[0], at[2] + 1)] for at in spots]
        firsts = [[next(c for c in r if not c[0].isspace()) for r in x] for x in rows]
        self.bullet = firsts[0][0]
        size = self.bullet[3]["size"]
        steps = [b[2][1] - a[2][1] for x in firsts for a, b in zip(x, x[1:])]
        self.pitch = min(steps) if steps else size * 1.3
        between = [b[0][2][1] - a[-1][2][1] for a, b in zip(firsts, firsts[1:])]
        self.next = min((x for x in between if x > 0), default=self.pitch)
        self.mark = next((c for c in self.sample if not c[0].isspace() and abs(c[2][1] - self.bullet[2][1]) < 3
                          and c[2][0] < self.bullet[2][0] - 2), None)
        self.link = None  # how a web address looks here: (letter, underline, link)
        for c in self.sample:
            if not c[0].isspace() and (found := fonts.marks.on([c]))[1]:
                self.link = (c, *found)
                break
        self.dot = None
        if not self.mark:  # some PDFs draw their bullet points as small shapes
            x, y = self.bullet[2]
            for d in page.get_drawings():
                r = d["rect"]
                if d.get("fill") and 0.5 < r.width < 8 and r.height < 8 and x - 30 < r.x0 and r.x1 < x and y - size < r.y0 and r.y1 < y + 2:
                    self.dot = (r - (0, y, 0, y), d["fill"])
                    break
        self.right = _right_edge(lines, self.name[2][0])
        self.below = max(l.box.y1 for l in part) - max(x[-1][2][1] for x in firsts)

    def draw(self, new, top):
        """The words of a new project whose top is at this height, and the height it needs."""
        out, down = [], top - self.top

        def put(x, y, text, like):
            span = like[3]
            font = self.fonts.pick(span, text, self.sample)
            out.append((x, y + down, text, font, span["size"], span["color"]))
            return x + font.text_length(text, span["size"])

        x = put(*self.name[2], new.name, self.name)
        if self.tech and new.tech:
            tech = self.sep.join(new.tech)
            if self.tech_end:
                span, use = self.tech[3], list(new.tech)
                font = self.fonts.pick(span, tech, self.sample)
                while len(use) > 1 and self.tech_end - font.text_length(self.sep.join(use), span["size"]) < x + 15:
                    use.pop()
                tech = self.sep.join(use)
                put(self.tech_end - font.text_length(tech, span["size"]), self.tech[2][1], tech, self.tech)
            elif self.gap is not None:
                put(x, self.tech[2][1], (self.gap if self.gap.strip() else "  ") + tech, self.tech)
            else:
                put(*self.tech[2], tech, self.tech)
        if self.date and new.dates:
            span = self.date[3]
            font = self.fonts.pick(span, new.dates, self.sample)
            left = self.date[1].x1 - font.text_length(new.dates, span["size"])
            out.append((left, self.date[2][1] + down, new.dates, font, span["size"], span["color"]))
        y = self.bullet[2][1]
        span = self.bullet[3]
        for n, text in enumerate(new.bullets):
            y += self.next if n else 0
            if self.mark:
                put(self.mark[2][0], y, self.mark[0], self.mark)
            elif self.dot:
                r, fill = self.dot
                out.append((r.x0, y + down, r, None, 0, fill))
            if web := WEB_LINE.fullmatch(text):  # "Code: github.com/me/project"
                x = put(self.bullet[2][0], y, web[1], self.bullet)
                like, under, link = self.link or (self.bullet, None, None)
                put(x, y, web[2], like)
                box = link[0] if link else pymupdf.Rect(0, like[2][1] - like[3]["size"], 0, like[2][1] + 2)
                out += _decorate([(out[-1], under, (box, "https://" + web[2]), like[2][1])])
                continue
            font, row = self.fonts.pick(span, text, self.sample), ""
            for w in text.split():
                if row and self.bullet[2][0] + font.text_length(f"{row} {w}", span["size"]) > self.right:
                    out.append((self.bullet[2][0], y + down, row, font, span["size"], span["color"]))
                    y, row = y + self.pitch, ""
                row = f"{row} {w}".strip()
            out.append((self.bullet[2][0], y + down, row, font, span["size"], span["color"]))
        return out, y + self.below - self.top


def _arrange(page, lines, c, read, fonts) -> Arranged | None:
    """Put the projects in their new order. None when moving them isn't safe."""
    names = [p.name for p in read.projects]
    at, end = _find_project_titles([l.text for l in lines], names)
    if not at:
        return None
    first = sorted(at, key=at.get)
    stops = [at[n] for n in first] + [end]
    mine = {name: set(range(a, b)) for name, a, b in zip(first, stops, stops[1:])}
    boxes = {}
    for name in first:
        boxes[name] = pymupdf.Rect(lines[at[name]].box)
        for i in mine[name]:
            boxes[name] |= lines[i].box
    # Dates on the right are often stored apart from their project's title.
    left = min(b.x0 for b in boxes.values())
    right = max(_right_edge(lines, left), *(b.x1 for b in boxes.values()))
    for i, l in enumerate(lines):
        if not stops[0] <= i < end and left <= l.box.x0 and l.box.x1 <= right + 1:
            for name, box in boxes.items():
                if box.y0 < (l.box.y0 + l.box.y1) / 2 < box.y1:
                    mine[name].add(i)
                    boxes[name] = box | l.box
                    break
    tops = [boxes[n] for n in first]
    gaps = [low.y0 - up.y1 for up, low in zip(tops, tops[1:])]
    whole = pymupdf.Rect(tops[0])
    for t in tops:
        whole |= t
    used = set().union(*mine.values())
    small = [x for x in (pymupdf.Rect(x["bbox"]) for x in page.get_image_info()) if not x.contains(whole)]
    if any(g < -3 for g in gaps) or any((l.box & whole).get_area() > 4 for i, l in enumerate(lines) if i not in used) \
            or any(x.intersects(whole) for x in small):
        return None
    # What follows the projects in the same column moves too when they need more or less room.
    after = {i for i, l in enumerate(lines) if i not in used and l.box.y0 > whole.y1 - 2 and left - 25 <= l.box.x0 and l.box.x1 <= right + 1}
    single = all(l.box.x0 >= left - 25 for l in lines)
    side = (page.rect.x0, page.rect.x1) if single else (left - 12, right + 12)
    tail_top = min((lines[i].box.y0 for i in after), default=page.rect.y1)
    tail = pymupdf.Rect(side[0], (whole.y1 + tail_top) / 2, side[1], page.rect.y1)
    foot = max((lines[i].box.y1 for i in after), default=whole.y1)
    margin = max(24, min(l.box.y0 for l in lines))
    room = max(foot, page.rect.y1 - margin) - foot
    gap = sum(gaps) / len(gaps) if gaps else 8
    look = None
    if c.added:
        model = max(read.projects, key=lambda p: (len(p.bullets) > 1, sum(map(len, p.bullets))))
        try:
            look = _Look(page, lines, mine[model.name], model, model.bullets, fonts)
        except (ValueError, TypeError):
            c.notes += [f"{n} couldn't be added, because the app couldn't work out how this PDF writes a project" for n in c.added]
    keep = [n for n in c.order if n in boxes or look]
    added = {n: p.model_copy(deep=True) for n, p in c.added.items()}
    points = lambda p: [b for b in p.bullets if not WEB_LINE.fullmatch(b)]
    while True:
        steps, y = [], tops[0].y0
        for i, name in enumerate(keep):
            y += (gaps[i - 1] if i <= len(gaps) else gap) if i else 0
            if name in boxes:
                box = boxes[name]
                area = pymupdf.Rect(whole.x0 - 12, box.y0 - 2, whole.x1 + 12, box.y1 + 2)
                steps.append((mine[name], area, y - box.y0))
                y += box.height
            else:
                words, height = look.draw(added[name], y)
                steps.append(words)
                y += height
        extra = y - whole.y1
        late = [n for n in keep if n not in boxes]
        if extra <= room + 0.5 or not late:
            break
        name = late[-1]
        if len(points(added[name])) > 1:  # a shorter entry is better than none
            added[name].bullets.remove(points(added[name])[-1])
            continue
        need, off = extra - room, []
        for other in reversed([n for n in keep if n in boxes]):
            if need > 0:
                off.append(other)
                need -= boxes[other].height + gap
        keep.remove(name)
        c.notes.append(f"{name} didn't fit on the page. " + (f"Switch off {' and '.join(off)} to make room for it" if need <= 0
                                                             else "There isn't enough room for it in this layout"))
    c.notes += [f"{n} shows {len(points(added[n]))} of its {len(points(c.added[n]))} points, so that it fits on the page"
                for n in keep if n in added and len(points(added[n])) < len(points(c.added[n]))]
    dropped = set().union(*(mine[n] for n in names if n not in keep))
    if abs(extra) > 0.5 and after:
        if any(x.intersects(tail) for x in small):
            return None
        steps.append((after, tail, extra))
    return Arranged(steps, dropped)


@_alone
def keep_pdf(data: bytes, c: Changes, read: Resume) -> bytes:
    doc = pymupdf.open(stream=data, filetype="pdf")
    names = [p.name for p in read.projects]
    pages = [_read(p) for p in doc]
    todo = list(c.texts)
    if c.skills:
        lists = [(n, x) for n, lines in enumerate(pages) for x in _skill_lists(lines)]
        changed = [(old, new) for _, old in lists if (new := reorder_list(old, c.skills))]
        todo += [x for x in changed if x[0].strip() != x[1].strip()]
        if not changed:
            c.notes.append("Your skills are in their original order, because they aren't written as a list the app can sort")
    moved = c.order == names
    out, swapped, subset = pymupdf.open(), 0, False
    for n, page in enumerate(doc):
        lines, fonts, edits = pages[n], _Fonts(doc, page), []
        plain = page.rotation == 0 and page.cropbox == page.mediabox
        for item in list(todo) if plain else []:
            where = _find(lines, item[0])
            if not where or any(not (where[2] < e[0][0] or where[0] > e[0][2]) for e in edits):
                continue
            todo.remove(item)
            fonts.swapped = fonts.different = False
            words = _set(lines, where, item[1], fonts)
            if words:
                edits.append((where, words))
                swapped += fonts.different
                subset |= fonts.swapped
            else:
                c.notes.append(f"This change was too long for its space, so your original line was kept: “{item[1]}”")
        blocks, fonts.different = None, False
        if not moved and plain and (blocks := _arrange(page, lines, c, read, fonts)):
            moved = True
            swapped += fonts.different
            subset |= bool(c.added)
        if not edits and not blocks:
            out.insert_pdf(doc, from_page=n, to_page=n)
        else:
            _rebuild(out, doc, n, lines, edits, blocks, fonts.marks)
    c.notes += [f"This line couldn't be found in your file, so it wasn't changed: “{old}”" for old, _ in todo]
    if not moved:
        c.notes.append("Your projects are as they were in your file, because moving them could damage this PDF's design")
    if swapped:
        c.notes.append(f"{swapped} changed {'line uses' if swapped == 1 else 'lines use'} a similar font, because your PDF doesn't contain every letter of its own")
    if subset:
        out.subset_fonts()
    _plain_spaces(out)
    out.set_metadata({k: v for k, v in doc.metadata.items() if k in ("title", "author", "subject", "keywords")})
    return out.tobytes(garbage=4, deflate=True)


def _skill_lists(lines: list[Line]) -> list[str]:
    out, inside = [], False
    for l in lines:
        if is_heading(l.text):
            inside = "skill" in l.text.casefold().replace(" ", "")
            fresh = True
        elif inside:
            if fresh or re.match(r"\s*[^:,]{1,40}:", l.text):
                out.append(l.text.strip())
            else:
                out[-1] += " " + l.text.strip()
            fresh = False
    return out


def _rebuild(out, doc, n, lines, edits, blocks, marks):
    """Draw the page again in reading order: kept text as it was, changed text in its place."""
    old = doc[n]
    pieces = []
    for i, l in enumerate(lines):
        mine = next(((w, words) for w, words in edits if w[0] <= i <= w[2]), None)
        if not mine:
            pieces.append(Piece(i, _band(l.chars)))
            continue
        (s, a, e, b), words = mine
        if i == s:
            pieces += [Piece(i, _band(l.chars[:a])), Piece(i, words=words)]
        if i == e:
            pieces.append(Piece(i, _band(l.chars[b + 1:])))
    pieces = [p for p in pieces if p.band or p.words]
    # Text that is replaced has to go from every copy.
    gone = [band for (s, a, e, b), _ in edits for i in range(s, e + 1)
            if (band := _band(lines[i].chars[a if i == s else 0:b + 1 if i == e else None]))]
    groups = [("rest", pieces, None, 0)]
    spans = [x for x in blocks.steps if isinstance(x, tuple)] if blocks else []
    if blocks:
        moving = set().union(blocks.dropped, *(x[0] for x in spans))
        row = lambda p: (round(lines[p.line].box.y1 / 4), lines[p.line].box.x0)
        groups = [("rest", [p for p in pieces if p.line not in moving and p.line < max(moving)], None, 0)]
        for x in blocks.steps:
            if isinstance(x, tuple):
                groups.append(("block", sorted((p for p in pieces if p.line in x[0]), key=row), x[1], x[2]))
            else:
                groups.append(("new", [Piece(-1, words=x)], None, 0))
        groups.append(("after", [p for p in pieces if p.line not in moving and p.line > max(moving)], None, 0))
    hidden = [lines[i].box + (-12, -2, 12, 2) for i in blocks.dropped] if blocks else []
    page = out.new_page(width=old.rect.width, height=old.rect.height)
    bands = [p.band for p in pieces if p.band] + gone
    for kind, group, area, dy in groups:
        runs = []
        for p in group:
            if p.words:
                runs.append(p)
            elif runs and isinstance(runs[-1], list):
                runs[-1].append(p.band)
            else:
                runs.append([p.band])
        if kind in ("rest", "block") and not (runs and isinstance(runs[0], list)):
            runs.insert(0, [])  # the drawings still have to be there
        for i, run in enumerate(runs):
            if isinstance(run, Piece):
                writers = {}
                for x, y, text, font, size, colour in run.words:
                    if not font and size == 2:
                        page.insert_link({"kind": pymupdf.LINK_URI, "from": text + (0, y + dy, 0, y + dy), "uri": colour})
                        continue
                    if not font and size == 1:
                        page.draw_rect(text + (0, y + dy, 0, y + dy), color=None, fill=colour)
                        continue
                    if not font:
                        page.draw_oval(text + (0, y + dy, 0, y + dy), color=None, fill=colour)
                        continue
                    writers.setdefault(colour, pymupdf.TextWriter(page.rect)).append((x, y + dy), text + " ", font=font, fontsize=size)
                for colour, w in writers.items():
                    w.write_text(page, color=pymupdf.sRGB_to_pdf(colour))
                continue
            if i or kind == "after":
                art, everything = [old.rect], True
            elif kind == "block":
                art, everything = _outside(old, area), True
            else:
                art, everything = [x[1] for x in spans] + hidden, False
            art = art + [r + (-0.3, -0.3, 0.3, 0.3) for r in marks.cut]
            part = _copy(doc, n, [b for b in bands if b not in run], art, everything)
            try:
                page.show_pdf_page(old.rect + (0, dy, 0, dy), part, 0)
            except ValueError:  # nothing left on this copy
                pass
    for link in old.get_links():
        if link.get("kind") != pymupdf.LINK_URI:
            continue
        middle = (link["from"].tl + link["from"].br) / 2
        if link["from"] in marks.cut_links or any(x.contains(middle) for x in hidden):
            continue
        dy = next((dy for _, area, dy in spans if area.contains(middle)), 0)
        link["from"] = link["from"] + (0, dy, 0, dy)
        page.insert_link(link)


@_alone
def pictures(data: bytes) -> list[str]:
    doc = pymupdf.open(stream=data, filetype="pdf")
    return ["data:image/png;base64," + base64.b64encode(p.get_pixmap(dpi=110).tobytes("png")).decode() for p in list(doc)[:4]]


@_alone
def read_text(data: bytes) -> str:
    """All the text, with a date on the right put back after the title on its row."""
    doc = pymupdf.open(stream=data, filetype="pdf")
    if doc.needs_pass:
        raise ValueError("The PDF has a password")
    rows = []
    for page in doc:
        lines, dates = _read(page), {}
        base = lambda l: l.chars[0][2][1]
        for i, l in enumerate(lines):
            if len(l.text) < 40 and re.search(r"\b(19|20)\d\d\b", l.text):
                beside = [k for k, x in enumerate(lines) if k != i and k not in dates and abs(base(x) - base(l)) < 3 and x.box.x1 < l.box.x0 + 1]
                if beside:
                    dates[i] = max(beside, key=lambda k: lines[k].box.x1)
        for i, l in enumerate(lines):
            if i not in dates:
                rows.append("  ".join([l.text.strip(), *(lines[d].text.strip() for d, k in dates.items() if k == i)]))
    return "\n".join(rows)
