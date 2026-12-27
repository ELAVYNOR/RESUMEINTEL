import { useEffect, useState } from "react";
import { Award, Building, Calendar, ChartColumn, ExternalLink, Link as LinkIcon, Pencil, Plus, Presentation, RotateCcw, Save, Star } from "lucide-react";

import Button from "../../components/ui/Button";
import DeleteButton from "../../components/ui/DeleteButton";
import { CardHead, IconInput, PageHead } from "../../components/PageKit";
import { FeatureToggle, Rows, Tiles, Tips, type Stat } from "../../components/Blocks";
import { useToast } from "../../context/ToastContext";
import { formatDate } from "../../utils/format";
import { isWebUrl } from "../../utils/urls";
import {
  getCertifications,
  addCertification,
  updateCertification,
  deleteCertification,
} from "../../services/certifications";

const TIPS = [
  "Use the official certificate title.",
  "Mention the issuing organization (e.g., Google).",
  "Add the issue date (month & year).",
  "Include a verification link (if available).",
  "Keep it relevant to your domain and skills.",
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

export default function CertificationsModule() {
  const toast = useToast();
  const empty = {
    title: "",
    issuer: "",
    issue_date: "",
    credential_url: "",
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
      setItems(await getCertifications());
    } catch (error) {
      console.error(error);
      toast.error("Could not load your certifications. Check that the backend is running.");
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
      featured: item.featured === true,
    });
    setEditing(item);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function add() {
    if (!form.title.trim()) {
      toast.error("Certificate title is required.");
      return;
    }
    if (!form.issuer.trim()) {
      toast.error("Certificate issuer is required.");
      return;
    }
    if (!form.issue_date) {
      toast.error("Issue date is required.");
      return;
    }
    if (form.credential_url && !isWebUrl(form.credential_url)) {
      toast.error("Credential URL must be a valid http or https link.");
      return;
    }

    setSaving(true);
    try {
      if (editing) {
        await updateCertification(editing.id, form);
      } else {
        await addCertification(form);
      }
      reset();
      await load();
      toast.success(editing ? "Certification updated." : "Certification added.");
    } catch (error) {
      console.error(error);
      const detail = error && typeof error === "object" && "response" in error
        ? (error as any).response?.data?.detail
        : undefined;
      toast.error(typeof detail === "string"
        ? detail
        : "Could not save this certification. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  async function remove(id: string) {
    try {
      await deleteCertification(id);
      if (id === editing?.id) reset();
      await load();
      toast.success("Certification removed.");
    } catch (error) {
      console.error(error);
      toast.error("Could not remove this certification. Please try again.");
    }
  }

  const featured = items.filter((item) => item.featured === true).length;
  const newest = monthYear(latest(items, "issue_date"));
  const ready = items.length
    ? Math.round((items.filter((item) => item.title && item.issuer && item.issue_date).length / items.length) * 100)
    : 0;
  const tiles: Stat[] = [
    [Award, items.length, "Total Certifications", "violet"],
    [Star, featured, "Featured", "amber"],
    [Calendar, newest, "Latest Issued", "blue"],
    [ChartColumn, `${ready}%`, "Resume Ready", "violet"],
  ];

  return (
    <div className="pg pg-show">
      <PageHead icon={Award} title="Certifications" text="Courses and credentials that back up your skills and add credibility to your profile." />
      <Tiles stats={tiles} />

      <div className="pg-grid" data-kind="show">
        <div className="pg-main">
          <section className="pg-card">
            <div className="pg-top">
              <CardHead icon={Plus} title={editing ? "Edit Certification" : "Add Certification"} text="Add a certification or course you have completed." />
            </div>
            <div className="pg-form pg-showform">
              <IconInput label="Title" required icon={<Presentation size={18} />} placeholder="e.g., Google IT Automation with Python" value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} />
              <IconInput label="Issuer" required icon={<Building size={18} />} placeholder="e.g., Google, Coursera, Meta" value={form.issuer} onChange={(event) => setForm({ ...form, issuer: event.target.value })} />
              <IconInput label="Issue Date" required type="date" icon={<Calendar size={18} />} value={form.issue_date} onChange={(event) => setForm({ ...form, issue_date: event.target.value })} />
              <IconInput label="Credential URL" type="url" icon={<LinkIcon size={18} />} placeholder="https://..." hint="Optional link to verify it (e.g., Coursera, Google, Credly)" value={form.credential_url} onChange={(event) => setForm({ ...form, credential_url: event.target.value })} />
            </div>
            <div className="pg-foot pg-foot--split">
              <FeatureToggle star title="Mark as featured" text="Show this certification first on your resume" checked={form.featured} onChange={(featured) => setForm({ ...form, featured })} />
              <Button variant="secondary" icon={<RotateCcw size={18} />} onClick={reset}>
                Reset
              </Button>
              <Button icon={editing ? <Save size={18} /> : <Plus size={18} />} loading={saving} onClick={add}>
                {editing ? "Save Certification" : "Add Certification"}
              </Button>
            </div>
          </section>

          <section className="pg-card">
            <div className="pg-top">
              <CardHead icon={Award} title="Your Certifications" text="Featured certifications are used first on your resume.">
                <span className="pg-count">{items.length} {items.length === 1 ? "record" : "records"}</span>
              </CardHead>
            </div>
            {items.length === 0 && (
              <p className="pg-none">No certifications yet. Add a course or credential above.</p>
            )}
            {ordered(items).map((item) => (
              <article className="pg-record" key={item.id}>
                <div className="pg-logo">
                  <i aria-hidden="true">{String(item.issuer || item.title || "?").trim().charAt(0).toUpperCase()}</i>
                  {item.featured === true && (
                    <span className="pg-badge"><Star size={12} />Featured</span>
                  )}
                </div>
                <div>
                  <h3>{item.title}</h3>
                  <p>{item.issuer}</p>
                  <div className="pg-meta">
                    {item.issue_date && (
                      <span><Calendar size={15} />{formatDate(item.issue_date)}</span>
                    )}
                    {isWebUrl(item.credential_url) && (
                      <a href={item.credential_url} target="_blank" rel="noopener noreferrer">
                        <LinkIcon size={15} />View Credential<ExternalLink size={14} />
                      </a>
                    )}
                  </div>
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
          <Tips title="Tips for Certifications" tips={TIPS} />
          <Rows icon={ChartColumn} title="Certification Summary" stats={[
            [Award, items.length, "Total Added", "violet"],
            [Star, featured, "Featured", "amber"],
            [Calendar, newest, "Latest Certificate", "violet"],
          ]} />
        </aside>
      </div>
    </div>
  );
}
