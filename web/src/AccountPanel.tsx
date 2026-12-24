import { X } from "@phosphor-icons/react";
import { Dialog } from "radix-ui";
import { useEffect, useState, type FormEvent } from "react";
import { post } from "./api";
import { checkedJobs } from "./jobs";
import { open } from "./main";
import { useStore } from "./store";
import { SecretBox } from "./ui";

function Enter() {
  const { account } = useStore();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const making = account.panel === "signup";
  const go = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      await account.enter(making ? "signup" : "signin", email, password);
      account.setPanel("");
      if (!location.pathname.startsWith("/studio")) open("/studio");
    } catch (x) {
      setProblem((x as Error).message);
      setBusy(false);
    }
  };
  return <>
    <Dialog.Title>{making ? "Create your account" : "Sign in"}</Dialog.Title>
    <p id="account-help" className="muted">{making ? "Your resume, jobs and tailored versions are saved as you work. Anything already in this browser is saved too." : "Pick up your resume, jobs and tailored versions where you left them."}</p>
    <form onSubmit={go}>
      <label htmlFor="email">Email</label>
      <input id="email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
      <SecretBox key={account.panel} id="password" label="Password" what="password" autoComplete={making ? "new-password" : "current-password"} value={password} onChange={setPassword} />
      {making && <p className="small muted">At least 10 characters. The app can’t email you a new one, so keep it somewhere safe.</p>}
      {problem && <p className="error" role="alert">{problem}</p>}
      <button className="btn solid wide" disabled={busy || !email.trim() || !password}>{busy ? "One moment..." : making ? "Create account" : "Sign in"}</button>
    </form>
    <p className="switch">{making ? "Already have an account?" : "New here?"} <button className="link" onClick={() => { setProblem(""); account.setPanel(making ? "signin" : "signup"); }}>{making ? "Sign in" : "Create an account"}</button></p>
  </>;
}

function Manage() {
  const { account } = useStore();
  const [problem, setProblem] = useState("");
  const [unsaved, setUnsaved] = useState(false);
  const [old, setOld] = useState("");
  const [fresh, setFresh] = useState("");
  const [changed, setChanged] = useState(false);
  const [last, setLast] = useState("");
  const attempt = async (what: () => Promise<unknown>) => {
    setProblem("");
    try { await what(); } catch (x) { setProblem((x as Error).message); }
  };
  const count = checkedJobs().length;
  return <>
    <Dialog.Title>Your account</Dialog.Title>
    <p id="account-help" className="email">{account.user!.email}</p>
    <p className="muted">{count === 0 ? "No jobs saved yet." : count === 1 ? "1 job saved." : `${count} jobs saved.`} AI keys aren’t saved in your account. They stay in this browser.</p>
    {problem && <p className="error" role="alert">{problem}</p>}
    {unsaved && <p className="error" role="alert">Your latest changes aren’t saved yet. Signing out now would lose them.</p>}
    <button className="btn solid wide" onClick={() => attempt(async () => { if (await account.leave(unsaved)) account.setPanel(""); else setUnsaved(true); })}>{unsaved ? "Sign out anyway" : "Sign out"}</button>
    <p className="small muted">Signing out clears your resume and jobs from this browser. They stay in your account.</p>
    <details>
      <summary>Change password</summary>
      <form onSubmit={(e) => { e.preventDefault(); attempt(async () => { await post("account/password/change", { password: old, new: fresh }); setOld(""); setFresh(""); setChanged(true); }); }}>
        <input type="hidden" autoComplete="username" value={account.user!.email} readOnly />
        <SecretBox id="old" label="Current password" what="password" autoComplete="current-password" value={old} onChange={setOld} />
        <SecretBox id="new" label="New password" what="password" autoComplete="new-password" value={fresh} onChange={(v) => { setFresh(v); setChanged(false); }} />
        <button className="btn line" disabled={!old || !fresh}>Change password</button>
        {changed && <p className="works" role="status">Password changed. Other browsers are signed out.</p>}
      </form>
    </details>
    <details>
      <summary>Delete account</summary>
      <form onSubmit={(e) => { e.preventDefault(); attempt(async () => { await account.close(last); account.setPanel(""); }); }}>
        <p>This deletes your account, resume, jobs and tailored versions for good. Download anything you want to keep first.</p>
        <SecretBox id="last" label="Your password" what="password" autoComplete="current-password" value={last} onChange={setLast} />
        <button className="btn line" disabled={!last}>Delete my account</button>
      </form>
    </details>
  </>;
}

export function AccountPanel() {
  const { account } = useStore();
  const [shown, setShown] = useState<"enter" | "manage">("enter");
  // Decided when it opens, so the panel doesn't flip while it's closing.
  useEffect(() => { if (account.panel) setShown(account.user ? "manage" : "enter"); }, [account.panel]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Dialog.Root open={!!account.panel} onOpenChange={(o) => !o && account.setPanel("")}>
      <Dialog.Portal>
        <Dialog.Overlay className="veil" />
        <Dialog.Content className="drawer" aria-describedby="account-help">
          <Dialog.Close className="icon-btn" aria-label="Close"><X weight="bold" /></Dialog.Close>
          {shown === "manage" && account.user ? <Manage /> : <Enter />}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
