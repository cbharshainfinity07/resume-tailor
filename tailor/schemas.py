"""Shapes of the data passed between the app, the AI calls and the Word export."""
from typing import Literal

from pydantic import BaseModel


class Experience(BaseModel):
    role: str
    company: str
    dates: str
    bullets: list[str]


class Project(BaseModel):
    name: str
    tech: list[str]
    dates: str
    bullets: list[str]


class Projects(BaseModel):
    projects: list[Project]


class Proofs(BaseModel):
    proven: list[int]


class Education(BaseModel):
    degree: str
    school: str
    dates: str
    details: str


class Resume(BaseModel):
    name: str
    email: str
    phone: str
    links: list[str]
    summary: str
    skills: list[str]
    experience: list[Experience]
    projects: list[Project]
    education: list[Education]
    extras: list[str]  # certifications, awards, publications


class Job(BaseModel):
    title: str
    company: str
    location: str
    must_have: list[str]  # short skill names
    nice_to_have: list[str]
    responsibilities: list[str]
    other_requirements: list[str]  # years of experience, degree, visa...
    unclear: list[str]  # anything that could not be read in a photo


class Condition(BaseModel):
    condition: str
    status: Literal["met", "not_met", "check"]
    why: str


class Fit(BaseModel):
    conditions: list[Condition]


class Answer(BaseModel):
    """What the AI says about one requirement."""
    verdict: Literal["yes", "part", "no"]
    quote: str = ""  # the words of the resume that prove it


class NumberedAnswer(Answer):
    number: int


class Answers(BaseModel):
    answers: list[NumberedAnswer]


class CompanyWork(BaseModel):
    name: str
    what_it_is: str
    relevance_to_role: str
    skills_used: list[str]
    source_url: str


class ProjectMatch(BaseModel):
    project_name: str  # must be one of the candidate's projects
    company_work: str
    connection: str
    talking_point: str
    strength: str  # strong, medium or weak
    source_url: str


class ProjectIdea(BaseModel):
    title: str
    what_to_build: str
    why_it_interests_them: str
    skills: list[str]


class Research(BaseModel):
    company_summary: str
    role_insights: list[str]
    company_work: list[CompanyWork]
    project_matches: list[ProjectMatch]
    project_ideas: list[ProjectIdea]
    not_found: list[str]


class Letter(BaseModel):
    """The body of a cover letter. The app adds the greeting and the name."""
    paragraphs: list[str]


class Mended(BaseModel):
    id: str
    text: str


class Mends(BaseModel):
    lines: list[Mended]


class BulletEdit(BaseModel):
    bullet_id: str
    new_text: str
    reason: str


class TailorPlan(BaseModel):
    summary: str
    skills_order: list[str]
    project_order: list[str]
    edits: list[BulletEdit]
