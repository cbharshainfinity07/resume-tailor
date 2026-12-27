import type { Answer, Answers, Fit, Job, Resume } from "./api";

/** Jobs the person has checked, kept in this browser so every tab can be compared in Results. The resume isn't stored here. */
export type Stage = "researched" | "tailored";
export type Checked = { id: string; job: Job; conditions?: Fit["conditions"] | null; basis?: number | null; stage?: Stage | null } & Partial<Read>;
/** The AI's answers about long requirements, without the words it quoted from the resume. */
type Read = { read: Record<string, Answer["verdict"]> | null; readBasis: number | null };

const NAME = "jobs", MOST = 200;
export const idOf = (j: Job) => `${j.company}|${j.title}`.toLowerCase().replace(/[^\p{L}\p{M}\p{N}|]/gu, "").slice(0, 400);
/** Marks which resume details an answer was based on, without storing them. */
export const mark = (s: string) => {
  let h = 7;
  for (const c of s) h = (Math.imul(h, 31) + c.charCodeAt(0)) | 0;
  return h;
};

/** Changes whenever the resume or the job's skills do, so old answers aren't used for new details. */
export const readBasis = (r: Resume, j: Job) =>
  mark(JSON.stringify([r.summary, r.skills, r.experience, r.projects, r.education, r.extras, j.must_have, j.nice_to_have]));
/** Answers kept for this job, when they are about this resume. */
export const keptAnswers = (c: Checked, r: Resume): Answers | undefined =>
  c.read && c.readBasis === readBasis(r, c.job) ? Object.fromEntries(Object.entries(c.read).map(([k, verdict]) => [k, { verdict }])) : undefined;

export function checkedJobs(): Checked[] {
  try {
    const found = JSON.parse(localStorage.getItem(NAME) ?? "[]");
    return Array.isArray(found) ? found : [];
  } catch {
    return [];
  }
}
export const writeJobs = (all: Checked[]) => {
  try { localStorage.setItem(NAME, JSON.stringify(all.slice(0, MOST))); } catch { /* storage is off or full */ }
};
export function keepJob(job: Job, extra: { conditions?: Fit["conditions"]; basis?: number; stage?: Stage } & Partial<Read> = {}): Checked {
  const id = idOf(job), all = checkedJobs(), old = all.find((x) => x.id === id);
  const same = old && JSON.stringify(old.job) === JSON.stringify(job) ? old : undefined;
  const answer = extra.conditions ? { conditions: extra.conditions, basis: extra.basis } : { conditions: same?.conditions, basis: same?.basis };
  const read = extra.read ? { read: extra.read, readBasis: extra.readBasis } : { read: same?.read, readBasis: same?.readBasis };
  const entry: Checked = { id, job, ...answer, ...read, stage: extra.stage ?? old?.stage };
  writeJobs([entry, ...all.filter((x) => x.id !== id)]);
  return entry;
}
export const dropJob = (id: string) => writeJobs(checkedJobs().filter((x) => x.id !== id));
export const forgetJobs = () => localStorage.removeItem(NAME);
