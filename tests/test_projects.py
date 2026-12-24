import httpx
import pytest

from tailor import projects
from tailor.providers import AIError
from tailor.schemas import Project

REPO = {"html_url": "https://github.com/asha/parley", "name": "parley", "description": "Chat agent", "language": "TypeScript",
        "topics": ["react"], "pushed_at": "2026-12-01T00:00:00Z", "created_at": "2025-02-01T00:00:00Z", "fork": False}


def github(request):
    path = request.url.path
    if path == "/users/asha/repos":
        return httpx.Response(200, json=[REPO, {**REPO, "name": "copied", "fork": True}, {**REPO, "name": "Asha"}])
    if path == "/repos/asha/parley":
        return httpx.Response(200, json=REPO)
    if path.endswith("/languages"):
        return httpx.Response(200, json={"TypeScript": 9, "CSS": 1})
    if path.endswith("/readme"):
        return httpx.Response(200, text="# Parley\n<img src=x>\nAnswers 24 [leads](http://x.test) with SQLite.\n```\nnpm i secret\n```")
    return httpx.Response(429 if "busy" in path else 404, json={})


FAKE = httpx.MockTransport(github)


@pytest.mark.parametrize("link", ["asha", "@asha", "https://github.com/asha", "github.com/asha/", "www.github.com/asha"])
def test_finds_own_projects_only(link):
    assert [x["name"] for x in projects.find(link, FAKE)] == ["parley"]


def test_one_project_or_a_website():
    assert projects.find("github.com/asha/parley/tree/main", FAKE)[0]["year"] == "2026"
    assert projects.find("asha.dev/work", FAKE)[0]["link"] == "https://asha.dev/work"


@pytest.mark.parametrize("link,words", [("", "Paste"), ("nobody", "No public"), ("busy", "hour"), ("https://github.com", "username")])
def test_problems_are_explained(link, words):
    with pytest.raises(AIError, match=words):
        projects.find(link, FAKE)


def test_reads_the_readme_without_code_or_pictures():
    text = projects.collect(["https://github.com/asha/parley"], FAKE)[0][0]
    assert "Dates: 2025 - 2026" in text and "Answers 24 leads with SQLite." in text and "secret" not in text and "<img" not in text


def test_private_addresses_are_refused():
    with pytest.raises(AIError, match="couldn't be opened"):
        projects.collect(["http://127.0.0.1:8600/"])


def test_unsupported_claims_are_dropped():
    p = Project(name="Parley", tech=["SQLite", "Kafka", "React"], dates="2019", bullets=["Built a bot for 24 leads.", "Cut costs by 70%."])
    kept = projects.keep_true([p], "Parley 2026 uses React and SQLite for 24 leads")[0]
    assert kept.tech == ["SQLite", "React"] and kept.bullets == ["Built a bot for 24 leads."] and kept.dates == ""


def test_suggests_what_to_add_with_proof():
    from tailor.schemas import Job, Resume
    readme = "# Parley\nServers with tool calling work, such as Groq. Data is kept in SQLite.\n- [ ] Add LangGraph\n```\nnpm run eval  # 16 conversations judged by facts\n```"
    def site(request):
        if request.url.host == "raw.githubusercontent.com":
            return httpx.Response(200, text=readme) if "/parley/" in request.url.path else httpx.Response(404)
        return httpx.Response(200, json=[REPO, {**REPO, "name": "bolt", "html_url": "https://github.com/asha/bolt", "topics": []}])
    job = Job(title="AI Intern", company="", location="", must_have=["tool calling", "LangGraph", "React"], nice_to_have=["databases"],
              responsibilities=[], other_requirements=[], unclear=[])
    cv = Resume(name="Asha", email="", phone="", links=[], summary="React developer", skills=["React"], experience=[], projects=[], education=[], extras=[])
    got = projects.suggest("asha", cv, job, transport=httpx.MockTransport(site))
    first = got["projects"][0]
    assert first["name"] == "parley" and not first["on_resume"] and got["learn"] == ["LangGraph"]
    shows = {s["skill"]: s for s in first["shows"]}
    assert shows["tool calling"]["new"] and shows["tool calling"]["quote"].startswith("Servers with tool calling") and "SQLite" in shows["databases"]["quote"]
    assert not shows["React"]["new"] and "LangGraph" not in shows
    asked = []
    strict = projects.suggest("asha", cv, job, lambda claims: asked.extend(claims) or {c["number"] for c in claims if c["skill"] != "tool calling"}, httpx.MockTransport(site))
    assert {c["skill"] for c in asked} == {"tool calling", "databases"} and strict["learn"] == ["tool calling", "LangGraph"]
    assert [s["skill"] for s in strict["projects"][0]["shows"]] == ["databases", "React"] and "intro" not in strict["projects"][0]
    assert projects.suggest("asha", cv, job, lambda claims: set(), httpx.MockTransport(site))["projects"] == []
    tagged = job.model_copy(update={"must_have": ["AI agent"], "nice_to_have": []})
    REPO["topics"].append("ai-agent")
    try:
        assert projects.suggest("asha", cv, tagged, lambda claims: set(), httpx.MockTransport(site))["projects"][0]["shows"][0]["new"]
    finally:
        REPO["topics"].remove("ai-agent")
    cv.projects = [Project(name="Parley", tech=[], dates="", bullets=["Built a chat agent."])]
    assert projects.suggest("asha", cv, job, transport=httpx.MockTransport(site))["projects"][-1]["on_resume"]
    assert "16 conversations judged by facts" in projects._plain(readme) and "npm" not in projects._plain(readme)


def test_job_skills_the_page_does_not_show_are_dropped():
    p = Project(name="Parley", tech=[], dates="", bullets=["Built a bot with tool calling.", "Built a LangGraph agent."])
    assert projects.keep_true([p], "Parley uses tool calling", ["tool calling", "LangGraph"])[0].bullets == ["Built a bot with tool calling."]


def test_proven_skills_are_passed_to_the_writer(monkeypatch):
    from types import SimpleNamespace

    from tailor import ai as ai_module
    from tailor.schemas import Projects
    asked = []
    made = Projects(projects=[Project(name="Parley", tech=[], dates="", bullets=["Built a chatbot with tool calling."])])
    monkeypatch.setattr(ai_module, "collect", lambda links, **more: [("Parley chatbot uses tool calling", "github.com/asha/parley")])
    writer = ai_module.Tailor(SimpleNamespace(name="groq", structured=lambda shape, system, parts, **kw: asked.append(system) or made))
    out = writer.read_projects(["x"], True, ["tool calling", "LangGraph"], ["tool calling (its line)"])
    assert "  - tool calling (its line)" in asked[0] and out[0].bullets == ["Built a chatbot with tool calling.", "Code: github.com/asha/parley"]


def test_answers_from_the_browser_are_used_instead_of_asking_github_again():
    def nobody(request):
        raise AssertionError(f"asked {request.url}")
    asleep = httpx.MockTransport(nobody)
    repo = {"name": "parley", "html_url": "https://github.com/asha/parley", "description": "Chat", "language": "Python", "topics": ["rag"],
            "fork": False, "pushed_at": "2026-05-01T00:00:00Z", "created_at": "2025-01-01T00:00:00Z"}
    assert projects.find("asha", asleep, {"/users/asha/repos": [repo, {**repo, "fork": True}]}) == [
        {"link": repo["html_url"], "name": "parley", "about": "Chat", "tags": ["Python", "rag"], "year": "2026"}]
    given = {"/repos/asha/parley": repo, "/repos/asha/parley/languages": {"Python": 9}, "/repos/asha/parley/readme": "# Parley\nUses tool calling."}
    assert "Uses tool calling." in projects.collect([repo["html_url"]], asleep, given)[0][0]
    for wrong in ({"/users/asha/repos": None}, {"/users/asha/repos": [{"fork": False}]}, {"/users/asha/repos": "text"}):
        with pytest.raises(AIError):
            projects.find("asha", asleep, wrong)
