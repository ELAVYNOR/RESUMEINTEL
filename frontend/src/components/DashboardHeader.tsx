import { useEffect, useState } from "react";
import { Bell, Check, Menu, Plus, Search, Settings, Sparkles } from "lucide-react";

import { useApp, type Page } from "../context/AppContext";
import { useTheme } from "../context/ThemeContext";
import { useAuth } from "./AuthGate";
import { getKeys } from "../services/keys";
import { getProjects } from "../services/projects";
import { getSkills } from "../services/skills";
import { getHistory } from "../services/dashboard";
import ApiKeysDialog from "./ApiKeysDialog";
import { findNav } from "./nav";

type Hit = { label: string; kind: string; page: Page };

export default function DashboardHeader({ onMenu }: { onMenu: () => void }) {
  const { page, setPage } = useApp();
  const home = page === "dashboard";
  const { group, item } = findNav(page);
  const { toggleTheme, theme } = useTheme();
  const { signOut } = useAuth();
  const [hasKey, setHasKey] = useState(false);
  const [keysOpen, setKeysOpen] = useState(false);
  const [open, setOpen] = useState<"" | "search" | "bell" | "settings">("");
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<Hit[]>([]);
  const [notes, setNotes] = useState<Hit[]>([]);

  function refreshKeys() {
    getKeys()
      .then((data) => setHasKey(Object.values(data.providers).some((key) => key.saved)))
      .catch(() => setHasKey(false));
  }

  useEffect(() => {
    refreshKeys();
    Promise.allSettled([getProjects(), getSkills(), getHistory()]).then(
      ([projects, skills, history]) => {
        const found: Hit[] = [];
        const info: Hit[] = [];
        if (projects.status === "fulfilled") {
          for (const project of projects.value)
            found.push({ label: project.title, kind: "Project", page: "projects" });
          if (!projects.value.length)
            info.push({ label: "Add your first project", kind: "To do", page: "projects" });
        }
        if (skills.status === "fulfilled") {
          for (const category of Object.values<any>(skills.value))
            for (const skill of category?.skills ?? [])
              found.push({
                label: typeof skill === "string" ? skill : skill.name,
                kind: "Skill",
                page: "skills",
              });
        }
        if (history.status === "fulfilled") {
          for (const resume of history.value)
            found.push({ label: `${resume.title} – Resume`, kind: "Resume", page: "resume" });
          const latest = history.value[0];
          if (latest)
            info.push({ label: `Latest resume: ${latest.title}`, kind: "Ready", page: "resume" });
        }
        setItems(found.filter((hit) => hit.label));
        setNotes(info);
      }
    );
  }, []);

  const hits = query.trim()
    ? items.filter((item) => item.label.toLowerCase().includes(query.trim().toLowerCase())).slice(0, 8)
    : [];

  const row = (hit: Hit, index: number) => (
    <button key={index} type="button" onClick={() => setPage(hit.page)}>
      <span>{hit.label}</span><small>{hit.kind}</small>
    </button>
  );

  const toggle = (name: "bell" | "settings") => setOpen(open === name ? "" : name);

  return (
    <header
      className="topbar"
      onKeyDown={(event) => event.key === "Escape" && setOpen("")}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen("");
      }}
    >
      <button type="button" className="btn btn--ghost btn--icon menu-button" aria-label="Open navigation" onClick={onMenu}>
        <Menu size={20} />
      </button>
      <div className="topbar__crumbs">
        <span className="hide-sm" style={{ textTransform: "capitalize" }}>{group?.title}</span>
        <span className="hide-sm" aria-hidden="true">/</span>
        <strong>{item?.title}</strong>
      </div>
      <div className="topbar__spacer" />
      {home && <div className="dh-pop dh-search hide-sm">
        <Search size={16} />
        <input
          aria-label="Search projects, skills, resumes"
          placeholder="Search projects, skills, resumes..."
          value={query}
          onFocus={() => setOpen("search")}
          onChange={(event) => { setQuery(event.target.value); setOpen("search"); }}
        />
        {open === "search" && query.trim() && (
          <div className="dh-menu">{hits.length ? hits.map(row) : <p>No matches</p>}</div>
        )}
      </div>}
      <button type="button" className={hasKey && !home ? "dh-pill" : "dh-key"} onClick={() => setKeysOpen(true)}>
        {!hasKey && <Plus size={16} />}
        {hasKey && !home && <Check size={15} />}
        {hasKey ? "API key connected" : "Add API Key"}
      </button>
      {!home && <button type="button" className="dh-key hide-sm" onClick={() => setPage("resume")}>
        <Sparkles size={15} /> Generate Resume
      </button>}
      {home && <div className="dh-pop">
        <button type="button" className="dh-icon" aria-label="Notifications" onClick={() => toggle("bell")}>
          <Bell size={18} />{notes.length > 0 && <i />}
        </button>
        {open === "bell" && <div className="dh-menu">{notes.length ? notes.map(row) : <p>No notifications</p>}</div>}
      </div>}
      <div className="dh-pop">
        <button type="button" className="dh-icon" aria-label="Settings" onClick={() => toggle("settings")}>
          <Settings size={18} />
        </button>
        {open === "settings" && (
          <div className="dh-menu">
            <button type="button" onClick={toggleTheme}>{theme === "dark" ? "Light theme" : "Dark theme"}</button>
            <button type="button" onClick={() => setKeysOpen(true)}>API keys</button>
            <button type="button" onClick={() => setPage("profile")}>Edit profile</button>
            <button type="button" onClick={signOut}>Sign out</button>
          </div>
        )}
      </div>
      <ApiKeysDialog open={keysOpen} onClose={() => setKeysOpen(false)} onChanged={refreshKeys} />
    </header>
  );
}
