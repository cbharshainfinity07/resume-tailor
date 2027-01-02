"""Checks that stop the tailored resume from claiming things the original does not."""
import re
from collections import Counter
from difflib import get_close_matches
from pathlib import Path

from .knowledge import named, shown, skill_of, words, in_other_words
from .matching import choices, evidence, has_skill, resume_text
from .schemas import Job, Research, Resume, TailorPlan

INFLATED = ("led", "managed", "headed", "spearheaded", "directed", "architected", "founded", "owned",
            "supervised", "pioneered", "expert", "proficient", "seasoned", "extensive", "production", "enterprise", "award-winning")
# Results nobody measured. "Shows latency" easily becomes "low latency".
QUALITY = ("low latency", "minimal latency", "high accuracy", "highly accurate", "high performance", "real time", "scalable", "robust",
           "seamless", "fast", "faster", "efficient", "reliable", "secure", "optimized", "improved", "reduced", "increased")
# Words that carry no claim of their own.
PLAIN = set("""a an the and or but nor so of in on at to for from by with without as into onto over under between across within per than then
that which who whose this these those it its their there here is are was were be been being am do did done has have had having can could will would may
when where while after before during until if not no also both each every all any some such via using used use i my me we our you your he she they them
one two three based include included including feature featured featuring project built build make made making create created creating develop developed developing implement
implemented implementing write wrote written work working worked up out off down about around plus how what why etc along together same other another set setup let lets letting allow allows allowing enable enables enabling employing employed utilizing utilized leveraging leveraged taking perform performs performed performing provide provides provided providing""".split())
# A summary may also say these about the person.
ABOUT = {"experience", "experienced", "hand", "skill", "skills", "skilled", "seeking", "looking", "interested", "interest", "focus", "focused", "background", "student", "role", "opportunity"}
# Someone who helped, or built a first version, shouldn't be turned into the one who did it all.
PART_OF_IT = ("help", "assist", "support", "contribut", "participat", "worked on", "part of", "prototype", "volunteer", "shadow", "learning")
HELPED = PART_OF_IT[:7]


# A result is a fact, but why it happened is a second claim.
RESULT = re.compile(r"\b(rais|gr[eo]w|increas|improv|reduc|cut|boost|lift|doubl|tripl|sav|lower|drop|speed|sped|short|gain|reach)\w*\b.*\d", re.I)
CAUSE = re.compile(r"\b(through|thanks to|via|resulting|leading to|driving|driven by|because of|by(?! (?:about |over |around |nearly |almost )?[\d₹$€£]))\b", re.I)

EFFECT = re.compile(r",?\s(?:thereby |thus |while )?(?:improving|increasing|ensuring|boosting|reducing|enhancing|strengthening|streamlining|maximi[sz]ing|minimi[sz]ing|optimi[sz]ing|enabling)\b", re.I)


def _root(word: str) -> str:
    """So "built", "building" and "builds" are one word."""
    w = {"built": "build", "made": "make", "wrote": "write", "written": "write", "ran": "run", "taught": "teach", "kept": "keep", "found": "find", "took": "take",
         "taken": "take", "shown": "show", "sent": "send", "sold": "sell", "held": "hold", "led": "lead", "grew": "grow", "grown": "grow", "won": "win",
         "began": "begin", "chose": "choose", "gave": "give", "got": "get", "went": "go", "met": "meet", "saw": "see", "spoke": "speak", "spoken": "speak", "drew": "draw",
         "drove": "drive", "volunteered": "volunteer", "volunteering": "volunteer", "brought": "bring", "bought": "buy", "caught": "catch", "sorted": "sort", "running": "run", "planning": "plan",
         "tuning": "tune", "cutting": "cut", "getting": "get", "putting": "put", "setting": "set", "splitting": "split"}.get(word, word)
    if w.endswith(("ied", "ies")) and len(w) > 4:
        w = w[:-3] + "y"
    for _ in range(2):  # "regional" gives "region", and then the same root as "region"
        w = _cut(w)
    return w[:-1] if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "sl" else w  # "planned" gives "plan"


def _cut(w: str) -> str:
    for end in ("ations", "ation", "ings", "ing", "ions", "ion", "ments", "ment", "ers", "er", "ors", "or", "ed", "ly", "al", "es", "s", "e", "y"):
        if w.endswith(end) and len(w) - len(end) >= 3:
            return w[:-len(end)]
    return w


SWAPS = [{_root(w) for w in line.split()} for line in (Path(__file__).parent / "synonyms.txt").read_text("utf-8").splitlines() if line and line[0] != "#"]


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


# "One" is left out, because it's often not a number: "one of the pages".
NUMBER_WORDS = {w: str(n) for n, w in enumerate("two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), 2)} \
    | {w: str(n) for n, w in zip(range(20, 100, 10), "twenty thirty forty fifty sixty seventy eighty ninety".split())}
SHARES = {"half": "50%", "third": "33%", "quarter": "25%", "fifth": "20%", "tenth": "10%", "doubled": "2x", "tripled": "3x"}


def _numbers(text: str) -> set[str]:
    found = {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", text)}
    said = re.findall(r"[a-z]+", text.lower())
    return found | {NUMBER_WORDS[w] for w in said if w in NUMBER_WORDS}


def _new_numbers(new: str, old: str) -> set[str]:
    """Numbers the old text doesn't have, or has fewer of: "3 shops in three days" says more than "3 shops in five days"."""
    count = lambda text: Counter(n for part in re.findall(r"[^\s]+", text) for n in _numbers(part))
    return set(count(new) - count(old)) | (_numbers(new) - _numbers(old))


def _shares(text: str) -> set[str]:
    """Sizes of a change written as words, such as "by half"."""
    return {m[1].lower() for m in re.finditer(r"\b(?:by|in|a|one)\s+(half|third|quarter|fifth|tenth)\b", text, re.I)} | {w for w in ("doubled", "tripled") if re.search(rf"\b{w}\b", text, re.I)}


def _nearly(text: str, skill: str) -> bool:
    """"AI voice agents" says "AI agents" too: the same words in order, with one more between."""
    words = [re.escape(w.rstrip("s")) + "s?" for w in skill.split()]
    return len(words) > 1 and re.search(r"\b" + r"(?:\s+[\w-]+)?\s+".join(words) + r"\b", text, re.I) is not None


def _unbacked(new: str, context: str, plain: set[str]) -> tuple[list[str], list[str]]:
    """Skills and words in the rewrite that nothing in the original backs up."""
    there, have = {_root(w) for w, *_ in words(context.replace("'", " "))}, shown(context)
    allowed = there | {r for group in SWAPS if group & there for r in group}
    fine = lambda w: w in plain or _root(w) in allowed or w.isdigit() or w in NUMBER_WORDS or len(w) < 2 and w not in "rc"
    skills, covered = [], []
    for skill, written, start, end in named(new):
        parts = [w for w, *_ in words(written)]
        if skill in have or _nearly(context, written):
            covered.append((start, end))
        elif not all(map(fine, parts)) and not any(a <= start and end <= b for a, b in covered):
            skills.append(written)
            covered.append((start, end))
    for general, spans in in_other_words(new):  # "Administer medication" says what "Give medication" shows
        if general & have.keys():
            covered += spans
    others = []
    for w, written, start, end in words(new):
        if not fine(w) and not re.fullmatch(r"[\d.,]+[%kKmM+x]*", written) and not any(a <= start < b for a, b in covered):
            whole = next(m[0] for m in re.finditer(r"[\w+#&₹%.'-]+", new) if m.start() <= start < m.end())
            others.append(whole.strip(".'-") if "-" in whole else written)
    return list(dict.fromkeys(skills)), list(dict.fromkeys(others))


def problems(new: str, context: str, resume: Resume, job: Job, line: str = "") -> list[str]:
    """Reasons to distrust rewritten text. An empty list means nothing was found.

    The context is everything the entry says. The line is the one being rewritten, when there is one."""
    whole = resume_text(resume)
    found = [f"Adds the number {n}, which isn't in the original entry" for n in sorted(_new_numbers(new, context))]
    found += [f'Says "{w}", which the original doesn\'t' for w in sorted(_shares(new) - _shares(context))
              if not {SHARES[w].rstrip("%x")} & _numbers(context)]
    skills, others = _unbacked(new, context, PLAIN if line else PLAIN | ABOUT)
    # "Exposure to prompt engineering or LLM-based applications" asks for two skills, and either could be slipped in.
    asked = list(dict.fromkeys([*(c for s in [*job.must_have, *job.nice_to_have] for c in (s, *choices(s))), *(s for s in resume.skills if " " in s)]))
    for skill in asked:
        if not skill_of(skill) and has_skill(new, skill) and not has_skill(context, skill) and not _nearly(context, skill):
            skills.append(skill)
    for skill in dict.fromkeys(next((a for a in asked if skill_of(a) and skill_of(a) == skill_of(s)), s) for s in skills):
        found.append(f"Mentions {skill}, which isn't in {'this entry' if has_skill(whole, skill) or evidence(whole, skill) else 'your resume'}")
    said = lambda word: any(re.search(rf"\b{re.escape(word)}\b", f, re.I) for f in found)
    plain = re.sub(r"\bself-(directed|led|managed)\b", "", new, flags=re.I)  # means "on my own", not leading others
    for word in INFLATED:
        if has_skill(plain, word) and not has_skill(context, word):
            found.append(f'Uses "{word}", which the original doesn\'t say')
    for word in QUALITY:
        # "Cut" and "reduced" are the same fact, when the original has one of them.
        same = any(_root(word) in group and group & {_root(w) for w, *_ in words(line or context)} for group in SWAPS)
        if has_skill(new, word) and not has_skill(context, word) and not said(word) and not same:
            found.append(f'Says "{word}", which the original doesn\'t')
    if re.search(r"\b(I|[Mm]y)\b(?!/)", new) and not re.search(r"\b(I|[Mm]y)\b(?!/)", context):
        found.append('Says "I" or "my", which resumes leave out')
    for word in others:
        if not said(word) and not re.fullmatch(r"self-(directed|led|managed)", word, re.I):
            capital = word[0].isupper() and not new.startswith(word)
            found.append(f"Mentions {word}, which isn't in {'this entry' if has_skill(whole, word) else 'your resume'}" if capital
                         else f'Says "{word}", which the original doesn\'t')
    if RESULT.search(line) and CAUSE.search(new) and not CAUSE.search(line):
        found.append("Says what caused the result, which the original line doesn't")
    elif line and (m := EFFECT.search(new)) and not EFFECT.search(line):
        found.append(f"Adds an effect (“{m[0].strip(' ,')}…”), which the original line doesn't")
    for part in PART_OF_IT:
        if part in line.lower() and not any(x in new.lower() for x in (HELPED if part in HELPED else (part, "prototyp"))):
            found.append(f'Leaves out "{re.search(re.escape(part) + r"[a-z]*", line.lower())[0]}", which makes your part sound bigger')
            break
    return list(dict.fromkeys(found))


# "I haven't used Docker yet" is honest, so the skill in it isn't a claim.
NOT_YET = re.compile(r"\b(?:haven[’']t|have not|not yet|never|don[’']t|do not|want(?:ing)? to learn|(?:keen|eager|happy|ready|excited|like|love|hope) to (?:learn|build|grow)|"
                     r"learning|new to|yet to)\b", re.I)


# Words any letter needs, which claim nothing about the person.
LETTER = set("""role position job post posting opening company team work application apply applying letter dear hiring manager regards sincerely thank thanks
match matches align aligns extend extends fit fits suit suits relate related relevant similar close same first second last also most more well very much many few new next kind part thing way lot
would like want hope happy glad welcome interested interests interest look looking forward chance talk discuss speak call meet hear learn more tell
because since so that if whether then now today recently currently always often each time year month week day day-to-day mattered matter matters mean means meant
problem problems solve solving larger bigger smaller version tried try trying spot spotting help helping useful need needs ask asks asked calls mention mentions
went came hold holds yet there here where these this what how why who one two three both between about during before after again still already bring brings give gives
experience background example detail share show shows see seen know find found think does did scale current intern internship
student graduate degree course job project result idea question answer reason example real own every everything something someone people person""".split())
WISH = re.compile(r"\b(?:would|could|[’']d|want|hope|like to|happy to|glad to|welcome|look(?:ing)? forward|interest(?:s|ed)?|keen|(?:writing|apply|applying) (?:for|to|about))\b", re.I)


THEM = re.compile(r"\b(?:you|your|yours|their|role|position|posting|advert|vacancy|opening)\b", re.I)
# After a hope, "because I ran a ward" is a claim again.
MY_PAST = re.compile(r"\b(?:(?:because|since|as|and|but|where|which|so)\s+I\s+(?!would|could|will|can|want|hope|may|might|like|look|am\b)\w+|bring(?:ing)?|my\s+(?:\w+\s+)?(?:experience|work|background|skills?|training|time)|I\s+(?:have|had|already)|I[’']ve)\b(?!\s+not|n[’']t).*", re.I | re.S)


def letter_problems(text: str, resume: Resume, job: Job, research: Research | None = None) -> list[dict]:
    """Sentences of a cover letter that claim something about the person the resume doesn't say.

    A letter may talk about the job and the company, so only sentences about the person are held to the resume."""
    mine = resume_text(resume)
    around = " ".join([mine, resume.name, job.model_dump_json(), research.model_dump_json() if research else ""])
    have, known = shown(mine), shown(around)
    name = next(iter(re.findall(r"[^\W\d_]{3,}", job.company.lower())), "")
    them = [name, job.title, *(w.name for w in (research.company_work if research else []))]
    out = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        # What isn't about the company or the job is about the person: "That saved a lot of money."
        about_me = re.search(r"\b(?:I|I[’'](?:ve|m|d)|me|my|mine|myself)\b", sentence, re.I) is not None or not (
            THEM.search(sentence) or any(n and n.lower() in sentence.lower() for n in them))
        # A hope isn't a claim, so it may use the job's words. What someone did has to be on the resume.
        claim = sentence
        if about_me and (WISH.search(sentence) or NOT_YET.search(sentence)):
            claim = m[0] if (m := MY_PAST.search(sentence)) else ""  # "I'd like to help, because my experience with..."
        there, skills = (mine, have) if about_me and claim else (around, known)
        theirs = not about_me or not claim or re.search(r"\b(?:you|your|their|posting|advert)\b", sentence, re.I) or bool(name) and name in sentence.lower()
        found = [f"Says {n}, which isn’t in your resume" + (" or the job details" if theirs else "")
                 for n in sorted(_numbers(sentence) - _numbers(around if theirs else mine))]
        if not (about_me and NOT_YET.search(sentence)):
            for skill, written, *_ in named(sentence):
                if skill not in skills and not has_skill(there, written) and not _nearly(there, written) and not evidence(there, written):
                    found.append(f"Mentions {written}, which isn’t in your resume" + ("" if about_me else " or the job details"))
        if about_me:
            found += [f"Says “{w}”, which your resume doesn’t" for w in (*INFLATED, *QUALITY) if has_skill(sentence, w) and not has_skill(mine, w)]
            backing = " ".join([mine, resume.name, job.title, job.company, *(w.name for w in (research.company_work if research else []))])
            said = " ".join(found).lower()
            new = [w for w in _unbacked(re.sub(r"\b\w+n[’']t\b|[’'](?:ve|m|d|ll|re|s)\b", " not ", claim), f"{backing} {' '.join(LETTER)}", PLAIN | ABOUT)[1] if w.lower() not in said]
            if new:
                found.append(f"Your resume doesn’t mention {', '.join(f'“{w}”' for w in new[:4])}. Keep this only if it’s true")
        if found:
            out.append({"sentence": sentence.strip(), "problems": list(dict.fromkeys(found))})
    if gaps := re.findall(r"\[[^\]\n]{2,40}\]", text):
        out.append({"sentence": gaps[0], "problems": ["Fill in or remove this blank"]})
    return out


def _addresses(text: str) -> set[str]:
    """Web addresses, which a rewritten line has to keep."""
    return {x.rstrip(".,;)").lower() for x in re.findall(r"(?:[\w-]+\.)+[a-z]{2,}/\S+|(?:[\w-]+\.)+(?:com|app|dev|io|in|org|net|cc|ai|me)\b", text)}


ING = re.compile(r"[A-Za-z]*[aeiouy][a-z]*ing\b")


def _clumsy(old: str, new: str) -> list[str]:
    """A keyword pushed to the front breaks the sentence: "Lesson planning weekly lessons and adapting them"."""
    first = lambda text: next((written for _, written, start, _ in named(text) if start == 0 and " " in written), "")
    if (skill := first(new)) and not first(old):
        return [f"Starts with the keyword “{skill}” where the original starts with what was done"]
    if bool(ING.match(new)) != bool(ING.match(old)):
        return ["Starts in another form than the original, so it doesn’t fit the lines around it"]
    return []


def losses(old: str, new: str, resume: Resume) -> list[str]:
    """A rewrite that drops a result or a tool, or reads badly, makes the resume weaker."""
    return _clumsy(old, new) + [f"Leaves out {x}, which has to stay" for x in (*sorted(_numbers(old) - _numbers(new)), *(s for s in resume.skills if has_skill(old, s) and not has_skill(new, s)))]


# What every form letter says.
STOCK = re.compile(r"\b(?:align(?:s|ed|ing)?\b|directly address|(?:these|my) skills to\b|contribut\w*|leverag\w*|passionate|thrilled|excited|perfect fit|track record|i believe|"
                   r"demonstrat\w*|dynamic|cutting-edge|expertise|(?:would|will) allow me to|supports? that aim|opportunity to|"
                   r"th(?:is|at|ese|ose) (?:\w+ )?(?:experience|duties|work|role|skills?|background) (?:\w+ )?(?:match|involve|support|reinforce|show|meet|reflect|gave|give|highlight|fit|relate)\w*|"
                   r"requirements? listed)", re.I)


def stiff(letter: str) -> list[dict]:
    """Sentences that sound like a form letter. They aren't false, so only the AI is asked to put them in plainer words."""
    lines = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", letter) if s.strip()]
    out = [{"sentence": s, "problems": [f"“{m[0]}” sounds like a form letter. Say it the way people talk, or leave it out"]} for s in lines if (m := STOCK.search(s))]
    # "Staff Nurse, Medical Ward." is a heading, not a first sentence.
    if lines and len(lines) > 1 and len(lines[0].split()) < 10 and not re.search(r"\b(?:I|my|me|you|your|is|are|was|has|have|asks?|needs?|wants?)\b|[’']", lines[0], re.I) and lines[0].istitle() | (sum(w[0].isupper() for w in lines[0].split()) * 2 >= len(lines[0].split())):
        out.insert(0, {"sentence": lines[0], "problems": ["Isn’t a full sentence. Turn it into one that says which job the letter is for, such as: I would like to be your next teacher"]})
    return out


def repeats(line: str, rest: str) -> bool:
    """The line says again what the rest of the letter already says."""
    if WISH.search(line):  # what someone would like to do next is new, even in words used before
        return False
    said, new = {_root(w) for w, *_ in words(rest)}, {_root(w) for w, *_ in words(line)} - PLAIN - LETTER
    return len(new) > 3 and len(new - said) <= 0.2 * len(new)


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
