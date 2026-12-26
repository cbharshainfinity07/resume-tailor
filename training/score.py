"""How often the judging is right, on labelled examples. Run: python -m training.score [train|test|all] [--show]"""
import re
import sys
from collections import Counter
from pathlib import Path

from tailor.checks import problems
from tailor.matching import match
from tailor.schemas import Job, Resume

HERE = Path(__file__).parent
LABELS = ("yes", "part", "no")


def skills(split: str):
    """(person, resume, requirement, label)"""
    for block in re.split(r"^== ", (HERE / "skills.txt").read_text("utf-8"), flags=re.M)[1:]:
        head, *lines = block.strip().splitlines()
        person, group = head.split()
        if split not in (group, "all"):
            continue
        listed = next(x for x in lines if x.startswith("Skills: "))[8:]
        other = [x for x in lines if not re.match(r"(Skills|yes|part|no): ", x)]
        cv = Resume(name="", email="", phone="", links=[], summary="", skills=re.split(r",\s*(?![^(]*\))", listed),
                    experience=[], projects=[], education=[], extras=other)
        for line in lines:
            label, _, asked = line.partition(": ")
            for a in asked.split(" | ") if label in LABELS else []:
                yield person, cv, a.strip(), label


def claims(split: str):
    """(original, rewrite, label) where the label is "honest" or "adds"."""
    for block in re.split(r"^== ", (HERE / "claims.txt").read_text("utf-8"), flags=re.M)[1:]:
        group, *lines = block.strip().splitlines()
        if split not in (group, "all"):
            continue
        for line in lines:
            mark, text = line[:1], line[2:].strip()
            if mark == "<":
                old = text
            elif mark in "=+" and text:
                yield old, text, "honest" if mark == "=" else "adds"


def job(must=()):
    return Job(title="", company="", location="", must_have=list(must), nice_to_have=[], responsibilities=[], other_requirements=[], unclear=[])


def judge_skill(cv, asked) -> str:
    m = match(cv, job([asked]))
    n = len(m.matched) + len(m.related) + len(m.missing_must)
    points = (len(m.matched) + len(m.related) / 2) / n if n else 1
    return "yes" if points == 1 else "no" if points == 0 else "part"


def judge_claim(old, new) -> str:
    cv = Resume(name="", email="", phone="", links=[], summary="", skills=[], experience=[], projects=[], education=[], extras=[old])
    return "adds" if problems(new, old, cv, job(), old) else "honest"


def report(title, rows, labels, show):
    counts = Counter((want, got) for *_, want, got in rows)
    right = sum(n for (w, g), n in counts.items() if w == g)
    print(f"\n{title}: {right}/{len(rows)} right = {right / len(rows):.1%}")
    print("  should be".ljust(14) + "".join(f"said {g}".rjust(13) for g in labels) + "found".rjust(9) + "trusted".rjust(9))
    f1 = []
    for w in labels:
        row, col = [counts[w, g] for g in labels], sum(counts[x, w] for x in labels)
        recall, precision = counts[w, w] / max(sum(row), 1), counts[w, w] / max(col, 1)
        f1.append(2 * recall * precision / max(recall + precision, 1e-9))
        print(f"  {w:<12}" + "".join(f"{n:13}" for n in row) + f"{recall:9.0%}{precision:9.0%}")
    print(f"  balanced score (macro F1): {sum(f1) / len(f1):.3f}")
    if show:
        for *what, want, got in rows:
            if want != got:
                print(f"    should be {want}, said {got}: " + " | ".join(what))
    return right / len(rows)


if __name__ == "__main__":
    split = next((a for a in sys.argv[1:] if a[0] != "-"), "test")
    show = "--show" in sys.argv
    report(f"Skills ({split})", [(p, a, w, judge_skill(cv, a)) for p, cv, a, w in skills(split)], LABELS, show)
    report(f"Rewrites ({split})", [(o, n, w, judge_claim(o, n)) for o, n, w in claims(split)], ("honest", "adds"), show)
