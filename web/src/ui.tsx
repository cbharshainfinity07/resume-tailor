import { useEffect, useRef, useState, type ReactNode } from "react";
import { ArrowUpRight, Eye, EyeSlash, Square, WarningDiamond } from "@phosphor-icons/react";
import type { Plan, Resume } from "./api";
import { motion } from "motion/react";

export const EASE = [0.23, 1, 0.32, 1] as const;

export function Logo() {
  return (
    <span className="logo">
      <img src="/favicon.svg" width="26" height="26" alt="" />
      Resume Tailor
    </span>
  );
}

/** A key or password, hidden unless the person asks to see it. */
export function SecretBox({ id, label, what, value, onChange, autoComplete = "off" }: {
  id: string; label: string; what: string; value: string; onChange: (v: string) => void; autoComplete?: string;
}) {
  const [show, setShow] = useState(false);
  return <>
    <label htmlFor={id}>{label}</label>
    <div className="with-button">
      <input id={id} type={show ? "text" : "password"} autoComplete={autoComplete} spellCheck={false} value={value} onChange={(e) => onChange(e.target.value)} />
      <button type="button" className="icon-btn" onClick={() => setShow(!show)} aria-label={show ? `Hide ${what}` : `Show ${what}`}>{show ? <EyeSlash /> : <Eye />}</button>
    </div>
  </>;
}

/** A meter made of dots that thin out at its edge. */
export function DotMeter({ value, rows = 6, cols = 56 }: { value: number; rows?: number; cols?: number }) {
  const order = [0, 32, 8, 40, 2, 34, 10, 42, 48, 16, 56, 24, 50, 18, 58, 26, 12, 44, 4, 36, 14, 46, 6, 38, 60, 28, 52, 20, 62, 30, 54, 22,
    3, 35, 11, 43, 1, 33, 9, 41, 51, 19, 59, 27, 49, 17, 57, 25, 15, 47, 7, 39, 13, 45, 5, 37, 63, 31, 55, 23, 61, 29, 53, 21];
  const dots = [];
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    const strength = (value / 100 - x / cols) * 7 + 0.5;
    const on = strength > (order[(y % 8) * 8 + (x % 8)] + 0.5) / 64;
    dots.push(<rect key={`${x}.${y}`} x={x * 10 + 1} y={y * 10 + 1} width="8" height="8" className={on ? "on" : "off"} />);
  }
  return (
    <svg className="meter" viewBox={`0 0 ${cols * 10} ${rows * 10}`} role="meter" aria-valuenow={value} aria-valuemin={0}
      aria-valuemax={100} aria-label="Match score">{dots}</svg>
  );
}

export function Problems({ items }: { items: string[] }) {
  if (!items.length) return null;
  return (
    <ul className="problems">
      {items.map((p) => <li key={p}><WarningDiamond weight="fill" aria-hidden /> {p}</li>)}
    </ul>
  );
}

export function Source({ url }: { url: string }) {
  if (!/^https?:\/\//.test(url)) return <p className="small muted">No confirmed source. Check this before you use it.</p>;
  return (
    <a className="source" href={url} target="_blank" rel="noopener noreferrer">
      {new URL(url).hostname.replace("www.", "")} <ArrowUpRight aria-hidden />
    </a>
  );
}

export function Working({ label, since, onCancel }: { label: string; since: number; onCancel: () => void }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="working" role="status">
      <div className="working-dots" aria-hidden>{Array.from({ length: 48 }, (_, i) => <i key={i} style={{ animationDelay: `${((i * 37) % 48) * 45}ms` }} />)}</div>
      <p><strong>{label}</strong><span className="muted" aria-hidden> {Math.max(0, Math.floor((now - since) / 1000))}s</span></p>
      <button className="btn quiet" onClick={onCancel}><Square weight="fill" aria-hidden /> Stop</button>
    </div>
  );
}

/** The resume as a printed page. Accepted changes are marked, and projects glide into their new order. */
export function Paper({ resume, plan, accepted = [], useSummary = false, show }: {
  resume: Resume; plan?: Plan | null; accepted?: string[]; useSummary?: boolean; show?: string[];
}) {
  const edits = new Map((plan?.edits ?? []).filter((e) => accepted.includes(e.bullet_id)).map((e) => [e.bullet_id, e.new_text]));
  const line = (id: string, text: string) => edits.has(id) ? <mark>{edits.get(id)}</mark> : text;
  const skills = plan?.skills_order ?? resume.skills;
  const place = (name: string) => plan ? plan.project_order.indexOf(name) : 0;
  const projects = resume.projects.map((p, i) => ({ p, i })).filter(({ p }) => !show || show.includes(p.name)).sort((a, b) => place(a.p.name) - place(b.p.name));
  const summary = useSummary && plan ? plan.summary : resume.summary;
  return (
    <article className="paper" aria-label="Resume preview">
      <h3>{resume.name || "Your name"}</h3>
      <p className="contact">{[resume.email, resume.phone, ...resume.links].filter(Boolean).join("  |  ")}</p>
      {summary && <><h4>Summary</h4><p>{useSummary && plan ? <mark>{summary}</mark> : summary}</p></>}
      {!!skills.length && <><h4>Skills</h4><p>{skills.join(", ")}</p></>}
      {!!resume.experience.length && <h4>Experience</h4>}
      {resume.experience.map((e, i) => (
        <div key={i} className="entry">
          <p><b>{e.role}</b> {[e.company, e.dates].filter(Boolean).map((x) => ` | ${x}`)}</p>
          <ul>{e.bullets.map((b, j) => <li key={j}>{line(`E${i + 1}.${j + 1}`, b)}</li>)}</ul>
        </div>
      ))}
      {!!projects.length && <h4>Projects</h4>}
      {projects.map(({ p, i }) => (
        <motion.div layout="position" transition={{ duration: 0.45, ease: EASE }} key={i} className="entry">
          <p><b>{p.name}</b> {[p.tech.join(", "), p.dates].filter(Boolean).map((x) => ` | ${x}`)}</p>
          <ul>{p.bullets.map((b, j) => <li key={j}>{line(`P${i + 1}.${j + 1}`, b)}</li>)}</ul>
        </motion.div>
      ))}
      {!!resume.education.length && <h4>Education</h4>}
      {resume.education.map((e, i) => (
        <div key={i} className="entry"><p><b>{e.degree}</b> {[e.school, e.dates].filter(Boolean).map((x) => ` | ${x}`)}</p>{e.details && <p>{e.details}</p>}</div>
      ))}
      {!!resume.extras.length && <><h4>Certifications and awards</h4><ul>{resume.extras.map((x) => <li key={x}>{x}</li>)}</ul></>}
    </article>
  );
}

/** Draws something, then reduces it to pure black and white dots (Floyd-Steinberg dithering). */
export function DitherPicture({ width, height, paint, label }: {
  width: number; height: number; paint: (c: CanvasRenderingContext2D) => void; label: string;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    let gone = false;
    document.fonts.load("700 20px 'Geist Variable'").finally(() => {
      const c = ref.current?.getContext("2d", { willReadFrequently: true });
      if (!c || gone) return;
      paint(c);
      const image = c.getImageData(0, 0, width, height), d = image.data;
      const grey = new Float32Array(width * height);
      for (let i = 0; i < grey.length; i++) grey[i] = d[i * 4] * 0.3 + d[i * 4 + 1] * 0.59 + d[i * 4 + 2] * 0.11;
      for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
        const i = y * width + x, v = grey[i] > 128 ? 255 : 0, err = grey[i] - v;
        if (x + 1 < width) grey[i + 1] += (err * 7) / 16;
        if (y + 1 < height) {
          if (x) grey[i + width - 1] += (err * 3) / 16;
          grey[i + width] += (err * 5) / 16;
          if (x + 1 < width) grey[i + width + 1] += err / 16;
        }
        const [r, g, b] = v ? [253, 252, 246] : [17, 19, 15];
        d.set([r, g, b, 255], i * 4);
      }
      c.putImageData(image, 0, 0);
    });
    return () => { gone = true; };
  }, [width, height, paint]);
  return <canvas ref={ref} width={width} height={height} className="dither" role="img" aria-label={label} />;
}

export function Reveal({ children, delay = 0, className }: { children: ReactNode; delay?: number; className?: string }) {
  return (
    <motion.div className={className} initial={{ opacity: 0, y: 22 }} whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "0px 0px -12% 0px" }} transition={{ duration: 0.6, ease: EASE, delay }}>{children}</motion.div>
  );
}
