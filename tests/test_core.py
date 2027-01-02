import io
import pytest
from docx import Document
from PIL import Image

from tailor import demo
from tailor.checks import apply_plan, bullets_by_id, clean_plan, clean_research, problems
from tailor.files import prepare_photo, read_docx, write_brief, write_docx
from tailor.matching import choices, has_skill, match

R, J = demo.RESUME, demo.JOB


@pytest.mark.parametrize("text,skill,expected", [
    ("Used ML at work", "Machine Learning", True),
    ("Used HTML at work", "ML", False),
    ("JavaScript apps", "Java", False),
    ("Wrote C++ code", "C", False),
    ("Worked in R&D", "R", False),
    ("Analysis in R, Python", "R", True),
    ("willing to go far", "Go", False),
    ("Postgres tables", "PostgreSQL", True),
    ("C++ and C#", "C++", True),
    ("Built in Python.", "python", True),
])
def test_has_skill(text, skill, expected):
    assert has_skill(text, skill) is expected


def test_match_lists_and_range():
    m = match(R, J)
    assert "Python" in m.matched and "Machine Learning" in m.matched
    assert "Docker" in m.missing_must and "AWS" in m.missing_nice
    assert 0 < m.score < 100


def test_match_without_listed_skills():
    assert 0 <= match(R, J.model_copy(update={"must_have": [], "nice_to_have": []})).score <= 100


def ctx(bullet):
    return bullets_by_id(R)[bullet]["context"]


def test_honest_edit_passes():
    assert problems(demo.PLAN.edits[0].new_text, ctx("P2.1"), R, J) == []


def test_invented_claims_are_caught():
    found = " ".join(problems(demo.PLAN.edits[1].new_text, ctx("E1.1"), R, J))
    assert "15" in found and "Docker" in found and '"led"' in found


def test_skill_from_another_entry_is_caught():
    assert any("this entry" in x for x in problems("Cleaned data with TensorFlow", ctx("E1.1"), R, J))


def test_unknown_tool_not_in_job_is_caught():
    assert any("Snowflake" in x for x in problems("Cleaned data in Snowflake", ctx("E1.1"), R, J))


def test_clean_plan_drops_invented_items():
    plan = demo.PLAN.model_copy(deep=True)
    plan.skills_order.insert(0, "Docker")
    plan.project_order.insert(0, "Fake Project")
    plan.edits[0].bullet_id = "P9.9"
    out = clean_plan(plan, R)
    assert "Docker" not in out.skills_order and set(R.skills) <= set(out.skills_order)
    assert out.project_order == demo.PLAN.project_order
    assert [e.bullet_id for e in out.edits] == ["E1.1"]


def test_apply_plan_only_uses_accepted_edits():
    out = apply_plan(R, clean_plan(demo.PLAN, R), {"P2.1"}, False)
    assert out.summary == R.summary and out.experience == R.experience and out.education == R.education
    assert out.projects[0].name == "Machine Fault Detector" and "TensorFlow" in out.projects[0].bullets[0]
    assert R.projects[0].name == "Movie Recommender"  # the original is unchanged


def test_unseen_links_and_fake_projects_are_removed():
    fake = demo.RESEARCH.model_copy(deep=True)
    fake.project_matches[0].project_name = "Not mine"
    out = clean_research(fake, R, {"https://other.example"})
    assert out.company_work[0].source_url == "" and out.project_matches == []
    kept = clean_research(demo.RESEARCH, R, {"https://example.com/enginewatch/"})
    assert kept.company_work[0].source_url and kept.project_matches


def test_word_round_trip():
    text = read_docx(write_docx(R))
    for x in (R.name, "Machine Fault Detector", "Reached 91% accuracy on the test set", "Example University"):
        assert x in text


def test_interview_brief_has_talking_points_and_sources():
    text = read_docx(write_brief(J, demo.RESEARCH, ["Docker"]))
    for x in ("EngineWatch", demo.RESEARCH.project_matches[0].talking_point, "https://example.com/enginewatch", "Docker"):
        assert x in text


def test_word_tables_are_read():
    doc = Document()
    doc.add_table(1, 2).rows[0].cells[1].text = "Python"
    buf = io.BytesIO()
    doc.save(buf)
    assert "Python" in read_docx(buf.getvalue())


def test_photo_is_shrunk_and_location_removed():
    img, buf = Image.new("RGB", (4000, 3000), "white"), io.BytesIO()
    exif = Image.Exif()
    exif[0x0112] = 6  # sideways phone photo
    exif[0x010F] = "PhoneMaker"
    img.save(buf, "JPEG", exif=exif)
    out = Image.open(io.BytesIO(prepare_photo(buf.getvalue())))
    assert out.size == (1500, 2000) and not dict(out.getexif())


def test_specific_tools_show_general_skills_but_not_the_reverse():
    from tailor.matching import evidence, has_skill
    assert evidence("Used Qdrant and MongoDB", "vector databases") == "Qdrant"
    assert evidence("Tests run in GitHub Actions", "CI/CD") == "GitHub Actions"
    assert not evidence("Good with databases", "MongoDB") and not has_skill("Good with databases", "MongoDB")
    assert has_skill("Built AI agents", "AI agent") and not has_skill("Built CSS pages", "C")


def test_soft_skills_do_not_change_the_score():
    from tailor import demo
    from tailor.matching import match
    job = demo.JOB.model_copy(update={"must_have": [*demo.JOB.must_have, "problem-solving", "Debugging"]})
    assert match(demo.RESUME, job).missing_must == match(demo.RESUME, demo.JOB).missing_must


def test_one_of_several_is_enough():
    from tailor import demo
    from tailor.matching import match
    m = match(demo.RESUME, demo.JOB.model_copy(update={"must_have": ["PyTorch or TensorFlow", "Rust or Haskell"]}))
    assert m.matched[0] == "PyTorch or TensorFlow (TensorFlow)" and m.missing_must == ["Rust or Haskell"]


def test_self_directed_is_not_inflated_but_directed_is():
    from tailor import demo
    from tailor.checks import problems
    check = lambda text: problems(text, "Built two projects", demo.RESUME, demo.JOB)
    assert not any("directed" in p for p in check("Built two self-directed projects"))
    assert any("directed" in p for p in check("Built and directed two projects"))


def test_company_is_not_credited_with_the_candidates_tools():
    from tailor import demo
    from tailor.checks import clean_research
    found = demo.RESEARCH.model_copy(deep=True)
    work = found.company_work[0]
    work.skills_used = ["Qdrant", "Python", "Kafka"]
    kept = clean_research(found, demo.RESUME, {work.source_url}, {work.source_url: "We stream data with Kafka."})
    assert kept.company_work[0].skills_used == ["Kafka"]
    assert clean_research(found, demo.RESUME, {work.source_url}).company_work[0].skills_used == work.skills_used


def test_ci_is_shown_by_github_actions():
    from tailor import demo
    from tailor.checks import problems
    r = demo.RESUME.model_copy(update={"extras": ["GitHub Actions runs tests"]})
    j = demo.JOB.model_copy(update={"must_have": ["CI/CD"]})
    assert problems("Set up CI/CD with GitHub Actions", "GitHub Actions runs tests", r, j) == []
    assert problems("Set up CI/CD for tests", "Ran tests", demo.RESUME, j)


def test_reworded_terms_the_entry_already_shows_are_not_flagged():
    from tailor.checks import problems
    from tailor.schemas import Job, Resume
    job = Job.model_validate({**demo.JOB.model_dump(), "must_have": ["AI agents", "databases"], "nice_to_have": []})
    empty = Resume.model_validate({**demo.RESUME.model_dump(), "summary": "AI student", "skills": [], "experience": [], "projects": []})
    check = lambda new, old: problems(new, old, empty, job)
    assert check("Built AI agents that call leads", "Built AI voice agents that call leads") == []
    assert check("Added a vector database", "Added a Qdrant knowledge base") == []
    assert check("Built an AI agent for files", "Built an assistant for files")
    assert check("Added databases", "Added a Qdrant knowledge base")


def test_special_hyphens_become_plain_ones():
    from tailor.providers import _json_only
    assert _json_only('x {"a": "post\u2011call \\u2011 24\u202fh"}') == '{"a": "post-call - 24 h"}'


def test_job_terms_slipped_into_a_line_are_flagged():
    """Edits that a real model made, and that earlier checks let through."""
    from tailor.checks import problems
    from tailor.schemas import Job, Resume
    job = Job.model_validate({**demo.JOB.model_dump(), "must_have": ["AI agent", "LLM-powered workflow", "tool calling", "databases"],
                              "nice_to_have": ["vector databases", "workflow orchestration", "CI/CD", "cloud deployment"]})
    cv = Resume.model_validate({**demo.RESUME.model_dump(), "skills": ["LLM Applications", "AI", "Qdrant", "SQLite", "GitHub Actions"]})
    check = lambda new, old: " ".join(problems(new, old, cv, job))
    crm = "Worked on CRM lead and call management, adding AI calling and call scheduling."
    assert "tool calling" in check("Improved CRM call management with AI calling and tool-calling.", crm)
    parley = "Parley 2026 TypeScript React SQLite Built a WhatsApp AI agent for sales leads. Added a flow builder saved in SQLite."
    assert "LLMs" in check("Built a WhatsApp AI agent for sales leads, powered by LLMs.", parley)
    assert "orchestrating" in check("Added a flow builder saved in SQLite, orchestrating many steps.", parley)
    assert check("Built an AI agent on WhatsApp for sales leads with React.", parley) == ""
    assert check("Added a private Qdrant vector database for documents.", "Added a private Qdrant store for documents.") == ""
    assert check("GitHub Actions CI/CD runs tests on every push.", "GitHub Actions CI runs tests on every push.") == ""


def test_words_from_different_lines_are_not_a_related_skill():
    from tailor.matching import _related
    assert not _related("Built a planner that picks tools\nAdded AI calling", "tool calling")
    assert _related("Built calling features with tools", "tool calling")


def test_first_person_is_flagged():
    from tailor.checks import problems
    assert any("resumes leave out" in x for x in problems("I am a student", "Student", demo.RESUME, demo.JOB))
    assert not any("resumes leave out" in x for x in problems("Built I/O tools", "Built tools", demo.RESUME, demo.JOB))


def test_copying_mistakes_are_put_right():
    from tailor.checks import copy_exactly
    r = demo.RESUME.model_copy(update={"summary": "Student at NIIT, builds automation, see niit.dev", "skills": ["Python"]})
    source = " ".join([demo.RESUME.model_dump_json(), "Student at NIAT, builds auto- mation"])
    out = copy_exactly(source, r)
    assert out.summary == "Student at NIAT, builds automation, see niit.dev"  # a word split over two lines stays whole
    assert out.model_copy(update={"summary": r.summary}) == r


def test_similar_ai_tools_count_and_show_why():
    job = demo.JOB.model_copy(update={"must_have": ["ChatGPT or Gemini or similar AI tools"], "nice_to_have": []})
    r = demo.RESUME.model_copy(update={"skills": ["LLM APIs"]})
    m = match(r, job)
    assert m.matched == ["ChatGPT or Gemini or similar AI tools (LLM APIs)"]


def test_level_words_and_slashes_do_not_hide_a_skill():
    r = demo.RESUME.model_copy(update={"skills": ["Python"]})
    job = demo.JOB.model_copy(update={"must_have": ["basic Python or scripting", "Python / R"], "nice_to_have": []})
    assert not match(r, job).missing_must


def test_scope_a_real_model_made_up_is_flagged():
    from tailor.checks import problems
    old = "Built a voice assistant and an automation website. Strong in Python and SQL, with a focus on scalable code."
    new = "Student building scalable systems that automate business workflows. Proficient in Python. Experienced in building data pipelines."
    found = " ".join(problems(new, old, demo.RESUME, demo.JOB))
    assert all(w in found for w in ('"business"', 'data pipelines', '"proficient"'))
    assert not any("pipeline" in x for x in problems("Built two pipelines", "Built a pipeline", demo.RESUME, demo.JOB))


def test_bundled_skills_are_separated():
    """Ways that real postings bundled their skills."""
    from tailor.matching import choices, split_list
    assert split_list("REST APIs, SQL and Git") == ["REST APIs", "SQL", "Git"]
    assert split_list("large language models and generative AI") == ["large language models", "generative AI"]
    for whole in ("data structures and algorithms", "React, Node.js or FastAPI", "Research and development", "Gen AI tools (OpenAI, Claude)"):
        assert split_list(whole) == [whole]
    assert choices("React, Node.js or FastAPI") == ["React", "Node.js", "FastAPI"]
    assert choices("JavaScript/TypeScript or Python") == ["JavaScript", "TypeScript", "Python"]
    assert choices("workflow / process automation") == ["workflow automation", "process automation"]
    assert choices("Excel/Google Sheets") == ["Excel", "Google Sheets"] and choices("CI/CD") == ["CI/CD"]
    assert choices("Generative AI tools and APIs (OpenAI, Hugging Face)") == ["Generative AI", "OpenAI", "Hugging Face"]
    r = demo.RESUME.model_copy(update={"skills": ["React", "Git"], "summary": "Built a sales workflow"})
    m = match(r, demo.JOB.model_copy(update={"must_have": ["React, Node.js or FastAPI", "Docker and Git", "workflow/process automation"], "nice_to_have": []}))
    assert "React, Node.js or FastAPI (React)" in m.matched and "workflow/process automation" in m.missing_must


def test_general_api_and_frontend_skills_are_shown_by_specific_ones():
    r = demo.RESUME.model_copy(update={"skills": ["REST APIs", "React", "LLM Applications"]})
    job = demo.JOB.model_copy(update={"must_have": ["API", "modern frontend development", "AI-powered application development"], "nice_to_have": []})
    assert not match(r, job).missing_must


def test_words_before_a_skill_do_not_hide_it():
    for asked, skill in {"Exposure to prompt engineering or LLM-based applications": "prompt engineering", "Hands-on experience with Python": "Python",
                         "Strong understanding of SQL": "SQL", "Previous experience in React": "React", "Proficient in Docker": "Docker",
                         "Experience working with AWS": "AWS", "A good grasp of machine learning concepts": "machine learning"}.items():
        assert choices(asked)[0] == skill
    assert choices("Previous projects in EdTech") == ["Previous projects in EdTech"] and choices("Experience") == ["Experience"]
    cv = demo.RESUME.model_copy(update={"skills": ["LLM Applications"]})
    assert match(cv, demo.JOB.model_copy(update={"must_have": ["Exposure to LLM-based applications"]})).missing_must == []


def test_the_full_name_of_something_on_the_resume_is_not_doubted():
    said = "Built a voice RAG system with Qdrant."
    assert problems("Built a voice Retrieval-Augmented Generation system with Qdrant.", said, demo.RESUME, demo.JOB) == []
    assert problems("Built a voice Retrieval-Augmented Generation system.", "Built a voice system.", demo.RESUME, demo.JOB)


def test_a_match_takes_the_confirmed_source_of_the_product_it_names():
    found = demo.RESEARCH.model_copy(deep=True)
    work, link = found.company_work[0], found.project_matches[0]
    link.company_work, link.source_url = work.name, ""
    assert clean_research(found, R, {work.source_url}).project_matches[0].source_url == work.source_url
    assert clean_research(found, R, set()).project_matches[0].source_url == ""
    link.company_work = "Something else"
    assert clean_research(found, R, {work.source_url}).project_matches[0].source_url == ""


def test_skills_inside_a_longer_requirement_and_unmeasured_results_are_doubted():
    job = J.model_copy(update={"must_have": ["Exposure to prompt engineering or LLM-based applications"], "nice_to_have": []})
    cv = R.model_copy(update={"skills": ["Prompt Engineering", "Semantic Search"]})
    said = "Built a voice RAG system: ask a question and get a grounded answer with citations and latency. Added prompt-injection blocking."
    assert problems(said, said, cv, job) == []
    assert any("prompt engineering" in p for p in problems("Built a voice RAG system, employing prompt engineering.", said, cv, job))
    assert any("low latency" in p for p in problems("Built a voice RAG system with citations and low latency.", said, cv, job))
    assert any("Semantic Search" in p for p in problems("Built a voice RAG system with semantic search.", said, cv, job))
    assert problems("Built a low-latency voice system.", "Built a voice system with low latency.", cv, job) == []


def cv(*lines, skills=()):
    return R.model_copy(update={"summary": "", "skills": list(skills), "experience": [], "projects": [], "education": [], "extras": list(lines)})


def wants(*skills):
    return J.model_copy(update={"must_have": list(skills), "nice_to_have": []})


def test_every_labelled_group_stays_accurate():
    """The scores this had when it was last improved, with a little room. See training/score.py."""
    from training.score import claims, judge_claim, judge_skill, skills
    for split, least in (("train", 0.96), ("test", 0.96)):
        rows = [judge_skill(c, asked) == label for _, c, asked, label in skills(split)]
        assert sum(rows) / len(rows) >= least
    rows = [(label, judge_claim(old, new)) for old, new, label in claims("all")]
    assert all(said == "adds" for label, said in rows if label == "adds")  # no invented claim gets through
    assert sum(said == "honest" for label, said in rows if label == "honest") >= 32  # of 40


def test_a_tool_of_the_same_kind_is_close_but_not_the_same():
    m = match(cv(skills=["PyTorch", "MySQL"]), wants("TensorFlow", "PostgreSQL", "Kubernetes"))
    assert m.related == ["TensorFlow", "PostgreSQL"] and m.close == {"TensorFlow": "PyTorch", "PostgreSQL": "MySQL"} and m.missing_must == ["Kubernetes"]


def test_longer_requirements_are_judged_by_every_skill_they_name():
    c = cv(skills=["Python", "SQL", "Docker"])
    for asked, where in {"Proficiency in at least one language: Python, Go, or Rust": "matched", "Hands-on experience writing Python services": "matched",
                         "Python work that also uses Terraform": "related", "Background in a cloud provider": "missing_must",
                         "Experience with Kubernetes in production": "missing_must"}.items():
        assert getattr(match(c, wants(asked)), where) [0].startswith(asked), asked
    m = match(c, wants("Databases (SQL) and CI tools (Jenkins)"))
    assert len(m.matched) == 1 and len(m.missing_must) == 1


def test_work_described_in_other_words_is_found_on_one_line_only():
    told = cv("Meeting with the parents each term")
    assert match(told, wants("Communicating with parents")).missing_must == []
    assert match(cv("Report after each meeting", "Parents of two"), wants("Communicating with parents")).missing_must
    assert match(cv("Closed the books in five working days at", "Bank of files kept"), wants("Financial services")).missing_must
    assert match(cv("Microsoft Word"), wants("Microsoft Excel")).missing_must


def test_everyday_words_are_not_taken_for_tools():
    c = cv("Willing to go the extra mile, excel at school and spark ideas in the room")
    assert match(c, wants("Go", "Microsoft Excel", "Apache Spark", "Room")).missing_must == ["Go", "Microsoft Excel", "Apache Spark", "Room"]
    assert match(cv("python, excel, sql"), wants("Microsoft Excel")).missing_must == []


def test_a_smaller_part_is_not_made_bigger():
    old = "Helped the team test a billing page."
    assert any("Helped" in p or "helped" in p for p in problems("Tested a billing page.", old, cv(old), wants(), old))
    assert problems("Supported the team in testing a billing page.", old, cv(old), wants(), old) == []


def test_a_reason_for_a_result_is_a_claim():
    line = "Raised the average open rate from 19% to 27% in ten months by testing subject lines"
    alone = line.split(" by ")[0]
    ask = lambda new, old: any("caused" in p for p in problems(new, line, R, J, old))
    assert ask(line, alone) and ask("Raised the open rate from 19% to 27% through testing", alone)
    assert not ask(line, line) and not ask("In ten months, raised the open rate from 19% to 27%", alone) and not ask("Raised it by 8% in ten months", alone)


def test_an_edit_never_loses_a_tool_or_a_result():
    from tailor.checks import losses
    old, resume = "Report results for 12 stores each month using Python and Excel", R.model_copy(update={"skills": [*R.skills, "Excel"]})
    assert not losses(old, "Use Excel and Python to report results for 12 stores each month", resume)
    assert "Excel" in losses(old, "Report results for 12 stores using Python", resume)[0] and "12" in losses(old, "Report results using Python and Excel", resume)[0]
