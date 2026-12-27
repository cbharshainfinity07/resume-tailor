"""The web addresses for accounts and saved work."""
import base64
import binascii
import os
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Depends, Request, Response
from pydantic import BaseModel, Field

from tailor import settings
from tailor.accounts import DAYS, AccountError, Accounts, Limiter
from tailor.database import database
from tailor.schemas import Job, Research, Resume, TailorPlan

COOKIE, MAX_FILE = "resume_tailor", settings.MAX_FILE
store = Accounts(database(settings.DATABASE_URL, Path(os.environ.get("RESUME_TAILOR_DATA") or Path(__file__).parent.parent / "data")))
guesses, visits = Limiter(8, 900), Limiter(40, 900)
anywhere = Limiter(50, 900)  # wrong passwords for one account, however many places they come from


def visitor(request: Request) -> str:
    """The visitor's address. Online, Cloudflare writes this header itself, so a visitor can't fake it."""
    real = request.headers.get("cf-connecting-ip") if settings.PUBLIC else ""
    return real or (request.client.host if request.client else "")


def private(response: Response):
    response.headers["Cache-Control"] = "no-store"


api = APIRouter(prefix="/api/account", dependencies=[Depends(private)])
Token = Annotated[str, Cookie(alias=COOKIE)]


def signed_in(token: Token = "") -> dict:
    user = store.who(token)
    if not user:
        raise AccountError("You’re signed out. Sign in again to keep saving.", 401)
    return user


Person = Annotated[dict, Depends(signed_in)]


class Login(BaseModel):
    email: str = Field(max_length=300)
    password: str = Field(max_length=1000)


class Password(BaseModel):
    password: str = Field(max_length=1000)


class NewPassword(Password):
    new: str = Field(max_length=1000)


class Mine(BaseModel):
    """The browser says whose work it's sending, so a tab left open can't save into the next person's account."""
    user: int


JobId = Annotated[str, Field(min_length=1, max_length=400, pattern=r"^[^\x00]+$")]


class OneJob(Mine):
    id: JobId


class Rename(OneJob):
    to: JobId


class SavedResume(BaseModel):
    resume: Resume
    read: Resume | None = None
    missed: list[str] | None = None


class SavedJob(BaseModel):
    id: JobId
    job: Job
    conditions: list[dict] | None = Field(None, max_length=100)
    basis: int | None = None
    read: dict[str, Literal["yes", "part", "no"]] | None = Field(None, max_length=100)
    readBasis: int | None = None


class SavedWork(SavedResume):
    links: list[str] = []
    research: Research | None = None
    plan: TailorPlan | None = None
    accepted: list[str] | None = None
    useSummary: bool | None = None
    show: list[str] | None = None
    letter: str | None = Field(None, max_length=12000)
    tips: dict | None = None
    fit: dict | None = None
    proof: dict | None = None


class Save(Mine):
    newest: bool  # this is now the person's main resume
    resume: SavedResume
    job: SavedJob | None = None
    work: SavedWork | None = None
    file: str = Field("", max_length=100, pattern=r"^[^\x00]*$")
    file_name: str = Field("", max_length=300, pattern=r"^[^\x00]*$")
    file_data: str = Field("", max_length=MAX_FILE * 4 // 3 + 4)


class Jobs(Mine):
    jobs: list[SavedJob] = Field(max_length=200)


def same(user: dict, sent: Mine):
    if sent.user != user["id"]:
        raise AccountError("Another account is signed in now. Reload this page.", 409)


def out(saved: dict | None) -> dict | None:
    if saved and saved["file"]:
        saved["file"]["data"] = base64.b64encode(saved["file"]["data"]).decode()
    return saved


def remember(request: Request, response: Response, token: str):
    response.set_cookie(COOKIE, token, max_age=DAYS * 86400, httponly=True, samesite="strict", secure=settings.PUBLIC or request.url.scheme == "https", path="/api")


@api.get("")
def account(token: Token = ""):
    return {"user": store.who(token)}


@api.post("/enter/{way}")
def enter(way: Literal["signup", "signin"], r: Login, request: Request, response: Response, token: Token = ""):
    place, email = visitor(request), r.email.strip().lower()
    who = f"{place} {email}"
    visits.check(place)
    guesses.check(who)
    anywhere.check(email)
    visits.add(place)
    try:
        user, new = (store.sign_up if way == "signup" else store.sign_in)(r.email, r.password)
    except AccountError as e:
        if e.status == 403:
            guesses.add(who)
            anywhere.add(email)
        raise
    guesses.clear(who)
    if token:
        store.sign_out(token)
    remember(request, response, new)
    return user


@api.post("/session/end")
def sign_out(response: Response, token: Token = ""):
    if token:
        store.sign_out(token)
    response.delete_cookie(COOKIE, path="/api")
    return {}


def confirm(user: dict, password: str):
    key = f"confirm {user['id']}"
    guesses.check(key)
    try:
        store.confirm(user["id"], password)
    except AccountError:
        guesses.add(key)
        raise
    guesses.clear(key)


@api.post("/password/change")
def change_password(user: Person, r: NewPassword, token: Token = ""):
    confirm(user, r.password)
    store.set_password(user["email"], r.new, keep=token)
    return {}


@api.post("/delete/everything")
def delete_account(user: Person, r: Password, response: Response):
    confirm(user, r.password)
    store.delete(user["id"])
    response.delete_cookie(COOKIE, path="/api")
    return {}


@api.get("/jobs")
def jobs(user: Person):
    return store.jobs(user["id"])


@api.get("/resume")
def latest_resume(user: Person):
    return out(store.resume(user["id"]))


@api.post("/work/save")
def save(user: Person, r: Save):
    same(user, r)
    try:
        data = base64.b64decode(r.file_data, validate=True)
    except binascii.Error as e:
        raise AccountError("Your original file couldn’t be saved. Upload it again.") from e
    if len(data) > MAX_FILE:
        raise AccountError("That file is over 10 MB. Please use a smaller one.")
    done = store.save(user["id"], r.resume.model_dump(), r.newest, r.job and r.job.model_dump(), r.work and r.work.model_dump(),
                      r.file, r.file_name, data)
    return {"need_file": not done}


@api.post("/work/open")
def open_work(user: Person, r: OneJob):
    same(user, r)
    return out(store.work(user["id"], r.id))


@api.post("/jobs/add")
def add_jobs(user: Person, r: Jobs):
    same(user, r)
    store.add_jobs(user["id"], [j.model_dump() for j in r.jobs])
    return {}


@api.post("/jobs/rename")
def rename_job(user: Person, r: Rename):
    same(user, r)
    store.rename_job(user["id"], r.id, r.to)
    return {}


@api.post("/jobs/remove")
def remove_job(user: Person, r: OneJob):
    same(user, r)
    store.remove_job(user["id"], r.id)
    return {}
