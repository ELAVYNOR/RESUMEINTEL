import { createContext, useContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import axios from "axios";

import Landing from "../landing/Landing";
import SignIn from "../landing/SignIn";
import {
  getAuthConfig,
  getMe,
  logout,
  type AuthConfig,
  type User,
} from "../services/auth";

type AuthState = {
  mode: "local" | "production";
  user: User | null;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<AuthState>({
  mode: "local",
  user: null,
  signOut: async () => {},
});

export const useAuth = () => useContext(AuthContext);

const LOCAL_FLAG = "resumeai_local_entered";

function readLocalFlag() {
  try {
    return sessionStorage.getItem(LOCAL_FLAG) === "1";
  } catch {
    return false;
  }
}

function writeLocalFlag(value: boolean) {
  try {
    if (value) sessionStorage.setItem(LOCAL_FLAG, "1");
    else sessionStorage.removeItem(LOCAL_FLAG);
  } catch {
    /* storage blocked: the flag simply is not remembered */
  }
}

function readOpenSignIn(): "landing" | "signin" {
  try {
    return sessionStorage.getItem("resumeai_open_signin") === "1"
      ? "signin"
      : "landing";
  } catch {
    return "landing";
  }
}

export default function AuthGate({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [view, setView] = useState<"landing" | "signin">(readOpenSignIn);
  const [localEntered, setLocalEntered] = useState(readLocalFlag);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    try {
      sessionStorage.removeItem("resumeai_open_signin");
    } catch {
      /* storage blocked: the flag simply is not cleared */
    }

    (async () => {
      try {
        const cfg = await getAuthConfig();
        setConfig(cfg);
        if (cfg.mode === "production") setUser(await getMe());
      } catch {
        setFailed(true);
      } finally {
        setReady(true);
      }
    })();
  }, []);

  // If the session expires, any 401 (except sign-in attempts) sends the
  // visitor back to the landing page. Login/register 401s are for the
  // SignIn form to display, not a sign that the session ended.
  useEffect(() => {
    const id = axios.interceptors.response.use(
      (response) => response,
      (error) => {
        if (axios.isAxiosError(error) && error.response?.status === 401) {
          const url = error.config?.url || "";
          const isAuthAttempt =
            url.includes("/auth/login") ||
            url.includes("/auth/register") ||
            url.includes("/auth/google");
          if (!isAuthAttempt) {
            setUser(null);
            setView("landing");
          }
        }
        return Promise.reject(error);
      }
    );
    return () => axios.interceptors.response.eject(id);
  }, []);

  async function signOut() {
    try {
      if (config?.mode === "production") await logout();
    } finally {
      writeLocalFlag(false);
      setLocalEntered(false);
      setUser(null);
      setView("landing");
    }
  }

  if (!ready) return <div className="boot" aria-busy="true" />;

  if (failed || !config) {
    return (
      <div className="boot">
        <p>The service is not reachable right now. Please try again in a moment.</p>
      </div>
    );
  }

  const isLocal = config.mode === "local";
  const needsGate = isLocal ? !localEntered : !user;

  if (needsGate) {
    return view === "landing" ? (
      <Landing onSignIn={() => setView("signin")} />
    ) : (
      <SignIn
        clientId={config.google_client_id}
        onBack={() => setView("landing")}
        onSuccess={(signedIn) => {
          setUser(signedIn);
          if (isLocal) {
            writeLocalFlag(true);
            setLocalEntered(true);
          }
        }}
      />
    );
  }

  return (
    <AuthContext.Provider value={{ mode: config.mode, user, signOut }}>
      {children}
    </AuthContext.Provider>
  );
}
