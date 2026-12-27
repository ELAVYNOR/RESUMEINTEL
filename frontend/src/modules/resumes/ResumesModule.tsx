import { useCallback, useEffect, useState } from "react";
import {
  ArrowUpDown, Calendar, Check, ChevronLeft, ChevronRight, Download, EllipsisVertical, Eye,
  FileText, Image as ImageIcon, ImageOff, Search, User,
  type LucideIcon,
} from "lucide-react";

import DeleteButton from "../../components/ui/DeleteButton";
import { PageHead } from "../../components/PageKit";
import "../../components/career.css";
import "./resumes.css";
import { useApp } from "../../context/AppContext";
import { useToast } from "../../context/ToastContext";
import { deleteResumeVersion, getHistory, renameResume } from "../../services/dashboard";
import { LIBRARY_CHANGED, toCards, type ResumeCard } from "../../utils/library";

const PER_PAGE = 3;

const day = (value: string) =>
  new Date(value).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
const moment = (value: string) =>
  `${day(value)}, ${new Date(value).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" })}`;

export default function ResumesModule() {
  const toast = useToast();
  const app = useApp();
  const [cards, setCards] = useState<ResumeCard[] | null>(null);
  const [filter, setFilter] = useState<"all" | "photo" | "plain">("all");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("new");
  const [page, setPage] = useState(1);
  const [menu, setMenu] = useState("");
  const [renaming, setRenaming] = useState<{ key: string; title: string } | null>(null);

  const load = useCallback(async () => {
    try {
      setCards(toCards(await getHistory()));
    } catch (error) {
      console.error(error);
      setCards([]);
      toast.error("Could not load your resumes. Check that the backend is running.");
    }
  }, [toast]);

  useEffect(() => {
    void load();
  }, [load]);

  async function changed() {
    await load();
    window.dispatchEvent(new Event(LIBRARY_CHANGED));
  }

  async function remove(card: ResumeCard) {
    try {
      await deleteResumeVersion(card.id, card.variant);
      await changed();
      toast.success("Resume deleted.");
    } catch (error) {
      console.error(error);
      toast.error("Could not delete this resume. Please try again.");
    }
  }

  async function rename(card: ResumeCard) {
    const title = renaming?.title.trim();
    if (!title) {
      toast.error("Enter a title.");
      return;
    }
    try {
      await renameResume(card.id, card.variant, title);
      setRenaming(null);
      await changed();
    } catch (error) {
      console.error(error);
      toast.error("Could not rename this resume. Please try again.");
    }
  }

  const all = cards ?? [];
  const withPhoto = all.filter((card) => card.photo).length;
  const latest = all.map((card) => card.created).sort().pop();
  const words = query.trim().toLowerCase();
  const shown = all
    .filter((card) => filter === "all" || card.photo === (filter === "photo"))
    .filter((card) =>
      `${card.title} ${card.profile} ${card.skills.join(" ")} ${moment(card.created)}`
        .toLowerCase()
        .includes(words))
    .sort((a, b) =>
      sort === "title" ? a.title.localeCompare(b.title)
        : sort === "old" ? a.created.localeCompare(b.created)
          : b.created.localeCompare(a.created));
  const pages = Math.max(1, Math.ceil(shown.length / PER_PAGE));
  const current = Math.min(page, pages);
  const start = (current - 1) * PER_PAGE;

  const tiles: [LucideIcon, string | number, string, string][] = [
    [FileText, all.length, "Total Resumes", "violet"],
    [ImageIcon, withPhoto, "With Photo", "blue"],
    [ImageOff, all.length - withPhoto, "Without Photo", "amber"],
    [Calendar, latest ? day(latest) : "—", "Latest Generated", "blue"],
  ];

  return (
    <div className="pg pg-lib">
      <PageHead
        icon={FileText}
        title="My Resumes"
        text="All your generated resumes are saved here. They will remain until you delete them."
      />

      <div className="pg-tiles">
        {tiles.map(([Icon, value, label, tone]) => (
          <div className="pg-tile" data-tone={tone} key={label}>
            <i><Icon size={28} /></i>
            <span><b>{value}</b>{label}</span>
          </div>
        ))}
      </div>

      <div className="lib-tabs" role="tablist" aria-label="Photo filter">
        {([
          ["all", FileText, "All Resumes", all.length],
          ["photo", ImageIcon, "With Photo", withPhoto],
          ["plain", ImageOff, "Without Photo", all.length - withPhoto],
        ] as const).map(([key, Icon, label, total]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={filter === key}
            onClick={() => { setFilter(key); setPage(1); }}
          >
            <Icon size={20} />
            {label} ({total})
          </button>
        ))}
      </div>

      <div className="lib-tools">
        <label className="pg-input">
          <Search size={18} />
          <input
            value={query}
            aria-label="Search resumes"
            placeholder="Search by job title, role or date..."
            onChange={(event) => { setQuery(event.target.value); setPage(1); }}
          />
        </label>
        <label className="pg-input">
          <ArrowUpDown size={17} />
          <select
            value={sort}
            aria-label="Sort"
            onChange={(event) => { setSort(event.target.value); setPage(1); }}
          >
            <option value="new">Sort: Latest First</option>
            <option value="old">Sort: Oldest First</option>
            <option value="title">Sort: Title A–Z</option>
          </select>
        </label>
      </div>

      {cards === null && <p className="pg-none">Loading your resumes…</p>}
      {cards !== null && shown.length === 0 && (
        <p className="pg-card pg-none">
          {all.length === 0 ? "No saved resumes yet. " : "No resume matches this search or filter. "}
          {all.length === 0 && (
            <button type="button" className="lib-link" onClick={() => app.setPage("resume")}>
              Generate your first resume
            </button>
          )}
        </p>
      )}

      {shown.slice(start, start + PER_PAGE).map((card) => (
        <article className="pg-card lib-card" key={card.key}>
          <div className="lib-thumb" aria-hidden="true">
            {card.html
              ? <iframe src={card.html} title="" tabIndex={-1} loading="lazy" scrolling="no" />
              : <FileText size={32} />}
          </div>
          <div className="lib-body">
            {renaming?.key === card.key ? (
              <form onSubmit={(event) => { event.preventDefault(); void rename(card); }}>
                <input
                  autoFocus
                  maxLength={80}
                  aria-label="Resume title"
                  value={renaming.title}
                  onChange={(event) => setRenaming({ key: card.key, title: event.target.value })}
                />
                <button type="submit" className="btn btn--primary btn--sm">Save</button>
                <button type="button" className="btn btn--secondary btn--sm" onClick={() => setRenaming(null)}>Cancel</button>
              </form>
            ) : (
              <h3>{card.title}</h3>
            )}
            <div className="lib-meta">
              <span><Calendar size={16} />{moment(card.created)}</span>
              {card.profile && <span><User size={16} />{card.profile}</span>}
              <span className="lib-photo" data-photo={card.photo}>
                {card.photo ? <ImageIcon size={14} /> : <ImageOff size={14} />}
                {card.photo ? "With Photo" : "Without Photo"}
              </span>
            </div>
            {card.skills.length > 0 && (
              <div className="pg-pills">
                {card.skills.map((skill) => <span key={skill}>{skill}</span>)}
              </div>
            )}
          </div>
          <div className="lib-side">
            <span className="lib-done"><Check size={14} />Generated</span>
            <div>
              <a className="btn btn--secondary" href={card.pdf} target="_blank" rel="noreferrer">
                <Eye size={17} />View
              </a>
              <a
                className="btn btn--secondary"
                href={card.pdf}
                download={`${card.title.replace(/[\\/:*?"<>|]+/g, " ").trim() || "resume"}${card.photo ? " (photo)" : ""}.pdf`}
              >
                <Download size={17} />Download
              </a>
              <DeleteButton onConfirm={() => remove(card)} />
              <div className="lib-menu">
                <button
                  type="button"
                  className="btn btn--secondary btn--icon"
                  aria-label="More actions"
                  aria-expanded={menu === card.key}
                  onClick={() => setMenu(menu === card.key ? "" : card.key)}
                >
                  <EllipsisVertical size={18} />
                </button>
                {menu === card.key && (
                  <button
                    type="button"
                    className="lib-menu__item"
                    onClick={() => { setRenaming({ key: card.key, title: card.title }); setMenu(""); }}
                  >
                    Rename
                  </button>
                )}
              </div>
            </div>
          </div>
        </article>
      ))}

      {shown.length > 0 && (
        <nav className="lib-pages" aria-label="Pages">
          <div>
            <button type="button" aria-label="Previous page" disabled={current === 1} onClick={() => setPage(current - 1)}>
              <ChevronLeft size={18} />
            </button>
            {Array.from({ length: pages }, (_, index) => index + 1)
              .filter((number) => number === 1 || number === pages || Math.abs(number - current) <= 2)
              .map((number) => (
                <button
                  key={number}
                  type="button"
                  aria-current={number === current ? "page" : undefined}
                  onClick={() => setPage(number)}
                >
                  {number}
                </button>
              ))}
            <button type="button" aria-label="Next page" disabled={current === pages} onClick={() => setPage(current + 1)}>
              <ChevronRight size={18} />
            </button>
          </div>
          <span>Showing {start + 1} – {Math.min(start + PER_PAGE, shown.length)} of {shown.length}</span>
        </nav>
      )}
    </div>
  );
}
