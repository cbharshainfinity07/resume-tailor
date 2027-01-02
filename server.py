"""Resume Tailor web server. Start it with: python server.py"""
import base64
import binascii
import json
import os
import re
import sys
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, Header, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from tailor import account_api, demo, settings
from tailor.accounts import AccountError, Limiter
from tailor.ai import Tailor
from tailor.checks import apply_plan, bullets_by_id, letter_problems, problems
from tailor.files import write_brief, write_docx, write_letter
from tailor.layout import keep_layout
from tailor.matching import match, resume_text
from tailor.providers import AIError, Busy, Provider
from tailor.pdf_layout import pictures
from tailor.projects import find, suggest
from tailor.readable import check_file
from tailor.schemas import Answer, Job, Research, Resume, TailorPlan

HOSTS = settings.HOSTS or ["localhost", "127.0.0.1", "testserver"]
MAX_FILE, MAX_PHOTOS, MAX_BODY = settings.MAX_FILE, 8, 50_000_000
EASY = ("/api/account", "/api/match", "/api/try-check", "/api/review")  # quick, so not counted
busy = Limiter(150, 300)
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SITE = Path(__file__).parent / "web" / "dist"
OPEN_FILES = ("favicon.svg", "share.png", "robots.txt")

app = FastAPI(title="Resume Tailor", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS)


@app.middleware("http")
async def same_site_only(request: Request, call_next):
    """Stop other websites open in the browser from using this server."""
    origin = request.headers.get("origin")
    if origin and origin.split("://")[-1] != request.headers.get("host"):
        return JSONResponse({"error": "Not allowed."}, 403)
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if not size.isdigit() or int(size) > MAX_BODY:
            return JSONResponse({"error": "That’s too much to send at once. Use fewer or smaller files."}, 413)
        if settings.PUBLIC and not request.url.path.startswith(EASY):
            try:
                busy.check(account_api.visitor(request))
            except AccountError as e:
                return JSONResponse({"error": str(e)}, e.status)
            busy.add(account_api.visitor(request))
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; font-src 'self' data:; "
        "connect-src 'self' https://api.github.com; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    if settings.PUBLIC:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


class Health:
    """Answers the host's "are you up?" checks, which don't use the site's own name."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] == "/healthz":
            return await Response("ok")(scope, receive, send)
        await self.app(scope, receive, send)


app.add_middleware(Health)  # added last, so it runs first


@app.exception_handler(AIError)
async def show_problem(_: Request, e: AIError):
    return JSONResponse({"error": str(e)}, 429 if isinstance(e, Busy) else 400)  # on 429 the page tries the person's backup key


@app.exception_handler(AccountError)
async def show_account_problem(_: Request, e: AccountError):
    return JSONResponse({"error": str(e)}, e.status)


app.include_router(account_api.api)


def provider(x_provider: Annotated[str, Header()] = "", x_api_key: Annotated[str, Header()] = "",
             x_model: Annotated[str, Header()] = "", x_base_url: Annotated[str, Header()] = "") -> Provider:
    """The key arrives with each request, is used once, and is never stored or logged."""
    return Provider(x_provider, x_api_key.strip(), x_model.strip(), x_base_url)


AI = Annotated[Provider, Depends(provider)]


def read(file: UploadFile) -> bytes:
    data = file.file.read(MAX_FILE + 1)
    if not data:
        raise AIError("That file is empty. Download or save it again, then upload it.")
    if len(data) > MAX_FILE:
        raise AIError("That file is over 10 MB. Please use a smaller one.")
    return data


@app.post("/api/models")
def models(ai: AI):
    return {"models": ai.models(), "photo_models": ai.photo_models, "free_only": ai.free_only}


@app.post("/api/resume")
def resume(ai: AI, file: Annotated[UploadFile, File()]):
    if not (file.filename or "").lower().endswith((".pdf", ".docx")):
        raise AIError("Upload a PDF or a Word (.docx) file.")
    found, missed = Tailor(ai).read_resume(file.filename, read(file))
    return {"resume": found, "missed": missed}


@app.post("/api/job")
def job(ai: AI, text: Annotated[str, Form()] = "", photos: Annotated[list[UploadFile], File()] = []):
    if not text.strip() and not photos:
        raise AIError("Add a photo or paste the job's text.")
    if len(photos) > MAX_PHOTOS:
        raise AIError(f"Add up to {MAX_PHOTOS} photos.")
    return Tailor(ai).read_job(text, [read(p) for p in photos])


class Pair(BaseModel):
    resume: Resume
    job: Job


class Judged(Pair):
    read: dict[str, Answer] = {}  # what the AI said about the longer requirements


class ResearchRequest(Pair):
    links: list[str] = []


class TailorRequest(Pair):
    research: Research | None = None


class ReviewRequest(Pair):
    plan: TailorPlan


class FinalRequest(ReviewRequest):
    accepted: list[str]
    use_summary: bool
    projects: list[str] | None = None  # the ones to show
    file: str = ""  # the person's own resume, as base64
    file_name: str = ""
    read: Resume | None = None  # the resume as it was read from that file

    def final(self) -> Resume:
        return apply_plan(self.resume, self.plan, set(self.accepted), self.use_summary, self.projects)

    def in_own_file(self) -> tuple[bytes, list[str]]:
        try:
            data = base64.b64decode(self.file, validate=True)
        except binascii.Error as e:
            raise AIError("Your original file couldn't be read. Upload it again.") from e
        if not data or not self.read or len(data) > MAX_FILE:
            raise AIError("Your original file isn't here any more. Upload it again, or download the plain Word file.")
        try:
            return keep_layout(self.file_name, data, self.read, self.final())
        except Exception as e:  # files made by other programs can break in ways no list of errors covers
            raise AIError("The app couldn't edit that file. Download the plain Word file instead.") from e


class LetterRequest(TailorRequest):
    text: str = Field("", max_length=12000)


class LinkRequest(BaseModel):
    link: str
    github: dict[str, list | dict | str | None] = {}  # what GitHub told the person's browser


class LinksRequest(BaseModel):
    links: list[str]
    github: dict[str, list | dict | str | None] = {}
    show_links: bool = False  # the resume lists its projects' addresses
    focus: list[str] = []  # what the job asks for
    proven: list[str] = []  # the ones this project's page shows, each with its line


class SuggestRequest(LinkRequest, Judged):
    pass


class BriefRequest(Judged):
    research: Research


class CheckRequest(BaseModel):
    text: str


@app.post("/api/match")
def score(r: Judged):
    return match(r.resume, r.job, r.read)


@app.post("/api/requirements")
def requirements(ai: AI, r: Pair):
    return {"answers": Tailor(ai).read_requirements(r.resume, r.job)}


@app.post("/api/research")
def research(ai: AI, r: ResearchRequest, x_search_key: Annotated[str, Header()] = ""):
    return Tailor(ai).research(r.resume, r.job, r.links, x_search_key.strip())


@app.post("/api/projects/find")
def find_projects(r: LinkRequest):
    return find(r.link, given=r.github)


@app.post("/api/eligibility")
def eligibility(ai: AI, r: Pair):
    return Tailor(ai).eligibility(r.resume, r.job)


@app.post("/api/projects/suggest")
def suggest_projects(ai: AI, r: SuggestRequest):
    return suggest(r.link, r.resume, r.job, Tailor(ai).judge, given=r.github, read=r.read)


@app.post("/api/projects/read")
def read_projects(ai: AI, r: LinksRequest):
    if not 0 < len(r.links) <= 6:
        raise AIError("Choose between one and six projects at a time.")
    return Tailor(ai).read_projects(r.links, r.show_links, r.focus, r.proven, r.github)


@app.post("/api/tailor")
def tailor(ai: AI, r: TailorRequest):
    return Tailor(ai).tailor(r.resume, r.job, r.research)


@app.post("/api/letter")
def letter(ai: AI, r: LetterRequest):
    return {"text": Tailor(ai).write_letter(r.resume, r.job, r.research)}


@app.post("/api/review/letter")
def review_letter(r: LetterRequest):
    return {"doubts": letter_problems(r.text, r.resume, r.job, r.research)}


@app.post("/api/download/letter")
def download_letter(r: LetterRequest):
    return send_file(write_letter(r.resume, r.job, r.text), "Cover_letter", r.resume.name, r.job.company or r.job.title)


@app.post("/api/review")
def review(r: ReviewRequest):
    """Each change next to its original line, with any reasons to distrust it."""
    lines = bullets_by_id(r.resume)
    return {
        "summary": problems(r.plan.summary, resume_text(r.resume), r.resume, r.job),
        "edits": [{"id": e.bullet_id, "where": lines[e.bullet_id]["where"], "before": lines[e.bullet_id]["text"],
                   "after": e.new_text, "reason": e.reason,
                   "problems": problems(e.new_text, lines[e.bullet_id]["context"], r.resume, r.job, lines[e.bullet_id]["text"])}
                  for e in r.plan.edits if e.bullet_id in lines],
    }


def send_file(data: bytes, *names: str, pdf: bool = False, notes: list[str] = []) -> Response:
    name = re.sub(r"[^A-Za-z0-9-]+", "_", "_".join(names)).strip("_") or "resume"
    return Response(data, media_type="application/pdf" if pdf else DOCX, headers={
        "Content-Disposition": f'attachment; filename="{name}.{"pdf" if pdf else "docx"}"', "X-Notes": quote(json.dumps(notes))})


@app.post("/api/download/resume")
def download_resume(r: FinalRequest):
    names = r.resume.name, r.job.company or r.job.title
    if not r.file:
        return send_file(write_docx(r.final()), *names)
    data, notes = r.in_own_file()
    return send_file(data, *names, pdf=r.file_name.lower().endswith(".pdf"), notes=notes)


@app.post("/api/preview")
def preview(r: FinalRequest):
    """Pictures of the finished pages, and what hiring software can read in them. Only a PDF can be shown exactly as it will look."""
    data, notes = r.in_own_file()
    return {"pages": pictures(data) if r.file_name.lower().endswith(".pdf") else [], "notes": notes, "reading": check_file(r.file_name, data, r.final(), r.read)}


@app.post("/api/download/brief")
def download_brief(r: BriefRequest):
    return send_file(write_brief(r.job, r.research, match(r.resume, r.job, r.read).missing_must),
                     "Interview_brief", r.job.company or r.job.title)


@app.get("/api/site")
def about_site():
    return {"public": settings.PUBLIC, "source": settings.SOURCE}


@app.get("/api/sample")
def sample():
    return {"resume": demo.RESUME, "job": demo.JOB, "research": demo.RESEARCH, "plan": demo.PLAN, "letter": demo.LETTER}


@app.post("/api/try-check")
def try_check(r: CheckRequest):
    """Powers the live demo on the home page, using the sample resume line."""
    line = bullets_by_id(demo.RESUME)["E1.1"]
    return {"problems": problems(r.text[:400], line["context"], demo.RESUME, demo.JOB, line["text"])}


@app.api_route("/api/{path:path}", methods=["GET", "POST"])
def unknown(path: str):
    return JSONResponse({"error": "Not found."}, 404)


if SITE.exists():
    app.mount("/assets", StaticFiles(directory=SITE / "assets"), name="assets")

    @app.get("/{path:path}")
    def site(path: str):
        file = SITE / (path if path in OPEN_FILES and (SITE / path).exists() else "index.html")
        return FileResponse(file, headers={"Cache-Control": "no-cache"})


def reset_password(email: str):
    """For someone who forgot theirs. Only a person at this computer can do it."""
    from getpass import getpass
    try:
        account_api.store.set_password(email, getpass("New password: "))
        print("Done. Sign in with the new password.")
    except AccountError as e:
        print(e)


if __name__ == "__main__":
    import uvicorn
    if sys.argv[1:2] == ["reset-password"]:
        sys.exit(reset_password(sys.argv[2] if len(sys.argv) > 2 else input("Email: ")))
    if settings.problem():
        sys.exit(settings.problem())
    if settings.PUBLIC:
        uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 10000)), log_level="warning", server_header=False)
    else:
        print("Open http://localhost:8600 in your browser")
        uvicorn.run(app, host="127.0.0.1", port=8600, log_level="warning")
