export type ProjectForm = {
  title: string;
  github: string;
  live_demo: string;
  technologies: string;
  highlights: string;
  keywords: string;
  architecture: string;
  metrics: string;
  description: string;
  featured: boolean;
};

export const EMPTY_PROJECT: ProjectForm = {
  title: "",
  github: "",
  live_demo: "",
  technologies: "",
  highlights: "",
  keywords: "",
  architecture: "",
  metrics: "",
  description: "",
  featured: false,
};

const list = (value: unknown, separator: RegExp): string[] => {
  const values = Array.isArray(value) ? value : String(value ?? "").split(separator);
  return values.map((item) => String(item).trim()).filter(Boolean);
};

const optional = (value: string, separator: RegExp) => {
  const result = list(value, separator);
  return result.length ? result : undefined;
};

export function isSelected(project: { enabled?: unknown; excluded?: unknown }): boolean {
  return project.enabled === undefined
    ? project.excluded !== true
    : project.enabled === true && project.excluded !== true;
}

export function toForm(project: Record<string, unknown>): ProjectForm {
  return {
    title: String(project.title ?? ""),
    github: String(project.github ?? ""),
    live_demo: String(project.live_demo ?? ""),
    technologies: list(project.technologies, /,/).join(", "),
    highlights: list(project.highlights, /\n+/).join("\n"),
    keywords: list(project.keywords, /,/).join(", "),
    architecture: String(project.architecture ?? ""),
    metrics: list(project.metrics, /\n+/).join("\n"),
    description: String(project.description ?? ""),
    featured: project.featured === true,
  };
}

function storedValue(key: keyof ProjectForm, value: ProjectForm[keyof ProjectForm]) {
  if (key === "technologies" || key === "keywords") {
    return optional(String(value), /,/);
  }
  if (key === "highlights" || key === "metrics") {
    return optional(String(value), /\n+/);
  }
  if (key === "architecture" || key === "description") {
    const text = String(value).trim();
    return text || undefined;
  }
  return value;
}

export function toRecord(form: ProjectForm): Record<string, unknown> {
  const record: Record<string, unknown> = {
    title: form.title.trim(),
    github: form.github.trim(),
    featured: form.featured,
  };
  for (const key of [
    "live_demo", "technologies", "highlights", "keywords",
    "architecture", "metrics", "description",
  ] as const) {
    const value = storedValue(key, form[key]);
    if (value !== undefined && value !== "") record[key] = value;
  }
  return record;
}

export function changedFields(original: ProjectForm, form: ProjectForm): Record<string, unknown> {
  const changes: Record<string, unknown> = { title: form.title.trim() };
  for (const key of Object.keys(form) as (keyof ProjectForm)[]) {
    if (key === "title" || form[key] === original[key]) continue;
    const value = storedValue(key, form[key]);
    changes[key] = value ?? (
      key === "technologies" || key === "highlights" || key === "keywords" || key === "metrics"
        ? []
        : ""
    );
  }
  return changes;
}

export function validateProject(form: ProjectForm): string | null {
  if (!form.title.trim()) return "Project title is required.";
  if (!form.github.trim()) return "GitHub URL is required.";
  if (!/^https:\/\/github\.com\/.+/.test(form.github.trim())) {
    return "Enter a valid GitHub URL.";
  }
  if (form.live_demo.trim() && !/^https?:\/\/.+/.test(form.live_demo.trim())) {
    return "Enter a valid Live Demo URL.";
  }
  if (!form.technologies.trim()) return "Technologies are required.";
  if (!form.highlights.trim()) return "Project highlights are required.";
  if (!form.keywords.trim()) return "Project keywords are required.";
  return null;
}
