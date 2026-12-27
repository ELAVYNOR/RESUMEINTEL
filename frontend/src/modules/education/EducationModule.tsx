import { useEffect, useState, type ChangeEvent } from "react";
import { BookOpen, Building2, Calendar, ChartColumn, Check, FileText, GraduationCap, Landmark, Layers, Lightbulb, Pencil, Plus, RotateCcw, Save, Star } from "lucide-react";

import Button from "../../components/ui/Button";
import DeleteButton from "../../components/ui/DeleteButton";
import { CardHead, IconInput, PageHead } from "../../components/PageKit";
import "../../components/study.css";
import { useToast } from "../../context/ToastContext";
import { formatRange } from "../../utils/format";
import { getEducation, addEducation, updateEducation, deleteEducation } from "../../services/education";

const DEGREES = ["Bachelor of Technology", "Bachelor of Engineering", "Bachelor of Science", "Bachelor of Computer Applications", "Master of Technology", "Master of Computer Applications", "Diploma"];
const BRANCHES = ["Artificial Intelligence & Machine Learning", "Computer Science and Engineering", "Information Technology", "Data Science", "Electronics and Communication", "Mechanical Engineering", "Civil Engineering"];
const UNIVERSITIES = ["RGPV", "Rajiv Gandhi Proudyogiki Vishwavidyalaya"];
const TIPS = [
  "Use the full degree name (e.g., Bachelor of Technology).",
  "Add your specialization or branch.",
  "Include college and university names.",
  "Mention CGPA or percentage (if good).",
  "Use consistent and correct dates.",
];

export default function EducationModule() {
  const toast = useToast();
  const empty = {
    degree: "", specialization: "", college: "", university: "",
    cgpa: "", start_date: "", end_date: "",
  };
  const [education, setEducation] = useState<any[]>([]);
  const [form, setForm] = useState(empty);
  const [saving, setSaving] = useState(false);
  const [editing, setEditing] = useState("");

  useEffect(() => { void load(); }, []);

  async function load() {
    try {
      setEducation(await getEducation());
    } catch (error) {
      console.error(error);
      toast.error("Could not load your education. Check that the backend is running.");
    }
  }

  function reset() {
    setForm(empty);
    setEditing("");
  }

  function edit(item: any) {
    setForm({ ...empty, ...item });
    setEditing(item.id);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function add() {
    if (!form.degree.trim()) { toast.error("Degree is required."); return; }
    if (!form.specialization.trim()) { toast.error("Specialization is required."); return; }
    if (!form.college.trim()) { toast.error("College name is required."); return; }
    if (!form.start_date) { toast.error("Start date is required."); return; }
    if (!form.end_date) { toast.error("End date is required."); return; }
    if (form.cgpa) {
      const cgpa = Number(form.cgpa);
      if (isNaN(cgpa) || cgpa < 0 || cgpa > 10) {
        toast.error("CGPA must be between 0 and 10.");
        return;
      }
    }
    setSaving(true);
    try {
      if (editing) await updateEducation(editing, form);
      else await addEducation(form);
      reset();
      await load();
      toast.success(editing ? "Education updated." : "Education added.");
    } catch (error) {
      console.error(error);
      toast.error("Could not save this education. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  async function remove(id: string) {
    try {
      await deleteEducation(id);
      if (id === editing) reset();
      await load();
      toast.success("Education removed.");
    } catch (error) {
      console.error(error);
      toast.error("Could not remove this education. Please try again.");
    }
  }

  const set = (field: string) => (event: ChangeEvent<HTMLInputElement>) =>
    setForm({ ...form, [field]: event.target.value });
  const latest = [...education]
    .filter((item) => item.cgpa)
    .sort((a, b) => String(b.end_date).localeCompare(String(a.end_date)))[0];

  return (
    <div className="pg">
      <PageHead icon={GraduationCap} title="Education" text="Add your degrees, colleges and academic results." />
      <div className="pg-grid" data-kind="education">
        <div className="pg-main">
          <section className="pg-card">
            <div className="pg-top">
              <CardHead icon={Plus} title={editing ? "Edit Education" : "Add Education"} text="Enter your academic details and add them to your resume." />
            </div>
            <div className="pg-form pg-edu">
              <IconInput label="Degree" required chevron options={DEGREES} icon={<GraduationCap size={18} />} placeholder="Bachelor of Technology" value={form.degree} onChange={set("degree")} />
              <IconInput label="Specialization" required chevron options={BRANCHES} icon={<Layers size={18} />} placeholder="Artificial Intelligence & Machine Learning" value={form.specialization} onChange={set("specialization")} />
              <IconInput label="College" required icon={<Building2 size={18} />} value={form.college} onChange={set("college")} />
              <IconInput label="University" chevron options={UNIVERSITIES} icon={<GraduationCap size={18} />} value={form.university} onChange={set("university")} />
              <IconInput label="CGPA" hint="Out of 10 (e.g., 7.34)" icon={<ChartColumn size={18} />} inputMode="decimal" value={form.cgpa} onChange={set("cgpa")} />
              <IconInput label="Start Date" required icon={<Calendar size={18} />} type="month" value={form.start_date} onChange={set("start_date")} />
              <IconInput label="End Date" required icon={<Calendar size={18} />} type="month" value={form.end_date} onChange={set("end_date")} />
            </div>
            <div className="pg-foot pg-foot--split">
              <Button variant="secondary" icon={<RotateCcw size={18} />} onClick={reset}>Reset</Button>
              <Button icon={editing ? <Save size={18} /> : <Plus size={18} />} loading={saving} onClick={add}>
                {editing ? "Save Education" : "Add Education"}
              </Button>
            </div>
          </section>

          <section className="pg-card">
            <div className="pg-top">
              <CardHead icon={BookOpen} title="Your Education">
                <span className="pg-count">{education.length} {education.length === 1 ? "record" : "records"}</span>
              </CardHead>
            </div>
            {education.length === 0 && <p className="pg-none">No education added yet.</p>}
            {education.map((item) => {
              const range = formatRange(item.start_date, item.end_date);
              return (
                <article className="pg-record" key={item.id}>
                  <i><GraduationCap size={34} /></i>
                  <div>
                    <h3>{item.degree}</h3>
                    <p>{item.specialization}</p>
                    <div className="pg-meta">
                      <span><Landmark size={16} />{item.college}</span>
                      {item.university && <span><GraduationCap size={16} />{item.university}</span>}
                      {range && <span><Calendar size={16} />{range}</span>}
                    </div>
                    {item.cgpa && <span className="pg-cgpa"><ChartColumn size={15} />CGPA: {item.cgpa} / 10</span>}
                  </div>
                  <div className="pg-acts">
                    <button type="button" className="btn btn--ghost btn--sm btn--icon" aria-label="Edit" onClick={() => edit(item)}><Pencil size={16} /></button>
                    <DeleteButton onConfirm={() => remove(item.id)} />
                  </div>
                </article>
              );
            })}
          </section>
        </div>

        <aside>
          <section className="pg-card">
            <CardHead icon={Lightbulb} title="Tips for Education" />
            <ul className="pg-ticks">
              {TIPS.map((tip) => <li key={tip}><i><Check size={14} strokeWidth={3.5} /></i>{tip}</li>)}
            </ul>
          </section>
          <section className="pg-card">
            <CardHead icon={ChartColumn} title="Quick Stats" />
            <div className="pg-stats">
              <div className="pg-stat"><i><GraduationCap size={28} /></i><span><b>{education.length}</b>Education Added</span></div>
              <div className="pg-stat" data-tone="amber"><i><Star size={28} fill="currentColor" /></i><span><b>{latest?.cgpa ?? "–"}</b>Current CGPA</span></div>
            </div>
          </section>
          <section className="pg-card">
            <CardHead icon={FileText} title="Resume Preview (Education)" />
            <div className="pg-paper">
              <h3>Education</h3>
              {education.length === 0 && <p>Nothing added yet.</p>}
              {education.map((item) => (
                <article key={item.id}>
                  <strong>{[item.degree, item.specialization].filter(Boolean).join(" – ")}</strong>
                  <div>{[item.college, item.university].filter(Boolean).join(", ")}</div>
                  <div>{[formatRange(item.start_date, item.end_date), item.cgpa && `CGPA: ${item.cgpa} / 10`].filter(Boolean).join("  |  ")}</div>
                </article>
              ))}
            </div>
          </section>
        </aside>
      </div>
    </div>
  );
}
