import { Check, X } from "@phosphor-icons/react";
import { Dialog } from "radix-ui";
import { useEffect, useState } from "react";
import { guessProvider, post, PROVIDERS, type Settings } from "./api";
import { useStore } from "./store";
import { SecretBox } from "./ui";

/** Good starting choices when the service offers them. The person can change any of them. */
const pick = (all: string[], likes: RegExp[]) => likes.map((l) => all.find((m) => l.test(m))).find(Boolean) ?? all[0] ?? "";
/** An account without credit gets no answer from a paid model. */
const answering = (all: string[], free?: boolean) => free && all.some((m) => m.endsWith(":free")) ? all.filter((m) => m.endsWith(":free")) : all;
const WRITERS = [/gpt-oss-120b$/, /intellect-[\d.]+:free$/, /^z-ai\/glm-[\d.]+:free$/, /gemma-[\w.-]+:free$/];
const READERS = [/qwen3\.\d+-27b$/, /gemini-[\d.]+-flash-lite$/, /gemini-[\d.]+-flash$/];
const nameOf = (id: string) => PROVIDERS.find((p) => p.id === id)?.name ?? id;

type Checked = { models: string[]; readers: string[] | null; free?: boolean; busy?: boolean; problem?: string };
const UNCHECKED: Checked = { models: [], readers: null };

async function check(s: Settings): Promise<Checked> {
  try {
    const r = await post<{ models: string[]; photo_models: string[] | null; free_only: boolean }>("models", {}, s);
    return { models: r.models, readers: r.photo_models, free: r.free_only, problem: r.models.length ? "" : "The key works, but the service listed no chat models. Type a model name below." };
  } catch (e) {
    return { ...UNCHECKED, problem: (e as Error).message };
  }
}

function ModelBox({ id, label, value, from, help, onChange }: {
  id: string; label: string; value: string; from: string[]; help: string; onChange: (v: string) => void;
}) {
  return <>
    <label htmlFor={id}>{label}</label>
    <input id={id} list={`${id}-list`} value={value} onChange={(e) => onChange(e.target.value.trim())} aria-describedby={`${id}-help`} autoComplete="off" spellCheck={false} />
    <datalist id={`${id}-list`}>{from.map((m) => <option key={m} value={m} />)}</datalist>
    <p id={`${id}-help`} className="small muted">{help}</p>
  </>;
}

function ProviderBox({ id, value, custom, onChange }: { id: string; value: string; custom?: boolean; onChange: (v: string) => void }) {
  return <>
    <label htmlFor={id}>Provider</label>
    <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
      {PROVIDERS.filter((p) => custom || p.id !== "custom").map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
    </select>
  </>;
}

function Outcome({ of }: { of: Checked }) {
  if (of.busy) return null;
  if (of.problem) return <p className="error" role="alert">{of.problem}</p>;
  return of.models.length ? <p className="works" role="status"><Check weight="bold" aria-hidden /> Key works. {of.models.length} models found.</p> : null;
}

export function KeyPanel() {
  const { site, settings, saveSettings, keyOpen, setKeyOpen, setError } = useStore();
  const [form, setForm] = useState<Settings>(settings);
  const [main, setMain] = useState<Checked>(UNCHECKED);
  const [photo, setPhoto] = useState<Checked>(UNCHECKED);
  const [second, setSecond] = useState(false);
  useEffect(() => {
    if (!keyOpen) return;
    setForm(settings);
    setMain(UNCHECKED);
    setPhoto(UNCHECKED);
    setSecond(!!settings.photoKey);
  }, [keyOpen, settings]);
  const change = (f: Partial<Settings>) => setForm((old) => ({ ...old, ...f }));

  const changeMain = (f: Partial<Settings>) => {
    setMain(UNCHECKED);
    const provider = f.provider ?? form.provider;
    // Moving to another provider keeps the saved key for photos, so nothing has to be pasted twice.
    const keep = !second && settings.key && provider !== settings.provider && settings.provider !== "custom";
    if (keep) {
      setSecond(true);
      change({ ...f, model: "", researchModel: "", photoProvider: settings.provider, photoKey: settings.key, photoModel: settings.photoModel });
    } else change({ ...f, model: "", researchModel: "", ...(second ? {} : { photoModel: "" }) });
  };
  const changePhoto = (f: Partial<Settings>) => { setPhoto(UNCHECKED); change({ ...f, photoModel: "" }); };

  const checkMain = async (then?: (s: Settings) => void) => {
    setMain({ ...UNCHECKED, busy: true });
    const r = await check(form);
    setMain(r);
    if (!r.models.length) return;
    const model = form.model && r.models.includes(form.model) ? form.model : pick(answering(r.models, r.free), WRITERS);
    const readers = r.readers && !r.readers.includes(model) ? r.readers : null;
    const chosen = { model, ...(!second && !form.photoModel && readers ? { photoModel: pick(answering(readers, r.free), READERS) } : {}) };
    change(chosen);
    if (!second) then?.({ ...form, ...chosen });
  };
  const checkPhoto = async () => {
    setPhoto({ ...UNCHECKED, busy: true });
    const r = await check({ ...form, provider: form.photoProvider, key: form.photoKey, baseUrl: "" });
    setPhoto(r);
    if (r.models.length && !form.photoModel) change({ photoModel: pick(answering(r.readers ?? r.models, r.free), READERS) });
  };

  /** The photo key does everything, and the old main key steps in when that one hits its limit. */
  const useForAll = () => {
    setSecond(false);
    setMain(UNCHECKED);
    change({ provider: form.photoProvider, key: form.photoKey, model: "", researchModel: "", baseUrl: "",
      backup: form.key && form.model && form.provider !== "custom" ? { provider: form.provider, key: form.key, model: form.model } : form.backup });
  };

  const custom = form.provider === "custom";
  const usable = !!form.provider && (custom ? !!form.baseUrl.trim() : !!form.key.trim());
  const complete = usable && !!form.model && (!second || (!!form.photoKey.trim() && !!form.photoModel));
  const save = (s: Settings = form) => {
    saveSettings(second ? s : { ...s, photoKey: "" });
    setError("");
    setKeyOpen(false);
  };

  return (
    <Dialog.Root open={keyOpen} onOpenChange={setKeyOpen}>
      <Dialog.Portal>
        <Dialog.Overlay className="veil" />
        <Dialog.Content className="drawer" aria-describedby="key-help">
          <Dialog.Close className="icon-btn" aria-label="Close"><X weight="bold" /></Dialog.Close>
          <Dialog.Title>Your AI keys</Dialog.Title>
          <p id="key-help" className="muted">Use one key for everything, or a second one for photos. Keys stay in this browser. The app passes each one to its own provider and never stores it.</p>
          {!settings.key && <details className="guide" open>
            <summary>No key yet? Get a free one</summary>
            <ol>
              <li>Open <a href="https://console.groq.com/keys" target="_blank" rel="noreferrer">Groq’s key page</a> and make a free account.</li>
              <li>Choose <b>Create API Key</b>, give it any name and copy it.</li>
              <li>Paste it below and press <b>Check and save</b>.</li>
            </ol>
            <p className="small muted">A key lets the app use an AI model under your name. Groq’s free plan has a limit for each minute and each day, so a busy moment may ask you to wait. Treat the key like a password.</p>
          </details>}
          <form onSubmit={(e) => { e.preventDefault(); if (complete) save(); else if (usable && !main.models.length) checkMain(save); }}>
            <SecretBox what="key" id="key" label="API key" value={form.key} onChange={(key) => changeMain({ key, provider: guessProvider(key) || form.provider })} />
            <ProviderBox id="provider" custom={!site.public} value={form.provider} onChange={(provider) => changeMain({ provider })} />
            {custom && <>
              <label htmlFor="base">Service address</label>
              <input id="base" inputMode="url" value={form.baseUrl} onChange={(e) => changeMain({ baseUrl: e.target.value })} aria-describedby="base-help" />
              <p id="base-help" className="small muted">Any service that follows OpenAI’s format, for example http://localhost:11434/v1 for Ollama.</p>
            </>}
            <button type="button" className="btn line" disabled={!usable || main.busy} onClick={() => checkMain()}>{main.busy ? "Checking..." : "Check key and list models"}</button>
            <Outcome of={main} />
            {(form.model || main.models.length > 0 || main.problem?.startsWith("The key works")) && <>
              <ModelBox id="model" label="Model for writing your resume" value={form.model} from={main.models} onChange={(model) => change({ model })}
                help="After checking the key, clear this box to see every model." />
              <ModelBox id="research-model" label="Model for company research" value={form.researchModel} from={main.models} onChange={(researchModel) => change({ researchModel })}
                help="Leave it empty to use the writing model." />
              {!second && <ModelBox id="photo-model" label="Model for reading job photos" value={form.photoModel} from={main.readers ?? main.models} onChange={(photoModel) => change({ photoModel })}
                help="It must accept images. Leave it empty to use the writing model." />}
            </>}
            <label className="tick"><input type="checkbox" checked={second} onChange={(e) => { setSecond(e.target.checked); changePhoto({}); }} /> Use a second key for photos</label>
            {second && <div className="second">
              <SecretBox what="key" id="photo-key" label="Key for photos" value={form.photoKey} onChange={(photoKey) => changePhoto({ photoKey, photoProvider: guessProvider(photoKey) || form.photoProvider })} />
              <ProviderBox id="photo-provider" value={form.photoProvider} onChange={(photoProvider) => changePhoto({ photoProvider })} />
              <button type="button" className="btn line" disabled={!form.photoKey.trim() || photo.busy} onClick={checkPhoto}>{photo.busy ? "Checking..." : "Check photo key"}</button>
              <Outcome of={photo} />
              <ModelBox id="photo-model" label="Model for reading job photos" value={form.photoModel} from={photo.readers ?? photo.models} onChange={(photoModel) => change({ photoModel })}
                help={photo.readers ? `This list shows only ${nameOf(form.photoProvider)} models that accept images.` : "It must accept images."} />
              {form.photoKey.trim() && form.photoProvider !== form.provider && <button type="button" className="btn line" onClick={useForAll}>Use {nameOf(form.photoProvider)} for everything</button>}
            </div>}
            {form.backup && <div className="second backup">
              <p><b>Backup: {nameOf(form.backup.provider)}</b> <span className="muted">{form.backup.model}</span></p>
              <p className="small muted">The app uses this key when your main one has hit its limit.</p>
              <button type="button" className="btn line" onClick={() => change({ backup: null })}>Remove backup</button>
            </div>}
            <details>
              <summary>Deeper company research (optional)</summary>
              <label htmlFor="search">Tavily search key</label>
              <input id="search" type="password" autoComplete="off" value={form.searchKey} onChange={(e) => change({ searchKey: e.target.value })} />
              <p className="small muted">Without it, the app reads the company’s website, its public GitHub and news stories. Claude keys can search the web by themselves.</p>
            </details>
            <label className="tick"><input type="checkbox" checked={form.remember} onChange={(e) => change({ remember: e.target.checked })} /> Remember in this browser. Untick this on a shared computer.</label>
            {[form.model, form.researchModel, form.photoModel].some((m) => m.endsWith(":free")) &&
              <p className="small" role="note">Free models may keep or train on what you send, and your resume has your contact details. A paid model is safer for that.</p>}
            <button className="btn solid wide" disabled={main.busy || !(complete || (usable && !second && !main.models.length))}>{main.busy ? "Checking..." : complete ? "Save" : "Check and save"}</button>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
