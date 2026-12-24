"""Finds public pages about a company, so research works with any AI provider.

Only the company name, the job title and the job's skills are ever searched, never the candidate.
"""
import ipaddress
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx

from . import settings
from .schemas import Job

AGENT = {"User-Agent": "Mozilla/5.0 (compatible; resume-tailor)"}
MAX_PAGE, MAX_TEXT = 1_500_000, 6000
USEFUL = ("engineering", "technolog", "research", "innovation", "product", "platform", "solution", "machine-learning",
          "artificial", "data", "blog", "case-stud", "about", "career", "autonom", "software")
DULL = ("privacy", "terms", "cookie", "login", "signin", "sign-in", "legal", "investor", "contact", "support", ".pdf")


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "form", "template"}

    def __init__(self):
        super().__init__()
        self.out, self.skip, self.title, self._in_title = [], 0, "", False
        self.links, self._href, self._letter = [], None, False

    def handle_starttag(self, tag, attrs):
        self.skip += tag in self.SKIP
        if tag not in ("span", "b", "i", "em", "strong"):
            self._letter = False
        self._in_title = tag == "title" and not self.title and not self.skip
        if tag == "a":
            self._href = dict(attrs).get("href")
            self.links.append([self._href or "", ""])

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        self._in_title = False
        if tag == "a":
            self._href = None

    def handle_data(self, data):
        if self._href:
            self.links[-1][1] += data
        if self._in_title:
            self.title += data
        elif not self.skip:
            # Animated headings put every letter in its own tag: join those letters back into words.
            if not (len(data) == 1 and self._letter):
                self.out.append(" ")
            self.out.append(data)
            self._letter = len(data) == 1 and not data.isspace()


def page_text(html: str) -> tuple[str, str, list]:
    p = _Text()
    p.feed(html)
    return p.title.strip(), re.sub(r"\s+", " ", "".join(p.out)).strip()[:MAX_TEXT], p.links


def github_headers() -> dict:
    return {"Authorization": f"Bearer {settings.GITHUB_TOKEN}"} if settings.GITHUB_TOKEN else {}


class _PublicOnly(httpcore.SyncBackend):
    """Checks the address actually being connected to. A website could answer the first check with a public address and
    then switch to a private one, so checking the name alone isn't enough."""

    def connect_tcp(self, host, port, **kw):
        try:
            found = [a[4][0] for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
        except (OSError, UnicodeError) as e:
            raise httpcore.ConnectError(str(e)) from e
        if not found or not all(ipaddress.ip_address(a.split("%")[0]).is_global for a in found):
            raise httpcore.ConnectError("Not a public address")
        return super().connect_tcp(found[0], port, **kw)


def public_only() -> httpx.HTTPTransport | None:
    """How to open links when the app is online. On this computer, httpx's own way also respects a proxy."""
    if not settings.PUBLIC:
        return None
    transport = httpx.HTTPTransport()
    transport._pool._network_backend = _PublicOnly()
    return transport


def is_public(url: str) -> bool:
    """Refuse addresses inside the person's own computer or network."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        found = socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError, ValueError):
        return False
    return bool(found) and all(ipaddress.ip_address(a[4][0].split("%")[0]).is_global for a in found)


def _page(client, url):
    for _ in range(4):  # follow a few redirects, checking each address
        if not is_public(url):
            return []
        with client.stream("GET", url) as r:
            if r.is_redirect:
                url = urljoin(url, r.headers["location"])
                continue
            if r.is_error or "html" not in r.headers.get("content-type", ""):
                return []
            data = b""
            for chunk in r.iter_bytes():
                data += chunk
                if len(data) > MAX_PAGE:
                    break
            title, text, links = page_text(data.decode(r.encoding or "utf-8", "replace"))
            return [{"url": url, "title": title, "text": text, "links": links}] if len(text) > 200 else []
    return []


def _site(client, url, skills):
    """A page plus the pages it links to that best fit the role."""
    first = _page(client, url)
    if not first:
        return []
    home = urlsplit(first[0]["url"]).hostname.removeprefix("www.")
    words = {w for s in skills for w in re.findall(r"[a-z]{4,}", s.lower())}
    scores = {}
    for href, label in first[0]["links"]:
        link = urljoin(first[0]["url"], href).split("#")[0]
        host = urlsplit(link).hostname or ""
        if link == first[0]["url"] or not (host == home or host.endswith("." + home)):
            continue
        text = f"{link} {label}".lower()
        score = 2 * sum(w in text for w in words) + sum(w in text for w in USEFUL) - 3 * any(w in text for w in DULL)
        if score > 0:
            scores[link] = max(score, scores.get(link, 0))
    best = sorted(scores, key=scores.get, reverse=True)[:5]
    with ThreadPoolExecutor(5) as pool:
        return first + [p for pages in pool.map(lambda u: _quiet(_page, client, u), best) for p in pages]


def company_site(client, job: Job) -> str:
    """The company's own website, when a likely address opens and its page fits both the name and the job."""
    name = re.sub(r"\b(pvt|private|ltd|limited|inc|llp|llc|corp|gmbh)\b\.?|\(.*?\)", "", job.company.lower())
    slug = re.sub(r"[^a-z0-9]", "", name)
    if len(slug) < 3:
        return ""
    words = set(re.findall(r"[a-z]{5,}", " ".join([job.title, *job.responsibilities, *job.must_have, *job.nice_to_have]).lower()))

    def look(end):
        for p in _quiet(_page, client, f"https://www.{slug}.{end}") or _quiet(_page, client, f"https://{slug}.{end}"):
            text = f"{p['title']} {p['text']}".lower()
            shared = sum(w[:6] in text for w in words)
            if slug in re.sub(r"[^a-z0-9]", "", text) and shared >= 2:
                return shared, p["url"]
        return 0, ""
    ends = ("com", "in", "ai", "io", "tech", "co", "co.in")
    with ThreadPoolExecutor(7) as pool:
        return max(pool.map(look, ends), key=lambda x: x[0])[1]


def _github(client, company):
    slug = re.sub(r"[^a-z0-9]", "", company.lower())
    orgs = client.get("https://api.github.com/search/users",
                      params={"q": f"{company} type:org", "per_page": 5}, headers=github_headers()).json().get("items") or []
    # Only accept an organisation whose name closely follows the company's.
    org = next((o["login"] for o in orgs if re.sub(r"[^a-z0-9]", "", o["login"].lower()).startswith(slug)
                or (len(o["login"]) > 3 and slug.startswith(o["login"].lower()))), None)
    if not org:
        return []
    repos = client.get("https://api.github.com/search/repositories",
                       params={"q": f"org:{org}", "sort": "stars", "per_page": 12}, headers=github_headers()).json().get("items") or []
    return [{"url": r["html_url"], "title": f"GitHub: {r['full_name']}",
             "text": f"{r['description']} (language: {r.get('language')}, stars: {r['stargazers_count']}, "
                     f"topics: {', '.join(r.get('topics') or [])})"} for r in repos if r.get("description")]


def _news(client, company):
    hits = client.get("https://hn.algolia.com/api/v1/search",
                      params={"query": company, "tags": "story", "hitsPerPage": 10}).json()["hits"]
    links = [h["url"] for h in hits if h.get("url") and company.split()[0].lower() in (h.get("title") or "").lower()]
    return [page for link in links[:3] for page in _quiet(_page, client, link)]


def _tavily(client, key, query):
    r = client.post("https://api.tavily.com/search", headers={"Authorization": f"Bearer {key}"},
                    json={"query": query, "max_results": 5, "search_depth": "advanced"}, timeout=30)
    r.raise_for_status()
    return [{"url": x["url"], "title": x.get("title", ""), "text": (x.get("content") or "")[:MAX_TEXT]}
            for x in r.json().get("results", [])]


def _quiet(fn, *args):
    """One source failing must not stop the others."""
    try:
        return fn(*args)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return []


def gather(job: Job, links: list[str], search_key: str = "") -> list[dict]:
    company, skills = job.company.strip(), [*job.must_have, *job.nice_to_have]
    with httpx.Client(headers=AGENT, timeout=15, transport=public_only()) as client, ThreadPoolExecutor(8) as pool:
        if company and not links:
            links = [x for x in [company_site(client, job)] if x]
        jobs = [pool.submit(_quiet, _site, client, u if "://" in u else f"https://{u}", skills) for u in links[:6]]
        if company:
            if search_key:
                for q in (f"{company} {job.title} team projects", f"{company} engineering blog {' '.join(skills[:3])}",
                          f"{company} products using {' '.join(skills[:2])}"):
                    jobs.append(pool.submit(_quiet, _tavily, client, search_key, q))
            jobs.append(pool.submit(_quiet, _github, client, company))
            jobs.append(pool.submit(_quiet, _news, client, company))
        pages = [p for j in jobs for p in j.result()]
    return list({p["url"]: {k: p[k] for k in ("url", "title", "text")} for p in pages}.values())
