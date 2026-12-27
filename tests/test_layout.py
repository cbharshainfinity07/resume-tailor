import io

import pytest
from docx import Document
from docx.shared import Pt, RGBColor

from tailor.layout import is_heading, keep_layout, reorder_list
from tailor.schemas import Experience, Project, Resume

READ = Resume(
    name="Asha Rao", email="a@example.com", phone="", links=[], summary="Student who builds AI apps.",
    skills=["C++", "Python", "SQL", "React", "Docker"],
    experience=[Experience(role="Intern", company="Acme", dates="2026", bullets=["Added a private Qdrant store for documents.", "Wrote weekly reports."])],
    projects=[Project(name="Bolt", tech=["C#", "Python"], dates="2025", bullets=["Built a voice assistant.", "Added undo."]),
              Project(name="Vaani", tech=["FastAPI", "Qdrant"], dates="2026", bullets=["Built a voice search app."])],
    education=[], extras=["Finalist, Campus Buildfest 2026"])


def final(**change):
    r = READ.model_copy(deep=True)
    r.summary = "Student who builds voice and AI apps."
    r.experience[0].bullets[0] = "Added a private Qdrant vector store for documents."
    r.skills = ["Python", "SQL", "Docker", "React", "C++"]
    r.projects = r.projects[::-1]
    return r.model_copy(update=change)


def word_file():
    d = Document()
    d.add_paragraph().add_run("Asha Rao").font.size = Pt(23)
    d.add_paragraph("a@example.com")
    d.add_heading("Summary", 1)
    d.add_paragraph("Student who builds AI apps.")
    d.add_heading("Technical Skills", 1)
    p = d.add_paragraph()
    p.add_run("Languages: ").bold = True
    p.add_run("C++, Python, SQL")
    d.add_paragraph("Tools: React, Docker")
    d.add_heading("Experience", 1)
    d.add_paragraph("Intern, Acme\t2026")
    p = d.add_paragraph(style="List Bullet")
    p.add_run("Added a private ")
    r = p.add_run("Qdrant")
    r.bold, r.font.color.rgb = True, RGBColor(200, 0, 0)
    p.add_run(" store for documents.")
    d.add_paragraph("Wrote weekly reports.", style="List Bullet")
    d.add_heading("Projects", 1)
    for x in READ.projects:
        p = d.add_paragraph()
        p.add_run(x.name).bold = True
        p.add_run(f" | {', '.join(x.tech)}").italic = True
        p.add_run(f"\t{x.dates}")
        for b in x.bullets:
            d.add_paragraph(b, style="List Bullet")
        if x.name == "Bolt":
            d.add_paragraph()
    d.add_heading("Achievements", 1)
    d.add_paragraph("Finalist, Campus Buildfest 2026")
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def test_headings_and_lists():
    assert all(map(is_heading, ["PROJECTS", "Technical Skills", "S K I L L S", "Certifications & Awards", "Work Experience:"]))
    assert not any(map(is_heading, ["Projects I built with Python for a company in Pune and more", "Bolt", "Skills: Python, SQL"]))
    assert reorder_list("Tools: Git, AWS (EC2, S3), Docker.", ["Docker", "AWS (EC2, S3)", "Git"]) == "Tools: Docker, AWS (EC2, S3), Git."
    assert reorder_list("C++ | Python", ["Python", "C++"]) == "Python | C++" and reorder_list("I like tea, and cake", ["Python"]) is None


def test_word_file_keeps_its_design():
    out, notes = keep_layout("cv.docx", word_file(), READ, final())
    d = Document(io.BytesIO(out))
    text = [p.text for p in d.paragraphs]
    assert notes == [] and "Student who builds voice and AI apps." in text
    assert "Languages: Python, SQL, C++" in text and "Tools: Docker, React" in text
    line = next(p for p in d.paragraphs if "vector store" in p.text)
    assert line.text == "Added a private Qdrant vector store for documents." and line.style.name == "List Bullet"
    assert [(r.text, r.bold, r.font.color.rgb) for r in line.runs if r.bold] == [("Qdrant", True, RGBColor(200, 0, 0))]
    skills = next(p for p in d.paragraphs if p.text.startswith("Languages"))
    assert skills.runs[0].text.strip() == "Languages:" and skills.runs[0].bold and not skills.runs[1].bold
    at = text.index("Projects")
    assert text[at:] == ["Projects", "Vaani | FastAPI, Qdrant\t2026", "Built a voice search app.", "",
                         "Bolt | C#, Python\t2025", "Built a voice assistant.", "Added undo.",
                         "Achievements", "Finalist, Campus Buildfest 2026"]
    assert d.paragraphs[0].runs[0].font.size == Pt(23)


def test_new_project_copies_the_look_of_the_others():
    new = Project(name="Tend", tech=["Expo"], dates="2026", bullets=["Built reminders.", "Shipped it.", "Added tests."])
    out, notes = keep_layout("cv.docx", word_file(), READ, final(projects=[new, *READ.projects]))
    d = Document(io.BytesIO(out))
    text = [p.text for p in d.paragraphs]
    at = text.index("Projects")
    assert notes == [] and text[at + 1:at + 7] == ["Tend | Expo\t2026", "Built reminders.", "Shipped it.", "Added tests.", "", "Bolt | C#, Python\t2025"]
    title = d.paragraphs[at + 1]
    assert title.runs[0].bold and title.runs[1].italic and d.paragraphs[at + 2].style.name == "List Bullet"
    assert text.count("Built a voice search app.") == 1


def test_what_cannot_be_placed_is_reported():
    lost = READ.model_copy(update={"summary": "Not in the file at all"})
    _, notes = keep_layout("cv.docx", word_file(), lost, final())
    assert len(notes) == 1 and "couldn't be found" in notes[0]
    _, notes = keep_layout("cv.docx", word_file(), READ, READ.model_copy(update={"extras": []}))
    assert "still in your file" in notes[0]
    same, notes = keep_layout("cv.docx", word_file(), READ, READ)
    assert notes == [] and [p.text for p in Document(io.BytesIO(same)).paragraphs] == [p.text for p in Document(io.BytesIO(word_file())).paragraphs]


# ---------- PDF ----------

def pdf_file(foot=0):
    """One page with a typed bullet mark, a bold word, rules, dates on the right and a link per project."""
    import pymupdf
    doc = pymupdf.open()
    page, y = doc.new_page(), 60

    def put(x, text, font="helv", size=10.5):
        page.insert_text((x, y), text, fontname=font, fontsize=size)
        return x + pymupdf.get_text_length(text, font, size)

    def head(text):
        nonlocal y
        y += 26
        put(50, text, "hebo", 12)
        page.draw_line((50, y + 4), (545, y + 4))
        y += 18
    put(50, "Asha Rao", "hebo", 22)
    y += 16
    put(50, "a@example.com")
    head("SUMMARY")
    put(50, "Student who builds AI apps.")
    head("TECHNICAL SKILLS")
    put(put(50, "Languages: ", "hebo"), "C++, Python, SQL")
    y += 14
    put(put(50, "Tools: ", "hebo"), "React, Docker")
    head("EXPERIENCE")
    put(50, "Intern, Acme", "hebo")
    y += 14
    put(56, "-")
    put(put(put(68, "Added a private "), "Qdrant", "hebo"), " store for documents.")
    y += 14
    put(56, "-")
    put(68, "Wrote weekly reports.")
    head("PROJECTS")
    for x in READ.projects:
        put(put(50, x.name, "hebo"), " | " + ", ".join(x.tech))
        put(520, x.dates)
        page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(50, y - 10, 75, y + 3), "uri": "https://example.com/" + x.name})
        for b in x.bullets:
            y += 14
            put(56, "-")
            put(68, b)
        y += 20
    y -= 20
    head("ACHIEVEMENTS")
    y += foot
    put(68, "Finalist, Campus Buildfest 2026")
    return doc.tobytes()


def look(data):
    import pymupdf
    page = pymupdf.open(stream=data, filetype="pdf")[0]
    spans = [s for b in page.get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"] if s["text"].strip()]
    return " ".join(page.get_text().split()), spans, {l["uri"].split("/")[-1]: l["from"].y0 for l in page.get_links()}, page


def test_pdf_keeps_its_design():
    before, old, where, _ = look(pdf_file())
    out, notes = keep_layout("cv.PDF", pdf_file(), READ, final())
    text, new, moved, page = look(out)
    assert notes == [] and "Student who builds voice and AI apps." in text and "Added a private Qdrant vector store for documents." in text
    assert "Languages: Python, SQL, C++" in text and "Tools: Docker, React" in text
    assert text.index("Vaani |") < text.index("Built a voice search app.") < text.index("Bolt |") < text.index("ACHIEVEMENTS")
    assert where["Bolt"] < where["Vaani"] and moved["Vaani"] < moved["Bolt"] and abs(moved["Vaani"] - where["Bolt"]) < 1
    at = lambda spans, t: next((round(s["origin"][0]), round(s["origin"][1]), round(s["size"], 1)) for s in spans if s["text"].strip().startswith(t))
    for same in ("Asha Rao", "SUMMARY", "Wrote weekly", "ACHIEVEMENTS", "Finalist"):
        assert at(old, same) == at(new, same)
    bold = next(s for s in new if s["text"].strip() == "Qdrant" and s["origin"][0] < 200 and s["flags"] & 16)
    assert bold and len(page.get_drawings()) == 5
    words = sorted("".join(before.split()))
    kept, _ = keep_layout("cv.pdf", pdf_file(), READ, READ)
    assert sorted("".join(look(kept)[0].split())) == words


def test_pdf_takes_a_new_project_and_drops_one():
    new = Project(name="Tend", tech=["Expo"], dates="2024", bullets=["Built reminders that work offline. " * 5, "Added tests."])
    out, notes = keep_layout("cv.pdf", pdf_file(), READ, final(projects=[new, READ.projects[1]]))
    text, spans, links, _ = look(out)
    assert notes == [] and "Bolt" not in text and "undo" not in text and list(links) == ["Vaani"]
    assert text.index("Tend | Expo") < text.index("Added tests.") < text.index("Vaani |") < text.index("ACHIEVEMENTS")
    title = next(s for s in spans if s["text"].strip() == "Tend")
    rows = [s["origin"][1] for s in spans]
    assert title["flags"] & 16 and max(s["bbox"][2] for s in spans) <= 547 and max(rows) < 842


def test_pdf_says_what_does_not_fit():
    long = final(summary="Student who builds " + "very useful " * 40 + "apps.")
    out, notes = keep_layout("cv.pdf", pdf_file(), READ, long)
    assert len(notes) == 1 and "too long" in notes[0] and "Student who builds AI apps." in look(out)[0]
    new = Project(name="Tend", tech=["Expo"], dates="2024", bullets=["Built it."])
    out, notes = keep_layout("cv.pdf", pdf_file(foot=380), READ, final(projects=[*READ.projects, new]))
    assert notes and "Tend didn't fit" in notes[0] and "Tend" not in look(out)[0]


def test_dates_stored_before_their_title_are_read_after_it():
    import pymupdf

    from tailor.pdf_layout import read_text
    doc = pymupdf.open()
    page = doc.new_page()
    for x, y, text in ((480, 80, "Dec 2026 - Present"), (50, 80, "AI Intern, Acme"), (50, 100, "Built agents")):
        page.insert_text((x, y), text)
    assert read_text(doc.tobytes()) == "AI Intern, Acme  Dec 2026 - Present\nBuilt agents"
    with pytest.raises(ValueError):
        read_text(doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y"))


def test_a_lost_date_counts_as_missed():
    from tailor.checks import missed_lines
    assert missed_lines("Intern, Acme  2019\nWrote weekly reports.", READ) == ["Intern, Acme  2019"]


def test_links_follow_their_words_and_new_projects_copy_the_style():
    """Tools at the right edge split by bars, and underlined web addresses inside bullet points."""
    import pymupdf
    doc = pymupdf.open()
    page, blue = doc.new_page(), (0.1, 0.3, 0.6)
    wide = lambda t, f="helv": pymupdf.get_text_length(t, f, 10)
    put = lambda x, y, t, f="helv", c=(0, 0, 0): page.insert_text((x, y), t, fontname=f, fontsize=10, color=c)
    put(50, 60, "PROJECTS", "hebo")
    projects = []
    for y, name, tech, text, web in ((80, "Bolt", ["C#", "Groq"], "Built an assistant. Live: ", "bolt.example.com"), (120, "Vaani", ["Python", "RAG"], "Built voice search. Live: ", "vaani.example.com")):
        put(50, y, name, "hebo")
        put(545 - wide(" | ".join(tech)), y, " | ".join(tech))
        put(56, y + 14, "-")
        put(68, y + 14, text)
        x = 68 + wide(text)
        put(x, y + 14, web, c=blue)
        page.draw_rect((x, y + 15.2, x + wide(web), y + 15.9), color=None, fill=blue)
        page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(x, y + 5, x + wide(web), y + 17), "uri": f"https://{web}/"})
        projects.append(Project(name=name, tech=tech, dates="", bullets=[text + web]))
    put(50, 160, "ACHIEVEMENTS", "hebo")
    put(68, 175, "Finalist")
    read = READ.model_copy(update={"summary": "", "skills": [], "experience": [], "projects": projects, "education": [], "extras": []})
    after = read.model_copy(deep=True)
    after.projects[0].bullets[0] = "Built a desktop voice assistant for Windows. Live: bolt.example.com"
    after.projects.insert(0, Project(name="Parley", tech=["React", "SQLite"], dates="2026", bullets=["Built a chat agent.", "Code: github.com/asha/parley"]))
    out, notes = keep_layout("cv.pdf", doc.tobytes(), read, after)
    page = pymupdf.open(stream=out, filetype="pdf")[0]
    assert notes == []
    links = {l["uri"]: l["from"] for l in page.get_links()}
    assert set(links) == {"https://bolt.example.com/", "https://vaani.example.com/", "https://github.com/asha/parley"}
    lines = [d["rect"] for d in page.get_drawings()]
    assert len(lines) == 3
    for word in ("bolt.example.com", "vaani.example.com", "github.com/asha/parley"):
        at = next(pymupdf.Rect(w[:4]) for w in page.get_text("words") if w[4] == word)
        assert any(abs(r.x0 - at.x0) < 1 and abs(r.x1 - at.x1) < 1 and 0 < at.y1 - r.y0 < 6 for r in lines)
        assert any(word in u and abs(b.x0 - at.x0) < 1 for u, b in links.items())
    assert abs(next(w[2] for w in page.get_text("words") if w[4] == "SQLite") - 545) < 1


def test_a_reworded_line_keeps_its_web_address():
    from tailor.checks import clean_plan
    from tailor.schemas import BulletEdit, TailorPlan
    cv = READ.model_copy(deep=True)
    cv.projects[0].bullets[0] = "Built a site. Live: bolt.vercel.app"
    plan = lambda text: clean_plan(TailorPlan(summary="", skills_order=[], project_order=[], edits=[BulletEdit(bullet_id="P1.1", new_text=text, reason="x")]), cv).edits
    assert plan("Designed a site. Live: bolt.vercel.app") and not plan("Designed a site.")


def test_a_lost_web_address_counts_as_missed():
    from tailor.checks import missed_lines
    cv = READ.model_copy(update={"email": "asha@example.com", "links": ["https://github.com/asha"]})
    assert missed_lines("asha@example.com | github.com/asha\nCode: github.com/asha/bolt", cv) == ["Code: github.com/asha/bolt"]


def test_a_new_project_is_shortened_to_fit_or_says_what_to_switch_off():
    new = Project(name="Tend", tech=["Expo"], dates="2024", bullets=["Built it. " * 12, "Second point. " * 12, "Third point. " * 12])
    out, notes = keep_layout("cv.pdf", pdf_file(foot=330), READ, final(projects=[new, *READ.projects]))
    text = look(out)[0]
    assert "Tend" in text and "Built it." in text and "Third point." not in text and "of its 3 points" in notes[0]
    out, notes = keep_layout("cv.pdf", pdf_file(foot=390), READ, final(projects=[new, *READ.projects]))
    assert "Tend" not in look(out)[0] and "Switch off Vaani" in notes[0]


def test_a_sans_font_never_turns_into_a_serif_one():
    """This file names its font in two ways and marks it as serif, as many programs do."""
    import pymupdf
    from tailor.pdf_layout import _Fonts
    out = io.BytesIO()
    story = pymupdf.Story("<h1>Asha Rao</h1><p>Student who builds AI apps.</p><h2>Skills</h2><p>C++, Python, SQL, React, Docker</p><h2>Experience</h2><p><b>Intern, Acme</b> 2026</p>"
                          "<ul><li>Added a private Qdrant store for documents.</li><li>Wrote weekly reports.</li></ul>", user_css="body{font-family:sans-serif;font-size:10pt}")
    writer = pymupdf.DocumentWriter(out)
    page = writer.begin_page(pymupdf.paper_rect("a4"))
    story.place(pymupdf.paper_rect("a4") + (40, 40, -40, -40))
    story.draw(page)
    writer.end_page()
    writer.close()
    read = READ.model_copy(update={"projects": [], "extras": []})
    new = read.model_copy(deep=True)
    new.experience[0].bullets[1] = "Wrote short weekly reports, quizzes & jokes."  # letters the file's own font may lack
    data, _ = keep_layout("cv.pdf", out.getvalue(), read, new)
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        used = {s["font"] for b in doc[0].get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]}
        assert "quizzes" in doc[0].get_text() and not any("times" in f.lower() or "serif" in f.lower() for f in used), used
    with pymupdf.open(stream=out.getvalue(), filetype="pdf") as doc:
        fonts = _Fonts(doc, doc[0])
        for name in ("OpenSans-Regular", "Inter-Medium", "ABCDEF+Roboto", "MSSansSerif"):
            assert "Arial" in fonts.similar({"font": name, "flags": 4}).name or "Liberation Sans" in fonts.similar({"font": name, "flags": 4}).name
        for name in ("SourceSerifPro", "Garamond", "PTSans-Serif"):
            assert "Times" in fonts.similar({"font": name, "flags": 0}).name or "Serif" in fonts.similar({"font": name, "flags": 0}).name
