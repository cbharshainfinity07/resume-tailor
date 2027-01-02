"""AI calls and web pages, with stand-ins for the network."""
import io
import json
from types import SimpleNamespace as NS

import httpx
import pytest
from PIL import Image

from tailor import ai as ai_module
from tailor import demo, sources
from tailor.ai import Tailor, found_urls, pdf_text
from tailor.matching import match
from tailor.providers import AIError, Provider
from tailor.schemas import Answer

R, J = demo.RESUME, demo.JOB


def service(*answers, name="openai", model="some-model"):
    """A stand-in AI service that gives these answers in order."""
    sent, answers = [], list(answers)

    def handle(request):
        sent.append(request)
        a = answers.pop(0)
        if isinstance(a, tuple):
            return httpx.Response(a[0], json=a[1])
        return httpx.Response(200, json={"choices": [{"message": {"content": a}}], "usage": {"total_tokens": 10}})
    return Provider(name, "test-key", model, "http://my-ai.test/v1", httpx.MockTransport(handle)), sent


def body(request):
    return json.loads(request.content)


@pytest.mark.parametrize("wrap", ["{}", "```json\n{}\n```", "<think>maybe {{x}}</think>\n{}"])
def test_any_service_can_answer(wrap):
    ai, sent = service(wrap.replace("{}", J.model_dump_json()).replace("{{", "{").replace("}}", "}"))
    assert Tailor(ai).read_job("ML engineer", []) == J
    assert sent[0].headers["authorization"] == "Bearer test-key" and ai.tokens == 10


def test_bad_answers_are_retried_with_the_reason():
    ai, sent = service('{"title": "x"}', J.model_dump_json())
    assert Tailor(ai).read_job("ML engineer", []) == J
    assert "didn't fit the schema" in body(sent[1])["messages"][-1]["content"]
    ai, _ = service("no", "still no", "no again")
    with pytest.raises(AIError, match="stronger model"):
        Tailor(ai).read_job("ML engineer", [])


def test_services_without_json_mode_still_work():
    ai, sent = service((400, {"error": {"message": "response_format is not supported"}}), J.model_dump_json())
    assert Tailor(ai).read_job("ML engineer", []) == J
    assert "response_format" not in body(sent[1])


@pytest.mark.parametrize("code,words", [(401, "accept this key"), (429, "limit"), (500, "having trouble")])
def test_service_errors_are_explained(code, words):
    ai, _ = service((code, {"error": {"message": "bad"}}))
    with pytest.raises(AIError, match=words):
        Tailor(ai).read_job("x", [])


def test_model_list_leaves_out_non_chat_models():
    ai, _ = service((200, {"data": [{"id": "old", "created": 1}, {"id": "text-embedding-1", "created": 9},
                                    {"id": "new", "created": 5}]}))
    assert ai.models() == ["new", "old"]


def test_openrouter_key_is_really_checked():
    ai, sent = service((401, {}), name="openrouter")
    with pytest.raises(AIError, match="key"):
        ai.models()
    assert sent[0].url.path.endswith("/key")


@pytest.mark.parametrize("name,key,words", [("", "k", "provider"), ("openai", "", "API key"), ("claude", "", "API key")])
def test_missing_settings(name, key, words):
    with pytest.raises(AIError, match=words):
        Provider(name, key)


def test_photos_are_sent_as_images_and_blind_models_explained():
    buf = io.BytesIO()
    Image.new("RGB", (50, 50)).save(buf, "PNG")
    ai, sent = service(J.model_dump_json())
    Tailor(ai).read_job("Some text", [buf.getvalue()])
    assert [p["type"] for p in body(sent[0])["messages"][1]["content"]] == ["image_url", "text", "text"]
    ai, _ = service((400, {"error": {"message": "image input not supported"}}))
    with pytest.raises(AIError, match="read photos"):
        Tailor(ai).read_job("", [buf.getvalue()])
    with pytest.raises(AIError, match="couldn't be opened"):
        Tailor(ai).read_job("", [b"not a photo"])


def test_unreadable_files_are_explained():
    ai, _ = service()
    for name in ("cv.pdf", "cv.docx"):
        with pytest.raises(AIError, match="couldn't be opened"):
            Tailor(ai).read_resume(name, b"broken")


def test_research_uses_real_pages_and_keeps_contact_details_private(monkeypatch):
    page = {"url": "https://example.com/enginewatch", "title": "EngineWatch", "text": "Monitoring"}
    monkeypatch.setattr(ai_module, "gather", lambda *a: [page])
    ai, sent = service(demo.RESEARCH.model_dump_json())
    out = Tailor(ai).research(R, J, [])
    assert out.project_matches and out.company_work[0].source_url
    for private in (R.name, R.email, R.phone):
        assert private not in sent[0].content.decode()
    monkeypatch.setattr(ai_module, "gather", lambda *a: [])
    with pytest.raises(AIError, match="No public pages"):
        Tailor(ai).research(R, J, [])


def test_tailoring_leaves_out_contact_details():
    ai, sent = service(demo.PLAN.model_dump_json(), '{"lines": []}')
    assert Tailor(ai).tailor(R, J, demo.RESEARCH).edits
    assert R.email not in sent[0].content.decode() and R.name not in sent[0].content.decode()


def test_small_plans_get_shorter_pages(monkeypatch):
    pages = [{"url": f"https://example.com/{i}", "title": "T", "text": "x" * 6000} for i in range(20)]
    monkeypatch.setattr(ai_module, "gather", lambda *a: pages)
    big = (413, {"error": {"message": "Request too large for model on tokens per minute (TPM): Limit 8000"}})
    ai, sent = service(big, big, big, demo.RESEARCH.model_dump_json())
    out = Tailor(ai).research(R, J, [])
    sizes = [len(r.content) for r in sent]
    assert sizes == sorted(sizes, reverse=True) and sizes[-1] < 20_000
    assert out.company_summary
    ai, _ = service(big, big, big, big)
    with pytest.raises(AIError, match="higher limit"):
        Tailor(ai).research(R, J, [])


def test_links_that_fail_are_reported(monkeypatch):
    page = {"url": "https://example.com/enginewatch", "title": "E", "text": "Monitoring"}
    monkeypatch.setattr(ai_module, "gather", lambda *a: [page])
    ai, _ = service(demo.RESEARCH.model_dump_json())
    found = Tailor(ai).research(R, J, ["www.example.com", "gone.example"]).not_found
    assert "gone.example" in found[-1] and not any("www.example.com" in x for x in found)
    monkeypatch.setattr(ai_module, "gather", lambda *a: [])
    with pytest.raises(AIError, match="couldn't be opened or read: gone.example"):
        Tailor(ai).research(R, J, ["gone.example"])


def test_short_limits_are_waited_out(monkeypatch):
    naps = []
    monkeypatch.setattr("tailor.providers.time.sleep", naps.append)
    answers = [httpx.Response(429, headers={"retry-after": "20"}, json={}),
               httpx.Response(200, json={"choices": [{"message": {"content": J.model_dump_json()}}]}),
               httpx.Response(429, headers={"retry-after": "3000"}, json={})]
    ai = Provider("groq", "k", "m", transport=httpx.MockTransport(lambda r: answers.pop(0)))
    assert Tailor(ai).read_job("ML", []) == J and naps == [20]
    with pytest.raises(AIError, match="limit"):
        Tailor(ai).read_job("ML", [])
    assert naps == [20]


def test_busy_free_model_is_retried_and_explained(monkeypatch):
    naps = []
    monkeypatch.setattr("tailor.providers.time.sleep", naps.append)
    busy = {"error": {"message": "Provider returned error", "metadata": {"raw": "m:free is temporarily rate-limited"}}}
    ai = Provider("openrouter", "k", "m:free", transport=httpx.MockTransport(lambda r: httpx.Response(429, json=busy)))
    with pytest.raises(AIError, match="temporarily rate-limited"):
        Tailor(ai).read_job("ML", [])
    assert naps == [5, 15]
    down = {"error": {"message": "x", "metadata": {"raw": '{"error":{"message":"screening is unavailable"}}'}}}
    ai = Provider("openrouter", "k", "m", transport=httpx.MockTransport(lambda r: httpx.Response(503, json=down)))
    with pytest.raises(AIError, match="trouble.*said: screening is unavailable$"):
        Tailor(ai).read_job("ML", [])


def test_openrouter_says_which_models_read_photos():
    models = [{"id": "openai/gpt-oss-120b", "architecture": {"input_modalities": ["text"]}},
              {"id": "a/sees-instruct", "architecture": {"input_modalities": ["text", "image"]}}, {"id": "a/sees:batch"}]
    ai = Provider("openrouter", "k", transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": models})))
    assert ai.models() == ["openai/gpt-oss-120b", "a/sees-instruct"] and ai.photo_models == ["a/sees-instruct"]


def test_failed_json_mode_is_dropped():
    ai, sent = service((400, {"error": {"message": "Failed to generate JSON. Please adjust your prompt."}}), J.model_dump_json())
    assert Tailor(ai).read_job("ML", []) == J and "response_format" not in body(sent[1])


# ---- Claude's own search ----
def reply(stop="end_turn", content=(), parsed=None, container=None):
    return NS(stop_reason=stop, content=list(content), parsed_output=parsed, container=container,
              usage=NS(input_tokens=1000, output_tokens=100))


def claude(monkeypatch, replies):
    ai, sent = Provider("claude", "test-key"), []

    class Stream:
        def __init__(self, **kw):
            sent.append({**kw, "messages": list(kw["messages"])})

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return replies.pop(0)
    ai.claude = NS(beta=NS(messages=NS(stream=Stream)))
    monkeypatch.setattr(ai_module, "gather", lambda *a: [])
    return ai, sent


SEARCH = NS(type="web_search_tool_result", content=[NS(url="https://example.com/enginewatch")])
NOTES = NS(type="text", text="Notes", citations=None)


def test_claude_search_continues_after_a_pause(monkeypatch):
    ai, sent = claude(monkeypatch, [reply("pause_turn", [SEARCH], container=NS(id="c1")), reply(content=[NOTES]),
                                    reply(parsed=demo.RESEARCH)])
    out = Tailor(ai).research(R, J, [])
    assert out.company_work[0].source_url and sent[1]["container"] == "c1"
    assert sent[1]["messages"][-1]["role"] == "assistant" and R.name not in str(sent)


def test_claude_refusal_is_explained(monkeypatch):
    ai, _ = claude(monkeypatch, [reply("refusal")])
    with pytest.raises(AIError, match="refusal"):
        Tailor(ai).tailor(R, J, None)


def test_search_error_block_has_no_urls():
    assert found_urls([NS(type="web_search_tool_result", content=NS(error_code="unavailable"))]) == set()


# ---- web pages ----
@pytest.mark.parametrize("url", ["http://localhost:8600/", "http://127.0.0.1/", "http://192.168.1.1/", "http://[::1]/",
                                 "file:///c:/secret.txt", "http://169.254.169.254/latest", "nonsense"])
def test_private_addresses_are_refused(url):
    assert not sources.is_public(url)


def test_redirect_to_a_private_address_is_refused(monkeypatch):
    monkeypatch.setattr(sources, "is_public", lambda u: "public" in u)
    client = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})))
    assert sources._page(client, "https://public.test/") == []


def test_page_text_skips_scripts_and_menus():
    title, text, links = sources.page_text(
        "<title>Hi</title><nav>Menu</nav><script>bad()</script><p>We build <a href='/x'>engines</a></p>"
        "<svg><title>Icon</title></svg>")
    assert title == "Hi" and text == "We build engines" and links == [["/x", "engines"]]


def test_page_text_joins_animated_letters():
    letters = "".join(f"<span>{c}</span>" for c in "AI Tech")
    assert sources.page_text(f"<h1>{letters}</h1><h2>{letters}</h2><p>We build</p><b>ads</b>")[1] == "AI Tech AI Tech We build ads"


def test_company_site_follows_only_its_own_useful_links(monkeypatch):
    monkeypatch.setattr(sources, "is_public", lambda u: True)
    filler = "We build monitoring software for engines. " * 10
    pages = {"/": f"<p>{filler}</p><a href='/python-platform'>Platform</a><a href='/privacy'>Privacy</a>"
                  "<a href='https://other.test/python'>Other</a>", "/python-platform": f"<p>{filler}</p>"}
    client = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, html=pages[r.url.path])))
    found = sources._site(client, "https://www.company.test/", ["Python"])
    assert [p["url"] for p in found] == ["https://www.company.test/", "https://www.company.test/python-platform"]


def test_a_dropped_resume_line_is_retried_then_reported():
    import io

    from docx import Document
    d = Document()
    for line in [R.name, *R.skills, "Finalist, Campus Buildfest 2026"]:
        d.add_paragraph(line)
    out = io.BytesIO()
    d.save(out)
    full = R.model_copy(update={"extras": ["Finalist, Campus Buildfest 2026"]})
    ai, sent = service(R.model_dump_json(), full.model_dump_json())
    assert Tailor(ai).read_resume("cv.docx", out.getvalue()) == (full, []) and "left out last time" in sent[1].content.decode()
    ai, sent = service(R.model_dump_json(), R.model_dump_json())
    assert Tailor(ai).read_resume("cv.docx", out.getvalue())[1] == ["Finalist, Campus Buildfest 2026"] and len(sent) == 2


def test_eligibility_leaves_out_contact_details():
    reply = {"conditions": [{"condition": "B.Tech from IIT Delhi or DTU", "status": "not_met", "why": "You study elsewhere."}]}
    ai, sent = service(json.dumps(reply))
    job = J.model_copy(update={"other_requirements": ["B.Tech from IIT Delhi or DTU"]})
    assert Tailor(ai).eligibility(R, job).conditions[0].status == "not_met"
    asked = sent[0].content.decode()
    assert "IIT Delhi" in asked and R.education[0].school in asked
    assert not any(x in asked for x in (R.name, R.email, R.phone))


def test_company_site_must_fit_the_name_and_the_job(monkeypatch):
    job = J.model_copy(update={"company": "Acme Pvt Ltd", "title": "Loan Automation Intern", "responsibilities": ["Collect university data"]})
    pages = {"https://www.acme.com": "Acme sells garden chairs", "https://acme.in": "Acme loan automation for university students"}
    monkeypatch.setattr(sources, "_page", lambda c, u: [{"url": u, "title": "", "text": pages[u], "links": []}] if u in pages else [])
    assert sources.company_site(None, job) == "https://acme.in"
    pages.pop("https://acme.in")
    assert sources.company_site(None, job) == ""


def test_a_used_up_daily_allowance_is_explained_without_account_details():
    said = {"error": {"message": "Rate limit reached for model `big` in organization `org_123` on tokens per day (TPD): "
                                 "Limit 200000, Used 196584, Requested 3855. Please try again in 3m9.648s. Need more tokens?"}}
    ai = Provider("groq", "k", "big", transport=httpx.MockTransport(lambda r: httpx.Response(429, json=said)))
    with pytest.raises(AIError) as e:
        ai.structured(type(J), "s", [("text", "x")])
    assert "allowance for big. Try again in about 3m, or" in str(e.value) and "org_123" not in str(e.value)


def test_year_of_study_and_soft_skills():
    from datetime import date
    year = ai_module._year_of_study
    assert year("2025 – 2029 (Exp.)", date(2026, 12, 24)) == "year 2 of 4" and year("2025 – 2029", date(2027, 3, 1)) == "year 2 of 4"
    assert year("2019 - 2023", date(2026, 12, 24)) == "" and year("2025", date(2026, 1, 1)) == ""
    posted = J.model_copy(update={"must_have": ["Python", "research skills", "Analytical thinking", "UX research"]})
    ai, _ = service(posted.model_dump_json())
    assert Tailor(ai).read_job("x", []).must_have == ["Python", "UX research"]


def test_groups_who_may_apply_become_one_condition():
    join = ai_module._one_audience
    listed = ["Students pursuing Computer Science or related disciplines.", "Final-year students, recent graduates and self-taught developers.", "Good English"]
    assert join(listed) == ["Any one of these groups may apply: Students pursuing Computer Science or related disciplines OR "
                            "Final-year students, recent graduates and self-taught developers", "Good English"]
    assert join(["Final-year student in Computer Engineering", "Good academic record"]) == ["Final-year student in Computer Engineering", "Good academic record"]


LONG = ["Hands-on experience cleaning large sales datasets in Python", "Experience in the banking industry with regulated data", "Comfortable explaining model results to non-technical people"]


def ask(*answers, must=LONG):
    ai, sent = service(json.dumps({"answers": [dict(zip(("number", "verdict", "quote"), a)) for a in answers]}))
    job = J.model_copy(update={"must_have": ["Python", *must], "nice_to_have": []})
    return Tailor(ai).read_requirements(R, job), sent, job


def test_the_ai_judges_only_long_requirements_and_must_quote_the_resume():
    from tailor.matching import match, resume_text
    line = R.experience[0].bullets[0]
    got, sent, job = ask((1, "yes", line.upper()), (2, "yes", "Worked at a bank for two years"), (3, "no", ""), (9, "yes", line))
    asked = body(sent[0])["messages"][1]["content"]
    asked = asked if isinstance(asked, str) else json.dumps(asked)
    assert LONG[0] in asked and "1. Python" not in asked and R.email not in asked and R.phone not in asked
    assert set(got) == {LONG[0], LONG[2]}  # the made-up quote and the number that wasn't asked are dropped
    alone, m = match(R, job), match(R, job, got)
    assert LONG[0] in m.matched and m.quotes[LONG[0]] and LONG[2] in m.missing_must and m.to_read == 3
    where = lambda x: [LONG[1] in y for y in (x.matched, x.related, x.missing_must)]
    assert where(m) == where(alone)  # without a real quote, the app's own answer stays
    assert line in resume_text(R)


def test_tools_known_by_name_never_go_to_the_ai():
    ai, sent = service("{}")
    job = J.model_copy(update={"must_have": ["Python", "React, Node.js or FastAPI", "Docker"], "nice_to_have": []})
    assert Tailor(ai).read_requirements(R, job) == {} and not sent


def test_short_skills_in_other_words_get_a_closer_look():
    """The AI can add a skill the app missed, with a quote, but can't take one away."""
    job = J.model_copy(update={"must_have": ["Python", "Shop figures", "Beekeeping"], "nice_to_have": []})
    line = R.experience[0].bullets[0]
    reply = {"answers": [{"number": 1, "verdict": "yes", "quote": line}, {"number": 2, "verdict": "yes", "quote": "kept bees for years"}]}
    ai, sent = service(json.dumps(reply))
    answers = Tailor(ai).read_requirements(R, job)
    assert "<requirements>\n1. Shop figures\n2. Beekeeping\n</requirements>" in body(sent[0])["messages"][1]["content"][0]["text"]
    m = match(R, job, answers)
    assert m.matched[:2] == ["Python", "Shop figures"] and m.quotes == {"Shop figures": line} and m.missing_must == ["Beekeeping"]
    down = {"Python": Answer(verdict="no")}
    assert "Python" in match(R, job, down).matched


def test_quotes_must_be_real_words_of_the_resume():
    from tailor.matching import quoted
    text = "Built a voice RAG system with Qdrant.\nTests run in C++"
    assert quoted(text, "built a Voice RAG-system") and quoted(text, "Built a voice ... with Qdrant") and quoted(text, "C++")
    assert not any(quoted(text, q) for q in ("", "...", "with a", "Built a fast voice RAG system", "Qdran", "C", "Kafka ... Qdrant"))
    skills = "Python, Google Analytics, SEO, Google Ads\nLed a team of 4, and trained them"
    assert quoted(skills, "Google Analytics, Google Ads")
    assert not any(quoted(skills, q) for q in ("Google Analytics, Kafka", "Google, SEO", "Python, team of 4", "SEO Python"))


def test_groq_photo_models_are_known_by_name():
    ai, _ = service((200, {"data": [{"id": "openai/gpt-oss-120b"}, {"id": "qwen/qwen3.8-27b"}]}), name="groq")
    ai.models()
    assert ai.photo_models == ["qwen/qwen3.8-27b"]


def test_eligibility_sees_the_work_and_how_long_it_lasted():
    from datetime import date
    long, now = ai_module._length, date(2026, 12, 27)
    assert long("2024 - Present", now) == "2.0 to 3.0 years" and long("Mar 2024 - Present", now) == "2.8 years"
    assert long("May 2026 - Jul 2026", now) == "3 months" and long("03/2023 – 08/2024", now) == "1.5 years"
    assert long("2023 - 2024", now) == "up to 2.0 years" and long("2025", now) == long("", now) == ""
    ai, sent = service(json.dumps({"conditions": []}))
    Tailor(ai).eligibility(R, J)
    assert R.experience[0].bullets[0] in sent[0].content.decode()


def test_an_answer_refused_for_a_tool_call_is_asked_for_again():
    slip = (400, {"error": {"message": "Tool choice is none, but model called a tool"}})
    ai, sent = service(slip, slip, J.model_dump_json(), name="groq")
    assert ai.structured(type(J), "s", [("text", "x")]) == J and len(sent) == 3
    ai, sent = service((400, {"error": {"message": "Failed to generate JSON"}}), slip, J.model_dump_json(), name="groq")
    assert ai.structured(type(J), "s", [("text", "x")]) == J and "response_format" not in body(sent[2])
    ai, sent = service(slip, slip, slip, slip, name="groq")
    with pytest.raises(AIError, match="usable answer"):
        ai.structured(type(J), "s", [("text", "x")])
    assert len(sent) == 4


def test_groq_is_held_to_the_shape_and_falls_back():
    from tailor import providers as providers_module, schemas
    ai, sent = service(J.model_dump_json(), name="groq", model="openai/gpt-oss-120b")
    assert ai.structured(type(J), "s", [("text", "x")]) == J
    form = body(sent[0])["response_format"]["json_schema"]
    assert form["strict"] and form["schema"]["additionalProperties"] is False and set(form["schema"]["required"]) == set(type(J).model_fields)
    for shape in (schemas.Resume, schemas.Research, schemas.Answers, schemas.Fit, schemas.TailorPlan, schemas.Letter, schemas.Mends):
        made = json.dumps(providers_module._strict(shape))
        assert "$ref" not in made and '"default"' not in made and made.count('"properties"') == made.count('"additionalProperties": false')
    no = (400, {"error": {"message": "This model does not support response format `json_schema`"}})
    ai, sent = service(no, J.model_dump_json(), name="groq", model="openai/gpt-oss-20b")
    assert ai.structured(type(J), "s", [("text", "x")]) == J and body(sent[1])["response_format"] == {"type": "json_object"}
    ai, sent = service(J.model_dump_json(), name="groq", model="qwen/qwen3.8-27b")
    ai.structured(type(J), "s", [("text", "x")])
    assert body(sent[0])["response_format"] == {"type": "json_object"}


def test_an_empty_answer_is_asked_for_again():
    ai, sent = service("", json.dumps({"lines": []}))
    assert ai.structured(ai_module.Mends, "x", [("text", "y")]).lines == [] and len(sent) == 2
    assert len(body(sent[1])["messages"]) == 2 and body(sent[1]).get("response_format") != body(sent[0]).get("response_format")


def test_openrouter_models_are_asked_to_think_briefly():
    def ask(model, *answers):
        sent, left = [], list(answers)

        def handle(r):
            sent.append(json.loads(r.content))
            code, reply = left.pop(0)
            return httpx.Response(code, json=reply)
        Provider("openrouter", "k", model, transport=httpx.MockTransport(handle)).structured(ai_module.Mends, "x", [("text", "y")])
        return [b.get("reasoning") for b in sent]
    good = 200, {"choices": [{"message": {"content": '{"lines": []}'}}]}
    refused = 400, {"error": {"message": "reasoning.effort is not supported"}}
    assert ask("a/thinker:free", good) == [{"effort": "low"}] and ask("openai/gpt-oss-120b", good) == [None]
    assert ask("a/other", refused, good) == [{"effort": "low"}, None]


def test_an_account_without_credit_is_noticed():
    def handle(r):
        return httpx.Response(200, json={"data": {"is_free_tier": True}} if r.url.path.endswith("/key") else {"data": [{"id": "a/b:free"}]})
    ai = Provider("openrouter", "k", transport=httpx.MockTransport(handle))
    assert ai.models() == ["a/b:free"] and ai.free_only


def test_partly_with_proof_does_not_outweigh_a_clear_yes():
    asked = "Hands-on experience writing Python services"
    job = J.model_copy(update={"must_have": [asked], "nice_to_have": []})
    line = R.experience[0].bullets[0]
    assert match(R, job).matched
    assert match(R, job, {asked: Answer(verdict="part", quote=line)}).matched and not match(R, job, {asked: Answer(verdict="no")}).matched
