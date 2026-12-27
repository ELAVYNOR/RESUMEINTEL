import { useId, type ReactNode, type TextareaHTMLAttributes } from "react";
import { Check, Lightbulb, Star, type LucideIcon } from "lucide-react";

import { CardHead } from "./PageKit";
import Toggle from "./ui/Toggle";
import "./study.css";
import "./career.css";
import "./showcase.css";

export type Stat = [LucideIcon, string | number, string, string];

export function Tiles({ stats }: { stats: Stat[] }) {
  return (
    <div className="pg-tiles">
      {stats.map(([Icon, value, label, tone]) => (
        <div className="pg-tile" data-tone={tone} key={label}>
          <i><Icon size={28} /></i>
          <span><b>{value}</b>{label}</span>
        </div>
      ))}
    </div>
  );
}

export function Tips({ title, tips }: { title: string; tips: string[] }) {
  return (
    <section className="pg-card">
      <CardHead icon={Lightbulb} title={title} />
      <ul className="pg-ticks">
        {tips.map((tip) => (
          <li key={tip}><i><Check size={14} strokeWidth={3.5} /></i>{tip}</li>
        ))}
      </ul>
    </section>
  );
}

export function Rows({ icon, title, stats }: { icon: LucideIcon; title: string; stats: Stat[] }) {
  return (
    <section className="pg-card">
      <CardHead icon={icon} title={title} />
      <ul className="pg-rows">
        {stats.map(([Icon, value, label, tone]) => (
          <li data-tone={tone} key={label}><Icon size={18} /><b>{value}</b>{label}</li>
        ))}
      </ul>
    </section>
  );
}

export function Area({ label, icon, required, hint, count, ...rest }:
  TextareaHTMLAttributes<HTMLTextAreaElement> & {
    label: string;
    icon?: ReactNode;
    required?: boolean;
    hint?: string;
    count?: boolean;
  }) {
  const id = useId();
  const lines = String(rest.value ?? "").split(/\n+/).filter((line) => line.trim()).length;
  return (
    <div className="pg-field pg-area" data-wide="true">
      <label htmlFor={id}>{label}{required && <b aria-hidden="true"> *</b>}</label>
      <div className="pg-box" data-icon={Boolean(icon)}>
        {icon}
        <textarea id={id} aria-required={required} {...rest} />
      </div>
      {(hint || count) && (
        <small>
          <span>{hint}</span>
          {count && <span>{lines} {lines === 1 ? "line" : "lines"}</span>}
        </small>
      )}
    </div>
  );
}

export function FeatureToggle({ title, text, checked, onChange, star }: {
  title: string;
  text: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  star?: boolean;
}) {
  return (
    <div className="pg-feature">
      <Toggle checked={checked} aria-label={title} onChange={(event) => onChange(event.target.checked)}>
        <span>
          <strong>{star && <Star size={16} fill="currentColor" />}{title}</strong>
          <small>{text}</small>
        </span>
      </Toggle>
    </div>
  );
}
