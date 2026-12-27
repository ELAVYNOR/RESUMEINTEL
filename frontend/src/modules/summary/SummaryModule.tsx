import { useEffect, useState } from "react";
import axios from "axios";
import { Bold, Check, Eye, FileText, Italic, Lightbulb, Link, List, Pencil, RotateCcw, Save, Sparkles } from "lucide-react";

import Button from "../../components/ui/Button";
import { CardHead, PageHead } from "../../components/PageKit";
import "../../components/study.css";
import { useToast } from "../../context/ToastContext";
import { getSummary, improveSummary, saveSummary } from "../../services/personal";

const PLAIN = "Your resume prints the summary as plain text";
const TIPS = [
  "Name your field and level (e.g., “AI and ML student”).",
  "Mention 2–4 core tools or technologies you use.",
  "Highlight what you build, learn or aim to do next.",
  "Keep it concise and aim for 40–70 words.",
];

export default function SummaryModule() {
  const toast = useToast();
  const [text, setText] = useState("");
  const [saved, setSaved] = useState("");
  const [saving, setSaving] = useState(false);
  const [improving, setImproving] = useState(false);

  useEffect(() => { void load(); }, []);

  async function load() {
    try {
      const data = await getSummary();
      setText(data.summary ?? "");
      setSaved(data.summary ?? "");
    } catch (error) {
      console.error(error);
      toast.error("Could not load your summary. Check that the backend is running.");
    }
  }

  async function save() {
    setSaving(true);
    try {
      await saveSummary({ summary: text });
      setSaved(text);
      toast.success("Summary saved.");
    } catch (error) {
      console.error(error);
      toast.error("Could not save your summary. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  async function improve() {
    if (!text.trim()) {
      toast.error("Write a summary first.");
      return;
    }
    setImproving(true);
    try {
      setText(await improveSummary(text));
      toast.info("Review the new text, then save it. Reset brings back your saved one.");
    } catch (error) {
      const detail = axios.isAxiosError(error) ? error.response?.data?.detail : null;
      toast.error(typeof detail === "string" ? detail : "Could not improve the summary.");
    } finally {
      setImproving(false);
    }
  }

  const words = text.trim() ? text.trim().split(/\s+/).length : 0;
  const length = words >= 40 && words <= 70 ? "Good length" : words > 70 ? "Too long" : "Too short";

  return (
    <div className="pg">
      <PageHead icon={FileText} title="Summary" text="Write a short professional summary that introduces you at the top of your resume." />
      <div className="pg-grid" data-kind="summary">
        <section className="pg-card">
          <div className="pg-top">
            <CardHead icon={Pencil} title="Professional Summary" text="A 2–3 sentence summary that highlights your background, key skills and goals." />
          </div>
          <div className="pg-editor">
            <div className="pg-tools">
              {[Bold, Italic, Link, List].map((Icon, index) => (
                <button key={index} type="button" disabled title={PLAIN} aria-label={["Bold", "Italic", "Link", "List"][index]}><Icon size={20} /></button>
              ))}
              <Button variant="secondary" icon={<Sparkles size={17} />} loading={improving} onClick={improve}>Improve with AI</Button>
            </div>
            <textarea aria-label="Summary" value={text} disabled={improving} onChange={(event) => setText(event.target.value)} />
          </div>
          <div className="pg-meter" data-state={length === "Good length" ? "good" : "off"}>
            <b>{words} words</b> • Ideal: 40 – 70 words
            <div className="pg-bar"><div style={{ width: `${Math.min(100, (words / 70) * 100)}%` }} /></div>
            <em>{length}</em>
          </div>
          <div className="pg-foot pg-foot--split">
            <Button variant="secondary" icon={<RotateCcw size={18} />} disabled={text === saved} onClick={() => setText(saved)}>Reset</Button>
            <Button icon={<Save size={18} />} loading={saving} onClick={save}>Save Summary</Button>
          </div>
        </section>
        <aside>
          <section className="pg-card pg-checkcard">
            <CardHead icon={Lightbulb} title="What Works Well" />
            <ul className="pg-ticks">
              {TIPS.map((tip) => (
                <li key={tip}><i><Check size={14} strokeWidth={3.5} /></i>{tip}</li>
              ))}
            </ul>
          </section>
          <section className="pg-card">
            <CardHead icon={Eye} title="Live Preview"><span className="pg-tag">How it appears on resume</span></CardHead>
            <div className="pg-paper">
              <h3>Professional Summary</h3>
              <p>{text || "Your summary will appear here."}</p>
            </div>
          </section>
        </aside>
      </div>
    </div>
  );
}
