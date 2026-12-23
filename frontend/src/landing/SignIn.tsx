import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import {
  loginWithGoogle,
  loginWithPassword,
  registerAccount,
  type User,
} from "../services/auth";
import "./landing.css";

declare global {
  interface Window {
    google?: any;
  }
}

type Props = {
  clientId: string | null;
  onBack: () => void;
  onSuccess: (user: User) => void;
};

type Tab = "signin" | "signup";

const GSI_SRC = "https://accounts.google.com/gsi/client";

export default function SignIn({ clientId, onBack, onSuccess }: Props) {
  const buttonRef = useRef<HTMLDivElement>(null);
  const [tab, setTab] = useState<Tab>("signin");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const isSignIn = tab === "signin";

  // Google button (popup mode: verify the token through the backend).
  useEffect(() => {
    if (!clientId) return;

    function setup() {
      if (!window.google || !buttonRef.current) return;
      window.google.accounts.id.initialize({
        client_id: clientId,
        ux_mode: "popup",
        callback: async (response: { credential?: string }) => {
          if (!response.credential) {
            setError("Google sign-in was cancelled. Please try again.");
            return;
          }
          setError("");
          setBusy(true);
          try {
            onSuccess(await loginWithGoogle(response.credential));
          } catch (err: any) {
            const detail = err?.response?.data?.detail;
            setError(
              typeof detail === "string"
                ? detail
                : "Google sign-in failed. Please try again."
            );
          } finally {
            setBusy(false);
          }
        },
      });
      buttonRef.current.innerHTML = "";
      window.google.accounts.id.renderButton(buttonRef.current, {
        theme: "outline",
        size: "large",
        shape: "rectangular",
        text: isSignIn ? "signin_with" : "signup_with",
        width: 320,
      });
    }

    if (window.google) {
      setup();
      return;
    }
    const script = document.createElement("script");
    script.src = GSI_SRC;
    script.async = true;
    script.defer = true;
    script.onload = setup;
    document.head.appendChild(script);
    return () => {
      script.onload = null;
    };
  }, [clientId, isSignIn, onSuccess]);

  // Show an error that came back from the Google redirect.
  useEffect(() => {
    const message = new URLSearchParams(window.location.search).get("auth_error");
    if (message) {
      setError(message);
      window.history.replaceState(null, "", "/");
    }
  }, []);

  function switchTab(next: Tab) {
    setTab(next);
    setError("");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");

    if (!isSignIn && password.length < 8) {
      setError("Use a password of at least 8 characters.");
      return;
    }

    setBusy(true);
    try {
      const user = isSignIn
        ? await loginWithPassword(email, password)
        : await registerAccount(name, email, password);
      onSuccess(user);
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      setError(
        typeof detail === "string"
          ? detail
          : Array.isArray(detail)
          ? "Check your details. The password needs at least 8 characters."
          : "Something went wrong. Please try again."
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="lp signin">
      <aside className="signin__side">
        <button className="lp-link" onClick={onBack}>
          ← Back
        </button>

        <div>
          <p className="lp-eyebrow">ResumeAI</p>
          <h1 className="signin__quote">
            Keep one honest profile.
            <br />
            Send a resume that fits each job.
          </h1>
        </div>

        <p className="signin__fine">
          Your details and API keys stay tied to your account.
        </p>
      </aside>

      <main className="signin__main">
        <div className="signin__card">
          <div className="signin__tabs" role="tablist">
            <button
              role="tab"
              aria-selected={isSignIn}
              className={isSignIn ? "is-active" : ""}
              onClick={() => switchTab("signin")}
            >
              Sign in
            </button>
            <button
              role="tab"
              aria-selected={!isSignIn}
              className={!isSignIn ? "is-active" : ""}
              onClick={() => switchTab("signup")}
            >
              Create account
            </button>
          </div>

          <h2>{isSignIn ? "Welcome back" : "Create your account"}</h2>

          <form className="signin__form" onSubmit={submit} noValidate>
            {!isSignIn && (
              <label className="signin__field">
                <span>Full name</span>
                <input
                  type="text"
                  autoComplete="name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                />
              </label>
            )}

            <label className="signin__field">
              <span>Email</span>
              <input
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </label>

            <label className="signin__field">
              <span>Password</span>
              <input
                type="password"
                autoComplete={isSignIn ? "current-password" : "new-password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </label>

            {error && (
              <p role="alert" className="signin__error">
                {error}
              </p>
            )}

            <button className="lp-btn" type="submit" disabled={busy}>
              {busy ? "Please wait…" : isSignIn ? "Sign in" : "Create account"}
            </button>
          </form>

          {clientId && (
            <>
              <div className="signin__or">
                <span>or</span>
              </div>
              <div ref={buttonRef} className="signin__button" />
            </>
          )}
        </div>
      </main>
    </div>
  );
}
