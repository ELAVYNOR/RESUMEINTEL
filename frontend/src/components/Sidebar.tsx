import { useEffect, useState } from "react";
import { ChevronRight, FileText, Layers, LogOut } from "lucide-react";

import { useApp } from "../context/AppContext";
import { useAuth } from "./AuthGate";
import { getProfile } from "../services/personal";
import { getHistory } from "../services/dashboard";
import { LIBRARY_CHANGED, toCards } from "../utils/library";
import { initials } from "../utils/format";
import { NAV_GROUPS } from "./nav";

type Props = {
  open: boolean;
  onNavigate: () => void;
};

export default function Sidebar({ open, onNavigate }: Props) {
  const { page, setPage } = useApp();
  const { mode, user, signOut } = useAuth();
  const [profile, setProfile] = useState<any>(null);

  // Re-read the profile when the page changes so the name stays fresh after saving.
  useEffect(() => {
    let cancelled = false;

    getProfile()
      .then((data) => {
        if (!cancelled) setProfile(data);
      })
      .catch(() => {
        /* the sidebar works without it */
      });

    return () => {
      cancelled = true;
    };
  }, [page]);

  const [saved, setSaved] = useState(0);

  useEffect(() => {
    let cancelled = false;
    const count = () => {
      getHistory()
        .then((items) => {
          if (!cancelled) setSaved(toCards(items).length);
        })
        .catch(() => {
          /* the sidebar works without history */
        });
    };
    count();
    window.addEventListener(LIBRARY_CHANGED, count);
    return () => {
      cancelled = true;
      window.removeEventListener(LIBRARY_CHANGED, count);
    };
  }, [page]);

  const fullName = [profile?.first_name, profile?.last_name]
    .filter(Boolean)
    .join(" ");

  return (
    <aside className="sidebar" data-open={open} aria-label="Main navigation">
      <div className="sidebar__brand">
        <span className="brand-mark">
          {["dashboard", "profile", "contact", "summary", "education", "skills", "experience", "projects", "certifications", "achievements", "resume", "resumes"].includes(page) ? <Layers size={22} /> : <FileText size={20} />}
        </span>

        <div>
          <div className="brand-name">ResumeAI</div>
          <div className="brand-tag">ATS resume builder</div>
        </div>
      </div>

      <nav className="sidebar__nav">
        {NAV_GROUPS.map((group) => (
          <div className="nav-group" key={group.title}>
            <div className="nav-group__title">{group.title}</div>

            {group.items.map((item) => {
              const Icon = item.icon;

              return (
                <button
                  key={item.value}
                  type="button"
                  className="nav-item"
                  aria-current={page === item.value ? "page" : undefined}
                  onClick={() => {
                    setPage(item.value);
                    onNavigate();
                  }}
                >
                  <Icon size={18} />
                  {item.title}
                  {item.value === "resumes" && saved > 0 && (
                    <span className="nav-count">{saved}</span>
                  )}
                </button>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="sidebar__foot">
        <div
          className="user-chip"
          role="button"
          tabIndex={0}
          onClick={() => setPage("profile")}
          onKeyDown={(event) => event.key === "Enter" && setPage("profile")}
        >
          <span className="avatar">
            {initials(profile?.first_name, profile?.last_name)}
          </span>

          <div>
            <div className="user-chip__name">
              {fullName || "Your profile"}
            </div>
            <div className="user-chip__meta">
              {profile?.professional_title || "Add your title in Profile"}
            </div>
          </div>
          <ChevronRight size={16} className="user-chip__go" />
        </div>

        {mode === "production" && user && (
          <div className="user-chip__meta" style={{ marginTop: 10 }}>
            Signed in as {user.email}
          </div>
        )}

        <button
          type="button"
          className="nav-item signout"
          onClick={signOut}
          style={{ marginTop: 10 }}
        >
          <LogOut size={18} />
          Sign out
        </button>
      </div>
    </aside>
  );
}
