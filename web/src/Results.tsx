import { ArrowRight, Check, Trash } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { post, type Match } from "./api";
import { checkedJobs, idOf, keptAnswers, type Checked } from "./jobs";
import { useStore } from "./store";

type Row = Checked & { m: Match; listed: number; state: keyof typeof STATE };
const STATE = {
  yes: "You can apply", open: "No rules listed", check: "Check the rules first", unknown: "Rules not checked yet", no: "You may not be able to apply",
};

function stateOf(c: Checked): Row["state"] {
  if (!c.conditions) return c.job.other_requirements.length || c.job.unclear.length ? "unknown" : "open";
  if (c.conditions.some((x) => x.status === "not_met")) return "no";
  if (c.conditions.some((x) => x.status === "check")) return "check";
  return c.conditions.length ? "yes" : "open";
}

/** Skills that several of the jobs ask for and the resume doesn't show. */
function oftenMissing(rows: Row[]) {
  const seen = new Map<string, { name: string; jobs: number }>();
  for (const r of rows)
    for (const s of new Set([...r.m.missing_must, ...r.m.missing_nice].flatMap((x) => x.split(/,\s*|\s+or\s+/)).map((x) => x.trim()).filter((x) => x && !/^similar /i.test(x)))) {
      const k = s.toLowerCase().replace(/s$/, ""), old = seen.get(k);
      seen.set(k, { name: old?.name ?? s, jobs: (old?.jobs ?? 0) + 1 });
    }
  return [...seen.values()].filter((x) => x.jobs > 1).sort((a, b) => b.jobs - a.jobs).slice(0, 8);
}

export function ResultsStep() {
  const { work, set, setError, account } = useStore();
  const { user, pullJobs } = account;
  const [jobs, setJobs] = useState(checkedJobs);
  const [rows, setRows] = useState<Row[] | null>(null);
  const [sure, setSure] = useState("");
  useEffect(() => {
    const again = () => setJobs(checkedJobs());
    addEventListener("storage", again);  // another tab checked a job
    return () => removeEventListener("storage", again);
  }, []);
  useEffect(() => {  // jobs checked on another computer
    setJobs(checkedJobs());
    if (user) pullJobs().then(setJobs).catch(() => {});
  }, [user, pullJobs]);
  useEffect(() => {
    const stop = new AbortController();
    Promise.all(jobs.map(async (c): Promise<Row> => {
      const m = await post<Match>("match", { resume: work.resume, job: c.job, read: keptAnswers(c, work.resume!) }, undefined, stop.signal);
      return { ...c, m, listed: m.matched.length + m.related.length + m.missing_must.length + m.missing_nice.length, state: stateOf(c) };
    })).then((all) => setRows(all.sort((a, b) => +(a.state === "no") - +(b.state === "no") || +(a.listed < 4) - +(b.listed < 4) || b.m.score - a.m.score)))
      .catch((e: Error) => e.name !== "AbortError" && setError(e.message));
    return () => stop.abort();
  }, [jobs, work.resume, setError]);

  if (!jobs.length) return (
    <div className="solo"><h1>No results yet</h1><p className="lead">Add a job and open its match. Every job you check is ranked here.</p>
      <button className="btn solid" onClick={() => set({ step: 1 })}>Add a job</button></div>);
  if (!rows) return <div className="solo"><div className="ghost" /></div>;
  const best = rows.find((r) => r.state !== "no" && r.listed > 3), can = rows.filter((r) => r.state !== "no"), gaps = oftenMissing(rows);
  const current = work.job && !work.isSample ? idOf(work.job) : "";
  const show = async (r: Row) => {
    scrollTo({ top: 0 });
    if (r.id === current && (work.plan || work.research || !r.stage)) return set({ step: work.plan ? 4 : work.research ? 3 : 2 });
    if (user) {
      try {
        if (await account.openJob(r.id)) return;
      } catch (e) { return setError((e as Error).message); }
    } else if ((work.research || work.plan) && sure !== r.id) return setSure(r.id);
    set({ step: 2, job: r.job, isSample: false, resume: work.isSample ? null : work.resume, tips: null, letter: null, fit: undefined, proof: undefined, links: [], research: null, plan: null, accepted: null, useSummary: null, show: null });
  };
  const remove = async (r: Row) => {
    if (user && r.stage && sure !== `-${r.id}`) return setSure(`-${r.id}`);
    try { await account.removeJob(r.id); } catch (e) { setError((e as Error).message); }
    setJobs(checkedJobs());
  };
  return (
    <div className="results">
      <h1>{best ? <>Your best match is {best.job.company || best.job.title}</> : "Your results"}</h1>
      <p className="lead">{best && <>{best.m.score}% for {best.job.title}. </>}{jobs.length === 1 ? "You’ve checked 1 job" : `You’ve checked ${jobs.length} jobs`}, and {can.length === jobs.length ? "none of them rules you out" : `${jobs.length - can.length} may not accept you`}.</p>
      <ol className="ranked">{rows.map((r, i) => {
        const gap = [...r.m.missing_must, ...r.m.missing_nice].slice(0, 3);
        return (
          <li key={r.id} className={r.state === "no" ? "out" : ""}>
            <span className="place">{i + 1}</span>
            <div className="who"><h2>{r.job.company || "Company not named"}</h2><p className="muted">{r.job.title}</p>{user && r.stage && <p className="small done"><Check weight="bold" aria-hidden /> {r.stage === "tailored" ? "Tailored resume saved" : "Research saved"}</p>}</div>
            <div className="amount"><strong>{r.m.score}%</strong><i className="bar" aria-hidden><i style={{ width: `${r.m.score}%` }} /></i>
              {r.listed < 4 && <span className="small muted">Rough: only {r.listed} {r.listed === 1 ? "skill" : "skills"} listed</span>}</div>
            <div className="verdict"><b>{STATE[r.state]}</b>
              {r.state === "no" && <p className="small">{r.conditions!.find((c) => c.status === "not_met")!.condition}</p>}
              <p className="small muted">{gap.length ? `Missing: ${gap.join("; ")}` : "Nothing missing from its list"}</p></div>
            <div className="row-actions">
              <button className="btn line" onClick={() => show(r)}>{sure === r.id ? "Replace this tab’s work?" : <>Open <ArrowRight weight="bold" aria-hidden /></>}</button>
              <button className="icon-btn" aria-label={`Remove ${r.job.company || r.job.title}`} onClick={() => remove(r)}><Trash aria-hidden /></button></div>
            {sure === `-${r.id}` && <p className="small sure" role="alert">Its saved {r.stage === "tailored" ? "tailored resume" : "research"} will be deleted too. Press the bin again to remove it.</p>}
          </li>);
      })}</ol>
      {gaps.length > 0 && <section><h2>Missing most often</h2><p className="muted">Learning these would help with several of your jobs. Add them only after you’ve used them.</p>
        <ul className="often">{gaps.map((g) => <li key={g.name}>{g.name} <span className="muted">{g.jobs} jobs</span></li>)}</ul></section>}
      <p className="small muted">Scores use the resume in this tab. The AI reads each job’s rules, so check the posting before you apply.</p>
      <div className="actions"><button className="btn solid" onClick={() => set({ step: 1 })}>Add another job</button>
        {!user && <button className="btn line" onClick={() => account.setPanel("signup")}>Create an account to save these</button>}</div>
    </div>
  );
}
