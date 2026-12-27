import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { get, sample as fetchSample, type Answers, type Site, type Fit, type Job, type Plan, type Research, type Tips, type Resume, type Settings } from "./api";
import { useAccount, type AccountStore } from "./account";
import { forgetJobs } from "./jobs";

export type Work = {
  step: number; isSample: boolean; resume: Resume | null; missed?: string[]; job: Job | null; links: string[];
  research: Research | null; plan: Plan | null; accepted: string[] | null; useSummary: boolean | null;
  /** The person's own file, the resume as read from it, and which projects to show. */
  tips?: Tips | null;
  /** Whether they may apply, and the details that answer was based on. */
  fit?: Fit & { for: string };
  /** What the AI said about the long requirements, and the details that was based on. */
  proof?: { for: number; answers: Answers };
  /** The cover letter, as the person last left it. */
  letter?: string | null;
  file: { name: string; data: string } | null; read: Resume | null; show: string[] | null;
};
const EMPTY: Work = {
  step: 0, isSample: false, resume: null, job: null, links: [], research: null, plan: null, accepted: null, useSummary: null,
  file: null, read: null, show: null,
};
const NO_KEY: Settings = { provider: "openrouter", key: "", model: "", photoProvider: "openrouter", photoKey: "", photoModel: "", researchModel: "", baseUrl: "", searchKey: "", remember: true };

function load<T>(store: Storage, name: string, fallback: T): T {
  try {
    return { ...fallback, ...JSON.parse(store.getItem(name) ?? "{}") };
  } catch {
    return fallback;
  }
}
function save(store: Storage, name: string, value: unknown) {
  try {
    store.setItem(name, JSON.stringify(value));
  } catch { /* private mode or full storage: the app still works for this visit */ }
}

type Task = { label: string; since: number } | null;
type Store = {
  work: Work; set: (w: Partial<Work>) => void; settings: Settings; saveSettings: (s: Settings) => void;
  ready: boolean; keyOpen: boolean; setKeyOpen: (o: boolean) => void; task: Task; error: string; setError: (e: string) => void;
  run: <T>(label: string, action: (signal: AbortSignal) => Promise<T>, done: (r: T) => void) => Promise<void>;
  cancel: () => void; loadSample: () => Promise<void>; erase: () => void; account: AccountStore; site: Site;
};
const Ctx = createContext<Store>(null!);
export const useStore = () => useContext(Ctx);

export function StoreProvider({ children }: { children: ReactNode }) {
  const [work, setWork] = useState<Work>(() => ({ ...load(sessionStorage, "work", EMPTY), file: load<{ file: Work["file"] }>(sessionStorage, "file", { file: null }).file }));
  const [settings, setSettings] = useState<Settings>(() => load(sessionStorage, "ai", load(localStorage, "ai", NO_KEY)));
  const [keyOpen, setKeyOpen] = useState(false);
  const [task, setTask] = useState<Task>(null);
  const [error, setError] = useState("");
  const [site, setSite] = useState<Site>({ public: false, source: "" });
  const abort = useRef<AbortController | null>(null);
  useEffect(() => { get<Site>("site").then(setSite, () => {}); }, []);

  // The file is kept apart, so a big one can't stop the rest from being saved.
  useEffect(() => save(sessionStorage, "work", { ...work, file: null }), [work]);
  useEffect(() => { sessionStorage.removeItem("file"); if (work.file) save(sessionStorage, "file", { file: work.file }); }, [work.file]);

  const set = useCallback((w: Partial<Work>) => setWork((old) => ({ ...old, ...w })), []);
  const saveSettings = useCallback((s: Settings) => {
    setSettings(s);
    save(sessionStorage, "ai", s);
    if (s.remember && (s.key || s.baseUrl || s.photoKey)) save(localStorage, "ai", s);
    else localStorage.removeItem("ai");
  }, []);
  const ready = !!settings.provider && !!settings.model && (!!settings.key || settings.provider === "custom");

  const run: Store["run"] = useCallback(async (label, action, done) => {
    setError("");
    if (!ready) {
      setKeyOpen(true);
      return;
    }
    const mine = new AbortController();
    abort.current?.abort();
    abort.current = mine;
    setTask({ label, since: Date.now() });
    try {
      const result = await action(mine.signal);
      if (!mine.signal.aborted) done(result);
    } catch (e) {
      if (!mine.signal.aborted) setError((e as Error).message);
    } finally {
      if (abort.current === mine) setTask(null);
    }
  }, [ready]);
  const cancel = useCallback(() => {
    abort.current?.abort();
    setTask(null);
  }, []);

  const account = useAccount(work, setWork, EMPTY, cancel);

  const loadSample = useCallback(async () => {
    setError("");
    try {
      const s = await fetchSample();
      setWork({ ...EMPTY, ...s, isSample: true });
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);
  const erase = useCallback(() => {
    cancel();
    setError("");
    setWork(EMPTY);
    forgetJobs();
    saveSettings(NO_KEY);
  }, [cancel, saveSettings]);

  const value = useMemo(
    () => ({ work, set, settings, saveSettings, ready, keyOpen, setKeyOpen, task, error, setError, run, cancel, loadSample, erase, account, site }),
    [work, set, settings, saveSettings, ready, keyOpen, task, error, run, cancel, loadSample, erase, account, site]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
