import { useId, type InputHTMLAttributes, type ReactNode } from "react";
import { Check, ChevronDown, ExternalLink, SquareCheckBig, type LucideIcon } from "lucide-react";

import { isWebUrl } from "../utils/urls";
import "./pages.css";

export type Step = { label: string; done: boolean; onClick?: () => void };

export function PageHead({ icon: Icon, title, text, children }: {
  icon: LucideIcon;
  title: string;
  text: string;
  children?: ReactNode;
}) {
  return (
    <div className="pg-head">
      <i><Icon size={32} /></i>
      <div><h1>{title}</h1><p>{text}</p></div>
      {children}
    </div>
  );
}

export function CardHead({ icon: Icon, title, text, children }: {
  icon: LucideIcon | (() => ReactNode);
  title: string;
  text?: string;
  children?: ReactNode;
}) {
  return (
    <div className="pg-cardhead">
      <i><Icon size={22} /></i>
      <div><h2>{title}</h2>{text && <p>{text}</p>}</div>
      {children}
    </div>
  );
}

export function IconInput({
  label, icon, required, hint, wide, link, chevron, options, ...rest
}: InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  icon: ReactNode;
  hint?: string;
  wide?: boolean;
  link?: boolean;
  chevron?: boolean;
  options?: string[];
}) {
  const id = useId();
  const value = String(rest.value ?? "");
  return (
    <div className="pg-field" data-wide={wide}>
      <label htmlFor={id}>{label}{required && <b aria-hidden="true"> *</b>}</label>
      <div className="pg-input">
        {icon}
        <input id={id} list={options ? `${id}-list` : undefined} aria-required={required} {...rest} />
        {chevron && <ChevronDown size={17} />}
        {link && isWebUrl(value) && (
          <a href={value} target="_blank" rel="noreferrer" aria-label={`Open ${label}`}>
            <ExternalLink size={16} />
          </a>
        )}
      </div>
      {options && (
        <datalist id={`${id}-list`}>
          {options.map((option) => <option key={option} value={option} />)}
        </datalist>
      )}
      {hint && <small>{hint}</small>}
    </div>
  );
}

export function Checklist({ title, steps }: { title: string; steps: Step[] }) {
  const count = steps.filter((step) => step.done).length;
  return (
    <section className="pg-card pg-checklist">
      <CardHead icon={SquareCheckBig} title={title}>
        <span>{count} of {steps.length} completed</span>
      </CardHead>
      <div className="pg-bar"><div style={{ width: `${(count / Math.max(steps.length, 1)) * 100}%` }} /></div>
      <ul>
        {steps.map((step) => (
          <li key={step.label}>
            <button type="button" data-done={step.done} onClick={step.onClick}>
              <i>{step.done && <Check size={15} strokeWidth={3.5} />}</i>
              <span>{step.label}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
