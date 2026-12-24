import type { Fit, Job } from "./api";

/** Jobs the person has checked, kept in this browser so every tab can be compared in Results. The resume isn't stored here. */
export type Stage = "researched" | "tailored";
export type Checked = { id: string; job: Job; conditions?: Fit["conditions"] | null; basis?: number | null; stage?: Stage | null };

const NAME = "jobs", MOST = 200;
export const idOf = (j: Job) => `${j.company}|${j.title}`.toLowerCase().replace(/[^\p{L}\p{M}\p{N}|]/gu, "").slice(0, 400);
/** Marks which resume details an answer was based on, without storing them. */
export const mark = (s: string) => {
  let h = 7;
  for (const c of s) h = (Math.imul(h, 31) + c.charCodeAt(0)) | 0;
  return h;
};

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
export function keepJob(job: Job, extra: { conditions?: Fit["conditions"]; basis?: number; stage?: Stage } = {}): Checked {
  const id = idOf(job), all = checkedJobs(), old = all.find((x) => x.id === id);
  const answer = extra.conditions ? { conditions: extra.conditions, basis: extra.basis }
    : old && JSON.stringify(old.job) === JSON.stringify(job) ? { conditions: old.conditions, basis: old.basis } : {};
  const entry: Checked = { id, job, ...answer, stage: extra.stage ?? old?.stage };
  writeJobs([entry, ...all.filter((x) => x.id !== id)]);
  return entry;
}
export const dropJob = (id: string) => writeJobs(checkedJobs().filter((x) => x.id !== id));
export const forgetJobs = () => localStorage.removeItem(NAME);
