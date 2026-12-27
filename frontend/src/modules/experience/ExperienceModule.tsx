import { useEffect, useState, type ChangeEvent } from "react";
import {
  Briefcase,
  Building2,
  Calendar,
  ChartColumn,
  Check,
  CodeXml,
  Layers,
  Lightbulb,
  MapPin,
  Pencil,
  Plus,
  RotateCcw,
  Save,
  User,
  Zap,
  type LucideIcon,
} from "lucide-react";

import Button from "../../components/ui/Button";
import DeleteButton from "../../components/ui/DeleteButton";
import { CardHead, IconInput, PageHead } from "../../components/PageKit";
import "../../components/study.css";
import "../../components/career.css";
import { useToast } from "../../context/ToastContext";
import { formatRange, toList } from "../../utils/format";
import {
  addExperience,
  deleteExperience,
  getExperience,
  updateExperience,
} from "../../services/experience";

type ExperienceItem = {
  id: string;
  company?: string;
  position?: string;
  employment_type?: string;
  location?: string;
  start_date?: string;
  end_date?: string;
  technologies?: unknown;
  responsibilities?: unknown;
};

type ExperienceForm = {
  company: string;
  position: string;
  employment_type: string;
  location: string;
  start_date: string;
  end_date: string;
  technologies: string;
  responsibilities: string;
};

const EMPTY_FORM: ExperienceForm = {
  company: "",
  position: "",
  employment_type: "",
  location: "",
  start_date: "",
  end_date: "",
  technologies: "",
  responsibilities: "",
};

const TYPES = ["Internship", "Full-time", "Part-time", "Freelance", "Contract"];
const VERBS = [
  "Built",
  "Developed",
  "Implemented",
  "Automated",
  "Optimized",
  "Designed",
  "Analyzed",
  "Monitored",
  "Improved",
];
const TIPS = [
  "Use a clear and specific job title.",
  "Start bullet points with action verbs (e.g., Built, Developed, Implemented).",
  "Mention the tools, technologies and frameworks used.",
  "Highlight measurable impact (e.g., improved performance by 40%).",
  "Keep 3–5 concise bullet points per experience.",
];

/** Calendar months covered by all entries; overlapping months count once. */
function totalDuration(items: ExperienceItem[]) {
  const months = new Set<number>();
  const index = (value: unknown) => {
    const match = /^(\d{4})-(\d{2})/.exec(String(value ?? ""));
    return match ? Number(match[1]) * 12 + Number(match[2]) - 1 : null;
  };
  const now = new Date().getFullYear() * 12 + new Date().getMonth();

  for (const item of items) {
    const start = index(item.start_date);
    if (start === null) continue;
    const end = Math.min(index(item.end_date) ?? now, now);
    for (let month = start; month <= end; month++) months.add(month);
  }

  const total = months.size;
  if (total < 12) return `${total} ${total === 1 ? "mo" : "mos"}`;
  return `${Math.round((total / 12) * 10) / 10} yrs`;
}

const distinct = (values: string[]) =>
  new Set(values.map((value) => value.trim().toLowerCase()).filter(Boolean)).size;

function keepShape(original: unknown, text: string, separator: RegExp, joiner: string) {
  if (!Array.isArray(original)) return text;
  return text === toList(original, separator).join(joiner)
    ? original
    : toList(text, separator);
}

export default function ExperienceModule() {
  const toast = useToast();
  const [form, setForm] = useState<ExperienceForm>(EMPTY_FORM);
  const [experience, setExperience] = useState<ExperienceItem[]>([]);
  const [saving, setSaving] = useState(false);
  const [editing, setEditing] = useState<ExperienceItem | null>(null);
  const [current, setCurrent] = useState(false);

  useEffect(() => {
    void load();
  }, []);

  async function load() {
    try {
      setExperience(await getExperience());
    } catch (error) {
      console.error(error);
      toast.error("Could not load your experience. Check that the backend is running.");
    }
  }

  function reset() {
    setForm(EMPTY_FORM);
    setEditing(null);
    setCurrent(false);
  }

  function edit(item: ExperienceItem) {
    setForm({
      company: item.company ?? "",
      position: item.position ?? "",
      employment_type: item.employment_type ?? "",
      location: item.location ?? "",
      start_date: item.start_date ?? "",
      end_date: item.end_date ?? "",
      technologies: toList(item.technologies).join(", "),
      responsibilities: toList(item.responsibilities, /\n+/).join("\n"),
    });
    setEditing(item);
    setCurrent(Boolean(item.start_date) && !item.end_date);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function add() {
    if (!form.company.trim()) {
      toast.error("Company is required.");
      return;
    }
    if (!form.position.trim()) {
      toast.error("Position is required.");
      return;
    }

    setSaving(true);
    try {
      if (editing) {
        await updateExperience(editing.id, {
          ...form,
          technologies: keepShape(editing.technologies, form.technologies, /,/, ", "),
          responsibilities: keepShape(
            editing.responsibilities,
            form.responsibilities,
            /\n+/,
            "\n"
          ),
        });
      } else {
        await addExperience(form);
      }
      const wasEditing = Boolean(editing);
      reset();
      await load();
      toast.success(wasEditing ? "Experience updated." : "Experience added.");
    } catch (error) {
      console.error(error);
      toast.error("Could not save this experience. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  async function remove(id: string) {
    try {
      await deleteExperience(id);
      if (id === editing?.id) reset();
      await load();
      toast.success("Experience removed.");
    } catch (error) {
      console.error(error);
      toast.error("Could not remove this experience. Please try again.");
    }
  }

  const set = (field: keyof ExperienceForm) =>
    (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setForm((value) => ({ ...value, [field]: event.target.value }));

  const lines = toList(form.responsibilities, /\n+/).length;
  const stats: [LucideIcon, string | number, string, string, string][] = [
    [Briefcase, experience.length, "Total Experience", "Total Experience", "violet"],
    [Calendar, totalDuration(experience), "Total Duration", "Total Duration", "blue"],
    [Building2, distinct(experience.map((item) => String(item.company ?? ""))), "Companies", "Companies", "amber"],
    [CodeXml, distinct(experience.flatMap((item) => toList(item.technologies))), "Technologies Used", "Technologies", "violet"],
  ];

  return (
    <div className="pg pg-exp">
      <PageHead
        icon={Briefcase}
        title="Experience"
        text="Internships, jobs and freelance work. Leave the end date empty if you still work there."
      />

      <div className="pg-tiles">
        {stats.map(([Icon, value, label, , tone]) => (
          <div className="pg-tile" data-tone={tone} key={label}>
            <i><Icon size={28} /></i>
            <span><b>{value}</b>{label}</span>
          </div>
        ))}
      </div>

      <div className="pg-grid" data-kind="experience">
        <div className="pg-main">
          <section className="pg-card">
            <div className="pg-top">
              <CardHead
                icon={Plus}
                title={editing ? "Edit Experience" : "Add Experience"}
                text="Enter your work, internship or freelance experience details."
              />
            </div>
            <div className="pg-form pg-exp-form">
              <IconInput label="Company" required icon={<Building2 size={18} />} placeholder="e.g., Jivrus Technologies" value={form.company} onChange={set("company")} />
              <IconInput label="Position" required icon={<User size={18} />} placeholder="e.g., Cybersecurity Intern" value={form.position} onChange={set("position")} />
              <IconInput label="Employment Type" chevron options={TYPES} icon={<Briefcase size={18} />} placeholder="Select type" value={form.employment_type} onChange={set("employment_type")} />
              <IconInput label="Location" icon={<MapPin size={18} />} placeholder="e.g., Bengaluru, India" value={form.location} onChange={set("location")} />
              <IconInput label="Start Date" icon={<Calendar size={18} />} type="month" value={form.start_date} onChange={set("start_date")} />
              <IconInput label="End Date" icon={<Calendar size={18} />} type="month" disabled={current} value={form.end_date} onChange={set("end_date")} />
              <label className="pg-current">
                <input
                  type="checkbox"
                  checked={current}
                  onChange={(event) => {
                    setCurrent(event.target.checked);
                    if (event.target.checked) {
                      setForm((value) => ({ ...value, end_date: "" }));
                    }
                  }}
                />
                Currently working here
              </label>
              <IconInput label="Technologies" wide icon={<Layers size={18} />} placeholder="Add technologies, separated by commas (e.g., Python, Nmap, Wireshark)" value={form.technologies} onChange={set("technologies")} />
              <div className="pg-field pg-area">
                <label htmlFor="exp-duties">Responsibilities</label>
                <textarea
                  id="exp-duties"
                  rows={4}
                  placeholder={"• Describe your key contributions and achievements...\n• Use action verbs and measurable impact (if possible)..."}
                  value={form.responsibilities}
                  onChange={set("responsibilities")}
                />
                <small>
                  <span>One responsibility per line</span>
                  <span>{lines} {lines === 1 ? "line" : "lines"}</span>
                </small>
              </div>
            </div>
            <div className="pg-foot pg-foot--split">
              <Button variant="secondary" icon={<RotateCcw size={18} />} onClick={reset}>
                Reset
              </Button>
              <Button
                icon={editing ? <Save size={18} /> : <Plus size={18} />}
                loading={saving}
                onClick={add}
              >
                {editing ? "Save Experience" : "Add Experience"}
              </Button>
            </div>
          </section>

          <section className="pg-card">
            <div className="pg-top">
              <CardHead icon={Briefcase} title="Your Experience">
                <span className="pg-count">
                  {experience.length} {experience.length === 1 ? "record" : "records"}
                </span>
              </CardHead>
            </div>
            {experience.length === 0 && (
              <p className="pg-none">Freshers can add internships, freelance work or open-source contributions.</p>
            )}
            {experience.map((item) => {
              const range = formatRange(item.start_date, item.end_date);
              const tech = toList(item.technologies);
              const duties = toList(item.responsibilities, /\n+/);
              const hasContent = item.position || item.company;

              return (
                <article className="pg-record" key={item.id}>
                  <i><Building2 size={32} /></i>
                  <div>
                    <h3>{item.position || "Untitled role"}</h3>
                    <p>
                      {[item.company, item.employment_type].filter(Boolean).join(" · ") ||
                        (hasContent ? "" : "No company or position saved")}
                    </p>
                    {(item.location || range) && (
                      <div className="pg-meta">
                        {item.location && <span><MapPin size={15} />{item.location}</span>}
                        {range && <span><Calendar size={15} />{range}</span>}
                      </div>
                    )}
                    {duties.length > 0 && (
                      <ul>
                        {duties.slice(0, 3).map((duty, index) => <li key={index}>{duty}</li>)}
                      </ul>
                    )}
                    {tech.length > 0 && (
                      <div className="pg-pills">
                        {tech.map((technology) => <span key={technology}>{technology}</span>)}
                      </div>
                    )}
                  </div>
                  <div className="pg-acts">
                    <button type="button" className="btn btn--ghost btn--sm btn--icon" aria-label="Edit" onClick={() => edit(item)}>
                      <Pencil size={16} />
                    </button>
                    <DeleteButton onConfirm={() => remove(item.id)} />
                  </div>
                </article>
              );
            })}
          </section>
        </div>

        <aside>
          <section className="pg-card">
            <CardHead icon={Lightbulb} title="Tips for a Strong Experience" />
            <ul className="pg-ticks">
              {TIPS.map((tip) => (
                <li key={tip}><i><Check size={14} strokeWidth={3.5} /></i>{tip}</li>
              ))}
            </ul>
          </section>
          <section className="pg-card">
            <CardHead icon={Zap} title="Action Verbs (Examples)" />
            <div className="pg-verbs">{VERBS.map((verb) => <span key={verb}>{verb}</span>)}</div>
          </section>
          <section className="pg-card">
            <CardHead icon={ChartColumn} title="Summary" />
            <ul className="pg-rows">
              {stats.map(([Icon, value, label, short]) => (
                <li key={label}><Icon size={18} /><b>{value}</b>{short}</li>
              ))}
            </ul>
          </section>
        </aside>
      </div>
    </div>
  );
}
