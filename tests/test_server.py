import io

import pytest
from fastapi.testclient import TestClient

from server import app
from tailor import demo
from tailor.ai import Tailor
from tailor.files import read_docx

web = TestClient(app)
BASE = {"resume": demo.RESUME.model_dump(), "job": demo.JOB.model_dump()}
KEY = {"X-Provider": "openai", "X-Api-Key": "test-key", "X-Model": "some-model"}


def test_sample_goes_all_the_way_to_a_word_file():
    s = web.get("/api/sample").json()
    pair = {"resume": s["resume"], "job": s["job"]}
    assert 0 < web.post("/api/match", json=pair).json()["score"] < 100
    review = web.post("/api/review", json={**pair, "plan": s["plan"]}).json()
    assert [bool(e["problems"]) for e in review["edits"]] == [False, True] and review["summary"] == []
    r = web.post("/api/download/resume", json={**pair, "plan": s["plan"], "accepted": ["P2.1"], "use_summary": True})
    text = read_docx(r.content)
    assert "TensorFlow neural network" in text and "15 stores" not in text and ".docx" in r.headers["content-disposition"]
    r = web.post("/api/download/brief", json={**pair, "research": s["research"]})
    assert "EngineWatch" in read_docx(r.content)


def test_uploads_reach_the_ai(monkeypatch):
    seen = {}
    monkeypatch.setattr(Tailor, "read_resume", lambda self, n, d: seen.update(r=(n, d)) or (demo.RESUME, ["Lost line"]))
    monkeypatch.setattr(Tailor, "read_job", lambda self, t, p: seen.update(t=t, p=p) or demo.JOB)
    got = web.post("/api/resume", headers=KEY, files={"file": ("cv.pdf", b"pdf")}).json()
    assert got["resume"]["name"] == demo.RESUME.name and got["missed"] == ["Lost line"]
    files = [("photos", ("a.png", b"1")), ("photos", ("b.png", b"2"))]
    assert web.post("/api/job", headers=KEY, data={"text": "hi"}, files=files).status_code == 200
    assert seen == {"r": ("cv.pdf", b"pdf"), "t": "hi", "p": [b"1", b"2"]}


@pytest.mark.parametrize("path,kw,words", [
    ("/api/models", {}, "provider"),
    ("/api/models", {"headers": {"X-Provider": "openai"}}, "API key"),
    ("/api/resume", {"headers": KEY, "files": {"file": ("cv.txt", b"x")}}, "PDF"),
    ("/api/job", {"headers": KEY, "data": {"text": " "}}, "photo"),
])
def test_problems_are_explained(path, kw, words):
    r = web.post(path, **kw)
    assert r.status_code == 400 and words in r.json()["error"]


def test_other_websites_cannot_use_the_server():
    assert web.post("/api/match", json=BASE, headers={"Origin": "https://evil.example"}).status_code == 403
    assert web.get("/api/sample", headers={"Host": "evil.example"}).status_code == 400
    assert web.post("/api/match", json=BASE, headers={"Origin": "http://testserver"}).status_code == 200


def test_home_page_claim_check():
    bad = web.post("/api/try-check", json={"text": "Led cleaning of data from 15 stores with Docker"}).json()["problems"]
    assert len(bad) == 3
    assert web.post("/api/try-check", json={"text": "Cleaned sales data from 12 stores in Python"}).json()["problems"] == []


def test_download_in_the_persons_own_layout():
    import base64
    import json
    from urllib.parse import unquote

    from tests.test_layout import READ, final, pdf_file, word_file
    plan = {"summary": "Student who builds voice and AI apps.", "skills_order": final().skills, "project_order": ["Vaani", "Bolt"], "edits": []}
    base = {"resume": READ.model_dump(), "read": READ.model_dump(), "job": BASE["job"], "plan": plan, "accepted": [], "use_summary": True, "projects": ["Vaani"]}
    for name, data in (("cv.pdf", pdf_file()), ("cv.docx", word_file())):
        body = {**base, "file": base64.b64encode(data).decode(), "file_name": name}
        r = web.post("/api/download/resume", json=body)
        assert r.status_code == 200 and name[2:] in r.headers["content-disposition"] and json.loads(unquote(r.headers["x-notes"])) == []
        shown = web.post("/api/preview", json=body).json()
        assert len(shown["pages"]) == (name == "cv.pdf") and shown["notes"] == []
    assert "Bolt" not in read_docx(r.content) and "Vaani" in read_docx(r.content)
    assert "can't" not in web.post("/api/preview", json={**body, "file": "%%"}).json()["error"]
    broken = web.post("/api/preview", json={**body, "file": base64.b64encode(b"junk").decode()})
    assert broken.status_code == 400 and "plain Word" in broken.json()["error"]


def test_projects_are_read_in_small_batches():
    assert "one and six" in web.post("/api/projects/read", headers=KEY, json={"links": []}).json()["error"]


def test_a_used_up_key_is_told_apart_so_the_page_can_try_the_backup(monkeypatch):
    from tailor.providers import AIError, Busy
    for error, status in ((Busy("limit"), 429), (AIError("wrong key"), 400)):
        def fail(*_, e=error):
            raise e
        monkeypatch.setattr("server.Provider.models", fail)
        r = web.post("/api/models", json={}, headers={"X-Provider": "openrouter", "X-Api-Key": "k"})
        assert r.status_code == status and r.json()["error"] == str(error)
