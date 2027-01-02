"""Match score between a resume and a job. Runs locally, no AI call."""
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .knowledge import ALSO_WORDS, BY_NAME, DEFINITE, TOOLS, close_to, key, named, shown, skill_of, words
from .schemas import Answer, Job, Resume

# Nearly every posting asks for these and a resume can't show them by listing a word, so they don't affect the score.
NOT_SCORED = {"problem-solving", "problem solving", "debugging", "communication", "teamwork", "analytical thinking",
              "analytical skills", "communication skills", "problem-solving skills", "software development workflows", "curiosity", "attention to detail"}
# Names that are also ordinary letters or words: match these with exact case.
CASE_SENSITIVE = {"R", "C", "Go"}
STOP = {"and", "or", "of", "the", "in", "with", "for", "to", "a", "an", "using", "skills", "experience", "knowledge"}

MUST_WEIGHT, NICE_WEIGHT, TEXT_WEIGHT = 0.70, 0.15, 0.15


def resume_text(resume: Resume) -> str:
    """All career content, without contact details."""
    parts = [resume.summary, ", ".join(resume.skills)]
    for e in resume.experience:
        parts += [e.role, e.company, e.dates, *e.bullets]
    for p in resume.projects:
        parts += [p.name, ", ".join(p.tech), p.dates, *p.bullets]
    for ed in resume.education:
        parts += [ed.degree, ed.school, ed.dates, ed.details]
    return "\n".join(x for x in [*parts, *resume.extras] if x)


def _contains(text: str, term: str, flags=re.IGNORECASE) -> bool:
    term = re.sub(r"(\\[ -])+", lambda _: r"[\s-]+", re.escape(term))  # "tool calling" and "tool-calling" are the same
    return re.search(rf"(?<![\w+#]){term}(?![\w+#&])", text, flags) is not None


def _forms(term: str) -> set[str]:
    """Singular and plural, so "AI agent" finds "AI agents"."""
    if term.endswith(("ss", "us", "is", ".js")) or len(term) < 4:
        return {term}
    return {term, term[:-1]} if term.endswith("s") else {term, term + "s"}


def evidence(text: str, skill: str) -> str:
    """The specific skill on the resume that shows this general one, if there is one."""
    return shown(text).get(skill_of(skill), "")


def has_skill(text: str, skill: str) -> bool:
    """The text names this skill, by this name or another one."""
    skill = skill.strip()
    if not skill:
        return False
    if skill in CASE_SENSITIVE:
        return _contains(text, skill, 0)
    name = skill_of(skill)
    if name and any(name == s for s, *_ in named(text)):
        return True
    return key(skill) not in ALSO_WORDS and any(_contains(text, n) for n in _forms(skill))


def split_list(skill: str) -> list[str]:
    """"REST APIs, SQL and Git" is three skills. "React, Node.js or FastAPI" is one, with a choice."""
    if skill_of(skill):
        return [skill]
    # "Databases (MySQL) and CI tools (Jenkins)" asks for two things, as long as each side names a skill.
    sides = re.split(r"\s+and\s+(?![^(]*\))", skill)
    if len(sides) == 2 and ("(" in skill or len(skill.split()) > 5) and not re.search(r"\bor\b|,", re.sub(r"\([^)]*\)", "", skill)) \
            and all(any(s in TOOLS for s, *_ in named(x)) for x in sides):
        return sides
    if re.search(r"\bor\b|[()]", skill):
        return [skill]
    parts = re.split(r",\s*(?:and\s+)?", skill)
    if any(len(p.split()) > 3 for p in parts) and sum(bool(skill_of(p)) for p in parts) < len(parts) / 2:
        return [skill]  # "Ability to write clean, tested code" is a sentence, not a list
    if "," in skill:
        return [x for part in skill.split(",") for x in split_list(re.sub(r"^\s*and\s+", "", part).strip()) if x] if not \
            re.search(r",[^,]*\sand\s[^,]*$", skill) else split_list(re.sub(r"\s+and\s+(?=[^,]*$)", ", ", skill))
    both = re.split(r"\s+and\s+", skill)
    return both if len(both) == 2 and all(map(skill_of, both)) else [skill]


# About where someone worked or what they were called, which a skill can't show.
PLACE = re.compile(r"\b(company|companies|industry|industries|startup|start-up|provider|vendor|role|certifications?|certified|publications?|conferences?|sector)s?$|"
                   r"\b(certifications?|publications?|conferences?|industry(?! experience)|startup)\b", re.I)
# Words before the skill itself: "Strong hands-on experience with Python" asks for Python.
LEVEL = re.compile(r"^((an?|some|any|prior|similar|other|modern|basic|good|strong|solid|deep|working|practical|hands-on|demonstrated|proven|"
                   r"(?:previous\s+)?experience\s+(?:with|in|of|using|building|working\s+with)|(?:exposure|introduction)\s+to|"
                   r"(?:familiarity|comfort|familiar|comfortable)\s+with|(?:proficiency|expertise|background|proficient|skilled|experienced)\s+in|"
                   r"(?:knowledge|understanding|grasp|command)\s+of)\s+)+", re.I)
FILLER = re.compile(r"\s+(tools and apis|concepts?|fundamentals|basics|knowledge|principles|awareness)$", re.I)


def choices(skill: str) -> list[str]:
    """The skills that would each satisfy this one."""
    skill = re.sub(r"\band/or\b", "or", skill)
    if skill_of(skill):  # "Deep learning" isn't "learning" at a deep level
        return [skill]
    if any_of := re.fullmatch(r"[^:]*\b(?:one|any|either)\b[^:]*:\s*(.+)", skill, re.I):  # "at least one language: Python, Go, or Rust"
        return choices(re.sub(r",\s*(?:and|or)?\s*|\s+and\s+", " or ", any_of[1]))
    inside = re.findall(r"\((?:e\.g\.,?|such as|like)?\s*([^)]*)\)", skill)
    main = re.sub(r"\([^)]*\)", " ", skill)
    if examples := re.fullmatch(r"(.+?),?\s+(?:such as|like|including|e\.g\.,?)\s+(.+)", main.strip(), re.I):
        main, listed = examples.groups()  # "LLM frameworks such as LangChain" asks for any LLM framework
        inside += [re.sub(r"\s+and\s+", ", ", listed)] if re.search(r"such as|like|e\.g", skill, re.I) else []
    parts = re.split(r"\s*,\s*(?:or\s+)?|\s+or\s+", main) if re.search(r"\bor\b", main) else [main]
    parts += [x for group in inside for x in re.split(r"\s*,\s*|\s+or\s+", group)]
    out = []
    for p in parts:
        halves = [p] if any("/" in written for _, written, *_ in named(p)) else re.split(r"\s*/\s*", p.strip())
        if len(halves) > 1 and (" / " in p or all(len(h) > 2 for h in halves)) and not skill_of(p):  # not CI/CD, AI/ML or UI/UX
            tail = halves[-1].split(" ", 1)
            # "workflow/process automation" shares its last word, while "Excel/Google Sheets" doesn't.
            if len(tail) == 2 and halves[-1].islower():
                halves = [f"{h} {tail[1]}" for h in halves[:-1]] + [halves[-1]]
            out += halves
        else:
            out.append(p)
    plain = lambda p: p if skill_of(p) else FILLER.sub("", LEVEL.sub("", p)).strip()
    return [x for p in out if (x := plain(p.strip()))] or [skill]


def _related(text: str, skill: str) -> bool:
    """Every main word of a multi-word skill appears in one line, though not as one phrase."""
    words = [w for w in re.findall(r"[A-Za-z][\w+#]*", skill) if w.lower() not in STOP]
    return len(words) > 1 and any(all(any(_contains(line, f) for f in _forms(w)) for w in words) for line in text.splitlines())


VERDICTS = ("no", "part", "yes")


def judge(text: str, option: str) -> tuple[str, str]:
    """Whether the text shows this skill (yes, part or no), and the words on it that show it."""
    if has_skill(text, option):
        return "yes", option
    if skill_of(option):
        if by := evidence(text, option):
            return "yes", by
        by = close_to(text, option)
        return ("part" if by else "no"), by
    # A longer requirement: look at each skill it names.
    asked, have = list(dict.fromkeys(s for s, *_ in named(option))), shown(text)
    if PLACE.search(option.strip(" .")):
        return "no", ""
    if not asked:
        return ("part", "") if _related(text, option) else ("no", "")
    by = next((have[s] for s in asked if s in have), "")
    if by:
        return "yes" if all(s in have for s in asked) else "part", by
    by = next((c for s in asked if (c := close_to(text, s))), "")
    return "part" if by else "no", by


# Words in a requirement that don't narrow down what is asked.
COMMON = STOP | set("""ability strong strongly solid deep good great proven demonstrated hand hands-on experienced understanding familiarity familiar proficiency
proficient expertise skill skilled exposure background fluency comfort comfortable working work build building built create develop developing design designing
write writing maintain use tool technology concept principle best practice like similar such including include e.g plus preferred helpful bonus have you your
has previous direct both various other modern large scale end-to-end end large-scale high quality clean clear reliable at least one language basic advanced across
their our we is are be into from how on by as""".split())
SIGNALS = ("shown", "close", "missing", "names no skill", "shows a definite skill", "lacks a definite skill", "unknown words", "share of unknown words",
           "about a place", "shows any", "offers a choice", "shows one of the choices", "words on one line", "rules say yes", "rules say part")
MODEL = json.loads((Path(__file__).parent / "model.json").read_text("utf-8"))


def signals(text: str, asked: str, by_rules: str) -> list[float]:
    """What a requirement written as a sentence is judged by."""
    have, found = shown(text), named(asked)
    names = list(dict.fromkeys(s for s, *_ in found))
    got = [n in have for n in names]
    near = [not g and bool(close_to(text, n)) for n, g in zip(names, got)]
    there = {w for w, *_ in words(text)}
    left = [w for w, _, start, _ in words(asked) if w not in COMMON and not any(a <= start < b for *_, a, b in found)]
    lost = [w for w in left if w not in there]
    choice = re.search(r"\bor\b|e\.g|such as|like", asked) is not None
    n = max(len(names), 1)
    return [float(x) for x in (
        sum(got) / n, sum(near) / n, (len(names) - sum(got) - sum(near)) / n, not names,
        any(g and s in DEFINITE for g, s in zip(got, names)), any(not g and s in DEFINITE for g, s in zip(got, names)),
        min(len(lost), 6) / 6, len(lost) / max(len(left) + len(names), 1), PLACE.search(asked) is not None, any(got), choice, choice and any(got),
        _related(text, asked), by_rules == "yes", by_rules == "part")]


def is_sentence(asked: str) -> bool:
    return not skill_of(asked) and len(asked.split()) > 3


def trained(x: list[float]) -> str:
    """The trained model's answer: the one with the highest weighted sum of signals. See training/train.py."""
    return max(VERDICTS, key=lambda v: MODEL[v]["base"] + math.fsum(w * s for w, s in zip(MODEL[v]["weights"], x)))


def rules(text: str, asked: str) -> tuple[str, str]:
    """"LangChain or LangGraph" needs only one of them, so the best choice counts."""
    return max((judge(text, o) for o in choices(asked)), key=lambda f: VERDICTS.index(f[0]))


@dataclass
class Match:
    score: int
    matched: list[str]
    related: list[str]
    missing_must: list[str]
    missing_nice: list[str]
    text_similarity: float
    close: dict[str, str] = field(default_factory=dict)  # for each related skill, what the resume has instead
    quotes: dict[str, str] = field(default_factory=dict)  # for each requirement the AI judged, the words that prove it
    to_read: int = 0  # how many requirements an AI would judge better


def _asked(skills: list[str]) -> list[str]:
    return [x for x in dict.fromkeys(x for s in skills for x in split_list(s)) if x.strip().lower() not in NOT_SCORED]


def is_long(asked: str) -> bool:
    """Written as a sentence, so it takes real reading."""
    return is_sentence(asked) and not all(map(skill_of, choices(asked)))


def to_read(job: Job, resume: Resume) -> list[str]:
    """What an AI would judge better: long requirements, and short ones the skills file finds nothing for, which the resume may show in other words."""
    text = resume_text(resume)
    unsure = lambda s: rules(text, s)[0] != "yes" and not all(skill_of(c) in BY_NAME for c in choices(s))
    return [s for s in dict.fromkeys(_asked([*job.must_have, *job.nice_to_have])) if is_long(s) or unsure(s)]


def quoted(text: str, quote: str) -> bool:
    """The quote is really in the text. Spacing, punctuation and capitals may differ, and "..." may skip a part.
    A quoted list may skip items, when each one it names is a whole item of a list in the text."""
    plain = lambda s: re.findall(r"[^\W_][\w+#]*", s.lower())
    whole = f" {' '.join(plain(text))} "
    parts = [p for x in re.split(r"\.{3}|…", quote) if (p := plain(x))]
    items = lambda s: [p for x in re.split(r"[,;\n]", s) if (p := plain(x))]
    listed = items(quote)
    return any(w not in STOP for p in parts for w in p) and (
        all(f" {' '.join(p)} " in whole for p in parts) or len(listed) > 1 and all(p in items(text) for p in listed))


def match(resume: Resume, job: Job, read: dict[str, Answer] | None = None) -> Match:
    """read holds the AI's answers about long requirements, once their quotes were checked."""
    text, read = resume_text(resume), read or {}
    matched, related, close, quotes = [], [], {}, {}
    sentences = to_read(job, resume)

    def coverage(skills):
        got, missing = 0.0, []
        for s in skills:
            verdict, by = rules(text, s)
            # On a short skill the AI can only add what the file missed, and only with a quote.
            if s in read and s in sentences and (is_long(s) or VERDICTS.index(read[s].verdict) > VERDICTS.index(verdict)):
                # Both found proof, so "partly" doesn't outweigh the app's yes.
                agreed = verdict == "yes" and read[s].verdict == "part" and bool(read[s].quote) and trained(signals(text, s, verdict)) == "yes"
                verdict, by = "yes" if agreed else read[s].verdict, ""
                if verdict != "no" and read[s].quote:
                    quotes[s] = read[s].quote
            elif is_sentence(s):
                verdict = trained(signals(text, s, verdict))
            if verdict == "yes":
                got += 1
                matched.append(s if not by or by.lower() in s.lower() and len(choices(s)) == 1 or by == s else f"{s} ({by})")
            elif verdict == "part":
                got += 0.5
                related.append(s)
                if by:
                    close[s] = by
            else:
                missing.append(s)
        return (got / len(skills) if skills else None), missing

    musts = _asked(job.must_have)
    must, missing_must = coverage(musts)
    nice, missing_nice = coverage([s for s in _asked(job.nice_to_have) if s not in musts])

    job_text = " ".join([job.title, *job.must_have, *job.nice_to_have, *job.responsibilities])
    try:
        vectors = TfidfVectorizer(stop_words="english").fit_transform([text, job_text])
        similarity = float(cosine_similarity(vectors[0], vectors[1])[0, 0])
    except ValueError:  # nothing left after stop words
        similarity = 0.0

    # Cosine similarity between a resume and a posting rarely passes 0.5.
    parts = [(must, MUST_WEIGHT), (nice, NICE_WEIGHT), (min(similarity / 0.5, 1.0), TEXT_WEIGHT)]
    used = [(v, w) for v, w in parts if v is not None]
    score = round(100 * sum(v * w for v, w in used) / sum(w for _, w in used))
    return Match(score, matched, related, missing_must, missing_nice, similarity, close, quotes, len(sentences))
