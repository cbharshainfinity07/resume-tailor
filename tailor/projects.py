"""Finds the person's own projects on GitHub or a website."""
import html
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import httpx

from .matching import NOT_SCORED, evidence, has_skill, match, resume_text
from .providers import AIError
from .schemas import Job, Project, Resume
from .sources import AGENT, _page, github_headers, public_only

GITHUB = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"  # reading files here doesn't use up the hourly lookups
README = 8000


def _api(client, path, given=None, **kw):
    """GitHub's answer. The person's browser may have asked already, because a hosted copy soon runs out of lookups."""
    if given and path in given:
        x = given[path]
        return httpx.Response(404) if x is None else httpx.Response(200, text=x) if isinstance(x, str) else httpx.Response(200, json=x)
    r = client.get(GITHUB + path, headers={**github_headers(), **kw.pop("headers", {})}, **kw)
    if r.status_code in (403, 429):
        raise AIError("GitHub allows only a few lookups an hour without signing in. Try again in an hour.")
    return r


def _github_path(link: str) -> list[str] | None:
    """["user"] or ["user", "repo"] when the link is GitHub or just a username."""
    link = link.strip().rstrip("/")
    if re.fullmatch(r"@?[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", link):
        return [link.lstrip("@")]
    parts = urlsplit(link if "://" in link else "https://" + link)
    if (parts.hostname or "").removeprefix("www.") != "github.com":
        return None
    path = [x for x in parts.path.split("/") if x][:2]
    if not path or not all(re.fullmatch(r"[\w.-]{1,100}", x) for x in path):
        raise AIError("That GitHub link has no username in it.")
    return path


def _entry(r: dict) -> dict:
    return {"link": r["html_url"], "name": r["name"], "about": r.get("description") or "",
            "tags": [x for x in [r.get("language"), *(r.get("topics") or [])[:5]] if x], "year": r["pushed_at"][:4]}


def find(link: str, transport=None, given: dict | None = None) -> list[dict]:
    """Public projects at a link, newest first. The person picks which ones to use."""
    if not link.strip():
        raise AIError("Paste a GitHub username, or a link to your projects.")
    path = _github_path(link)
    if not path:
        url = link.strip() if "://" in link else "https://" + link.strip()
        return [{"link": url, "name": urlsplit(url).hostname or url, "about": "Every project described on this page", "tags": [], "year": ""}]
    try:
        with httpx.Client(headers=AGENT, timeout=15, transport=transport or public_only()) as client:
            if len(path) == 2:
                r = _api(client, f"/repos/{path[0]}/{path[1]}", given)
                found = [r.json()] if r.is_success else []
            else:
                r = _api(client, f"/users/{path[0]}/repos", given, params={"per_page": 100, "sort": "pushed"})
                # Copies of other people's work and the profile page aren't the person's projects.
                found = [x for x in r.json() if not x["fork"] and x["name"].lower() != path[0].lower()] if r.is_success else []
        found = [_entry(x) for x in found]
    except (KeyError, TypeError, AttributeError, ValueError) as e:
        raise AIError("GitHub's answer couldn't be read. Try again.") from e
    except httpx.HTTPError as e:
        raise AIError("GitHub couldn't be reached. Check your connection and try again.") from e
    if not found:
        raise AIError("No public projects were found there. Check the spelling, and that the projects are public.")
    return found


def _plain(markdown: str) -> str:
    # Commands aren't worth reading, but the comments beside them often say what a test or script does.
    text = re.sub(r"(?s)```.*?```", lambda m: "\n".join(re.findall(r"\s#+ +(.+)", m[0])), markdown)
    text = re.sub(r"(?s)<!--.*?-->|<[^>]+>", " ", text)
    text = re.sub(r"(?m)^\s*[-*] \[ \].*$", "", text)  # plans that aren't built yet
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"[ \t\xa0]+", " ", re.sub(r"\n\s*\n+", "\n", html.unescape(text))).strip()[:README]


def collect(links: list[str], transport=None, given: dict | None = None) -> list[tuple[str, str]]:
    """What each project's own page says about it, and the address of its code."""
    out = []
    try:
        with httpx.Client(headers=AGENT, timeout=15, transport=transport or public_only()) as client:
            for link in links:
                path = _github_path(link)
                if path and len(path) == 2:
                    base = f"/repos/{path[0]}/{path[1]}"
                    r = _api(client, base, given)
                    if not r.is_success:
                        continue
                    repo = r.json()
                    languages = _api(client, base + "/languages", given)
                    readme = _api(client, base + "/readme", given, headers={"Accept": "application/vnd.github.raw+json"})
                    years = sorted({repo["created_at"][:4], repo["pushed_at"][:4]})
                    out.append(("\n".join([
                        f"Name: {repo['name']}", f"Description: {repo.get('description') or 'none'}", f"Dates: {' - '.join(years)}",
                        f"Languages: {', '.join(list(languages.json())[:6]) if languages.is_success else ''}",
                        f"Topics: {', '.join(repo.get('topics') or [])}", "README:", _plain(readme.text) if readme.is_success else "none"]), "github.com/" + "/".join(path)))
                elif not path:
                    out += [(f"{p['title']}\n{p['text']}", "") for p in _page(client, link if "://" in link else "https://" + link)]
    except (KeyError, TypeError, AttributeError, ValueError) as e:
        raise AIError("GitHub's answer couldn't be read. Try again.") from e
    except httpx.HTTPError as e:
        raise AIError("That page couldn't be reached. Check the link and try again.") from e
    if not out:
        raise AIError("That page couldn't be opened or has no text to read. Check the link.")
    return out


def _shown(text: str, skill: str) -> str:
    """The words in the text that show this skill, or an empty string."""
    for option in re.split(r"\s+or\s+", skill):
        if has_skill(text, option):
            return option
        if found := evidence(text, option):
            return found
    return ""


def _quote(text: str, term: str) -> str:
    for line in re.split(r"\n|(?<=[.!?])\s", text):
        line = re.sub(r"[*`#|>]+", " ", line)
        line = re.sub(r"\s+", " ", line).strip(" -")
        if has_skill(line, term):
            return line if len(line) <= 170 else line[:line.rfind(" ", 0, 170)] + "..."
    return ""


def suggest(link: str, resume: Resume, job: Job, judge=None, transport=None, given: dict | None = None, read: dict | None = None) -> dict:
    """Which of the person's public projects show what this job asks for, with the line that proves it.

    judge gets the new claims and returns the numbers of those whose line really proves the skill.
    """
    found = [f for f in find(link, transport, given) if f["year"]]
    if not found:
        raise AIError("Enter a GitHub username or a GitHub link here.")
    with httpx.Client(headers=AGENT, timeout=15, transport=transport or public_only()) as client, ThreadPoolExecutor(6) as pool:
        def page(f):
            for name in ("README.md", "readme.md"):
                try:
                    r = client.get(f"{RAW}/{'/'.join(_github_path(f['link']))}/HEAD/{name}")
                except httpx.HTTPError:
                    continue
                if r.is_success:
                    return _plain(r.text)
            return ""
        pages = list(pool.map(page, found[:30]))
    now = match(resume, job, read)
    missing = [*now.missing_must, *now.missing_nice, *now.related]
    whole, names = resume_text(resume).lower(), [_key(p.name) for p in resume.projects]
    out = []
    for f, text in zip(found, pages):
        about = f"{f['about']}\n{', '.join(f['tags'])}\n{text}"
        shows = []
        for skill in dict.fromkeys([*job.must_have, *job.nice_to_have]):
            if skill.strip().lower() in NOT_SCORED:
                continue
            if term := _shown(about, skill):
                tag = next((t for t in f["tags"] if has_skill(t, term)), "")
                quote = _quote(f"{f['about']}\n{text}", term) or (f"Tagged {tag} on GitHub" if tag else "")
                shows.append({"skill": skill, "quote": quote, "new": skill in missing})
        mine = _key(f["name"])
        on_resume = f["link"].lower().removeprefix("https://") in whole or any(n and (mine.startswith(n) or n.startswith(mine)) for n in names)
        if any(s["new"] for s in shows):
            out.append({**f, "on_resume": on_resume, "shows": shows, "intro": f"{f['about']} {text[:300]}".strip()})
    # A tag is the person's own statement about their project, so only quoted lines need judging.
    claims = [(f, s) for f in out for s in f["shows"] if s["new"] and not any(has_skill(t, s["skill"]) for t in f["tags"])]
    if judge and claims:
        kept = judge([{"number": i, "project": f["name"], "about": f["intro"], "skill": s["skill"], "line": s["quote"]} for i, (f, s) in enumerate(claims)])
        for i, (_, s) in enumerate(claims):
            s["new"] = s["proven"] = i in kept
        for f in out:
            f["shows"] = [s for s in f["shows"] if s.pop("proven", True)]
        out = [f for f in out if any(s["new"] for s in f["shows"])]
    proven = {s["skill"] for f in out for s in f["shows"] if s["new"]}
    weight = lambda f: sum((3 if s["new"] else 1) * (2 if s["skill"] in job.must_have else 1) for s in f["shows"])
    out.sort(key=lambda f: (f["on_resume"], -weight(f)))
    for f in out:
        del f["intro"]
        f["shows"].sort(key=lambda s: not s["new"])
    return {"checked": len(found[:30]), "projects": out[:6], "learn": [s for s in [*now.missing_must, *now.missing_nice] if s not in proven]}


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def keep_true(projects: list[Project], material: str, focus: list[str] = []) -> list[Project]:
    """Drop technologies, numbers and job skills the person's own page doesn't mention."""
    numbers = lambda s: set(re.findall(r"\d+(?:\.\d+)?", s.replace(",", "")))
    out = []
    for p in projects:
        p = p.model_copy(deep=True)
        p.tech = [t for t in dict.fromkeys(p.tech) if has_skill(material, t) or evidence(material, t)]
        p.bullets = [b for b in p.bullets if numbers(b) <= numbers(material)
                     and not any(has_skill(b, s) and not _shown(material, s) for s in focus)]
        if not numbers(p.dates) <= numbers(material):
            p.dates = ""
        if p.name.strip() and p.bullets:
            out.append(p)
    return out
