import { useCallback, useEffect, useRef, useState } from "react";
import { Box, ChartLine, Check, CircleCheck, CodeXml, ExternalLink, Folder, Layers, Link as LinkIcon, Pencil, Plus, RotateCcw, Star, Target, Trophy } from "lucide-react";

import Button from "../../components/ui/Button";
import Toggle from "../../components/ui/Toggle";
import DeleteButton from "../../components/ui/DeleteButton";
import { CardHead, PageHead } from "../../components/PageKit";
import { FeatureToggle, Rows, Tiles, Tips, type Stat } from "../../components/Blocks";
import { useToast } from "../../context/ToastContext";
import { toList } from "../../utils/format";
import { isWebUrl } from "../../utils/urls";
import {
  getProjects,
  addProject,
  updateProject,
  setProjectSelected,
  deleteProject,
} from "../../services/projects";
import {
  EMPTY_PROJECT,
  changedFields,
  isSelected,
  toForm,
  toRecord,
  validateProject,
} from "../../utils/projects";
import type { ProjectForm } from "../../utils/projects";
import ProjectFields from "./ProjectFields";

const TIPS = [
  "Use a clear and impactful title.",
  "Add GitHub and live demo links (if available).",
  "Highlight your key contributions and features.",
  "Mention the technologies and architecture used.",
  "Include measurable results (e.g., accuracy, speed, users).",
];

const quality = (p: ProjectForm): [string, boolean][] => [
  ["Title and description", Boolean(p.title.trim() && (p.description.trim() || p.highlights.trim()))],
  ["Technologies used", Boolean(p.technologies.trim())],
  ["Key highlights (bullet points)", Boolean(p.highlights.trim())],
  ["At least one link (GitHub / Live Demo)", Boolean(p.github.trim() || p.live_demo.trim())],
  ["Add measurable metric (optional)", Boolean(p.metrics.trim())],
];

type Editing = {
  id: string;
  version: string;
  original: ProjectForm;
  form: ProjectForm;
  hasDescription: boolean;
};

export default function ProjectsModule() {
  const toast = useToast();
  const [form, setForm] = useState<ProjectForm>(EMPTY_PROJECT);
  const [projects, setProjects] = useState<any[]>([]);
  const [saving, setSaving] = useState(false);
  const [editing, setEditing] = useState<Editing | null>(null);
  const [updating, setUpdating] = useState(false);
  const [toggling, setToggling] = useState<string[]>([]);
  const busy = useRef(false);
  const latest = useRef(0);
  const editor = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    const request = ++latest.current;
    try {
      const data = await getProjects();
      if (request === latest.current) setProjects(data);
    } catch (error) {
      console.error(error);
      toast.error("Could not load your projects. Check that the backend is running.");
    }
  }, [toast]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    editor.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [editing?.id]);

  async function save() {
    if (busy.current) return;
    const problem = validateProject(form);
    if (problem) {
      toast.error(problem);
      return;
    }
    busy.current = true;
    setSaving(true);
    try {
      await addProject(toRecord(form));
      setForm(EMPTY_PROJECT);
      await load();
      toast.success("Project added.");
    } catch (error) {
      console.error(error);
      toast.error("Could not add this project. Please try again.");
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }

  function edit(project: any) {
    const original = toForm(project);
    setEditing({
      id: project.id,
      version: project.version,
      original,
      form: original,
      hasDescription: project.description !== undefined,
    });
  }

  async function saveEdit() {
    if (!editing || busy.current) return;
    const problem = validateProject(editing.form);
    if (problem) {
      toast.error(problem);
      return;
    }
    busy.current = true;
    setUpdating(true);
    try {
      await updateProject(editing.id, editing.version,
        changedFields(editing.original, editing.form));
      setEditing(null);
      await load();
      toast.success("Project updated.");
    } catch (error: any) {
      console.error(error);
      if (error?.response?.status === 409) {
        await load();
        toast.error("This project changed elsewhere. Cancel, then edit it again.");
      } else {
        toast.error("Could not save your changes. Please try again.");
      }
    } finally {
      busy.current = false;
      setUpdating(false);
    }
  }

  function mark(id: string, enabled: boolean) {
    latest.current++;
    setProjects((items) => items.map((item) => item.id === id
      ? { ...item, enabled, excluded: enabled ? false : item.excluded }
      : item));
  }

  async function toggle(project: any, enabled: boolean) {
    setToggling((ids) => [...ids, project.id]);
    mark(project.id, enabled);
    try {
      await setProjectSelected(project.id, enabled);
    } catch (error) {
      console.error(error);
      latest.current++;
      setProjects((items) => items.map((item) => item.id === project.id ? project : item));
      toast.error("Could not change the selection. Please try again.");
      await load();
    } finally {
      setToggling((ids) => ids.filter((id) => id !== project.id));
    }
  }

  async function remove(project: any) {
    try {
      await deleteProject(project.id, project.version);
      if (editing?.id === project.id) setEditing(null);
      await load();
      toast.success("Project removed.");
    } catch (error) {
      console.error(error);
      await load();
      toast.error("Could not remove this project. Please try again.");
    }
  }

  const selected = projects.filter(isSelected).length;
  const featured = projects.filter((project) => project.featured === true).length;
  const unique = new Set(
    projects.flatMap((project) => toList(project.technologies)).map((technology) => technology.toLowerCase())
  ).size;
  const live = projects.filter((project) => isWebUrl(project.live_demo)).length;
  const ready = projects.length
    ? Math.round((projects.filter((project) => !validateProject(toForm(project))).length / projects.length) * 100)
    : 0;

  const draft = editing?.form ?? (JSON.stringify(form) === JSON.stringify(EMPTY_PROJECT) ? null : form);
  const saved = projects.map((project) => quality(toForm(project)));
  const checks = draft
    ? quality(draft)
    : quality(EMPTY_PROJECT).map(([label], index): [string, boolean] =>
        [label, saved.length > 0 && saved.every((list) => list[index][1])]);
  const score = checks.filter(([, done]) => done).length;

  const tiles: Stat[] = [
    [Layers, projects.length, "Total Projects", "violet"],
    [Star, featured, "Featured", "amber"],
    [CodeXml, unique, "Technologies Used", "blue"],
    [Trophy, `${ready}%`, "Resume Ready", "violet"],
  ];

  return (
    <div className="pg pg-show">
      <PageHead icon={Folder} title="Projects" text="Showcase the projects you've built. Strong projects increase your chances of getting shortlisted." />
      <Tiles stats={tiles} />

      <div className="pg-grid" data-kind="show">
        <div className="pg-main">
          <section className="pg-card">
            <div className="pg-top">
              <CardHead icon={Plus} title="Add Project" text="Add a project with key details, tech stack and your contributions." />
            </div>
            <ProjectFields form={form} onChange={setForm} />
            <div className="pg-foot pg-foot--split">
              <FeatureToggle title="Featured project" text="Gets priority when projects rank equally"
                checked={form.featured}
                onChange={(featured) => setForm({ ...form, featured })} />
              <Button variant="secondary" icon={<RotateCcw size={18} />} onClick={() => setForm(EMPTY_PROJECT)}>
                Reset
              </Button>
              <Button icon={<Plus size={18} />} loading={saving} onClick={save}>
                Add Project
              </Button>
            </div>
          </section>

          {editing && (
            <div ref={editor}>
              <section className="pg-card">
                <div className="pg-top">
                  <CardHead icon={Pencil} title="Edit Project" text={editing.original.title} />
                </div>
                <ProjectFields form={editing.form}
                  onChange={(next) => setEditing({ ...editing, form: next })}
                  showDescription={editing.hasDescription} />
                <div className="pg-foot pg-foot--split">
                  <FeatureToggle title="Featured project" text="Gets priority when projects rank equally"
                    checked={editing.form.featured}
                    onChange={(featured) => setEditing({
                      ...editing, form: { ...editing.form, featured },
                    })} />
                  <Button variant="secondary" disabled={updating} onClick={() => setEditing(null)}>
                    Cancel
                  </Button>
                  <Button loading={updating} onClick={saveEdit}>Save changes</Button>
                </div>
              </section>
            </div>
          )}
        </div>

        <aside>
          <Tips title="Tips for Great Projects" tips={TIPS} />
          <section className="pg-card">
            <CardHead icon={Target} title="Project Quality" text="Make your projects more impactful." />
            <div className="pg-quality">
              <div className="pg-bar"><div style={{ width: `${(score / checks.length) * 100}%` }} /></div>
              <span>{score} / {checks.length}</span>
            </div>
            <ul className="pg-checks">
              {checks.map(([label, done]) => (
                <li key={label} data-done={done}>
                  <i>{done && <Check size={13} strokeWidth={3.5} />}</i>
                  {label}
                </li>
              ))}
            </ul>
          </section>
          <Rows icon={ChartLine} title="Quick Stats" stats={[
            [Layers, projects.length, "Total Projects", "violet"],
            [Star, featured, "Featured Projects", "violet"],
            [CodeXml, unique, "Unique Technologies", "violet"],
            [LinkIcon, live, "Projects with Live Demo", "violet"],
          ]} />
        </aside>
      </div>

      <section className="pg-card pg-projects">
        <div className="pg-top">
          <CardHead icon={Box} title="Your Projects" text={projects.length === 0 ? undefined : selected === 0
            ? "No projects are selected, so your next resume will have no Projects section."
            : "Only selected projects are used. Changes apply to the next resume you generate."}>
            {projects.length > 0 && <span>{selected} of {projects.length} selected</span>}
          </CardHead>
        </div>
        {projects.length === 0 ? (
          <p className="pg-none">No projects added yet. Two or three strong projects is a good start.</p>
        ) : (
          <div className="pg-cards">
            {projects.map((project) => {
              const tech = toList(project.technologies);
              const highlights = toList(project.highlights, /\n+/);
              return (
                <article className="pg-project" key={project.id}>
                  <header>
                    <div>
                      <h3>{project.title}</h3>
                      {project.featured && (
                        <span className="pg-badge"><CircleCheck size={12} />Featured</span>
                      )}
                      {project.description && <p>{project.description}</p>}
                    </div>
                    <div className="pg-acts">
                      <Button variant="secondary" size="sm" icon={<Pencil size={15} />}
                        aria-label={`Edit ${project.title}`} disabled={updating}
                        onClick={() => edit(project)} />
                      <DeleteButton onConfirm={() => remove(project)} />
                    </div>
                  </header>
                  <Toggle checked={isSelected(project)}
                    disabled={toggling.includes(project.id)}
                    aria-label={`Use ${project.title} in resumes`}
                    onChange={(event) => toggle(project, event.target.checked)}>
                    {isSelected(project) ? "Selected for resumes" : "Not selected"}
                  </Toggle>
                  {highlights.length > 0 && (
                    <ul>
                      {highlights.slice(0, 2).map((line, index) => <li key={index}>{line}</li>)}
                    </ul>
                  )}
                  {tech.length > 0 && (
                    <div className="pg-pills">
                      {tech.map((technology) => <span key={technology}>{technology}</span>)}
                    </div>
                  )}
                  {(isWebUrl(project.github) || isWebUrl(project.live_demo)) && (
                    <div className="pg-links">
                      {isWebUrl(project.github) && (
                        <a href={project.github} target="_blank" rel="noreferrer">
                          <CodeXml size={15} />Source code
                        </a>
                      )}
                      {isWebUrl(project.live_demo) && (
                        <a href={project.live_demo} target="_blank" rel="noreferrer">
                          <ExternalLink size={15} />Live demo
                        </a>
                      )}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
