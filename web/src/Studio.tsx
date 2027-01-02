import { ArrowLeft, ArrowRight, Check, DownloadSimple, FileText, ImageSquare, Key, Minus, Trash, UserCircle, X } from "@phosphor-icons/react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { download, forPhotos, forResearch, post, type Answers, type Fit, type Found, type Job, type Doubt, type Match, type Reading, type Tips, type Plan, type Research, type Resume, type Review } from "./api";
import { lookUp, readPages } from "./github";
import { checkedJobs, idOf, keepJob, mark, readBasis } from "./jobs";
import { open } from "./main";
import { ResultsStep } from "./Results";
import { useStore, type Work } from "./store";
import { DotMeter, EASE, Logo, Paper, Problems, Source, Working } from "./ui";

const STEPS = ["Resume", "Job", "Match", "Research", "Tailor", "Results"];
const list = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);

const key = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "");
const toBase64 = (f: File) => new Promise<string>((done, fail) => {
  const r = new FileReader();
  r.onload = () => done(String(r.result).split(",")[1] ?? "");
  r.onerror = () => fail(new Error("That file couldn't be opened."));
  r.readAsDataURL(f);
});

/** A text field that updates the resume when you leave it. */
function Field({ label, value, onSave, rows }: { label: string; value: string; onSave: (v: string) => void; rows?: number }) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  const props = { value: text, onChange: (e: { target: { value: string } }) => setText(e.target.value), onBlur: () => text !== value && onSave(text) };
  return <label className="field"><span>{label}</span>{rows ? <textarea rows={rows} {...props} /> : <input {...props} />}</label>;
}

function DropZone({ accept, multiple, onFiles, icon, title, note }: {
  accept: string; multiple?: boolean; onFiles: (f: File[]) => void; icon: ReactNode; title: string; note: string;
}) {
  const [over, setOver] = useState(false);
  return (
    <label className={`drop ${over ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); const f = [...e.dataTransfer.files]; onFiles(multiple ? f : f.slice(0, 1)); }}>
      <input type="file" accept={accept} multiple={multiple} className="sr" onChange={(e) => { onFiles([...(e.target.files ?? [])]); e.target.value = ""; }} />
      {icon}<strong>{title}</strong><span className="muted">{note}</span>
    </label>
  );
}

/** Reads projects from their own pages and puts them on the resume. A project named in replace is written again. */
function useAddProjects() {
  const { work, set, run, settings, setError } = useStore();
  return (links: string[], done?: () => void, replace = "", proven: string[] = []) => run(replace ? `Rewriting ${replace}` : `Reading ${links.length === 1 ? "your project" : `${links.length} projects`}`,
    async (s) => post<Resume["projects"]>("projects/read", {
      github: await readPages(links, s), links, proven, focus: work.job ? [...work.job.must_have, ...work.job.nice_to_have] : [],
      show_links: work.resume!.projects.some((p) => p.bullets.some((b) => /^(code|live|github|link)\b.*:/i.test(b))),
    }, settings, s),
    (more) => {
      const kept = work.resume!.projects.filter((p) => p.name !== replace);
      const fresh = more.filter((p) => !kept.some((k) => key(k.name) === key(p.name)));
      if (!fresh.length) return setError("Those projects are already on your resume.");
      set({ resume: { ...work.resume!, projects: [...kept, ...fresh] }, research: null, plan: null, accepted: null, useSummary: null, show: null });
      done?.();
    });
}

/** Compares the person's public projects with the job, and shows the line that proves each skill. */
function WhatToAdd() {
  const { work, set, run, settings } = useStore();
  const add = useAddProjects();
  const own = JSON.stringify([work.resume!.links, work.missed, work.resume]).match(/github\.com\/([\w-]+)/i)?.[1] ?? "";
  const [link, setLink] = useState(own);
  const tips = work.tips;
  const names = work.resume!.projects.map((p) => p.name);
  const named = (f: Found) => names.find((n) => key(n) && (key(f.name).startsWith(key(n)) || key(n).startsWith(key(f.name))));
  const check = () => run("Comparing your projects with this job", async (s) => post<Tips>("projects/suggest", { github: await lookUp(link, s), link, resume: work.resume, job: work.job, read: answersFor(work) }, settings, s), (t) => set({ tips: t }));
  return (
    <section className="finder add">
      <h2>What to add</h2>
      <p className="muted">The app reads your public GitHub projects and finds what this job asks for. It never changes anything on GitHub.</p>
      <form className="finder-row" onSubmit={(e) => { e.preventDefault(); if (link.trim()) check(); }}>
        <input aria-label="Your GitHub username" placeholder="GitHub username" value={link} onChange={(e) => setLink(e.target.value)} autoComplete="off" spellCheck={false} />
        <button className="btn line" disabled={!link.trim()}>{tips ? "Check again" : "Check my projects"}</button>
      </form>
      {tips && <>
        {!tips.projects.length && <p>None of your {tips.checked} public projects shows a skill that’s missing from your resume.</p>}
        {tips.projects.map((f) => {
          const on = named(f), added = on && !work.read?.projects.some((p) => p.name === on);
          const proven = f.shows.filter((s) => s.new).map((s) => `${s.skill} (${s.quote})`);
          return (
            <article className="tip" key={f.link}>
              <div className="change-head"><h3>{on ?? f.name}</h3>
                {!on && !f.on_resume ? <button className="btn solid" onClick={() => add([f.link], undefined, "", proven)}>Add to resume</button>
                  : added ? <button className="btn line" onClick={() => add([f.link], undefined, on, proven)}>Rewrite for this job</button>
                  : <span className="small muted">Already on your resume</span>}</div>
              <ul>{f.shows.filter((s) => s.new).map((s) => <li key={s.skill}><Check weight="bold" aria-hidden /> <span><b>{s.skill}</b>{s.quote.startsWith("Tagged ") ? <span className="about small muted">{s.quote}</span> : s.quote && <q className="small">{s.quote}</q>}</span></li>)}</ul>
              {on && !added && <p className="small muted">Your resume doesn’t say this yet. If it’s true, add it to this project on the Resume step.</p>}
            </article>
          );
        })}
        {tips.learn.length > 0 && <div className="learn"><h3>Not found in your projects</h3><p>{tips.learn.join(", ")}</p><p className="small muted">Learn the ones that keep coming up, and list them only after you’ve used them.</p></div>}
      </>}
    </section>
  );
}

/** Finds the person's own projects at a link, and adds the ones they choose. */
function FindProjects() {
  const { work, setError } = useStore();
  const [link, setLink] = useState("");
  const [found, setFound] = useState<Found[]>([]);
  const [chosen, setChosen] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const here = work.resume!.projects.map((p) => key(p.name));
  const has = (f: Found) => here.some((n) => n && (key(f.name).startsWith(n) || n.startsWith(key(f.name))));
  const search = async () => {
    setBusy(true);
    setError("");
    try {
      const r = await post<Found[]>("projects/find", { link, github: await lookUp(link) });
      setFound(r);
      setChosen(r.length === 1 && !has(r[0]) ? [r[0].link] : []);
    } catch (e) {
      setFound([]);
      setError((e as Error).message);
    }
    setBusy(false);
  };
  const addThem = useAddProjects();
  const add = () => addThem(chosen, () => setChosen([]));
  return (
    <section className="finder">
      <h2>Add projects from a link</h2>
      <p className="muted">Use your GitHub username, a project link or your portfolio. You choose what goes in.</p>
      <form className="finder-row" onSubmit={(e) => { e.preventDefault(); if (link.trim() && !busy) search(); }}>
        <input aria-label="GitHub username or link" placeholder="github.com/your-name" value={link} onChange={(e) => setLink(e.target.value)} autoComplete="off" spellCheck={false} />
        <button className="btn line" disabled={!link.trim() || busy}>{busy ? "Looking..." : "Find projects"}</button>
      </form>
      {found.length > 0 && <>
        <ul className="found">{found.map((f) => (
          <li key={f.link}><label className={has(f) ? "off" : ""}>
            <input type="checkbox" checked={chosen.includes(f.link)} disabled={has(f) || (chosen.length >= 6 && !chosen.includes(f.link))}
              onChange={(e) => setChosen(e.target.checked ? [...chosen, f.link] : chosen.filter((x) => x !== f.link))} />
            <span><b>{f.name}</b> <span className="small muted">{has(f) ? "Already on your resume" : [f.tags.slice(0, 3).join(", "), f.year].filter(Boolean).join(" | ")}</span>
              {f.about && <span className="about small">{f.about}</span>}</span>
          </label></li>))}</ul>
        <button className="btn line" disabled={!chosen.length} onClick={add}>{chosen.length > 1 ? `Add ${chosen.length} projects` : "Add project"}</button>
      </>}
    </section>
  );
}

function Need({ children, step }: { children: ReactNode; step: number }) {
  const { set } = useStore();
  return <div className="empty"><h1>{children}</h1><button className="btn solid" onClick={() => set({ step })}><ArrowLeft weight="bold" aria-hidden /> Go to {STEPS[step].toLowerCase()}</button></div>;
}

function Next({ step, children }: { step: number; children: ReactNode }) {
  const { set } = useStore();
  return <button className="btn solid" onClick={() => { set({ step }); scrollTo({ top: 0 }); }}>{children} <ArrowRight weight="bold" aria-hidden /></button>;
}

function ResumeStep() {
  const { work, set, run, settings, ready, setKeyOpen } = useStore();
  const r = work.resume;
  const read = ([file]: File[]) => {
    if (!file) return;
    const body = new FormData();
    body.append("file", file);
    run("Reading your resume", async (s) => ({ ...await post<{ resume: Resume; missed: string[] }>("resume", body, settings, s), data: await toBase64(file) }), ({ resume, missed, data }) =>
      set({ resume, missed, read: resume, file: { name: file.name, data }, tips: null, letter: null, isSample: false, job: work.isSample ? null : work.job, links: work.isSample ? [] : work.links, research: null, plan: null, accepted: null, useSummary: null, show: null }));
  };
  const edit = (change: Partial<Resume>) => set({ resume: { ...r!, ...change }, research: null, plan: null, accepted: null, useSummary: null, show: null });
  return (
    <div className={r ? "split" : "solo"}>
      <section>
        <h1>{r ? "Check what was read" : "Start with your resume"}</h1>
        <p className="lead">{r ? "Fix any mistakes here. Everything after this step is based on it." : "The app reads it once, then you can reuse it for every job."}</p>
        {!ready && !r && <div className="guide start"><strong>First, connect an AI model</strong><p>It takes about two minutes and can be free. The app shows you each step.</p><button className="btn solid" onClick={() => setKeyOpen(true)}>Get started</button></div>}
        <DropZone accept=".pdf,.docx" onFiles={read} icon={<FileText size={34} aria-hidden />} title={r ? "Upload a different resume" : "Drop your resume here, or choose a file"} note="PDF or Word, up to 10 MB" />
        {r && <>
          {!!work.missed?.length && <div className="second" role="note"><strong>These lines weren’t copied. Add the ones that matter below.</strong><ul className="plain">{work.missed.map((l) => <li key={l}>{l}</li>)}</ul></div>}
          <div className="pair"><Field label="Name" value={r.name} onSave={(name) => edit({ name })} /><Field label="Email" value={r.email} onSave={(email) => edit({ email })} /></div>
          <div className="pair"><Field label="Phone" value={r.phone} onSave={(phone) => edit({ phone })} /><Field label="Links, separated by commas" value={r.links.join(", ")} onSave={(v) => edit({ links: list(v) })} /></div>
          <Field label="Summary" rows={3} value={r.summary} onSave={(summary) => edit({ summary })} />
          <Field label="Skills, separated by commas" rows={3} value={r.skills.join(", ")} onSave={(v) => edit({ skills: list(v) })} />
          {r.experience.map((e, i) => <Field key={i} rows={Math.max(3, e.bullets.length + 1)} label={`${e.role}, ${e.company} (one point per line)`} value={e.bullets.join("\n")}
            onSave={(v) => edit({ experience: r.experience.map((x, j) => (i === j ? { ...x, bullets: lines(v) } : x)) })} />)}
          {r.projects.map((p, i) => <Field key={i} rows={Math.max(3, p.bullets.length + 1)} label={`${p.name} (one point per line)`} value={p.bullets.join("\n")}
            onSave={(v) => edit({ projects: r.projects.map((x, j) => (i === j ? { ...x, bullets: lines(v) } : x)) })} />)}
          <Field label="Achievements, awards and certifications (one per line)" rows={3} value={r.extras.join("\n")} onSave={(v) => edit({ extras: lines(v) })} />
          <FindProjects />
          <Next step={1}>Add the job</Next>
        </>}
      </section>
      {r && <aside><Paper resume={r} /></aside>}
    </div>
  );
}

function Thumb({ file, onRemove }: { file: File; onRemove: () => void }) {
  const [url, setUrl] = useState("");
  useEffect(() => { const u = URL.createObjectURL(file); setUrl(u); return () => URL.revokeObjectURL(u); }, [file]);
  return <li>{url && <img src={url} alt={file.name} />}<button className="icon-btn" onClick={onRemove} aria-label={`Remove ${file.name}`}><X weight="bold" /></button></li>;
}

function JobStep() {
  const { work, set, run, settings, account } = useStore();
  const [photos, setPhotos] = useState<File[]>([]);
  const [text, setText] = useState("");
  const j = work.job;
  const add = (f: File[]) => setPhotos((old) => [...old, ...f.filter((x) => x.type.startsWith("image/"))].slice(0, 8));
  useEffect(() => {
    const paste = (e: ClipboardEvent) => { const f = [...(e.clipboardData?.files ?? [])]; if (f.length) add(f); };
    addEventListener("paste", paste);
    return () => removeEventListener("paste", paste);
  }, []);
  const read = () => {
    const body = new FormData();
    body.append("text", text);
    photos.forEach((p) => body.append("photos", p));
    run("Reading the job opening", (s) => post<Job>("job", body, photos.length ? forPhotos(settings) : settings, s), (job) =>
      set({ job, tips: null, letter: null, isSample: false, resume: work.isSample ? null : work.resume, links: [], research: null, plan: null, accepted: null, useSummary: null, show: null }));
  };
  const edit = (change: Partial<Job>) => {
    const job = { ...j!, ...change };
    account.renameJob(idOf(j!), idOf(job));
    set({ job, tips: null, research: null, plan: null, accepted: null, useSummary: null, show: null });
  };
  return (
    <div className={j ? "split" : "solo"}>
      <section>
        <h1>Add the opening</h1>
        <p className="lead">Use photos, screenshots or text. You can also paste a screenshot straight onto this page.</p>
        <DropZone accept="image/png,image/jpeg,image/webp" multiple onFiles={add} icon={<ImageSquare size={34} aria-hidden />} title="Drop photos here, or choose files" note="JPG, PNG or WebP, up to 8" />
        {!!photos.length && <ul className="thumbs">{photos.map((p, i) => <Thumb key={`${p.name}${i}`} file={p} onRemove={() => setPhotos(photos.filter((x) => x !== p))} />)}</ul>}
        <label className="field"><span>Job description text</span><textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} /></label>
        <button className={`btn ${j ? "line" : "solid"}`} disabled={!photos.length && !text.trim()} onClick={read}>Read this job</button>
      </section>
      {j && <aside className="job">
        <h2>{j.title || "Job title not found"}</h2>
        <p className="muted">{[j.company, j.location].filter(Boolean).join(", ")}</p>
        {!!j.unclear.length && <Problems items={j.unclear.map((x) => `Couldn’t read clearly: ${x}`)} />}
        <Field label="Must have" rows={3} value={j.must_have.join(", ")} onSave={(v) => edit({ must_have: list(v) })} />
        <Field label="Nice to have" rows={2} value={j.nice_to_have.join(", ")} onSave={(v) => edit({ nice_to_have: list(v) })} />
        <Field label="Company to research" value={j.company} onSave={(company) => edit({ company })} />
        <Field label="Company website or blog links, separated by commas" value={work.links.join(", ")} onSave={(v) => set({ links: list(v) })} />
        {!!j.other_requirements.length && <p className="small muted">Also asked for: {j.other_requirements.join("; ")}</p>}
        <Next step={2}>See my match</Next>
      </aside>}
    </div>
  );
}

const STATUS = { met: "Looks fine", not_met: "Doesn’t match", check: "Check this" };

/** Compares degree, college, year and similar conditions with the resume, before any time goes into tailoring. */
function CanApply() {
  const { work, set, settings } = useStore();
  const [error, setError] = useState("");
  const r = work.resume!, j = work.job!;
  const about = JSON.stringify([r.education, r.extras, r.experience.map((e) => e.dates), j.other_requirements, j.unclear]);
  const kept = checkedJobs().find((c) => c.id === idOf(j) && c.conditions && c.basis === mark(about));
  const fit: Fit | null = work.fit?.for === about ? work.fit : kept ? { conditions: kept.conditions! } : null;
  const needed = !fit && !!(j.other_requirements.length || j.unclear.length);
  useEffect(() => {
    if (!needed) return;
    const stop = new AbortController();
    setError("");
    post<Fit>("eligibility", { resume: r, job: j }, settings, stop.signal).then((f) => set({ fit: { ...f, for: about } }))
      .catch((e: Error) => e.name !== "AbortError" && setError(e.message));
    return () => stop.abort();
  }, [needed, about]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => void keepJob(j, { conditions: fit?.conditions, basis: mark(about) }), [j, about, !!fit]); // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <p className="small muted">Couldn’t check who can apply: {error}</p>;
  if (needed) return <p className="small muted" role="status">Checking who can apply…</p>;
  if (!fit?.conditions.length) return null;
  const blocked = fit.conditions.some((c) => c.status === "not_met");
  return (
    <section className={`fit${blocked ? " blocked" : ""}`}>
      <h2>{blocked ? "You may not be able to apply" : "Who can apply"}</h2>
      <ul className="skills">{fit.conditions.map((c) => (
        <li key={c.condition} className={c.status === "not_met" ? "gap" : ""}>
          {c.status === "met" ? <Check weight="bold" aria-hidden /> : c.status === "check" ? <Minus weight="bold" aria-hidden /> : <X weight="bold" aria-hidden />}
          <div>{c.condition} <span>{STATUS[c.status]}</span><p className="small muted">{c.why}</p></div>
        </li>))}</ul>
      {blocked && <p className="small muted">The AI read this from the posting, so check the posting yourself. If it’s unclear, ask the recruiter before you spend time on it.</p>}
    </section>
  );
}

/** The AI's answers, when they are about this resume and job. */
const answersFor = (w: Work) => (w.resume && w.job && w.proof?.for === readBasis(w.resume, w.job) ? w.proof.answers : undefined);

function Shown({ skill, quote }: { skill: string; quote?: string }) {
  return <div className="asked">{skill}{quote && <p className="proof">“{quote}”</p>}</div>;
}

function MatchStep() {
  const { work, set, settings, setError } = useStore();
  const [m, setM] = useState<Match | null>(null);
  const [failed, setFailed] = useState("");
  const basis = readBasis(work.resume!, work.job!), answers = answersFor(work);
  useEffect(() => {
    const stop = new AbortController();
    post<Match>("match", { resume: work.resume, job: work.job, read: answers }, undefined, stop.signal).then(setM)
      .catch((e: Error) => e.name !== "AbortError" && setError(e.message));
    return () => stop.abort();
  }, [work.resume, work.job, answers, setError]);
  // Long requirements, and skills the app finds nothing for, take real reading, so the person's AI judges those. The first score doesn't wait for it.
  const reading = !!m?.to_read && !answers && !work.isSample && !!settings.key && !!settings.model;
  useEffect(() => {
    if (!reading) return;
    const stop = new AbortController();
    setFailed("");
    post<{ answers: Answers }>("requirements", { resume: work.resume, job: work.job }, settings, stop.signal).then((r) => {
      keepJob(work.job!, { read: Object.fromEntries(Object.entries(r.answers).map(([k, a]) => [k, a.verdict])), readBasis: basis });
      set({ proof: { for: basis, answers: r.answers } });
    }).catch((e: Error) => e.name !== "AbortError" && setFailed(e.message));
    return () => stop.abort();
  }, [reading, basis]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!m) return <div className="solo"><div className="ghost" /></div>;
  const listed = m.matched.length + m.related.length + m.missing_must.length + m.missing_nice.length;
  return (
    <div className="match">
      <h1 className="sr">Your match</h1>
      <div className="match-top"><p className="digits">{m.score}%</p><p>match with <strong>{work.job!.title}</strong> at {work.job!.company || "this company"}</p></div>
      <DotMeter value={m.score} />
      {listed < 4 && <p>This posting names only {listed === 1 ? "one skill" : `${listed} skills`}, so treat the score as a rough guess.</p>}
      {reading && !failed && <p className="small muted" role="status">Your AI is taking a closer look at {m.to_read === 1 ? "one requirement" : `${m.to_read} requirements`}. The score may change…</p>}
      {reading && failed && <p className="small muted">Your AI couldn’t take a closer look, so the app judged everything by itself: {failed}</p>}
      {!work.isSample && <CanApply />}
      <div className="columns">
        <section><h2>On your resume</h2><ul className="skills">
          {m.matched.map((s) => <li key={s}><Check weight="bold" aria-hidden /> <Shown skill={s} quote={m.quotes[s]} /></li>)}
          {m.related.map((s) => <li key={s}><Minus weight="bold" aria-hidden /> <Shown skill={s} quote={m.quotes[s]} /> <span className="muted">{m.close?.[s] ? `close: you have ${m.close[s]}` : "partly shown"}</span></li>)}
          {!m.matched.length && !m.related.length && <li className="muted">None of the listed skills yet</li>}
        </ul></section>
        <section><h2>Not on your resume</h2><ul className="skills">
          {m.missing_must.map((s) => <li key={s} className="gap"><X weight="bold" aria-hidden /> <Shown skill={s} /> <span>required</span></li>)}
          {m.missing_nice.map((s) => <li key={s}><X weight="bold" aria-hidden /> <Shown skill={s} /> <span className="muted">nice to have</span></li>)}
          {!m.missing_must.length && !m.missing_nice.length && <li className="muted">Nothing from the list</li>}
        </ul></section>
      </div>
      <p className="small muted">Required skills count for 70%, nice-to-have skills 15% and overall wording 15%. {answers && " Your AI looked at the requirements the app wasn’t sure about, and an answer in your favour counts only with a real quote from your resume."} It’s a guide, not an employer’s score. If you do have a missing skill, add it on the Resume step.</p>
      {!work.isSample && <WhatToAdd />}
      <Next step={3}>Research the company</Next>
    </div>
  );
}

function ResearchStep() {
  const { work, set, run, settings, setError } = useStore();
  const r = work.research, name = work.job!.company || "the company";
  const start = () => run(`Researching ${name}. This can take a few minutes`, (s) =>
    post<Research>("research", { resume: work.resume, job: work.job, links: work.links }, forResearch(settings), s), (research) => set({ research, plan: null, accepted: null, useSummary: null, show: null }));
  if (!r) return (
    <div className="solo">
      <h1>What does {name} build?</h1>
      <p className="lead">The app reads the company’s public pages, then looks for real links to your projects. Every finding comes with its source.</p>
      <Field label="Company website or blog links, separated by commas" value={work.links.join(", ")} onSave={(v) => set({ links: list(v) })} />
      <p className="small muted">Adding the company’s own site gives much better results.</p>
      <div className="actions"><button className="btn solid" onClick={start}>Start research</button><button className="btn quiet" onClick={() => set({ step: 4 })}>Skip this step</button></div>
    </div>
  );
  return (
    <div className="research">
      <h1>{name}</h1>
      <p className="lead">{r.company_summary}</p>
      <h2>Projects of yours they may care about</h2>
      {!r.project_matches.length && <p>No genuine link was found between your projects and their work. The ideas further down may help.</p>}
      {r.project_matches.map((m) => (
        <article className="lead-match" key={m.project_name + m.company_work}>
          <p className="pairing"><b>{m.project_name}</b><ArrowRight aria-label="connects to" /><b>{m.company_work}</b><span>{m.strength} link</span></p>
          <p>{m.connection}</p>
          <blockquote>“{m.talking_point}”</blockquote>
          <Source url={m.source_url} />
        </article>
      ))}
      <div className="columns">
        <section><h2>What they build</h2>{r.company_work.map((w) => (
          <div className="fact" key={w.name}><h3>{w.name}</h3><p>{w.what_it_is} {w.relevance_to_role}</p>{w.skills_used.length > 0 && <p className="small muted">{w.skills_used.join(", ")}</p>}<Source url={w.source_url} /></div>))}</section>
        <section><h2>What matters in this role</h2><ul className="plain">{r.role_insights.map((x) => <li key={x}>{x}</li>)}</ul>
          <h2>What you could build next</h2>{r.project_ideas.map((i) => (
            <div className="fact" key={i.title}><h3>{i.title}</h3><p>{i.what_to_build} {i.why_it_interests_them}</p><p className="small muted">{i.skills.join(", ")}</p></div>))}</section>
      </div>
      {!!r.not_found.length && <p className="small muted">Couldn’t find: {r.not_found.join("; ")}</p>}
      <div className="actions">
        <Next step={4}>Tailor my resume</Next>
        <button className="btn line" onClick={() => download("brief", { resume: work.resume, job: work.job, research: r, read: answersFor(work) }).catch((e) => setError(e.message))}><DownloadSimple weight="bold" aria-hidden /> Interview brief</button>
        {!work.isSample && <button className="btn quiet" onClick={start}>Research again</button>}
      </div>
    </div>
  );
}

function TailorStep() {
  const { work, set, run, settings, setError } = useStore();
  const [review, setReview] = useState<Review | null>(null);
  const { plan, resume, job } = work;
  useEffect(() => {
    if (!plan) return setReview(null);
    const stop = new AbortController();
    post<Review>("review", { resume, job, plan }, undefined, stop.signal).then(setReview).catch((e: Error) => e.name !== "AbortError" && setError(e.message));
    return () => stop.abort();
  }, [plan, resume, job, setError]);
  // Anything the checks doubt starts switched off.
  const safe = useMemo(() => review?.edits.filter((e) => !e.problems.length).map((e) => e.id) ?? [], [review]);
  const accepted = work.accepted ?? safe;
  const useSummary = work.useSummary ?? (!!review && !review.summary.length);
  const [look, setLook] = useState<{ pages: string[]; notes: string[]; reading: Reading } | null>(null);
  const choices = { resume, job, plan, accepted, use_summary: useSummary, projects: work.show };
  const inOwn = { ...choices, file: work.file?.data ?? "", file_name: work.file?.name ?? "", read: work.read };
  const wanted = plan && review && work.file && work.read ? JSON.stringify([accepted, useSummary, work.show, plan]) : "";
  useEffect(() => {
    if (!wanted) return setLook(null);
    const stop = new AbortController();
    const wait = setTimeout(() => post<{ pages: string[]; notes: string[]; reading: Reading }>("preview", inOwn, undefined, stop.signal)
      .then(setLook).catch((e: Error) => { if (e.name !== "AbortError") { setLook(null); setError(e.message); } }), 250);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [wanted]);
  const save = (layout: boolean) => download("resume", layout ? inOwn : choices).catch((e) => setError(e.message));
  const start = () => run("Tailoring your resume", (s) => post<Plan>("tailor", { resume, job, research: work.research }, settings, s),
    (p) => set({ plan: p, accepted: null, useSummary: null, show: null }));
  if (!plan) return (
    <div className="solo">
      <h1>Cut it to fit</h1>
      <p className="lead">The app reorders and rewords what’s already on your resume for {job!.title || "this role"}. You approve every change.</p>
      {!work.research && <p className="small muted">You haven’t researched the company yet, so your project order won’t reflect what they build.</p>}
      <button className="btn solid" onClick={start}>Tailor my resume</button>
    </div>
  );
  const names = plan.project_order;
  const show = work.show ?? names;
  const own = work.file && work.read ? work.file : null;
  const pdf = !!own && /\.pdf$/i.test(own.name);
  const flip = (id: string) => set({ accepted: accepted.includes(id) ? accepted.filter((x) => x !== id) : [...accepted, id] });
  return (
    <div className="split">
      <section>
        <h1>Approve each change</h1>
        <p className="lead">Lines that may not be true start switched off.</p>
        {!review && <div className="ghost" />}
        {review && <>
          <Change where="Summary" before={resume!.summary || "No summary"} after={plan.summary} problems={review.summary} on={useSummary} onFlip={() => set({ useSummary: !useSummary })} />
          {review.edits.map((e) => <Change key={e.id} {...e} on={accepted.includes(e.id)} onFlip={() => flip(e.id)} />)}
          <fieldset className="shown"><legend>Projects to show, in this order</legend>
            {names.map((n) => <label className="tick" key={n}><input type="checkbox" checked={show.includes(n)} disabled={show.length === 1 && show.includes(n)}
              onChange={(e) => set({ show: e.target.checked ? names.filter((x) => x === n || show.includes(x)) : show.filter((x) => x !== n) })} /> {n}</label>)}
          </fieldset>
          <p className="small muted">The checks catch new numbers, tools and inflated words, but not everything. Read the final file before you send it.</p>
          <div className="actions">
            {own && <button className="btn solid" onClick={() => save(true)}><DownloadSimple weight="bold" aria-hidden /> Download in your layout</button>}
            <button className={`btn ${own ? "line" : "solid"}`} onClick={() => save(false)}>{!own && <DownloadSimple weight="bold" aria-hidden />} {own ? "Plain Word file" : "Download Word file"}</button>
            {!work.isSample && <button className="btn quiet" onClick={start}>Tailor again</button>}
            {!work.isSample && <button className="btn quiet" onClick={() => { set({ step: 5 }); scrollTo({ top: 0 }); }}>Compare all your jobs</button>}
          </div>
          {own && look && look.notes.length > 0 && <div className="second" role="note"><strong>In your layout, these stay different</strong><ul className="plain">{look.notes.map((n) => <li key={n}>{n}.</li>)}</ul></div>}
          {own && look && <CanBeRead reading={look.reading} plain={() => save(false)} />}
          {!own && <p className="small muted">The Word file has one column, real headings and no tables, which hiring software reads best.</p>}
          {own && !pdf && <p className="small muted">The picture shows the wording. Your Word file keeps its own design.</p>}
          <CoverLetter />
        </>}
      </section>
      <aside>
        {own && <p className="layout-of small"><span>Layout from <b>{own.name}</b></span><button className="btn line" onClick={() => { set({ step: 0 }); scrollTo({ top: 0 }); }}>Change file</button></p>}
        {pdf && look?.pages.length
        ? look.pages.map((p, i) => <img key={i} className="sheet" src={p} alt={`Page ${i + 1} of your tailored resume`} />)
        : <Paper resume={resume!} plan={plan} accepted={accepted} useSummary={useSummary} show={show} />}</aside>
    </div>
  );
}

/** Many employers' software copies the text out of a resume before a person sees it. */
function CanBeRead({ reading, plain }: { reading: Reading; plain: () => void }) {
  const bad = reading.some((r) => !r.ok);
  return (
    <section className={`fit${bad ? " blocked" : ""}`}>
      <h2>{bad ? "Hiring software may misread this file" : "Hiring software can read this file"}</h2>
      <ul className="skills">{reading.map((r) => (
        <li key={r.text} className={r.ok ? "" : "gap"}>{r.ok ? <Check weight="bold" aria-label="Fine:" /> : <X weight="bold" aria-label="Problem:" />}<div className="asked">{r.text}</div></li>))}</ul>
      {bad && <p className="small">For online forms, the <button className="link" onClick={plain}>plain Word file</button> is safer. You can still email this one to a person.</p>}
    </section>
  );
}

function CoverLetter() {
  const { work, set, run, settings, setError } = useStore();
  const { resume, job, research, letter } = work;
  const [doubts, setDoubts] = useState<Doubt[]>([]);
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    setCopied(false);
    if (!letter?.trim()) return setDoubts([]);
    const stop = new AbortController();
    const wait = setTimeout(() => post<{ doubts: Doubt[] }>("review/letter", { resume, job, research, text: letter }, undefined, stop.signal)
      .then((r) => setDoubts(r.doubts)).catch(() => {}), 300);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [letter, resume, job, research]);
  const write = () => run("Writing your cover letter", (s) => post<{ text: string }>("letter", { resume, job, research }, settings, s), (r) => set({ letter: r.text }));
  const words = letter?.trim().split(/\s+/).length ?? 0;
  return (
    <section className="letter">
      <h2>Cover letter</h2>
      {letter == null ? <>
        <p className="muted">A short letter for this job, made only from what’s on your resume{research ? " and what the app found about the company" : ""}.</p>
        <button className="btn line" onClick={write}>Write a cover letter</button>
      </> : <>
        <p className="muted" id="letter-help">Change anything you like, so it sounds like you. {words} words.</p>
        <textarea aria-label="Cover letter" aria-describedby="letter-help" rows={14} maxLength={12000} value={letter} onChange={(e) => set({ letter: e.target.value })} />
        <div aria-live="polite">{doubts.map((d) => <div key={d.sentence} className="doubt"><p className="small">“{d.sentence}”</p><Problems items={d.problems} /></div>)}
          {!doubts.length && !!words && <p className="works"><Check weight="bold" aria-hidden /> Nothing found that your resume doesn’t back up. Read it once more before you send it.</p>}</div>
        <div className="actions">
          <button className="btn solid" disabled={!words} onClick={() => navigator.clipboard.writeText(letter).then(() => setCopied(true), () => setError("Your browser didn’t allow copying. Select the text and copy it."))}>{copied ? "Copied" : "Copy letter"}</button>
          <button className="btn line" disabled={!words} onClick={() => download("letter", { resume, job, text: letter }).catch((e) => setError(e.message))}>Download as Word</button>
          {!work.isSample && <button className="btn quiet" onClick={write}>Write it again</button>}
        </div>
      </>}
    </section>
  );
}

function Change({ where, before, after, reason, problems, on, onFlip }: {
  where: string; before: string; after: string; reason?: string; problems: string[]; on: boolean; onFlip: () => void;
}) {
  return (
    <label className={`change ${on ? "on" : ""}`}>
      <span className="change-head"><b>{where}</b><input type="checkbox" role="switch" checked={on} onChange={onFlip} aria-label={`Use this change: ${where}`} /></span>
      <span className="before">{before}</span>
      <span className="after">{after}</span>
      {reason && <span className="small muted">{reason}</span>}
      <Problems items={problems} />
    </label>
  );
}

export function Studio() {
  const { work, set, ready, setKeyOpen, task, cancel, error, setError, erase, loadSample, account, site } = useStore();
  const { step, resume, job } = work, { user, saving } = account;
  const main = useRef<HTMLElement>(null);
  const done = [!!resume, !!job, !!(resume && job), !!work.research, !!work.plan];
  const steps = useRef<HTMLOListElement>(null);
  useEffect(() => {  // on a phone the steps scroll sideways, so keep the current one in view
    const show = () => {
      const row = steps.current, bar = row?.parentElement, now = row?.children[step];
      if (!bar || !now) return;
      const box = bar.getBoundingClientRect(), tab = now.getBoundingClientRect();
      bar.scrollLeft += tab.left + tab.width / 2 - (box.left + box.width / 2);
    };
    show();
    document.fonts?.ready.then(show);  // the tabs get wider once the font arrives
  }, [step]);
  let screen: ReactNode;
  if (step === 0) screen = <ResumeStep />;
  else if (step === 1) screen = <JobStep />;
  else if (!resume) screen = <Need step={0}>Add your resume first</Need>;
  else if (step === 5) screen = <ResultsStep />;
  else if (!job) screen = <Need step={1}>Add a job opening first</Need>;
  else screen = step === 2 ? <MatchStep /> : step === 3 ? <ResearchStep /> : <TailorStep />;
  const go = (i: number) => { setError(""); set({ step: i }); scrollTo({ top: 0 }); main.current?.focus({ preventScroll: true }); };
  return (
    <div className="studio">
      <header>
        <a href="/" onClick={(e) => { e.preventDefault(); open("/"); }} aria-label="Resume Tailor home"><Logo /></a>
        <nav aria-label="Steps"><ol ref={steps}>{STEPS.map((s, i) => (
          <li key={s}><button aria-current={i === step ? "step" : undefined} onClick={() => go(i)}>
            {i === step && <motion.i layoutId="tab" className="tab" transition={{ duration: 0.3, ease: EASE }} />}
            <span>{s}{done[i] && <Check weight="bold" size={13} aria-label="done" />}</span></button></li>))}</ol></nav>
        <div className="tools">
          <button className={`btn ${ready ? "quiet" : "line"}`} onClick={() => setKeyOpen(true)}><Key weight="bold" aria-hidden /> <span>{ready ? "View key" : "Add AI key"}</span></button>
          <button className={`btn ${user ? "quiet" : "line"}`} onClick={() => account.setPanel("signin")}><UserCircle weight="bold" size={19} aria-hidden /> <span>{user ? "Account" : "Sign in"}</span></button>
        </div>
      </header>
      {work.isSample && <p className="notice">You’re viewing sample data. The person, company and links are fictional.</p>}
      <AnimatePresence>{error && (
        <motion.div className="notice bad" role="alert" initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.2, ease: EASE }}>
          <span>{error}</span><button className="icon-btn" aria-label="Dismiss" onClick={() => setError("")}><X weight="bold" /></button></motion.div>)}</AnimatePresence>
      <main ref={main} tabIndex={-1}>
        {task && <Working {...task} onCancel={cancel} />}
        {/* Kept mounted while working, so photos and pasted text survive a failed attempt. */}
        <motion.div key={step} hidden={!!task} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.28, ease: EASE }}>{screen}</motion.div>
      </main>
      <footer>
        <p className="small muted">Your files go to the AI service you choose. {user ? null : "Your work stays in this browser. Sign in to save it."}
          {user && <span role="status">{work.isSample ? "The sample isn’t saved." : saving === "failed" ? `Not saved yet: ${account.why}` : saving === "saving" ? "Saving..." : resume ? "Saved to your account." : ""}</span>}</p>
        {user && saving === "failed" && <button className="btn quiet" onClick={account.saveNow}>Try again</button>}
        <a className="small" href="/privacy" onClick={(e) => { e.preventDefault(); open("/privacy"); }}>Your data</a>
        {site.source && <a className="small" href={site.source}>Source code</a>}
        {!resume && !job && <button className="btn quiet" onClick={loadSample}>Load a sample</button>}
        {!user && <button className="btn quiet" onClick={erase}><Trash aria-hidden /> Erase everything</button>}
      </footer>
    </div>
  );
}
