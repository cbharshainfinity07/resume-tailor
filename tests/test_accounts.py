import base64
import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from server import app
from tailor import account_api, demo
from tailor.accounts import AccountError, Accounts, Limiter
from tailor.database import database

POSTGRES = bool(os.environ.get("TEST_DATABASE_URL"))  # a throwaway database: its accounts are deleted
PASSWORD = "a-made-up-passphrase"
RESUME = {"resume": demo.RESUME.model_dump(), "read": demo.RESUME.model_dump(), "missed": ["A line"]}
JOB = {"id": "acme|ml", "job": demo.JOB.model_dump(), "conditions": [{"condition": "Student", "status": "met", "why": "Yes"}], "basis": 5, "read": {"A long one": "yes"}, "readBasis": 6}
WORK = {**RESUME, "letter": demo.LETTER, "links": ["https://a.example"], "research": demo.RESEARCH.model_dump(), "plan": demo.PLAN.model_dump(),
        "accepted": ["P2.1"], "useSummary": True, "show": None, "tips": None, "fit": {"for": "x", "conditions": []},
        "proof": {"for": 6, "answers": {"A long one": {"verdict": "yes", "quote": "Built it"}}}}
FILE = {"file": "f1", "file_name": "cv.pdf", "file_data": base64.b64encode(b"my pdf").decode()}


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(account_api, "store", Accounts(database(os.environ.get("TEST_DATABASE_URL", ""), tmp_path / "data")))
    monkeypatch.setattr(account_api, "guesses", Limiter(8, 900))
    monkeypatch.setattr(account_api, "visits", Limiter(40, 900))
    monkeypatch.setattr(account_api, "anywhere", Limiter(50, 900))
    yield
    if POSTGRES:
        with account_api.store._db() as db:
            db.execute("delete from users")
        account_api.store.database.pool.close()


def rows(sql):
    with account_api.store._db() as db:
        return [tuple(dict(r).values()) for r in db.execute(sql).fetchall()]


def person(email="asha@example.com"):
    web = TestClient(app)
    r = web.post("/api/account/enter/signup", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    web.id = r.json()["id"]
    web.save = lambda **kw: web.post("/api/account/work/save", json={"user": web.id, "newest": True, "resume": RESUME, **kw})
    return web


def test_sign_up_in_and_out():
    web = person(" Asha@Example.com ")
    assert web.get("/api/account").json()["user"]["email"] == "asha@example.com"
    assert web.post("/api/account/session/end").status_code == 200
    assert web.get("/api/account").json() == {"user": None} and web.get("/api/account/jobs").status_code == 401
    again = web.post("/api/account/enter/signin", json={"email": "ASHA@example.com", "password": PASSWORD})
    cookie = again.headers["set-cookie"].lower()
    assert again.status_code == 200 and "httponly" in cookie and "samesite=strict" in cookie
    assert again.headers["cache-control"] == "no-store" and web.get("/api/account").json()["user"]


@pytest.mark.parametrize("way,email,password,words", [
    ("signup", "not-an-email", PASSWORD, "email"), ("signup", "b@example.com", "short", "10 characters"),
    ("signup", "asha@example.com", PASSWORD, "already"), ("signin", "asha@example.com", "wrong-password", "don’t match"),
    ("signin", "nobody@example.com", PASSWORD, "don’t match"),
])
def test_sign_in_problems_are_explained(way, email, password, words):
    person()
    r = TestClient(app).post(f"/api/account/enter/{way}", json={"email": email, "password": password})
    assert r.status_code in (400, 403) and words in r.json()["error"] and "set-cookie" not in r.headers


def test_guessing_is_slowed_down(monkeypatch):
    monkeypatch.setattr(account_api, "guesses", Limiter(3, 900))
    person()
    web, tries = TestClient(app), []
    for guess in ["wrong-guess-1", "wrong-guess-2", "wrong-guess-3", PASSWORD]:
        tries.append(web.post("/api/account/enter/signin", json={"email": "asha@example.com", "password": guess}).status_code)
    assert tries == [403, 403, 403, 429]


def test_the_file_holds_no_password_or_usable_sign_in():
    web = person()
    raw = str(rows("select * from users") + rows("select * from sessions"))
    assert "asha" in raw and PASSWORD not in raw and web.cookies["resume_tailor"] not in raw


def test_work_comes_back_on_another_computer():
    web = person()
    assert web.save(job=JOB, work=WORK, file="f1", file_name="cv.pdf").json() == {"need_file": True}
    assert web.get("/api/account/resume").json() is None
    assert web.save(job=JOB, work=WORK, **FILE).json() == {"need_file": False}
    assert web.save(job=JOB, work=WORK, file="f1").json() == {"need_file": False}

    other = TestClient(app)
    other.post("/api/account/enter/signin", json={"email": "asha@example.com", "password": PASSWORD})
    file = {"name": "cv.pdf", "data": FILE["file_data"]}
    assert other.get("/api/account/resume").json() == {**RESUME, "file": file}
    assert other.get("/api/account/jobs").json() == [{**JOB, "stage": "tailored"}]
    assert other.post("/api/account/work/open", json={"user": web.id, "id": JOB["id"]}).json() == {**WORK, "file": file}


def test_a_finished_version_survives_later_edits():
    web = person()
    web.save(job=JOB, work=WORK, **FILE)
    web.save(job=JOB, **{**FILE, "file": "f2", "file_data": base64.b64encode(b"new").decode()})
    saved = web.post("/api/account/work/open", json={"user": web.id, "id": JOB["id"]}).json()
    assert saved["plan"] == WORK["plan"] and saved["file"]["data"] == FILE["file_data"]
    web.post("/api/account/jobs/rename", json={"user": web.id, "id": JOB["id"], "to": "acme|new"})
    assert [j["id"] for j in web.get("/api/account/jobs").json()] == ["acme|new"]
    web.post("/api/account/jobs/remove", json={"user": web.id, "id": "acme|new"})
    assert rows("select id from files") == [("f2",)]


def test_a_lost_file_or_an_older_tab_replaces_nothing():
    web = person()
    web.save(**FILE)
    web.save()
    assert web.get("/api/account/resume").json()["file"]["name"] == "cv.pdf"
    older = {**RESUME, "missed": ["Older"]}
    web.save(newest=False, resume=older)
    assert web.get("/api/account/resume").json()["missed"] == ["A line"]


def test_jobs_checked_before_signing_in_are_added_once():
    web = person()
    web.save(job=JOB, work=WORK)
    plain = {"id": JOB["id"], "job": JOB["job"]}
    assert web.post("/api/account/jobs/add", json={"user": web.id, "jobs": [plain, {**plain, "id": "b|x"}]}).status_code == 200
    assert {j["id"]: j["stage"] for j in web.get("/api/account/jobs").json()} == {"acme|ml": "tailored", "b|x": None}


def test_people_cannot_reach_each_other():
    asha, ben = person(), person("ben@example.com")
    asha.save(job=JOB, work=WORK, **FILE)
    assert ben.get("/api/account/jobs").json() == [] and ben.get("/api/account/resume").json() is None
    for user in (ben.id, asha.id):
        r = ben.post("/api/account/work/open", json={"user": user, "id": JOB["id"]})
        assert r.status_code == 409 or r.json() is None
        ben.post("/api/account/jobs/remove", json={"user": user, "id": JOB["id"]})
    assert ben.post("/api/account/work/save", json={"user": asha.id, "newest": True, "resume": RESUME}).status_code == 409
    assert ben.save(file="f1").json() == {"need_file": True}
    assert len(asha.get("/api/account/jobs").json()) == 1
    evil = {"Origin": "https://evil.example"}
    assert asha.post("/api/account/jobs/remove", json={"user": asha.id, "id": JOB["id"]}, headers=evil).status_code == 403


def test_changing_the_password_signs_out_other_browsers():
    web, other = person(), TestClient(app)
    other.post("/api/account/enter/signin", json={"email": "asha@example.com", "password": PASSWORD})
    assert web.post("/api/account/password/change", json={"password": "not-my-password", "new": "another-passphrase"}).status_code == 403
    assert web.post("/api/account/password/change", json={"password": PASSWORD, "new": "another-passphrase"}).status_code == 200
    assert web.get("/api/account").json()["user"] and other.get("/api/account").json()["user"] is None
    assert other.post("/api/account/enter/signin", json={"email": "asha@example.com", "password": PASSWORD}).status_code == 403


def test_deleting_the_account_removes_everything():
    web = person()
    web.save(job=JOB, work=WORK, **FILE)
    assert web.post("/api/account/delete/everything", json={"password": "not-my-password"}).status_code == 403
    assert web.post("/api/account/delete/everything", json={"password": PASSWORD}).status_code == 200
    assert web.get("/api/account").json() == {"user": None}
    assert [rows(f"select * from {t}") for t in ("users", "sessions", "files", "resumes", "jobs")] == [[]] * 5
    if not POSTGRES:
        assert b"asha@example.com" not in account_api.store.database.path.read_bytes()


def test_accounts_have_a_limit(monkeypatch):
    monkeypatch.setattr("tailor.accounts.MOST_JOBS", 1)
    web = person()
    assert web.save(job=JOB).status_code == 200 and web.save(job=JOB).status_code == 200
    r = web.save(job={**JOB, "id": "second"})
    assert r.status_code == 400 and "Remove some" in r.json()["error"]


def test_old_sign_ins_run_out(monkeypatch):
    web = person()
    with account_api.store._db() as db:
        db.execute("update sessions set expires = 1")
    assert web.get("/api/account").json() == {"user": None}
    with pytest.raises(AccountError):
        account_api.store.set_password("nobody@example.com", PASSWORD)


def test_space_is_limited(monkeypatch):
    monkeypatch.setattr("tailor.accounts.MOST_BYTES", 10)
    web = person()
    assert web.save(**FILE).status_code == 200
    r = web.save(**{**FILE, "file": "f2", "file_data": base64.b64encode(b"much too big").decode()})
    assert r.status_code == 400 and "space" in r.json()["error"]
    assert web.get("/api/account/resume").json()["file"]["data"] == FILE["file_data"]


def test_tabs_can_save_at_the_same_moment():
    web = person()
    with ThreadPoolExecutor(8) as pool:
        done = list(pool.map(lambda i: web.save(job={**JOB, "id": f"job|{i}"}, work=WORK, **FILE).status_code, range(16)))
    assert done == [200] * 16 and len(web.get("/api/account/jobs").json()) == 16
    twice = [TestClient(app) for _ in range(4)]
    with ThreadPoolExecutor(4) as pool:
        made = list(pool.map(lambda c: c.post("/api/account/enter/signup", json={"email": "same@example.com", "password": PASSWORD}).status_code, twice))
    assert sorted(made) == [200, 400, 400, 400]


def test_guessing_from_many_places_is_slowed_down(monkeypatch):
    monkeypatch.setattr(account_api, "anywhere", Limiter(2, 900))
    monkeypatch.setattr(account_api.settings, "PUBLIC", True)
    person()
    web, tries = TestClient(app, base_url="https://testserver"), []
    for n, guess in enumerate(["wrong-guess-1", "wrong-guess-2", PASSWORD]):
        tries.append(web.post("/api/account/enter/signin", headers={"CF-Connecting-IP": f"203.0.113.{n}"},
                              json={"email": "asha@example.com", "password": guess}).status_code)
    assert tries == [403, 403, 429]
