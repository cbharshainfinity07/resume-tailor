"""Checks that stop the tailored resume from claiming things the original does not."""
import re
from difflib import get_close_matches

from .matching import ALIASES, SHOWN_BY, choices, evidence, has_skill, resume_text
from .schemas import Job, Research, Resume, TailorPlan

INFLATED = ("led", "managed", "headed", "spearheaded", "directed", "architected", "founded", "owned",
            "supervised", "pioneered", "expert", "proficient", "seasoned", "extensive", "production", "enterprise", "award-winning")
# Things people say they built or worked with. Models add these to sound relevant.
SCOPE = ("pipeline", "dashboard", "microservice", "infrastructure", "architecture", "dataset", "business", "client",
         "customer", "stakeholder", "revenue")
# Results nobody measured. "Shows latency" easily becomes "low latency".
QUALITY = ("low latency", "minimal latency", "high accuracy", "highly accurate", "high performance", "real time", "scalable", "robust",
           "seamless", "fast", "faster", "efficient", "reliable", "secure", "optimized", "improved", "reduced", "increased")
# Words in job skills that say nothing on their own.
GENERAL = {"system", "applic", "develo", "manage", "engine", "integr", "framew", "powere", "softwa", "progra", "design", "buildi"}


def bullets_by_id(resume: Resume) -> dict[str, dict]:
    """Give every bullet a fixed ID, so an edit always points at an original line."""
    out = {}
    for prefix, items, label in (("E", resume.experience, lambda e: f"{e.role}, {e.company}"),
                                 ("P", resume.projects, lambda p: p.name)):
        for i, item in enumerate(items, 1):
            context = " ".join([label(item), item.dates, *getattr(item, "tech", []), *item.bullets])
            for j, text in enumerate(item.bullets, 1):
                out[f"{prefix}{i}.{j}"] = {"text": text, "where": label(item), "context": context}
    return out


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", text)}


def _nearly(text: str, skill: str) -> bool:
    """"AI voice agents" says "AI agents" too: the same words in order, with one more between."""
    words = [re.escape(w.rstrip("s")) + "s?" for w in skill.split()]
    return len(words) > 1 and re.search(r"\b" + r"(?:\s+[\w-]+)?\s+".join(words) + r"\b", text, re.I) is not None


def _without_shown(new: str, context: str) -> str:
    """Take out longer terms the entry supports, so "vector database" isn't also judged as "database"."""
    for term in SHOWN_BY:
        if " " in term and evidence(context, term):
            new = re.sub(rf"\b{re.escape(term)}s?\b", "", new, flags=re.I)
    return new


def _without_other_names(new: str, context: str) -> str:
    """Take out full names the entry has in another form, so "Retrieval-Augmented Generation" is fine where it says RAG."""
    for group in ALIASES:
        for name in sorted(group, key=len, reverse=True):
            if re.search(r"[ -]", name) and has_skill(context, name):
                new = re.sub(rf"\b{re.escape(name)}\b", "it", new, flags=re.I)
    return new


def problems(new: str, context: str, resume: Resume, job: Job) -> list[str]:
    """Reasons to distrust rewritten text. An empty list means nothing was found."""
    whole = resume_text(resume)
    found = []
    for n in sorted(_numbers(new) - _numbers(context)):
        found.append(f"Adds the number {n}, which isn't in the original entry")
    flagged = set()
    rest = _without_shown(new, context)
    # "Exposure to prompt engineering or LLM-based applications" asks for two skills, and either could be slipped in.
    asked = [c for s in [*job.must_have, *job.nice_to_have] for c in (s, *choices(s))]
    for skill in dict.fromkeys([*asked, *(s for s in resume.skills if " " in s)]):
        if skill.lower() in flagged:
            continue
        if has_skill(rest, skill) and not (has_skill(context, skill) or evidence(context, skill) or _nearly(context, skill)):
            flagged.add(skill.lower())
            where = "this entry" if has_skill(whole, skill) else "your resume"
            found.append(f"Mentions {skill}, which isn't in {where}")
    plain = re.sub(r"\bself-(directed|led|managed)\b", "", new, flags=re.I)  # means "on my own", not leading others
    for word in INFLATED:
        if has_skill(plain, word) and not has_skill(context, word):
            found.append(f'Uses "{word}", which the original doesn\'t say')
    for word in QUALITY:
        if has_skill(rest, word) and not has_skill(context, word):
            found.append(f'Says "{word}", which the original doesn\'t')
    for word in SCOPE:
        said_as = re.search(rf"\b{word}(s|es)?\b", rest, re.I)
        if said_as and not re.search(rf"\b{word}", context, re.I) and not any(word in f for f in flagged):
            found.append(f'Says "{said_as[0].lower()}", which the original doesn\'t')
    if re.search(r"\b(I|[Mm]y)\b(?!/)", new) and not re.search(r"\b(I|[Mm]y)\b(?!/)", context):
        found.append('Says "I" or "my", which resumes leave out')
    # Single words borrowed from the job's skills, such as "orchestrating" from "workflow orchestration".
    stems = lambda text: {w[:6]: w for w in re.findall(r"[a-z]{6,}", text.lower())}
    wanted = stems(" ".join([*job.must_have, *job.nice_to_have]))
    said = f"{context} {' '.join(flagged)} {' '.join(g for g in SHOWN_BY if evidence(context, g))}"
    for stem, word in stems(rest).items():
        if stem in wanted and stem not in GENERAL and stem not in stems(said):
            found.append(f'Adds "{word}" from the job post, which the original doesn\'t say')
    # Names of tools and companies that this entry doesn't have.
    for m in re.finditer(r"(?<=[\w,;] )[A-Z][\w+#./-]*\w", _without_other_names(new, context)):
        name = m.group()
        if not has_skill(context, name) and not evidence(context, name) and not any(name.lower() in f for f in flagged):
            found.append(f"Mentions {name}, which isn't in {'this entry' if has_skill(whole, name) else 'your resume'}")
    return list(dict.fromkeys(found))


def _addresses(text: str) -> set[str]:
    """Web addresses, which a rewritten line has to keep."""
    return {x.rstrip(".,;)").lower() for x in re.findall(r"(?:[\w-]+\.)+[a-z]{2,}/\S+|(?:[\w-]+\.)+(?:com|app|dev|io|in|org|net|cc|ai|me)\b", text)}


def clean_plan(plan: TailorPlan, resume: Resume) -> TailorPlan:
    """Drop anything that doesn't map back to the original resume."""
    whole, bullets = resume_text(resume), bullets_by_id(resume)
    skills = [s for s in dict.fromkeys(plan.skills_order) if has_skill(whole, s)]
    lower = {s.lower() for s in skills}
    skills += [s for s in resume.skills if s.lower() not in lower]
    names = [p.name for p in resume.projects]
    order = [n for n in dict.fromkeys(plan.project_order) if n in names]
    order += [n for n in names if n not in order]
    edits, seen = [], set()
    for e in plan.edits:
        if e.bullet_id in bullets and e.bullet_id not in seen and e.new_text.strip() != bullets[e.bullet_id]["text"] \
                and _addresses(bullets[e.bullet_id]["text"]) <= _addresses(e.new_text):
            seen.add(e.bullet_id)
            edits.append(e)
    return TailorPlan(summary=plan.summary, skills_order=skills, project_order=order, edits=edits)


DATE = re.compile(r"(19|20)\d\d|present|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec")


def copy_exactly(source: str, resume: Resume) -> Resume:
    """Put back words the AI misspelled while copying, such as NIIT for NIAT."""
    real = {w.lower(): w for w in re.findall(r"[^\W\d_]{3,}", source)}

    def fix(value):
        if isinstance(value, str):
            def word(m):
                w = m[0].lower()
                if w in real:
                    return m[0]
                # A big difference in length means a joined or split word, not a misspelled one.
                near = get_close_matches(w, [x for x in real if x[0] == w[0] and abs(len(x) - len(w)) < 2], 1, 0.74)
                return real[near[0]] if near else m[0]
            # Web and email addresses are left alone.
            return " ".join(t if re.search(r"[@/]|\w\.\w", t) else re.sub(r"[^\W\d_]{3,}", word, t) for t in value.split(" "))
        if isinstance(value, list):
            return [fix(x) for x in value]
        return {k: fix(v) for k, v in value.items()} if isinstance(value, dict) else value
    if not source.strip():
        return resume
    kept = resume.model_dump(include={"email", "phone", "links"})
    return Resume.model_validate(fix(resume.model_dump()) | kept)


def missed_lines(source: str, resume: Resume) -> list[str]:
    """Lines of the original file whose words mostly didn't make it into the resume that was read."""
    words = lambda s: re.findall(r"[^\W_]+", s.lower())
    copied = set(words(" ".join([resume_text(resume), resume.name, resume.email, resume.phone, *resume.links])))
    kept = _addresses(" ".join([resume_text(resume), *resume.links])) | {re.sub(r"^\w+://(www\.)?|/$", "", x.lower()) for x in [*resume.links, resume.email.split("@")[-1]]}
    out = []
    for line in dict.fromkeys(x.strip(" •-–*|\t") for x in source.splitlines()):
        found = words(line)
        lost_date = [w for w in found if DATE.fullmatch(w) and w not in copied]
        if lost_date or not _addresses(line) <= kept or len(found) >= 4 and sum(w in copied for w in found) < len(found) / 2:  # shorter lines are mostly headings
            out.append(line)
    return out


def clean_research(research: Research, resume: Resume, seen_urls: set[str], pages: dict[str, str] | None = None) -> Research:
    """Keep only links the search really returned, technologies their pages name, and the candidate's real projects."""
    texts = {u.rstrip("/"): t for u, t in (pages or {}).items()}
    names = {p.name for p in resume.projects}
    r = research.model_copy(deep=True)
    for item in [*r.company_work, *r.project_matches]:
        if item.source_url.rstrip("/") not in {u.rstrip("/") for u in seen_urls}:
            item.source_url = ""
    confirmed = {w.name.strip().lower(): w.source_url for w in r.company_work if w.source_url}
    for m in r.project_matches:  # the same product was already found on a page that was read
        m.source_url = m.source_url or confirmed.get(m.company_work.strip().lower(), "")
    for w in r.company_work:  # models tend to credit the company with the candidate's own tools
        page = texts.get(w.source_url.rstrip("/"), None if w.source_url else "")
        if page is not None:
            w.skills_used = [s for s in w.skills_used if has_skill(page, s) or evidence(page, s)]
    r.project_matches = [m for m in r.project_matches if m.project_name in names]
    return r


def apply_plan(resume: Resume, plan: TailorPlan, accepted: set[str], use_summary: bool, show: list[str] | None = None) -> Resume:
    """Build the final resume. Names, dates, employers and degrees are never touched."""
    out = resume.model_copy(deep=True)
    if use_summary:
        out.summary = plan.summary
    out.skills = plan.skills_order
    for e in plan.edits:
        if e.bullet_id in accepted:
            kind, rest = e.bullet_id[0], e.bullet_id[1:]
            i, j = (int(x) - 1 for x in rest.split("."))
            (out.experience if kind == "E" else out.projects)[i].bullets[j] = e.new_text.strip()
    out.projects.sort(key=lambda p: plan.project_order.index(p.name))
    if show is not None:
        out.projects = [p for p in out.projects if p.name in show]
    return out
