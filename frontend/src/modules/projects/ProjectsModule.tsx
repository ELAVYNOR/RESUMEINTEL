import { useCallback, useEffect, useRef, useState } from "react";
import { ExternalLink, Folder, Link as LinkIcon, Pencil, Plus } from "lucide-react";

import Container from "../../components/ui/Container";
import SectionHeader from "../../components/ui/SectionHeader";
import Card from "../../components/ui/Card";
import Button from "../../components/ui/Button";
import Chip from "../../components/ui/Chip";
import Toggle from "../../components/ui/Toggle";
import EmptyState from "../../components/ui/EmptyState";
import DeleteButton from "../../components/ui/DeleteButton";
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
    load();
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

  return (
    <Container>
      <SectionHeader
        title="Projects"
        subtitle="The generator ranks your projects against each job and picks the best matches."
      />
      <Card
        title="Add project"
        footer={
          <>
            <Toggle checked={form.featured}
              onChange={(e) => setForm({ ...form, featured: e.target.checked })}>
              Featured project
            </Toggle>
            <span style={{ flex: 1 }} />
            <Button icon={<Plus size={16} />} loading={saving} onClick={save}>
              Add project
            </Button>
          </>
        }
      >
        <ProjectFields form={form} onChange={setForm} />
      </Card>

      {editing && (
        <div ref={editor} className="stack" style={{ margin: "20px 0" }}>
          <Card
            title="Edit project"
            footer={
              <>
                <Toggle checked={editing.form.featured}
                  onChange={(e) => setEditing({
                    ...editing, form: { ...editing.form, featured: e.target.checked },
                  })}>
                  Featured project
                </Toggle>
                <span style={{ flex: 1 }} />
                <Button variant="secondary" disabled={updating} onClick={() => setEditing(null)}>
                  Cancel
                </Button>
                <Button loading={updating} onClick={saveEdit}>Save changes</Button>
              </>
            }
          >
            <ProjectFields form={editing.form}
              onChange={(next) => setEditing({ ...editing, form: next })}
              showDescription={editing.hasDescription} />
          </Card>
        </div>
      )}

      <Card
        title="Your projects"
        description={projects.length === 0 ? undefined : selected === 0
          ? "No projects are selected, so your next resume will have no Projects section."
          : "Only selected projects are used. Changes apply to the next resume you generate."}
        action={projects.length > 0
          ? <Chip>{selected} of {projects.length} selected</Chip>
          : undefined}
      >
        {projects.length === 0 ? (
          <EmptyState icon={<Folder size={20} />} title="No projects added yet"
            text="Add your first project above. Two or three strong projects is a good start." />
        ) : (
          <div className="item-grid">
            {projects.map((project) => {
              const tech = toList(project.technologies);
              const highlights = toList(project.highlights, /\n+/);
              return (
                <article className="item" key={project.id}>
                  <div className="item__top">
                    <div>
                      <h3 className="item__title">{project.title}</h3>
                      {project.featured && (
                        <div style={{ marginTop: 6 }}>
                          <span className="badge badge--accent">Featured</span>
                        </div>
                      )}
                      {project.description && <p className="item__sub">{project.description}</p>}
                    </div>
                    <div style={{ display: "flex", gap: 8 }}>
                      <Button variant="secondary" size="sm" icon={<Pencil size={14} />}
                        aria-label={`Edit ${project.title}`} disabled={updating}
                        onClick={() => edit(project)}>
                        Edit
                      </Button>
                      <DeleteButton onConfirm={() => remove(project)} />
                    </div>
                  </div>
                  <Toggle checked={isSelected(project)}
                    disabled={toggling.includes(project.id)}
                    aria-label={`Use ${project.title} in resumes`}
                    onChange={(e) => toggle(project, e.target.checked)}>
                    {isSelected(project) ? "Selected for resumes" : "Not selected"}
                  </Toggle>
                  {highlights.length > 0 && (
                    <ul className="item__list">
                      {highlights.slice(0, 2).map((line, i) => <li key={i}>{line}</li>)}
                    </ul>
                  )}
                  {tech.length > 0 && (
                    <div className="chips">
                      {tech.map((technology) => <Chip key={technology} small>{technology}</Chip>)}
                    </div>
                  )}
                  {(isWebUrl(project.github) || isWebUrl(project.live_demo)) && (
                    <div className="item__links">
                      {isWebUrl(project.github) && (
                        <a href={project.github} target="_blank" rel="noreferrer">
                          <LinkIcon size={14} />Source code
                        </a>
                      )}
                      {isWebUrl(project.live_demo) && (
                        <a href={project.live_demo} target="_blank" rel="noreferrer">
                          <ExternalLink size={14} />Live demo
                        </a>
                      )}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </Card>
    </Container>
  );
}
