import { ChartColumn, ExternalLink, GitBranch, Layers, Network, Tag, Type } from "lucide-react";

import { IconInput } from "../../components/PageKit";
import { Area } from "../../components/Blocks";
import type { ProjectForm } from "../../utils/projects";

type Props = {
  form: ProjectForm;
  onChange: (form: ProjectForm) => void;
  showDescription?: boolean;
};

export default function ProjectFields({ form, onChange, showDescription }: Props) {
  const set = (key: Exclude<keyof ProjectForm, "featured">) =>
    (event: { target: { value: string } }) =>
      onChange({ ...form, [key]: event.target.value });

  return (
    <div className="pg-form pg-showform">
      <IconInput label="Title" required wide icon={<Type size={18} />} placeholder="e.g., RiskGuard AI – Return Abuse Risk Manager" value={form.title} onChange={set("title")} />
      <IconInput label="GitHub" required type="url" icon={<GitBranch size={18} />} placeholder="https://github.com/username/repo" hint="Starts with https://github.com/" value={form.github} onChange={set("github")} />
      <IconInput label="Live Demo" type="url" icon={<ExternalLink size={18} />} placeholder="https://your-project.vercel.app" hint="Optional" value={form.live_demo} onChange={set("live_demo")} />
      <IconInput label="Technologies" required wide icon={<Layers size={18} />} placeholder="Add technologies, separated by commas (e.g., Python, FastAPI, React)" value={form.technologies} onChange={set("technologies")} />
      <Area label="Highlights" required rows={4} hint="One highlight per line" placeholder={"• Describe what you built and the problem it solves...\n• Mention key features, impact or results...\n• Keep it concise (2–4 bullet points)."} value={form.highlights} onChange={set("highlights")} />
      <IconInput label="Keywords" required icon={<Tag size={18} />} placeholder="e.g., AI, Backend, Security" value={form.keywords} onChange={set("keywords")} />
      <IconInput label="Architecture" icon={<Network size={18} />} placeholder="e.g., RAG, Microservices, Agentic" value={form.architecture} onChange={set("architecture")} />
      <Area label="Metrics" rows={1} icon={<ChartColumn size={18} />} hint="Optional. One recorded result per line" placeholder="e.g., 30% faster, 1K+ requests, 95% accuracy" value={form.metrics} onChange={set("metrics")} />
      {showDescription && (
        <Area label="Description" rows={2} hint="Optional" value={form.description} onChange={set("description")} />
      )}
    </div>
  );
}
