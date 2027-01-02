"""Looks up skills in skills.txt: other names, what shows what, and tools of the same kind."""
import re
from functools import lru_cache
from pathlib import Path

LONGEST = 6  # words in a skill's name
# Names that are also everyday words count only with a capital letter, or alone in a list: "python, excel, sql".
ALSO_WORDS = {"go", "rust", "swift", "excel", "express", "spark", "sketch", "room", "combine", "unity", "maya", "creo", "looker", "render", "chef",
              "puppet", "sage", "jest", "helm", "dart", "ruby", "rails", "flask", "spring", "hive", "triton", "neptune", "comet", "linear", "word", "buffer",
              "intercom", "prophet", "remix", "node", "rest", "arc", "r", "c", "meta", "gin", "metabase", "inventor", "keras", "bash", "llama", "whisper",
              "railway", "epic", "brevo", "indeed", "chroma", "sas", "gemini", "gan"}

# Skills when they stand alone, and everyday words inside a sentence: "experience writing Python services" isn't about writing.
EVERYDAY = {"writing", "training", "shipping", "receiving", "reading", "selling", "cleaning", "supervision", "leadership", "administration", "inventory", "sales", "teaching",
            "driving", "logistics", "hiring", "interviewing", "coaching", "presentation", "presenting", "instruction", "differentiation", "scheduling", "literacy", "grading",
            "marking", "closing", "mentoring", "audit", "dispatch", "surgery", "cooking", "send", "sen", "ar", "ap", "compliance", "prospecting", "negotiation", "induction", "renewal",
            "mediation", "pharmacy", "security", "english", "send", "administrative support", "numeracy", "delivery", "casualty department", "reservation", "pastry", "nursing"}


def _word(w: str) -> str:
    """Singular, so "AI agents" and "AI agent" are the same."""
    w = w.rstrip(".")
    if w in ("apis", "ads"):
        return w[:-1]
    if len(w) < 4 or w.endswith(("ss", "us", "is", ".js", "ics")) or w in {"aws", "kubernetes", "redis", "pandas", "sales", "postgres", "canvas"}:
        return w
    return w[:-3] + "y" if w.endswith("ies") and len(w) > 4 else w[:-1] if w.endswith("s") else w


def words(text: str) -> list[tuple[str, str, int, int]]:
    """(plain form, as written, start, end) of every word. "CI/CD" and "real-time" are two words each."""
    return [(_word(m[0].lower()), m[0], m.start(), m.end()) for m in re.finditer(r"\.?[^\W_][\w+#&₹%]*(?:\.(?=\w)[\w+#]+)*", text)]


def key(name: str) -> str:
    return " ".join(w for w, *_ in words(name))


def _regex(pattern: str):
    """"meet-..parent" finds "Meeting with the parents": these words in this order on one line, at most four others between. "-" allows any ending."""
    ends = lambda w: re.escape(w[:-1]) + r"[\w'-]*" if w[-1] == "-" else re.escape(w) + r"(?:e?s)?"
    parts = ["(" + r"[^\S\n]+".join(map(ends, p.split())) + ")" for p in pattern.split("..")]
    return re.compile(r"\b" + r"(?:[^\S\n]+[\w&%$£₹'’.,-]*[\w%]){0,4}?[^\S\n]+".join(parts) + r"(?![\w-])", re.I)


def _load():
    same, shows, kinds, plain, patterns = {}, {}, [], set(), {}
    lines = [x for x in (Path(__file__).parent / "skills.txt").read_text("utf-8").splitlines() if x.strip() and x[0] != "#"]
    names = lambda s: [k for x in s.split(",") if (k := key(x))]
    for line in lines:
        if line[0] == "=":
            group = names(line[1:])
            first = next((same[n] for n in group if n in same), group[0])  # a later line can add names to an earlier one
            for n in group:
                same[n] = first
    main = lambda n: same.get(n, n)
    for line in lines:
        if line[0] == "~":
            kinds.append({main(n) for n in names(line[1:])})
        elif line[0] == ".":
            plain |= {main(n) for n in names(line[1:])}
        elif line[0] != "=":
            general, _, specific = line.partition("<")
            for s in filter(str.strip, specific.split(",")):
                if ".." in s or "- " in s or s.endswith("-"):
                    s = s.strip()
                    patterns[s] = _regex(s)
                    needs = frozenset([s])
                    for g in names(general):
                        shows.setdefault(needs, set()).add(main(g))
                    continue
                needs = frozenset(main(key(x)) for x in s.split(" + "))
                for g in names(general):
                    if main(g) not in needs:
                        shows.setdefault(needs, set()).add(main(g))
    known = plain | set(same) | {n for needs in shows for n in needs if n not in patterns} | {n for g in shows.values() for n in g} | {n for k in kinds for n in k}
    return same, shows, kinds, known, patterns


SAME, SHOWS, KINDS, KNOWN, PATTERNS = _load()
GENERAL = {g for gs in SHOWS.values() for g in gs}
LANGUAGES = {n for needs, gs in SHOWS.items() if "programming language" in gs for n in needs}
# Products and languages. A resume without the name, or one like it, doesn't show them.
BY_NAME = {n for k in KINDS for n in k} | LANGUAGES | {"sql", "html", "css"} | {n for needs in SHOWS for n in needs if n not in GENERAL and n not in PATTERNS}
# "Python" or "Kafka" says exactly what is asked. "Security" or "programming" in a sentence doesn't.
DEFINITE = {n for k in KINDS for n in k} | LANGUAGES | {"sql", "html", "css"} | (KNOWN - GENERAL)
# Skills with a place in the web of facts, rather than only a name.
TOOLS = {n for k in KINDS for n in k} | {n for needs in SHOWS for n in needs if n in {g for gs in SHOWS.values() for g in gs}}


def skill_of(name: str) -> str:
    """The main name of a known skill, or "" when it isn't in the file."""
    k = key(name)
    return SAME.get(k, k) if k in KNOWN else ""


def alone(line: str, word) -> bool:
    return re.search(r"(^|[,;:|(•/])\s*$", line[:word[2]]) is not None and re.match(r"\s*($|[,;|)/])", line[word[3]:]) is not None


@lru_cache(512)
def named(text: str) -> tuple[tuple[str, str, int, int], ...]:
    """Known skills the text names: (skill, as written, start, end). The longest name wins."""
    out = []
    for line in re.finditer(r"[^\n]+", text):
        ws, i = words(line[0]), 0
        while i < len(ws):
            for n in range(min(LONGEST, len(ws) - i), 0, -1):
                k = " ".join(w[0] for w in ws[i:i + n])
                gap = line[0][ws[i][2]:ws[i + n - 1][3]]
                if k in KNOWN and not (k in EVERYDAY and not alone(line[0], (0, 0, ws[i][2], ws[i + n - 1][3]))) and not re.search(r"[,;:|()•]|\.\s", gap) and not (n == 1 and k in ALSO_WORDS and ws[i][1][0].islower() and not alone(line[0], ws[i])):
                    out.append((SAME.get(k, k), gap, line.start() + ws[i][2], line.start() + ws[i + n - 1][3]))
                    break
            i += n if n > 1 else 1
    return tuple(out)


def in_other_words(text: str) -> list[tuple[set[str], list[tuple[int, int]]]]:
    """Work the text describes without naming it: what it shows, and where its words are."""
    return [(SHOWS[frozenset([name])], [m.span(i) for i in range(1, m.re.groups + 1)]) for name, p in PATTERNS.items() for m in p.finditer(text)]


@lru_cache(512)
def shown(text: str) -> dict[str, str]:
    """Every skill the text shows, and the words on it that show it."""
    have = {}
    for skill, written, *_ in named(text):
        have.setdefault(skill, written)
        for part, w, *_ in named(written.replace(" ", "\n")) if " " in written else ():  # "Python scripting" names Python too
            have.setdefault(part, w)
    for name, pattern in PATTERNS.items():
        if m := pattern.search(text):
            have.setdefault(name, " ".join(m[0].split()))
    todo = True
    while todo:
        todo = False
        for needs, general in SHOWS.items():
            if needs <= have.keys():
                for g in general - have.keys():
                    have[g], todo = have[next(iter(sorted(needs)))], True
    return have


def close_to(text: str, skill: str) -> str:
    """A tool of the same kind that the text shows, if it shows one."""
    have, name = shown(text), skill_of(skill)
    return next((have[o] for kind in KINDS if name in kind for o in sorted(kind & have.keys()) if o != name), "")
