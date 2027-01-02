export type Experience = { role: string; company: string; dates: string; bullets: string[] };
export type Project = { name: string; tech: string[]; dates: string; bullets: string[] };
export type Found = { link: string; name: string; about: string; tags: string[]; year: string };
export type Fit = { conditions: { condition: string; status: "met" | "not_met" | "check"; why: string }[] };
export type Tips = {
  checked: number; learn: string[];
  projects: (Found & { on_resume: boolean; shows: { skill: string; quote: string; new: boolean }[] })[];
};
export type Education = { degree: string; school: string; dates: string; details: string };
export type Resume = {
  name: string; email: string; phone: string; links: string[]; summary: string; skills: string[];
  experience: Experience[]; projects: Project[]; education: Education[]; extras: string[];
};
export type Job = {
  title: string; company: string; location: string; must_have: string[]; nice_to_have: string[];
  responsibilities: string[]; other_requirements: string[]; unclear: string[];
};
export type Research = {
  company_summary: string; role_insights: string[]; not_found: string[];
  company_work: { name: string; what_it_is: string; relevance_to_role: string; skills_used: string[]; source_url: string }[];
  project_matches: { project_name: string; company_work: string; connection: string; talking_point: string; strength: string; source_url: string }[];
  project_ideas: { title: string; what_to_build: string; why_it_interests_them: string; skills: string[] }[];
};
export type Plan = {
  summary: string; skills_order: string[]; project_order: string[];
  edits: { bullet_id: string; new_text: string; reason: string }[];
};
export type Match = {
  score: number; matched: string[]; related: string[]; close?: Record<string, string>; missing_must: string[]; missing_nice: string[]; text_similarity: number;
  quotes: Record<string, string>; to_read: number;
};
/** What the AI said about a long requirement, and the resume's words that prove it. */
export type Answer = { verdict: "yes" | "part" | "no"; quote?: string };
export type Answers = Record<string, Answer>;
/** What hiring software finds in the finished file. */
export type Reading = { ok: boolean; text: string }[];
export type Doubt = { sentence: string; problems: string[] };
export type Review = {
  summary: string[];
  edits: { id: string; where: string; before: string; after: string; reason: string; problems: string[] }[];
};
export type Settings = { provider: string; key: string; model: string; photoProvider: string; photoKey: string; photoModel: string; researchModel: string; baseUrl: string; searchKey: string; remember: boolean;
  /** Used when the main key has hit its limit. */
  backup?: { provider: string; key: string; model: string } | null };

export const PROVIDERS: { id: string; name: string; hint?: string }[] = [
  { id: "openrouter", name: "OpenRouter" },
  { id: "openai", name: "OpenAI" },
  { id: "gemini", name: "Google Gemini" },
  { id: "groq", name: "Groq" },
  { id: "claude", name: "Claude" },
  { id: "custom", name: "Another service" },
];

/** The key and model for photos. A second key is optional. */
export const forPhotos = (s: Settings): Settings => s.photoKey
  ? { ...s, provider: s.photoProvider, key: s.photoKey, baseUrl: "", model: s.photoModel, backup: null }
  : { ...s, model: s.photoModel || s.model, backup: null };  // the backup model may not see pictures
/** The main key, with the model chosen for research. */
export const forResearch = (s: Settings): Settings => ({ ...s, model: s.researchModel || s.model });

/** Work out the provider from the shape of the key. */
export function guessProvider(key: string): string {
  const k = key.trim();
  if (k.startsWith("sk-ant-")) return "claude";
  if (k.startsWith("sk-or-")) return "openrouter";
  if (k.startsWith("gsk_")) return "groq";
  if (k.startsWith("AIza")) return "gemini";
  if (k.startsWith("sk-")) return "openai";
  return "";
}

const keyHeaders = (s: Settings): Record<string, string> => ({
  "X-Provider": s.provider, "X-Api-Key": s.key.trim(), "X-Model": s.model, "X-Base-Url": s.baseUrl, "X-Search-Key": s.searchKey.trim(),
});

/** Whether this copy is on the internet, and where its source code is. */
export type Site = { public: boolean; source: string };

/** An error the server explained. */
export class Problem extends Error {
  constructor(message: string, public status: number) { super(message); }
}

async function send(path: string, init: RequestInit): Promise<Response> {
  let r: Response;
  try {
    r = await fetch(`/api/${path}`, init);
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    // Browsers refuse header values with unusual characters, for example a key pasted with curly quotes.
    if (e instanceof TypeError && /header|ISO-8859/i.test(e.message)) throw new Error("That key contains characters a key can't have. Copy it again.");
    throw new Error("The app isn’t answering. Wait a minute and try again. If you run it yourself, check that it’s still running.");
  }
  if (!r.ok) {
    const body = await r.json().catch(() => ({}));
    throw new Problem(typeof body.error === "string" ? body.error : "Something went wrong. Please try again.", r.status);
  }
  return r;
}

export async function post<T>(path: string, body: unknown, settings?: Settings, signal?: AbortSignal): Promise<T> {
  try {
    return await ask(path, body, settings, signal);
  } catch (e) {
    if (!(e instanceof Problem) || e.status !== 429 || !settings?.backup) throw e;
    try {
      return await ask(path, body, { ...settings, ...settings.backup, baseUrl: "" }, signal);
    } catch (b) {
      if (b instanceof Problem) throw new Problem(`${e.message} Your backup key didn’t work either: ${b.message}`, b.status);
      throw b;
    }
  }
}

async function ask<T>(path: string, body: unknown, settings?: Settings, signal?: AbortSignal): Promise<T> {
  const form = body instanceof FormData;
  const r = await send(path, {
    method: "POST", signal, body: form ? body : JSON.stringify(body),
    headers: { ...(form ? {} : { "Content-Type": "application/json" }), ...(settings ? keyHeaders(settings) : {}) },
  });
  return r.json();
}

export const get = async <T,>(path: string): Promise<T> => (await send(path, {})).json();

export const sample = async () =>
  (await send("sample", {})).json() as Promise<{ resume: Resume; job: Job; research: Research; plan: Plan; letter: string }>;

/** Saves a file and returns notes about anything that couldn't be changed in it. */
export async function download(path: string, body: unknown): Promise<string[]> {
  const r = await send(`download/${path}`, {
    method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" },
  });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await r.blob());
  a.download = /filename="(.+?)"/.exec(r.headers.get("content-disposition") ?? "")?.[1] ?? "resume.docx";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  return JSON.parse(decodeURIComponent(r.headers.get("x-notes") ?? "") || "[]");
}
