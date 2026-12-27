import { useEffect, useState } from "react";
import { Award, Calendar, ChartColumn, Pencil, Plus, RotateCcw, Save, Star, Target, Trophy } from "lucide-react";

import Button from "../../components/ui/Button";
import DeleteButton from "../../components/ui/DeleteButton";
import { CardHead, IconInput, PageHead } from "../../components/PageKit";
import { Area, FeatureToggle, Rows, Tiles, Tips, type Stat } from "../../components/Blocks";
import { useToast } from "../../context/ToastContext";
import { formatDate, toList } from "../../utils/format";
import {
  getAchievements,
  addAchievement,
  updateAchievement,
  deleteAchievement,
} from "../../services/achievements";

const TIPS = [
  "Use a clear and specific title (e.g., \"Winner – Hackathon\").",
  "Mention the event/organization (e.g., Meta, Google).",
  "Add your role or contribution (if relevant).",
  "Highlight the impact or outcome (e.g., Top 5%, ₹1L prize).",
  "Keep it concise (1–3 bullet points).",
];

const latest = (items: any[], key: string) =>
  items.map((item) => String(item[key] ?? "")).filter(Boolean).sort().pop();

const monthYear = (value?: string) => {
  const date = new Date(value ?? "");
  return value && !Number.isNaN(date.getTime())
    ? date.toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" })
    : "—";
};

const ordered = (items: any[]) =>
  [...items].sort((a, b) => Number(b.featured === true) - Number(a.featured === true));

export default function AchievementsModule() {
  const toast = useToast();
  const empty = {
    title: "",
    description: "",
    date: "",
    featured: false,
  };
  const [form, setForm] = useState(empty);
  const [items, setItems] = useState<any[]>([]);
  const [saving, setSaving] = useState(false);
  const [editing, setEditing] = useState<any>(null);

  useEffect(() => {
    void load();
  }, []);

  async function load() {
    try {
      setItems(await getAchievements());
    } catch (error) {
      console.error(error);
      toast.error("Could not load your achievements. Check that the backend is running.");
    }
  }

  function reset() {
    setForm(empty);
    setEditing(null);
  }

  function edit(item: any) {
    setForm({
      ...empty,
      ...item,
      description: toList(item.description, /\n+/).join("\n"),
      featured: item.featured === true,
    });
    setEditing(item);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function add() {
    if (!form.title.trim()) {
      toast.error("Achievement title is required.");
      return;
    }
    if (!form.description.trim()) {
      toast.error("Achievement description is required.");
      return;
    }
    if (!form.date) {
      toast.error("Achievement date is required.");
      return;
    }

    setSaving(true);
    try {
      if (editing) {
        await updateAchievement(editing.id, form);
      } else {
        await addAchievement(form);
      }
      reset();
      await load();
      toast.success(editing ? "Achievement updated." : "Achievement added.");
    } catch (error) {
      console.error(error);
      toast.error("Could not save this achievement. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  async function remove(id: string) {
    try {
      await deleteAchievement(id);
      if (id === editing?.id) reset();
      await load();
      toast.success("Achievement removed.");
    } catch (error) {
      console.error(error);
      toast.error("Could not remove this achievement. Please try again.");
    }
  }

  const highlighted = items.filter((item) => item.featured === true).length;
  const newest = monthYear(latest(items, "date"));
  const ready = items.filter((item) => item.title && item.date && String(item.description ?? "").length).length;
  const tiles: Stat[] = [
    [Trophy, items.length, "Total Achievements", "violet"],
    [Star, highlighted, "Key Highlights", "amber"],
    [Calendar, newest, "Latest Achievement", "blue"],
    [Target, ready, "Resume Ready", "violet"],
  ];
  const startFirst = () => {
    const input = document.querySelector<HTMLInputElement>(".pg-show .pg-input input");
    input?.scrollIntoView({ behavior: "smooth", block: "center" });
    input?.focus({ preventScroll: true });
  };

  return (
    <div className="pg pg-show">
      <PageHead icon={Trophy} title="Achievements" text="Awards, rankings, and milestones worth mentioning on your resume." />
      <Tiles stats={tiles} />

      <div className="pg-grid" data-kind="show">
        <div className="pg-main">
          <section className="pg-card">
            <div className="pg-top">
              <CardHead icon={Plus} title={editing ? "Edit Achievement" : "Add Achievement"} text="Add an award, hackathon win, scholarship or notable milestone." />
            </div>
            <div className="pg-form pg-showform">
              <IconInput label="Title" required icon={<Trophy size={18} />} placeholder="e.g., Winner – Meta Global AI Developer Hackathon" value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} />
              <IconInput label="Date" required type="date" icon={<Calendar size={18} />} value={form.date} onChange={(event) => setForm({ ...form, date: event.target.value })} />
              <Area label="Description" required count rows={4} placeholder={"• Mention what you achieved and where (e.g., Winner, Finalist, Top 10%).\n• Include the context (e.g., Hackathon, Competition, Scholarship, Ranking).\n• Keep it concise and impact-focused."} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} />
            </div>
            <div className="pg-foot pg-foot--split">
              <FeatureToggle star title="Highlight on resume" text="List this achievement first on your resume." checked={form.featured} onChange={(featured) => setForm({ ...form, featured })} />
              <Button variant="secondary" icon={<RotateCcw size={18} />} onClick={reset}>Reset</Button>
              <Button icon={editing ? <Save size={18} /> : <Plus size={18} />} loading={saving} onClick={add}>
                {editing ? "Save Achievement" : "Add Achievement"}
              </Button>
            </div>
          </section>

          <section className="pg-card">
            <div className="pg-top">
              <CardHead icon={Award} title="Your Achievements" text="A list of your recorded achievements and milestones.">
                {items.length > 0 && (
                  <span className="pg-count">{items.length} {items.length === 1 ? "record" : "records"}</span>
                )}
              </CardHead>
            </div>
            {items.length === 0 && (
              <div className="pg-empty">
                <i><Trophy size={24} /></i>
                <strong>No achievements yet</strong>
                <p>Add your hackathon wins, competition rankings, scholarships or other notable milestones.</p>
                <Button variant="secondary" icon={<Plus size={16} />} onClick={startFirst}>
                  Add Your First Achievement
                </Button>
              </div>
            )}
            {ordered(items).map((item) => (
              <article className="pg-record" key={item.id}>
                <i><Trophy size={30} /></i>
                <div>
                  <h3>{item.title}</h3>
                  {item.featured === true && (
                    <span className="pg-badge"><Star size={12} />Highlighted</span>
                  )}
                  {item.date && (
                    <div className="pg-meta">
                      <span><Calendar size={15} />{formatDate(item.date)}</span>
                    </div>
                  )}
                  {item.description && (
                    <p className="pg-desc">{toList(item.description, /\n+/).join("\n")}</p>
                  )}
                </div>
                <div className="pg-acts">
                  <Button variant="secondary" size="sm" icon={<Pencil size={15} />} aria-label={`Edit ${item.title}`} onClick={() => edit(item)} />
                  <DeleteButton onConfirm={() => remove(item.id)} />
                </div>
              </article>
            ))}
          </section>
        </div>

        <aside>
          <Tips title="Tips for Great Achievements" tips={TIPS} />
          <Rows icon={ChartColumn} title="Quick Stats" stats={[
            [Trophy, items.length, "Total Added", "violet"],
            [Star, highlighted, "Highlighted", "amber"],
            [Target, ready, "Ready for Resume", "violet"],
          ]} />
        </aside>
      </div>
    </div>
  );
}
