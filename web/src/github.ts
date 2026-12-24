/** What GitHub answered, by address. The server uses these answers instead of asking again. */
export type Answers = Record<string, unknown>;

const API = "https://api.github.com";
const KEEP = ["name", "html_url", "description", "language", "topics", "fork", "pushed_at", "created_at"];

/** The username, or the username and project, when the link is GitHub's. */
function owner(link: string): string[] | null {
  const text = link.trim().replace(/\/+$/, "");
  if (/^@?[A-Za-z0-9][A-Za-z0-9-]{0,38}$/.test(text)) return [text.replace("@", "")];
  try {
    const url = new URL(text.includes("://") ? text : `https://${text}`);
    if (url.hostname.replace(/^www\./, "") !== "github.com") return null;
    const path = url.pathname.split("/").filter(Boolean).slice(0, 2);
    return path.length && path.every((x) => /^[\w.-]{1,100}$/.test(x)) ? path : null;
  } catch {
    return null;
  }
}

const small = (r: Record<string, unknown>) => Object.fromEntries(KEEP.map((k) => [k, r[k]]));

/** Asks GitHub from this browser. A hosted copy shares its address with many other sites, which use up GitHub's hourly limit. */
async function ask(into: Answers, path: string, query: string, signal?: AbortSignal, plain = false) {
  try {
    const r = await fetch(`${API}${path}${query}`, { signal, credentials: "omit", headers: { Accept: plain ? "application/vnd.github.raw+json" : "application/vnd.github+json" } });
    if (r.status === 404) into[path] = null;
    if (!r.ok) return; // left out, so the server tries instead
    const data = plain ? (await r.text()).slice(0, 100_000) : await r.json();
    into[path] = Array.isArray(data) ? data.map(small) : !plain && "html_url" in data ? small(data) : data;
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
  }
}

/** The projects at a link. */
export async function lookUp(link: string, signal?: AbortSignal): Promise<Answers> {
  const at = owner(link), out: Answers = {};
  if (at?.length === 2) await ask(out, `/repos/${at.join("/")}`, "", signal);
  else if (at) await ask(out, `/users/${at[0]}/repos`, "?per_page=100&sort=pushed", signal);
  return out;
}

/** What each chosen project's page says. */
export async function readPages(links: string[], signal?: AbortSignal): Promise<Answers> {
  const out: Answers = {};
  await Promise.all(links.flatMap((link) => {
    const at = owner(link);
    if (at?.length !== 2) return [];
    const base = `/repos/${at.join("/")}`;
    return [ask(out, base, "", signal), ask(out, `${base}/languages`, "", signal), ask(out, `${base}/readme`, "", signal, true)];
  }));
  return out;
}
