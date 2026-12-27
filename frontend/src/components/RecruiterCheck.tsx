import { CircleCheck } from "lucide-react";

type Check = { name: string; ok: boolean; detail?: string };

type Props = {
  data?: { passed: number; total: number; checks: Check[] } | null;
};

export default function RecruiterCheck({ data }: Props) {
  if (!data || !data.checks?.length) return null;

  return (
    <div className="gen-recruit">
      <p>
        <CircleCheck size={20} />
        Recruiter check: <b>{data.passed}/{data.total} passed</b>
      </p>
      <ul>
        {data.checks.map((check) => (
          <li key={check.name} data-ok={check.ok}>
            <i aria-hidden="true">{check.ok ? "✓" : "✗"}</i>
            <span>
              {check.name}
              {check.detail ? ` — ${check.detail}` : ""}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
