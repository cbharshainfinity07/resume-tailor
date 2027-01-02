"""The cover letter, and whether hiring software can read the finished file."""
import json

import pymupdf
import pytest
from fastapi.testclient import TestClient

from server import app
from tailor import demo
from tailor.ai import Tailor
from tailor.checks import letter_problems
from tailor.files import read_docx, write_docx
from tailor.providers import AIError
from tailor.readable import check_file
from tests.test_providers import body, service

web = TestClient(app)
R, J, RESEARCH = demo.RESUME, demo.JOB, demo.RESEARCH


def doubts(text, research=RESEARCH):
    job = J.model_copy(update={"responsibilities": ["Look after 500 engines"]})
    return [p for d in letter_problems(text, R, job, research) for p in d["problems"]]


@pytest.mark.parametrize("text", [
    demo.LETTER,
    "Your posting asks for Docker and time series work.",  # about the job, not the person
    "I haven't used Docker yet, but I want to learn it.",
    "I would like to help build EngineWatch.",
    "I would like to work on your 500 engines.",
    "I would love to look after 500 engines with Docker.",
    "Work on the 500 engines in the posting is a challenge I look forward to.",
    "Because those tasks are core to the role, I'm keen to talk about them.",
])
def test_an_honest_letter_passes(text):
    assert doubts(text) == []


@pytest.mark.parametrize("text,word", [
    ("I built services with Docker and Kubernetes.", "Docker"),
    ("I cleaned sales data from 40 stores.", "40"),
    ("I led the data team at Example Retail Co.", "led"),
    ("My models reached 99% accuracy.", "99"),
    ("I looked after 500 engines.", "500"),
    ("I would like to help, using my experience with Docker.", "Docker"),
    ("I would like to bring Kubernetes and Docker to the team.", "Docker"),
    ("I would like to work with Kubernetes.", "Kubernetes"),
    ("Your platform serves 5,000 airlines.", "5000"),
    ("I have used AWS for years. I haven't used Docker yet.", "AWS"),
    ("Dear [Hiring Manager], I know Python.", "blank"),
    ("I scheduled every shipment and negotiated with suppliers.", "negotiated"),
    ("The hybrid office suits my commute.", "commute"),
    ("I would like to help, because the role fits my experience with improving conversion rates.", "conversion"),
])
def test_invented_claims_in_a_letter_are_caught(text, word):
    assert any(word in p for p in doubts(text)), doubts(text)


def test_the_letter_is_written_without_contact_details_and_saved_as_word():
    ai, sent = service(json.dumps({"paragraphs": ["I know Python.", "  ", "I would like to talk."]}))
    assert Tailor(ai).write_letter(R, J, RESEARCH) == "I know Python.\n\nI would like to talk."
    asked = json.dumps(body(sent[0]))
    assert R.email not in asked and R.phone not in asked and "EngineWatch" in asked
    ai, _ = service(json.dumps({"paragraphs": []}))
    with pytest.raises(AIError):
        Tailor(ai).write_letter(R, J, None)
    pair = {"resume": R.model_dump(), "job": J.model_dump(), "text": "Dear Hiring Team,\n\nHello."}
    r = web.post("/api/download/letter", json=pair)
    text = read_docx(r.content)
    assert "Dear Hiring Team," in text and R.email in text and "Cover_letter" in r.headers["content-disposition"]
    assert web.post("/api/review/letter", json={**pair, "text": "I know Kubernetes."}).json()["doubts"][0]["problems"]
    assert web.post("/api/letter", json=pair).status_code == 400  # needs a key


def test_doubted_lines_get_one_truthful_second_try():
    first = {"paragraphs": ["I know Python. I managed a Kubernetes cluster.", "I negotiated with suppliers. I would welcome a talk."]}
    mend = {"lines": [{"id": "0", "text": "I cleaned sales data with Pandas."}, {"id": "1", "text": ""}, {"id": "9", "text": "x"}]}
    ai, sent = service(json.dumps(first), json.dumps(mend))
    assert Tailor(ai).write_letter(R, J, None) == "I know Python. I cleaned sales data with Pandas.\n\nI would welcome a talk."
    assert "Kubernetes" in json.dumps(body(sent[1])) and R.email not in json.dumps(body(sent[1]))
    # A second try that is no better, or no answer at all, leaves the line in place for the person to see.
    for reply in (json.dumps({"lines": [{"id": "0", "text": "I led a Docker team."}]}), (400, {"error": {"message": "no"}})):
        ai, _ = service(json.dumps(first), reply)
        assert "I managed a Kubernetes cluster." in Tailor(ai).write_letter(R, J, None)


def test_a_second_try_that_only_repeats_the_letter_is_left_out():
    first = {"paragraphs": ["I cleaned sales data from 12 stores with Python and Pandas. I managed a Kubernetes cluster."]}
    ai, _ = service(json.dumps(first), json.dumps({"lines": [{"id": "0", "text": "I used Python and Pandas on sales data from 12 stores."}]}))
    assert Tailor(ai).write_letter(R, J, None) == "I cleaned sales data from 12 stores with Python and Pandas."


def test_a_doubted_resume_line_gets_a_second_try_too():
    mend = {"lines": [{"id": "E1.1", "text": "Used Python and Pandas to clean sales data from 12 stores"}, {"id": "P1.1", "text": "Led a team"}]}
    ai, sent = service(demo.PLAN.model_dump_json(), json.dumps(mend))
    plan = Tailor(ai).tailor(R, J, RESEARCH)
    assert {e.bullet_id: e.new_text for e in plan.edits} == {"P2.1": demo.PLAN.edits[0].new_text, "E1.1": mend["lines"][0]["text"]}
    # An edit that still drops a tool goes, so the original line stays.
    mend["lines"][0]["text"] = "Used Python to clean sales data"
    ai, _ = service(demo.PLAN.model_dump_json(), json.dumps(mend))
    assert [e.bullet_id for e in Tailor(ai).tailor(R, J, RESEARCH).edits] == ["P2.1"]
    good = demo.PLAN.model_copy(update={"edits": demo.PLAN.edits[:1]})
    ai, sent = service(good.model_dump_json())
    assert Tailor(ai).tailor(R, J, RESEARCH).edits == good.edits and len(sent) == 1  # nothing doubted, so nothing more is asked


def pdf(blocks, font="helv"):
    doc = pymupdf.open()
    page = doc.new_page()
    for x, y, text in blocks:
        page.insert_text((x, y), text, fontname=font, fontsize=9)
    return doc.tobytes()


def whole():
    rows = [R.name, f"{R.email} {R.phone}", "Skills", ", ".join(R.skills), "Experience"]
    rows += [b for e in R.experience for b in e.bullets] + ["Projects"] + [b for p in R.projects for b in p.bullets] + ["Education", R.education[0].degree]
    return [(40, 40 + 16 * i, t) for i, t in enumerate(rows)]


def test_a_simple_file_can_be_read():
    for name, data in (("cv.pdf", pdf(whole())), ("cv.docx", write_docx(R))):
        found = check_file(name, data, R)
        assert found and all(f["ok"] for f in found), found


def test_problems_hiring_software_would_have_are_named():
    bad = lambda data: " ".join(f["text"] for f in check_file("cv.pdf", data, R) if not f["ok"])
    assert "empty page" in bad(pdf([(40, 40, "Hi")]))
    assert "email" in bad(pdf([b for b in whole() if R.email not in b[2]]))
    assert "TensorFlow" in bad(pdf([(x, y, t.replace("TensorFlow", "")) for x, y, t in whole()]))
    # Two columns whose halves were stored row by row, so every line is cut by its neighbour.
    mixed = []
    for i, (x, y, t) in enumerate(whole()):
        half = len(t) // 2
        mixed += [(40, y, t[:half]), (330, y, "Side note"), (40, y + 8, t[half:])]
    assert "broken or mixed" in bad(pdf(mixed))


def test_new_pages_and_files_are_served():
    assert "og:image" in web.get("/privacy").text and "Disallow: /api/" in web.get("/robots.txt").text
    assert web.get("/share.png").headers["content-type"] == "image/png"
    assert web.get("/../server.py").text.lower().startswith("<!doctype html>")


def test_a_line_kept_in_its_old_words_is_not_called_broken():
    from tailor.files import write_docx
    new = R.model_copy(deep=True)
    for e in [*new.experience, *new.projects]:
        e.bullets = [b + " and a longer ending that did not fit" for b in e.bullets]
    data = write_docx(R)
    said = lambda *a: next(f["ok"] for f in check_file("cv.docx", data, *a) if "lines" in f["text"])
    assert said(new, R) and not said(new)


def test_form_letter_phrases_are_put_in_plainer_words():
    first = {"paragraphs": ["My experience aligns with your need for Python.", "I would like to talk."]}
    ai, sent = service(json.dumps(first), json.dumps({"lines": [{"id": "0", "text": "I use Python."}]}))
    assert Tailor(ai).write_letter(R, J, None) == "I use Python.\n\nI would like to talk."
    assert "form letter" in json.dumps(body(sent[1]))


def test_clumsy_rewrites_and_added_effects_are_caught():
    from tailor.checks import losses, problems
    old = "Plan weekly lessons for 28 children"
    assert losses(old, "Lesson planning weekly lessons for 28 children", R) and losses(old, "Planning weekly lessons for 28 children", R)
    assert not losses(old, "Plan lessons each week for 28 children", R) and not losses("Bring stock to 28 shops", "Take stock to 28 shops", R)
    line = "Raised on-time dispatch from 91% to 97%"
    assert problems(line + ", improving performance", line + " performance", R, J, line) and not problems(line, line, R, J, line)


def test_a_number_written_as_a_word_is_the_same_number():
    from tailor.checks import letter_problems
    r = R.model_copy(deep=True)
    r.experience[0].bullets = ["Cared for 8 patients in 5 wards"]
    assert not letter_problems("I cared for eight patients in five wards.", r, J)
    assert letter_problems("I cared for nine patients in five wards.", r, J)


def test_a_bare_title_is_not_a_first_sentence():
    from tailor.checks import stiff
    assert stiff("Staff Nurse, Medical Ward. I care for 8 patients.")[0]["sentence"] == "Staff Nurse, Medical Ward."
    assert stiff("I use Python. These duties match the needs in the posting.")
    assert not stiff("You need a nurse who knows Cerner. I use it every day.") and not stiff("Your Staff Nurse role asks for Cerner. I use it.")


def test_a_wish_in_words_used_before_is_not_a_repeat():
    from tailor.checks import repeats
    said = "I cleaned sales data from 12 stores with Python and Pandas."
    assert repeats("I used Python and Pandas on sales data from 12 stores.", said)
    assert not repeats("I would like to keep working with Python and Pandas on sales data.", said)


def test_a_claim_hidden_behind_a_hope_is_caught():
    from tailor.checks import letter_problems
    assert letter_problems("I would like to help, because I ran an intensive care unit.", R, J)
    assert not letter_problems("I would like to help, and I hope we can talk.", R, J)
    assert not letter_problems(f"I am writing about the {J.title} position.", R, J)
