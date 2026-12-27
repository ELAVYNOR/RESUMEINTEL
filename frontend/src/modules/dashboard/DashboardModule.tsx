import { useEffect, useState, type CSSProperties } from "react";
import {
  ArrowRight, Award, Check, ChartColumn, CirclePlus, CodeXml, Download,
  Eye, FileText, Folder, Layers, MoreVertical, Plus, Sparkles, Trophy,
  Upload, User, Zap, type LucideIcon,
} from "lucide-react";

import { useApp, type Page } from "../../context/AppContext";
import { useToast } from "../../context/ToastContext";
import { deleteHistory, getDashboard, getHistory, type HistoryItem } from "../../services/dashboard";
import { getProfile } from "../../services/personal";
import { getProjects } from "../../services/projects";
import { getSkills } from "../../services/skills";
import { getEducation } from "../../services/education";
import { getExperience } from "../../services/experience";
import { hasSkills } from "../../utils/skills";
import { toList } from "../../utils/format";

const STEPS: { key: string; label: string; page: Page }[] = [
  { key: "profile", label: "Add basic profile details", page: "profile" },
  { key: "education", label: "Add education information", page: "education" },
  { key: "experience", label: "Add work experience", page: "experience" },
  { key: "projects", label: "Add projects (recommended)", page: "projects" },
  { key: "skills", label: "Add key technical skills", page: "skills" },
];

function greeting() {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

function when(iso: string) {
  const date = new Date(iso);
  const day = date.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  const time = date.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" });
  return `${day} • ${time}`;
}

function activity(history: HistoryItem[], days: number) {
  return Array.from({ length: days }, (_, index) => {
    const date = new Date();
    date.setDate(date.getDate() - (days - 1 - index));
    const key = date.toDateString();
    return {
      key,
      label: days === 7
        ? date.toLocaleDateString("en-US", { weekday: "short" })
        : String(date.getDate()),
      count: history.filter((item) => new Date(item.created).toDateString() === key).length,
    };
  });
}

export default function DashboardModule() {
  const { setPage } = useApp();
  const toast = useToast();
  const [stats, setStats] = useState({ projects: 0, skills: 0, certifications: 0, achievements: 0 });
  const [firstName, setFirstName] = useState("");
  const [done, setDone] = useState<Record<string, boolean>>({});
  const [projects, setProjects] = useState<any[]>([]);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [days, setDays] = useState(7);
  const [menu, setMenu] = useState("");

  useEffect(() => { void load(); }, []);

  async function load() {
    const [counts, profile, education, experience, list, skills, runs] = await Promise.allSettled([
      getDashboard(), getProfile(), getEducation(), getExperience(),
      getProjects(), getSkills(), getHistory(),
    ]);
    const value = <T,>(result: PromiseSettledResult<T>) =>
      result.status === "fulfilled" ? result.value : undefined;
    const p: any = value(profile);
    const projectList: any[] = value(list) ?? [];
    const skillData: any = value(skills);
    if (counts.status === "fulfilled") setStats(counts.value);
    else toast.error("Could not load your dashboard. Check that the backend is running.");
    setFirstName(p?.first_name ?? "");
    setProjects(projectList.slice(0, 3));
    setHistory(value(runs) ?? []);
    setDone({
      profile: Boolean(p?.first_name && p?.last_name && p?.professional_title),
      education: Boolean((value(education) as any)?.length),
      experience: Boolean((value(experience) as any)?.length),
      projects: projectList.length > 0,
      skills: Boolean(skillData && hasSkills(skillData)),
    });
  }

  function openLatest(kind: "html" | "pdf") {
    const url = history.find((item) => item[kind])?.[kind];
    if (url) window.open(url, "_blank");
    else toast.info("Generate a resume first.");
  }

  async function remove(id: string) {
    setMenu("");
    try {
      await deleteHistory(id);
      setHistory((items) => items.filter((item) => item.id !== id));
    } catch {
      toast.error("Could not delete this resume.");
    }
  }

  const percentage = Math.round((STEPS.filter((step) => done[step.key]).length / STEPS.length) * 100);
  const bars = activity(history, days);
  const top = Math.ceil(Math.max(4, ...bars.map((bar) => bar.count)) / 4) * 4;
  const statCards: [Page, string, number, LucideIcon, string][] = [
    ["projects", "Projects", stats.projects, Layers, "violet"],
    ["skills", "Skills", stats.skills, CodeXml, "blue"],
    ["certifications", "Certifications", stats.certifications, Award, "amber"],
    ["achievements", "Achievements", stats.achievements, Trophy, "green"],
  ];
  const actions: [string, string, LucideIcon, () => void][] = [
    ["Generate Resume", "Create a job-tailored resume", Sparkles, () => setPage("resume")],
    ["Preview Resume", "Open your latest HTML resume", Eye, () => openLatest("html")],
    ["Download PDF", "Save your latest resume as PDF", Download, () => openLatest("pdf")],
    ["Add Project", "Add a new project with evidence", CirclePlus, () => setPage("projects")],
  ];

  return (
    <div className="dx">
      <section className="dx-card dx-hero">
        <div className="dx-hero__copy">
          <h1>{greeting()}{firstName && <>, <em>{firstName}</em></>} 👋</h1>
          <p>Turn your experience into an ATS-friendly, job-ready resume.</p>
          <div>
            <button type="button" className="dx-btn" onClick={() => setPage("resume")}><Sparkles size={18} /> Generate Resume</button>
            <button type="button" className="dx-btn dx-btn--line" disabled title="Coming soon"><Upload size={18} /> Upload Resume</button>
          </div>
        </div>
        <svg className="dx-art" viewBox="0 -12 380 200" aria-hidden="true">
          <circle cx="190" cy="185" r="160" fill="#7c3aed" opacity=".14" />
          <circle cx="190" cy="185" r="122" fill="none" stroke="#8b5cf6" strokeWidth="12" opacity=".4" />
          <g transform="rotate(14 250 100)">
            <rect x="215" y="42" width="102" height="140" rx="8" fill="#4c2a9a" />
            <rect x="188" y="30" width="108" height="148" rx="8" fill="#6d3fd1" />
            <rect x="148" y="14" width="112" height="152" rx="8" fill="#e9e5ff" />
            <circle cx="175" cy="45" r="15" fill="#8b5cf6" />
            <circle cx="175" cy="40" r="5" fill="#fff" />
            <path d="M165 55a10 8 0 0 1 20 0z" fill="#fff" />
            <g stroke="#a99be0" strokeWidth="5" strokeLinecap="round">
              <path d="M199 39h44M199 52h32M163 76h78M163 91h84M163 106h64M163 121h80M163 136h46" />
            </g>
          </g>
          <circle cx="245" cy="146" r="24" fill="#22c984" />
          <path d="m234 146 8 8 15-15" fill="none" stroke="#fff" strokeWidth="5" strokeLinecap="round" />
        </svg>
        <ul className="dx-checks">
          {["ATS Optimized", "Evidence-based Bullets", "Skill Validation", "Job-tailored Output"].map((text) => (
            <li key={text}><i><Check size={13} strokeWidth={3.5} /></i>{text}</li>
          ))}
        </ul>
      </section>

      <div className="dx-stats">
        {statCards.map(([page, label, count, Icon, tone]) => (
          <button key={page} type="button" className="dx-stat" data-tone={tone} onClick={() => setPage(page)}>
            <i><Icon size={28} /></i><span><b>{count}</b>{label}</span>
          </button>
        ))}
      </div>

      <div className="dx-mid">
        <section className="dx-card">
          <h2><User size={20} /> Profile Completion</h2>
          <p className="dx-sub">Complete your profile to get better, more accurate resumes.</p>
          <div className="dx-completion">
            <div className="dx-ring" style={{ "--p": percentage } as CSSProperties}>
              <span><b>{percentage}%</b>Complete</span>
            </div>
            <ul>{STEPS.map((step) => (
              <li key={step.key}>
                <button type="button" data-done={Boolean(done[step.key])} onClick={() => setPage(step.page)}>
                  <i>{done[step.key] && <Check size={12} strokeWidth={3.5} />}</i>{step.label}
                </button>
              </li>
            ))}</ul>
          </div>
        </section>

        <section className="dx-card">
          <header>
            <h2><ChartColumn size={20} /> Activity Overview</h2>
            <select aria-label="Activity range" value={days} onChange={(event) => setDays(Number(event.target.value))}>
              <option value={7}>Last 7 Days</option>
              <option value={30}>Last 30 Days</option>
            </select>
          </header>
          <div className="dx-chart">
            <div className="dx-axis">{[4, 3, 2, 1, 0].map((step) => <span key={step}>{(top / 4) * step}</span>)}</div>
            <div className="dx-bars" data-dense={days > 7}>
              {bars.map((bar) => (
                <div key={bar.key} title={`${bar.key}: ${bar.count} resume(s)`}>
                  <i style={{ height: `${(bar.count / top) * 100}%` }} /><span>{bar.label}</span>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="dx-card dx-quick">
          <h2><Zap size={20} /> Quick Actions</h2>
          <p className="dx-sub">Common tasks to get started quickly.</p>
          {actions.map(([title, text, Icon, run]) => (
            <button key={title} type="button" onClick={run}>
              <i><Icon size={19} /></i><span><b>{title}</b>{text}</span><ArrowRight size={17} />
            </button>
          ))}
        </section>
      </div>

      <div className="dx-bottom">
        <section className="dx-card">
          <header><h2><Folder size={20} /> Recent Projects</h2>
            <button type="button" className="dx-link" onClick={() => setPage("projects")}>View All <ArrowRight size={14} /></button>
          </header>
          {projects.length === 0 ? (
            <div className="dx-empty"><i><Folder size={20} /></i><b>No projects yet</b><span>Projects are the strongest evidence on a fresher resume.</span>
              <button type="button" className="dx-btn dx-btn--sm" onClick={() => setPage("projects")}><Plus size={16} /> Add a Project</button>
            </div>
          ) : (
            <ul className="dx-rows">{projects.map((project, index) => (
              <li key={project.id ?? index}><i><Folder size={18} /></i><div><b>{project.title}</b><span>{toList(project.technologies).slice(0, 4).join(" • ")}</span></div></li>
            ))}</ul>
          )}
        </section>

        <section className="dx-card">
          <header><h2><FileText size={20} /> Recent Resumes</h2>
            <button type="button" className="dx-link" onClick={() => setPage("resumes")}>View All <ArrowRight size={14} /></button>
          </header>
          {history.length === 0 ? (
            <div className="dx-empty"><i><FileText size={20} /></i><b>No resumes yet</b><span>Your generated resumes will appear here.</span>
              <button type="button" className="dx-btn dx-btn--sm" onClick={() => setPage("resume")}><Sparkles size={16} /> Generate Resume</button>
            </div>
          ) : (
            <ul className="dx-rows">{history.slice(0, 3).map((item) => (
              <li key={item.id}>
                <i><FileText size={18} /></i>
                <div><b>{item.title} – Resume{item.pdf ? <em data-kind="pdf">PDF</em> : item.html && <em>HTML</em>}</b><span>{when(item.created)}</span></div>
                <a href={item.html ?? undefined} target="_blank" rel="noreferrer" aria-label="Preview"><Eye size={18} /></a>
                <a href={item.pdf ?? undefined} download aria-label="Download PDF"><Download size={18} /></a>
                <div className="dx-more" onBlur={(event) => {
                  if (!event.currentTarget.contains(event.relatedTarget)) setMenu("");
                }}>
                  <button type="button" aria-label="More options" onClick={() => setMenu(menu === item.id ? "" : item.id)}><MoreVertical size={18} /></button>
                  {menu === item.id && <div className="dh-menu"><button type="button" onClick={() => void remove(item.id)}>Delete</button></div>}
                </div>
              </li>
            ))}</ul>
          )}
        </section>
      </div>
    </div>
  );
}
