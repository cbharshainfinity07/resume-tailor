import { ArrowRight, Check, WarningDiamond } from "@phosphor-icons/react";
import { motion } from "motion/react";
import { useEffect, useState, type MouseEvent } from "react";
import { post, PROVIDERS, sample, type Plan, type Resume } from "./api";
import { open } from "./main";
import { Sheets } from "./Sheets";
import { useStore } from "./store";
import { DitherPicture, DotMeter, EASE, Logo, Paper, Reveal } from "./ui";

function Go({ to, className, children, before }: { to: string; className: string; children: React.ReactNode; before?: () => void }) {
  const click = (e: MouseEvent) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey) return;
    e.preventDefault();
    before?.();
    open(to);
  };
  return <a href={to} className={className} onClick={click}>{children}</a>;
}

const HONEST = "Cleaned sales data from 12 stores using Python and Pandas";
const TRIES = [
  ["Inflate a number", "Cleaned sales data from 15 stores using Python and Pandas"],
  ["Claim a new skill", "Cleaned sales data from 12 stores using Python, Pandas and Docker"],
  ["Promote yourself", "Led cleaning of sales data from 12 stores using Python and Pandas"],
  ["Stay honest", "Used Python and Pandas to clean sales data from 12 stores"],
];

function LieDetector() {
  const [text, setText] = useState(TRIES[0][1]);
  const [found, setFound] = useState<string[] | null>(null);
  useEffect(() => {
    const stop = new AbortController();
    const wait = setTimeout(() => {
      post<{ problems: string[] }>("try-check", { text }, undefined, stop.signal).then((r) => setFound(r.problems)).catch(() => {});
    }, 180);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [text]);
  return (
    <section className="band check" id="honest">
      <h2>Try to stretch the truth</h2>
      <p className="lead">The app rewrites your resume, but every line has to match what you really did. Edit the sentence below.</p>
      <div className="check-box">
        <p className="muted">On the resume: {HONEST}</p>
        <label className="sr" htmlFor="try">Rewritten line</label>
        <textarea id="try" value={text} maxLength={160} rows={2} spellCheck={false} onChange={(e) => setText(e.target.value.replace(/\n/g, " "))} />
        <div className="check-result" aria-live="polite">
          {found?.length === 0 && <p className="fine"><Check weight="bold" aria-hidden /> Nothing invented. This line can go in.</p>}
          {found?.map((f) => (
            <motion.p key={f} initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.25, ease: EASE }}>
              <WarningDiamond weight="fill" aria-hidden /> {f}
            </motion.p>
          ))}
        </div>
      </div>
      <div className="tries">
        {TRIES.map(([name, value]) => <button key={name} className="btn line" aria-pressed={text === value} onClick={() => setText(value)}>{name}</button>)}
      </div>
    </section>
  );
}

const LINKS: { mine: string; how: string; theirs: string; what: string }[] = [
  { mine: "Machine Fault Detector", how: "Neural network on vibration data", theirs: "EngineWatch", what: "Warns airlines about parts likely to fail" },
  { mine: "Movie Recommender", how: "Collaborative filtering on 100,000 ratings", theirs: "Parts Finder", what: "Suggests spare parts from past orders" },
];

function Connections() {
  return (
    <section className="band links" id="research">
      <h2>It finds the project they’ll ask about</h2>
      <p className="lead">The app reads what the company builds, then connects it to work you’ve already done and suggests what to say.</p>
      <div className="link-rows">
        {LINKS.map((l, i) => (
          <div className="link-row" key={l.mine}>
            <Reveal className="slip mine"><b>{l.mine}</b><span>{l.how}</span></Reveal>
            <svg viewBox="0 0 200 40" preserveAspectRatio="none" aria-hidden>
              <motion.path d={i ? "M0 20 C70 -6 130 46 200 20" : "M0 20 C70 46 130 -6 200 20"} initial={{ pathLength: 0 }} whileInView={{ pathLength: 1 }}
                viewport={{ once: true, amount: 1 }} transition={{ duration: 0.9, ease: EASE, delay: 0.25 + i * 0.15 }} />
            </svg>
            <Reveal className="slip theirs" delay={0.12}><b>{l.theirs}</b><span>{l.what}</span></Reveal>
          </div>
        ))}
      </div>
      <blockquote>“I trained a model on vibration data to find faulty motors, which is a smaller version of the problem EngineWatch solves.”</blockquote>
      <p className="small muted">Sample output. The company and its products are fictional.</p>
    </section>
  );
}

const W = 460, H = 560;
/** A made-up job notice, photographed at an angle. */
function poster(c: CanvasRenderingContext2D) {
  const wall = c.createLinearGradient(0, 0, W, H);
  wall.addColorStop(0, "#8d8d8d");
  wall.addColorStop(1, "#2c2c2c");
  c.fillStyle = wall;
  c.fillRect(0, 0, W, H);
  c.save();
  c.translate(W / 2, H / 2);
  c.rotate(-0.07);
  c.shadowColor = "rgba(0,0,0,.7)";
  c.shadowBlur = 26;
  c.shadowOffsetX = 14;
  c.shadowOffsetY = 18;
  const sheet = c.createLinearGradient(-180, -220, 180, 230);
  sheet.addColorStop(0, "#ffffff");
  sheet.addColorStop(1, "#d2d2d2");
  c.fillStyle = sheet;
  c.fillRect(-180, -230, 360, 460);
  c.shadowColor = "transparent";
  c.fillStyle = "#000";
  const say = (text: string, y: number, size: number, weight = 700) => {
    c.font = `${weight} ${size}px 'Geist Variable', sans-serif`;
    c.fillText(text, -150, y);
  };
  say("We’re hiring", -165, 46);
  say("Machine Learning", -108, 29);
  say("Engineer", -74, 29);
  say("Graduate role, Bengaluru", -38, 19, 600);
  c.fillRect(-150, -18, 300, 4);
  say("You need", 22, 21);
  ["Python and SQL", "Machine learning", "Time series", "Docker"].forEach((x, i) => say(`•  ${x}`, 56 + i * 32, 21, 600));
  say("Northwind Aerosystems", 202, 19);
  c.restore();
}

function Steps() {
  const [data, setData] = useState<{ resume: Resume; plan: Plan } | null>(null);
  useEffect(() => { sample().then(setData).catch(() => {}); }, []);
  return (
    <section className="steps" id="how" aria-labelledby="how-title">
      <div className="band"><h2 id="how-title">From a photo to a finished file</h2></div>
      <div className="stack">
        <div className="card">
          <div>
            <h3>Snap the opening</h3>
            <p>A photo of a notice, a screenshot from a job portal or pasted text all work. If part of it is unreadable, the app says so instead of guessing.</p>
            <dl>
              <div><dt>Role</dt><dd>Machine Learning Engineer</dd></div>
              <div><dt>Must have</dt><dd>Python, SQL, machine learning, time series, Docker</dd></div>
              <div><dt>Place</dt><dd>Bengaluru</dd></div>
            </dl>
          </div>
          <DitherPicture width={W} height={H} paint={poster} label="Dithered photo of a sample job notice for a graduate machine learning engineer" />
        </div>
        <div className="card">
          <div>
            <h3>See where you stand</h3>
            <p>You get a clear list of the skills you have, the ones you’re missing and what counts most.</p>
          </div>
          <div className="score-card"><p className="digits">53%</p><DotMeter value={53} rows={8} cols={48} /><p>3 of 5 required skills found</p></div>
        </div>
        <div className="card">
          <div>
            <h3>Leave ready to apply</h3>
            <p>Your tailored resume, a cover letter made only from what you’ve really done, and an interview brief with your talking points and the gaps to prepare for.</p>
          </div>
          <div className="mini-paper">{data && <Paper resume={data.resume} plan={data.plan} accepted={["P2.1"]} useSummary />}</div>
        </div>
      </div>
    </section>
  );
}

export function Home() {
  const { loadSample, setKeyOpen, ready, account, site } = useStore();
  const keyLabel = ready ? "View key" : "Add AI key";
  return (
    <div className="home">
      <a className="skip" href="#main">Skip to content</a>
      <header className="hero">
        <Sheets />
        <nav aria-label="Main">
          <Logo />
          <div className="nav-links"><a href="#honest">Honesty check</a><a href="#research">Research</a><a href="#how">How it works</a></div>
          <div className="tools"><button className="btn quiet" onClick={() => setKeyOpen(true)}>{keyLabel}</button>
            <button className="btn quiet" onClick={() => account.setPanel("signin")}>{account.user ? "Account" : "Sign in"}</button></div>
        </nav>
        <div className="hero-text">
          <h1>Your resume, cut to fit the job</h1>
          <p>Add a job opening. See how you match, what the company builds and which of your projects will interest them.</p>
          <div className="actions">
            <Go to="/studio" className="btn solid">Tailor my resume <ArrowRight weight="bold" aria-hidden /></Go>
            <Go to="/studio" className="btn line" before={loadSample}>See a sample</Go>
          </div>
        </div>
      </header>
      <main id="main">
        <LieDetector />
        <Connections />
        <Steps />
        <section className="band keys">
          <h2>Free with your own AI key</h2>
          <p className="lead">The app itself costs nothing. It needs a key from an AI service, and Groq gives free ones. The app shows you how to get one. Keys from {PROVIDERS.filter((p) => p.id !== "groq" && p.id !== "custom").map((p) => p.name).join(", ")}{site.public ? "" : " and local tools like Ollama"} work too. Your files are saved only if you make an account.</p>
          <button className="btn solid" onClick={() => setKeyOpen(true)}>{keyLabel}</button>
        </section>
      </main>
      <footer>
        <Sheets centre={[0.72, 0]} still />
        <div>
          <p className="big">Bring the job. Keep the truth.</p>
          <div className="ends">
            <Go to="/studio" className="btn solid">Tailor my resume <ArrowRight weight="bold" aria-hidden /></Go>
            <Go to="/privacy" className="">Your data</Go>
            {site.source && <a href={site.source}>Source code</a>}
          </div>
        </div>
      </footer>
    </div>
  );
}
