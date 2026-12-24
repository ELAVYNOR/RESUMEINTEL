import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import { ExternalLink, KeyRound, Trash2, X } from "lucide-react";

import { useAuth } from "./AuthGate";
import {
  deleteKey,
  getKeys,
  saveKey,
  type KeyProvider,
  type KeysResponse,
} from "../services/keys";
import { useToast } from "../context/ToastContext";
import "./apikeys.css";

type Props = {
  open: boolean;
  onClose: () => void;
  onChanged?: () => void;
};

const PROVIDERS: {
  id: KeyProvider;
  name: string;
  link: string;
  linkLabel: string;
  modelHint: string;
  steps: string[];
}[] = [
  {
    id: "gemini",
    name: "Google Gemini",
    link: "https://aistudio.google.com/apikey",
    linkLabel: "Open Google AI Studio",
    modelHint: "gemini-2.5-flash",
    steps: [
      "Open Google AI Studio with the button below and sign in with Google.",
      "Click “Create API key” and choose a project (or create one).",
      "Copy the key that starts with “AIza”.",
      "Paste it here and press Save. The model name is filled in for you.",
    ],
  },
  {
    id: "meta",
    name: "Meta",
    link: "https://llama.developer.meta.com/",
    linkLabel: "Open Meta API dashboard",
    modelHint: "Model name from your dashboard",
    steps: [
      "Open the Meta API dashboard with the button below and sign in.",
      "Go to the API keys section and create a new key.",
      "Copy the key. Also note the model name you want to use.",
      "Paste the key and the model name here, then press Save.",
    ],
  },
  { id: "openrouter", name: "OpenRouter", link: "https://openrouter.ai/keys", linkLabel: "Open OpenRouter", modelHint: "provider/model", steps: ["Create an API key and copy the exact model ID from OpenRouter.", "Paste both values and save."] },
];

function errorText(err: unknown): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string") return detail;
  }
  return "Something went wrong. Please try again.";
}

export default function ApiKeysDialog({ open, onClose, onChanged }: Props) {
  const toast = useToast();
  const { mode, user, signOut } = useAuth();

  const [data, setData] = useState<KeysResponse | null>(null);
  const [drafts, setDrafts] = useState<Record<string, { key: string; model: string }>>({
    gemini: { key: "", model: "" },
    meta: { key: "", model: "" },
    openrouter: { key: "", model: "" },
  });
  const [busy, setBusy] = useState<KeyProvider | null>(null);
  const [confirming, setConfirming] = useState<KeyProvider | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await getKeys());
    } catch {
      setData(null);
    }
  }, []);

  useEffect(() => {
    if (open) load();
  }, [open, load]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const local = data?.mode === "local" || mode === "local";

  function setDraft(id: KeyProvider, field: "key" | "model", value: string) {
    setDrafts((current) => ({ ...current, [id]: { ...current[id], [field]: value } }));
  }

  async function save(id: KeyProvider) {
    const draft = drafts[id];
    if (!draft.key.trim()) return;

    setBusy(id);
    try {
      await saveKey(id, draft.key.trim(), draft.model.trim());
      // Forget the key in the browser as soon as it is saved.
      setDraft(id, "key", "");
      toast.success("API key saved.");
      await load();
      onChanged?.();
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusy(null);
    }
  }

  async function remove(id: KeyProvider) {
    setBusy(id);
    try {
      await deleteKey(id);
      toast.success("API key removed.");
      await load();
      onChanged?.();
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="kd-overlay" onMouseDown={onClose}>
      <div
        className="kd"
        role="dialog"
        aria-modal="true"
        aria-labelledby="kd-title"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <header className="kd__head">
          <div>
            <h2 id="kd-title">
              <KeyRound size={18} /> API keys
            </h2>
            <p>
              {local
                ? "Running locally: keys are read from your .env file."
                : "Paste a key for the AI you want to use. It is stored encrypted and never shown again."}
            </p>
          </div>
          <button className="kd__x" onClick={onClose} aria-label="Close">
            <X size={18} />
          </button>
        </header>

        <div className="kd__body">
          {PROVIDERS.map((p) => {
            const status = data?.providers[p.id];
            const draft = drafts[p.id];

            return (
              <section className="kd__card" key={p.id}>
                <div className="kd__row">
                  <h3>{p.name}</h3>
                  <span className={status?.saved ? "kd__badge kd__badge--ok" : "kd__badge"}>
                    {status?.saved ? (
                      <>
                        Saved {local ? status.hint : <span className="key-mask">{status.hint}</span>}
                        {!local && <span className="enc-badge">Encrypted</span>}
                      </>
                    ) : "Not set"}
                  </span>
                </div>

                {status?.saved && status.model && (
                  <p className="kd__muted">Model: {status.model}</p>
                )}

                {!local && (
                  <>
                    <label className="kd__label" htmlFor={`${p.id}-key`}>
                      {status?.saved ? "Replace key" : "API key"}
                    </label>
                    <input
                      id={`${p.id}-key`}
                      className="kd__input"
                      type="password"
                      autoComplete="off"
                      spellCheck={false}
                      value={draft.key}
                      onChange={(e) => setDraft(p.id, "key", e.target.value)}
                      placeholder="Paste your API key"
                    />

                    <label className="kd__label" htmlFor={`${p.id}-model`}>
                      Model {p.id === "gemini" ? "(optional)" : ""}
                    </label>
                    <input
                      id={`${p.id}-model`}
                      className="kd__input"
                      type="text"
                      autoComplete="off"
                      spellCheck={false}
                      value={draft.model}
                      onChange={(e) => setDraft(p.id, "model", e.target.value)}
                      placeholder={p.modelHint}
                    />

                    <div className="kd__actions">
                      <button
                        className="kd__btn"
                        onClick={() => save(p.id)}
                        disabled={busy === p.id || !draft.key.trim()}
                      >
                        {busy === p.id ? "Saving…" : "Save"}
                      </button>

                      {status?.saved && (
                        confirming === p.id ? (
                          <>
                            <span className="kd__confirm-label">Remove this key?</span>
                            <button
                              className="kd__btn kd__btn--danger"
                              onClick={() => {
                                setConfirming(null);
                                void remove(p.id);
                              }}
                              disabled={busy === p.id}
                            >
                              Confirm remove
                            </button>
                            <button
                              className="kd__btn kd__btn--ghost"
                              onClick={() => setConfirming(null)}
                              disabled={busy === p.id}
                            >
                              Cancel
                            </button>
                          </>
                        ) : (
                          <button
                            className="kd__btn kd__btn--ghost"
                            onClick={() => setConfirming(p.id)}
                            disabled={busy === p.id}
                          >
                            <Trash2 size={14} /> Remove
                          </button>
                        )
                      )}
                    </div>
                  </>
                )}

                <details className="kd__how">
                  <summary>How do I get a key?</summary>
                  <ol>
                    {p.steps.map((step) => (
                      <li key={step}>{step}</li>
                    ))}
                  </ol>
                  <a href={p.link} target="_blank" rel="noopener noreferrer" className="kd__link">
                    {p.linkLabel} <ExternalLink size={13} />
                  </a>
                </details>
              </section>
            );
          })}
        </div>

        {!local && user && (
          <footer className="kd__foot">
            <span>Signed in as {user.email}</span>
            <button className="kd__btn kd__btn--ghost" onClick={signOut}>
              Sign out
            </button>
          </footer>
        )}
      </div>
    </div>
  );
}
