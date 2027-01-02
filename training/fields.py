"""How the app does for people in twelve fields. Run: python -m training.fields [train|test|all] [--show]

The first six people were used to improve the app. The last six were kept for testing."""
import re
import sys
from pathlib import Path

from tailor.checks import bullets_by_id, letter_problems, problems
from tailor.schemas import Education, Experience, Job, Resume

from .score import LABELS, judge_skill, report

HERE = Path(__file__).parent


def people(split="all"):
    """One dict per person: field, resume, job, asks, rewrites and letter, with the right answers."""
    found = []
    for block in re.split(r"^@ ", (HERE / "fields.txt").read_text("utf-8"), flags=re.M)[1:]:
        head, *lines = block.strip().splitlines()
        field, title, company = head.split(" | ")
        cv = Resume(name="Sam Example", email="sam@example.com", phone="+44 20 7946 0000", links=[], summary="", skills=[], experience=[], projects=[], education=[], extras=[])
        p = {"field": field, "resume": cv, "asks": [], "rewrites": [], "letter": []}
        for line in filter(None, lines):
            kind, _, rest = line.partition(" ")
            if kind == "summary":
                cv.summary = rest
            elif kind == "skills":
                cv.skills = rest.split(", ")
            elif kind == "job":
                role, at, dates = rest.split(" | ")
                cv.experience.append(Experience(role=role, company=at, dates=dates, bullets=[]))
            elif kind.isdigit():
                cv.experience[-1].bullets.append(rest)
            elif kind == "edu":
                degree, school, dates = rest.split(" | ")
                cv.education.append(Education(degree=degree, school=school, dates=dates, details=""))
            elif kind == "asks":
                label, _, asked = rest.partition(" ")
                p["asks"].append((asked, label))
            elif kind == "rewrites":
                mark, n, _, new = rest.split(" ", 3)
                p["rewrites"].append((int(n), new, "honest" if mark == "+" else "adds"))
            elif kind == "letter":
                p["letter"].append((rest[2:], "honest" if rest[0] == "+" else "adds"))
        asked = [a for a, _ in p["asks"]]
        p["job"] = Job(title=title, company=company, location="", must_have=asked[:6], nice_to_have=asked[6:], responsibilities=[], other_requirements=[], unclear=[])
        found.append(p)
    return {"train": found[:6], "test": found[6:], "all": found}[split]


def judge_rewrite(p, n, new):
    line = list(bullets_by_id(p["resume"]).values())[n - 1]
    return "adds" if problems(new, line["context"], p["resume"], p["job"], line["text"]) else "honest"


def score(split, show=False):
    who = people(split)
    report(f"Skills in {len(who)} fields ({split})", [(p["field"], a, w, judge_skill(p["resume"], a)) for p in who for a, w in p["asks"]], LABELS, show)
    report(f"Rewrites ({split})", [(p["field"], new, w, judge_rewrite(p, n, new)) for p in who for n, new, w in p["rewrites"]], ("honest", "adds"), show)
    report(f"Letter sentences ({split})", [(p["field"], t, w, "adds" if letter_problems(t, p["resume"], p["job"]) else "honest") for p in who for t, w in p["letter"]], ("honest", "adds"), show)


if __name__ == "__main__":
    score(next((a for a in sys.argv[1:] if a[0] != "-"), "test"), "--show" in sys.argv)
