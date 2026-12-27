import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { get, post, Problem, type Resume } from "./api";
import { checkedJobs, dropJob, forgetJobs, idOf, keepJob, mark, writeJobs, type Checked } from "./jobs";
import type { Work } from "./store";

export type User = { id: number; email: string };
type SavedResume = Pick<Work, "read" | "missed" | "file"> & { resume: Resume };
type SavedWork = SavedResume & Pick<Work, "links" | "research" | "plan" | "accepted" | "useSummary" | "show" | "tips" | "fit" | "proof" | "letter">;
/** What this tab last saved, and for whom. */
type Synced = { owner: number; work: string; resume: string };

const SYNCED = "synced";   // in this tab
const WHO = "account";     // in every tab: who is signed in
const OWNER = "owner";     // in every tab: whose jobs the list holds

const tag = (s: string) => `${s.length}.${mark(s)}`;
const fileTags = new WeakMap<object, string>();
const fileTag = (f: Work["file"]) => {
  if (!f) return "";
  if (!fileTags.has(f)) fileTags.set(f, tag(f.name + f.data));
  return fileTags.get(f)!;
};
const workTag = ({ step: _, isSample: __, file, ...rest }: Work) => tag(JSON.stringify(rest) + fileTag(file));
const resumeTag = (w: Work) => tag(JSON.stringify(w.resume));
const synced = (): Synced | null => {
  try { return JSON.parse(sessionStorage.getItem(SYNCED) ?? "null"); } catch { return null; }
};

export type AccountStore = ReturnType<typeof useAccount>;

/** Signing in, and keeping this tab's work saved in the account while signed in. */
export function useAccount(work: Work, setWork: (w: Work) => void, empty: Work, stop: () => void) {
  const [user, setUserState] = useState<User | null>(null);
  const [saving, setSaving] = useState<"saved" | "saving" | "failed">("saved");
  const [why, setWhy] = useState("");
  const [panel, setPanel] = useState<"" | "signup" | "signin">("");
  const who = useRef<User | null>(null);
  const now = useRef(work);
  now.current = work;
  const here = useRef(false);  // the person signed in from this tab, so its resume is the one they're using
  const line = useRef<Promise<unknown>>(Promise.resolve());  // one save at a time

  const setUser = useCallback((u: User | null) => { who.current = u; setUserState(u); }, []);
  const replace = useCallback((w: Work) => { stop(); now.current = w; setWork(w); }, [setWork, stop]);
  /** Shows work that came from the account, and notes that it's already saved. */
  const adopt = useCallback((w: Work, owner: number) => {
    replace(w);
    sessionStorage.setItem(SYNCED, JSON.stringify({ owner, work: workTag(w), resume: resumeTag(w) } satisfies Synced));
  }, [replace]);

  const saveOnce = useCallback(async (): Promise<boolean> => {
    const u = who.current, w = now.current;
    if (!u || w.isSample || !w.resume) return true;
    const last = synced(), mine = last?.owner === u.id;
    const next: Synced = { owner: u.id, work: workTag(w), resume: resumeTag(w) };
    if (mine && last.work === next.work) return true;
    setSaving("saving");
    const { read, missed, links, research, plan, accepted, useSummary, show, tips, fit, proof, letter } = w;
    const resume = { resume: w.resume, read, missed };
    const stage = plan ? "tailored" as const : research ? "researched" as const : undefined;
    const body = {
      user: u.id, newest: mine ? last.resume !== next.resume : here.current, resume, job: w.job ? keepJob(w.job, { stage }) : null,
      work: stage && w.job ? { ...resume, links, research, plan, accepted, useSummary, show, tips, fit, proof, letter } : null,
      file: fileTag(w.file), file_name: w.file?.name ?? "",
    };
    try {
      const r = await post<{ need_file: boolean }>("account/work/save", body);
      if (r.need_file && w.file) await post("account/work/save", { ...body, file_data: w.file.data });
      if (who.current?.id === u.id) sessionStorage.setItem(SYNCED, JSON.stringify(next));
      setSaving("saved");
      return true;
    } catch (e) {
      if (e instanceof Problem && e.status === 401) setUser(null);
      setWhy((e as Error).message);
      setSaving("failed");
      return false;
    }
  }, [setUser]);
  const inLine = useCallback(<T,>(what: () => Promise<T>): Promise<T> => {
    const mine = line.current.then(what);
    line.current = mine.catch(() => {});
    return mine;
  }, []);
  const saveNow = useCallback(() => inLine(saveOnce), [inLine, saveOnce]);

  const pullJobs = useCallback(async () => {
    writeJobs(await get<Checked[]>("account/jobs"));
    return checkedJobs();
  }, []);

  /** Someone is signed in: bring their saved work here, and keep anything this browser already had. */
  const arrive = useCallback(async (u: User, fromHere: boolean) => {
    const last = synced();
    if (last && last.owner !== u.id) {  // another person's work was left in this tab
      sessionStorage.removeItem(SYNCED);
      replace(empty);
    }
    const owner = localStorage.getItem(OWNER), before = checkedJobs();
    if (before.length && (!owner || (fromHere && owner === String(u.id)))) await post("account/jobs/add", { user: u.id, jobs: before });
    const jobs = await pullJobs();
    localStorage.setItem(OWNER, String(u.id));
    const w = now.current;
    if (!w.resume || (fromHere && w.isSample) || (!w.file && w.read && !w.isSample)) {
      const saved = await get<SavedResume | null>("account/resume");
      if (saved && w.resume && !w.isSample) {  // only the file was too big for this tab's storage
        if (JSON.stringify(saved.read) === JSON.stringify(w.read)) setWork({ ...w, file: saved.file });
      } else if (saved) adopt({ ...empty, ...saved, step: fromHere && jobs.length ? 5 : w.isSample ? 0 : w.step }, u.id);
    }
    here.current = fromHere;
    setSaving("saved");
    setUser(u);
  }, [adopt, empty, pullJobs, replace, setUser, setWork]);

  const enter = useCallback(async (way: "signup" | "signin", email: string, password: string) => {
    const u = await post<User>(`account/enter/${way}`, { email, password });
    await arrive(u, true);
    localStorage.setItem(WHO, String(u.id));
  }, [arrive]);

  /** Clears the person's work from this browser. */
  const clear = useCallback(() => {
    setUser(null);
    here.current = false;
    [WHO, OWNER].forEach((k) => localStorage.removeItem(k));
    forgetJobs();
    sessionStorage.removeItem(SYNCED);
    replace(empty);
  }, [empty, replace, setUser]);
  const leave = useCallback(async (anyway = false) => {
    if (!await saveNow() && !anyway) return false;
    await post("account/session/end", {});
    clear();
    return true;
  }, [clear, saveNow]);
  const close = useCallback(async (password: string) => {
    await post("account/delete/everything", { password });
    clear();
  }, [clear]);

  const openJob = useCallback(async (id: string): Promise<Work | null> => {
    const u = who.current;
    if (!u) return null;
    await saveNow();
    const saved = await post<SavedWork | null>("account/work/open", { user: u.id, id });
    const job = checkedJobs().find((j) => j.id === id)?.job;
    if (!saved || !job) return null;
    const w: Work = { ...empty, ...saved, job, step: saved.plan ? 4 : 3 };
    adopt(w, u.id);
    return w;
  }, [adopt, empty, saveNow]);
  const removeJob = useCallback(async (id: string) => {
    const u = who.current, w = now.current;
    if (u) {
      if (w.job && !w.isSample && idOf(w.job) === id) replace({ ...w, job: null, links: [], research: null, plan: null, accepted: null, useSummary: null, show: null, tips: null, letter: null, fit: undefined, proof: undefined });
      await inLine(() => post("account/jobs/remove", { user: u.id, id }));
    }
    dropJob(id);
  }, [inLine, replace]);
  /** The company or title was corrected, which changes the job's id. */
  const renameJob = useCallback((id: string, to: string) => {
    const all = checkedJobs();
    if (id === to || all.some((j) => j.id === to)) return;
    writeJobs(all.map((j) => (j.id === id ? { ...j, id: to } : j)));
    const u = who.current;
    if (u) inLine(() => post("account/jobs/rename", { user: u.id, id, to })).catch(() => {});
  }, [inLine]);

  useEffect(() => {
    get<{ user: User | null }>("account").then((r) => r.user && arrive(r.user, false)).catch(() => {});
    const other = (e: StorageEvent) => {
      if (e.key !== WHO) return;
      if (e.newValue) get<{ user: User | null }>("account").then((r) => r.user && arrive(r.user, false)).catch(() => {});
      else {
        const last = synced();
        setUser(null);
        if (last && last.work === workTag(now.current)) {  // it's all saved, so nothing is lost
          sessionStorage.removeItem(SYNCED);
          replace(empty);
        }
      }
    };
    addEventListener("storage", other);
    return () => removeEventListener("storage", other);
  }, [arrive, empty, replace, setUser]);

  useEffect(() => {
    if (!user) return;
    const t = setTimeout(saveNow, 700);
    return () => clearTimeout(t);
  }, [work, user, saveNow]);
  useEffect(() => {
    if (!user) return;
    const hidden = () => { if (document.visibilityState === "hidden") saveNow(); };
    addEventListener("visibilitychange", hidden);
    const again = saving === "failed" ? setTimeout(saveNow, 15000) : 0;
    return () => { removeEventListener("visibilitychange", hidden); clearTimeout(again); };
  }, [user, saving, saveNow]);

  return useMemo(() => ({ user, saving, why, panel, setPanel, enter, leave, close, saveNow, pullJobs, openJob, removeJob, renameJob }),
    [user, saving, why, panel, enter, leave, close, saveNow, pullJobs, openJob, removeJob, renameJob]);
}
