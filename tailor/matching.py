"""Match score between a resume and a job. Runs locally, no AI call."""
import re
from dataclasses import dataclass

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .schemas import Job, Resume

ALIASES = [
    {"machine learning", "ml"},
    {"artificial intelligence", "ai"},
    {"natural language processing", "nlp"},
    {"large language models", "large language model", "llm", "llms"},
    {"generative ai", "genai", "gen ai"},
    {"scikit-learn", "sklearn", "scikit learn"},
    {"pytorch", "torch"},
    {"javascript", "js"},
    {"typescript", "ts"},
    {"postgresql", "postgres"},
    {"kubernetes", "k8s"},
    {"amazon web services", "aws"},
    {"google cloud platform", "google cloud", "gcp"},
    {"microsoft azure", "azure"},
    {"computer vision", "cv models"},
    {"ci/cd", "cicd", "continuous integration"},
    {"power bi", "powerbi"},
    {"retrieval-augmented generation", "retrieval augmented generation", "rag"},
    {"time series", "time-series"},
    {"object-oriented programming", "object oriented programming", "oop"},
    {"data structures & algorithms", "data structures and algorithms", "dsa"},
    {"react", "react.js", "reactjs"},
    {"node", "node.js", "nodejs"},
    {"rest api", "restful api"},
    {"fastapi", "fast api"},
]
# A general skill on the left is shown by any of the specific ones on the right, but never the other way round.
SHOWN_BY = {
    "database": ["SQL", "PostgreSQL", "MySQL", "SQLite", "MongoDB"],
    "nosql": ["MongoDB", "Cassandra", "DynamoDB"],
    "vector database": ["Qdrant", "Pinecone", "Weaviate", "Milvus", "ChromaDB", "pgvector", "FAISS"],
    "ci/cd": ["GitHub Actions", "GitLab CI", "Jenkins", "CircleCI"],
    "frontend development": ["React", "Angular", "Vue"],
    "backend development": ["FastAPI", "Django", "Flask", "Node.js", "Express.js", "Spring Boot"],
    "cloud deployment": ["AWS", "Azure", "Google Cloud", "Vercel", "Render"],
    "ai framework": ["LangChain", "LangGraph", "LlamaIndex", "PyTorch", "TensorFlow"],
    "ai agent": ["AI voice agent"],
    "llm agent": ["AI agent", "AI voice agent"],
    "agentic ai": ["AI agent", "AI voice agent"],
    "github project": ["GitHub"],
    "api": ["REST API", "LLM API"],
    "ai-powered application development": ["LLM applications", "RAG"],
    "ai tool": ["LLM APIs", "Prompt engineering", "LLM applications", "LangChain"],
    "llm": ["LLM applications", "RAG"],
    "genai application": ["LLM applications", "RAG"],
    "llm-based application": ["LLM applications", "RAG"],
    "llm-powered application": ["LLM applications", "RAG"],
    "generative ai application": ["LLM applications", "RAG"],
}
# Nearly every posting asks for these and a resume can't show them by listing a word, so they don't affect the score.
NOT_SCORED = {"problem-solving", "problem solving", "debugging", "communication", "teamwork", "analytical thinking",
              "analytical skills", "communication skills", "problem-solving skills", "software development workflows", "curiosity", "attention to detail"}
# Names that are also ordinary letters or words: match these with exact case.
CASE_SENSITIVE = {"R", "C", "Go"}
STOP = {"and", "or", "of", "the", "in", "with", "for", "to", "a", "an", "using", "skills", "experience", "knowledge"}

MUST_WEIGHT, NICE_WEIGHT, TEXT_WEIGHT = 0.70, 0.15, 0.15


def resume_text(resume: Resume) -> str:
    """All career content, without contact details."""
    parts = [resume.summary, ", ".join(resume.skills)]
    for e in resume.experience:
        parts += [e.role, e.company, e.dates, *e.bullets]
    for p in resume.projects:
        parts += [p.name, ", ".join(p.tech), p.dates, *p.bullets]
    for ed in resume.education:
        parts += [ed.degree, ed.school, ed.dates, ed.details]
    return "\n".join(x for x in [*parts, *resume.extras] if x)


def _contains(text: str, term: str, flags=re.IGNORECASE) -> bool:
    term = re.sub(r"(\\[ -])+", lambda _: r"[\s-]+", re.escape(term))  # "tool calling" and "tool-calling" are the same
    return re.search(rf"(?<![\w+#]){term}(?![\w+#&])", text, flags) is not None


def _forms(term: str) -> set[str]:
    """Singular and plural, so "AI agent" finds "AI agents"."""
    if term.endswith(("ss", "us", "is", ".js")) or len(term) < 4:
        return {term}
    return {term, term[:-1]} if term.endswith("s") else {term, term + "s"}


def evidence(text: str, skill: str) -> str:
    """The specific skill on the resume that shows this general one, if there is one."""
    for form in _forms(skill.strip().lower()):
        for specific in SHOWN_BY.get(form, []):
            if has_skill(text, specific):
                return specific
    return ""


def has_skill(text: str, skill: str) -> bool:
    skill = skill.strip()
    if not skill:
        return False
    if skill in CASE_SENSITIVE:
        return _contains(text, skill, 0)
    names = _forms(skill)
    for group in ALIASES:
        if group & {n.lower() for n in names}:
            names |= {f for n in group for f in _forms(n)}
    return any(_contains(text, n) for n in names)


def _known(skill: str) -> bool:
    forms = {f.lower() for f in _forms(skill.strip().lower())}
    return any(forms & group for group in ALIASES) or bool(forms & SHOWN_BY.keys())


def split_list(skill: str) -> list[str]:
    """"REST APIs, SQL and Git" is three skills. "React, Node.js or FastAPI" is one, with a choice."""
    if re.search(r"\bor\b|[()]", skill) or _known(skill):
        return [skill]
    if "," in skill:
        return [x for part in skill.split(",") for x in split_list(re.sub(r"^\s*and\s+", "", part).strip()) if x] if not \
            re.search(r",[^,]*\sand\s[^,]*$", skill) else split_list(re.sub(r"\s+and\s+(?=[^,]*$)", ", ", skill))
    both = re.split(r"\s+and\s+", skill)
    return both if len(both) == 2 and all(map(_known, both)) else [skill]


# Words before the skill itself: "Strong hands-on experience with Python" asks for Python.
LEVEL = re.compile(r"^((an?|some|any|prior|similar|other|modern|basic|good|strong|solid|deep|working|practical|hands-on|demonstrated|proven|"
                   r"(?:previous\s+)?experience\s+(?:with|in|of|using|building|working\s+with)|(?:exposure|introduction)\s+to|"
                   r"(?:familiarity|comfort|familiar|comfortable)\s+with|(?:proficiency|expertise|background|proficient|skilled|experienced)\s+in|"
                   r"(?:knowledge|understanding|grasp|command)\s+of)\s+)+", re.I)
FILLER = re.compile(r"\s+(tools and apis|concepts?|fundamentals|basics|knowledge|principles|awareness)$", re.I)


def choices(skill: str) -> list[str]:
    """The skills that would each satisfy this one."""
    inside = re.findall(r"\((?:e\.g\.,?|such as|like)?\s*([^)]*)\)", skill)
    main = re.sub(r"\([^)]*\)", " ", skill)
    parts = re.split(r"\s*,\s*(?:or\s+)?|\s+or\s+", main) if re.search(r"\bor\b", main) else [main]
    parts += [x for group in inside for x in re.split(r"\s*,\s*|\s+or\s+", group)]
    out = []
    for p in parts:
        halves = re.split(r"\s*/\s*", p.strip())
        if len(halves) > 1 and (" / " in p or all(len(h) > 2 for h in halves)) and not _known(p):  # not CI/CD, AI/ML or UI/UX
            tail = halves[-1].split(" ", 1)
            # "workflow/process automation" shares its last word, while "Excel/Google Sheets" doesn't.
            if len(tail) == 2 and halves[-1].islower():
                halves = [f"{h} {tail[1]}" for h in halves[:-1]] + [halves[-1]]
            out += halves
        else:
            out.append(p)
    return [x for p in out if (x := FILLER.sub("", LEVEL.sub("", p.strip())).strip())] or [skill]


def _related(text: str, skill: str) -> bool:
    """Every main word of a multi-word skill appears in one line, though not as one phrase."""
    words = [w for w in re.findall(r"[A-Za-z][\w+#]*", skill) if w.lower() not in STOP]
    return len(words) > 1 and any(all(any(_contains(line, f) for f in _forms(w)) for w in words) for line in text.splitlines())


@dataclass
class Match:
    score: int
    matched: list[str]
    related: list[str]
    missing_must: list[str]
    missing_nice: list[str]
    text_similarity: float


def match(resume: Resume, job: Job) -> Match:
    text = resume_text(resume)
    matched, related = [], []

    def coverage(skills):
        got, missing = 0.0, []
        for s in skills:
            options = choices(s)  # "LangChain or LangGraph" needs only one of them
            shown = next((o for o in options if has_skill(text, o)), "") or \
                next((e for o in options if (e := evidence(text, o))), "")
            if shown:
                got += 1
                matched.append(s if shown == s else f"{s} ({shown})")
            elif any(_related(text, o) for o in options):
                got += 0.5
                related.append(s)
            else:
                missing.append(s)
        return (got / len(skills) if skills else None), missing

    split = lambda skills: list(dict.fromkeys(x for s in skills for x in split_list(s)))
    musts = split(job.must_have)
    must, missing_must = coverage([s for s in musts if s.strip().lower() not in NOT_SCORED])
    nice, missing_nice = coverage([s for s in split(job.nice_to_have) if s not in musts and s.strip().lower() not in NOT_SCORED])

    job_text = " ".join([job.title, *job.must_have, *job.nice_to_have, *job.responsibilities])
    try:
        vectors = TfidfVectorizer(stop_words="english").fit_transform([text, job_text])
        similarity = float(cosine_similarity(vectors[0], vectors[1])[0, 0])
    except ValueError:  # nothing left after stop words
        similarity = 0.0

    # Cosine similarity between a resume and a posting rarely passes 0.5.
    parts = [(must, MUST_WEIGHT), (nice, NICE_WEIGHT), (min(similarity / 0.5, 1.0), TEXT_WEIGHT)]
    used = [(v, w) for v, w in parts if v is not None]
    score = round(100 * sum(v * w for v, w in used) / sum(w for _, w in used))
    return Match(score, matched, related, missing_must, missing_nice, similarity)
