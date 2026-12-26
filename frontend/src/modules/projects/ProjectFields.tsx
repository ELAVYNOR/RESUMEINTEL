import Field from "../../components/ui/Field";
import Input from "../../components/ui/Input";
import TextArea from "../../components/ui/TextArea";
import type { ProjectForm } from "../../utils/projects";

type Props = {
  form: ProjectForm;
  onChange: (form: ProjectForm) => void;
  showDescription?: boolean;
};

export default function ProjectFields({ form, onChange, showDescription }: Props) {
  const set = (key: Exclude<keyof ProjectForm, "featured">) =>
    (e: { target: { value: string } }) =>
    onChange({ ...form, [key]: e.target.value });

  return (
    <div className="form-grid">
      <Field label="Title" required wide>
        <Input value={form.title} onChange={set("title")} />
      </Field>
      <Field label="GitHub" required hint="Starts with https://github.com/">
        <Input type="url" value={form.github} onChange={set("github")} />
      </Field>
      <Field label="Live demo" hint="Optional">
        <Input type="url" value={form.live_demo} onChange={set("live_demo")} />
      </Field>
      <Field label="Technologies" required wide hint="Separate with commas">
        <Input value={form.technologies} onChange={set("technologies")} />
      </Field>
      <Field label="Highlights" required wide hint="One highlight per line">
        <TextArea rows={5} value={form.highlights} onChange={set("highlights")} />
      </Field>
      <Field label="Keywords" required wide hint="Used to match this project to job descriptions">
        <Input value={form.keywords} onChange={set("keywords")} />
      </Field>
      <Field label="Architecture" wide hint="Optional">
        <TextArea rows={2} value={form.architecture} onChange={set("architecture")} />
      </Field>
      <Field label="Metrics" wide hint="Optional. One recorded result per line">
        <TextArea rows={2} value={form.metrics} onChange={set("metrics")} />
      </Field>
      {showDescription && (
        <Field label="Description" wide hint="Optional">
          <TextArea rows={2} value={form.description} onChange={set("description")} />
        </Field>
      )}
    </div>
  );
}
