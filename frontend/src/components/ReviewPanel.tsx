import Card from "./ui/Card";
import type { ScoreSet, Verification } from "../types/verification";

const NAMES: Record<string, string> = {
  ats: "ATS estimate",
  hr: "HR review",
  technical: "Technical review",
};

const VERDICTS: Record<string, string> = {
  verified: "Verified: all required final checks passed",
  limited: "Limited review: the PDF is downloadable, but some checks could not run",
  needs_revision: "Needs revision: the final review found problems",
  failed: "Failed: the PDF did not pass verification",
};

const VARIANTS: Record<string, string> = {
  resume: "Without photo",
  resume_photo: "With photo",
};

const score = (value: unknown) => (typeof value === "number" ? value : "Unavailable");
const words = (value: string) => value.replace(/_/g, " ");

const line = (set: ScoreSet | null | undefined) =>
  Object.entries(NAMES)
    .map(([key, label]) => `${label} ${score(set?.scores?.[key as keyof ScoreSet["scores"]]?.score)}`)
    .join(", ");

export default function ReviewPanel({ result }: { result: any }) {
  const review = result?.review;
  const final: Verification | undefined = result?.verification;
  const fallbacks = result?.diagnostics?.fallbacks ?? [];
  const versions = review?.versions ?? [];
  const before = versions[0];
  const after = versions.find((v: any) => v.selected);
  const gaps = (review?.findings ?? []).filter((f: any) => f.category === "candidate_gap");
  const issues = (review?.findings ?? []).filter((f: any) => f.category !== "candidate_gap");

  return (
    <>
      {final && (
        <Card title="Final verification" description={VERDICTS[final.status] ?? final.status}>
          <ul className="bullets">
            {Object.entries(final.checks ?? {}).map(([name, state]) => (
              <li key={name}>
                {words(name)}: {words(state)}
              </li>
            ))}
            {final.title_check?.status === "unsupported" && (
              <li>
                Title "{final.title_check.title}": {final.title_check.reason}
                {final.title_check.alternative
                  ? `. Truthful alternative: ${final.title_check.alternative}`
                  : ""}
              </li>
            )}
            <li>Scores, first draft: {line(final.scores?.initial)}</li>
            <li>Scores, selected draft before rendering: {line(final.scores?.selected)}</li>
            {(final.scores?.changes ?? []).map((change) => (
              <li key={change}>Change: {change}</li>
            ))}
            {(final.correction_log ?? []).map((entry, i) => (
              <li key={`c${i}`}>
                {entry.type} correction {entry.status}
                {entry.reason ? `: ${entry.reason}` : ""}
              </li>
            ))}
          </ul>
          {final.variants.map((item) => (
            <div key={item.variant} style={{ marginBottom: 16 }}>
              <p className="label">
                {VARIANTS[item.variant] ?? item.variant} · draft {item.draft_version.slice(0, 8)}
                {" · "}file {item.artifact_id.slice(0, 12)}
              </p>
              <ul className="bullets">
                {Object.entries(NAMES).map(([key, label]) => (
                  <li key={`final-${key}`}>
                    Final {label}:{" "}
                    {score(item.score_set?.scores?.[key as keyof ScoreSet["scores"]]?.score)}
                  </li>
                ))}
                {item.checks.map((check) => (
                  <li key={check.name}>
                    {words(check.name)}: {check.status}
                    {check.status === "fail" && check.evidence ? ` (${check.evidence})` : ""}
                  </li>
                ))}
                <li>
                  visual review: {words(item.visual_review?.status ?? "unavailable")}
                  {item.visual_review?.reason ? ` (${item.visual_review.reason})` : ""}
                </li>
                {Object.entries(item.coverage ?? {}).map(([name, value]) => (
                  <li key={name}>
                    {name} keywords found in the PDF: {value.score}%
                  </li>
                ))}
                {item.removed.map((entry, i) => (
                  <li key={i}>
                    Removed to fit one page ({entry.section}): {entry.text}
                  </li>
                ))}
                {(item.fit_report ?? [])
                  .filter((d) => d.disposition === "defect" && d.material)
                  .map((d, i) => (
                    <li key={`d${i}`}>
                      {d.section}: {words(d.reason)}
                      {d.expected ? `, expected "${d.expected}"` : ""}
                      {d.observed ? `, found "${d.observed}"` : ""}
                    </li>
                  ))}
                {(item.final_review?.findings ?? []).map((f, i) => (
                  <li key={`f${i}`}>
                    Final HR ({f.severity}): {f.correction}
                  </li>
                ))}
                {(item.layout_review?.findings ?? []).map((f) => (
                  <li key={`l${f.id}`}>
                    Layout ({f.severity}, {f.section}): {f.correction}
                  </li>
                ))}
                {(item.final_review?.candidate_gaps ?? []).map((gap) => (
                  <li key={gap}>Candidate gap: {gap}</li>
                ))}
                {!item.final_review && <li>Final HR review: unavailable</li>}
                {!item.layout_review && <li>Layout review: unavailable</li>}
              </ul>
            </div>
          ))}
          {final.unavailable_checks.length > 0 && (
            <p className="muted">Not checked: {final.unavailable_checks.join(", ")}</p>
          )}
        </Card>
      )}

      {review && (
        <Card title="Pre-render reviewer feedback" description={review.note}>
          <ul className="bullets">
            {Object.entries(NAMES).map(([key, label]) => (
              <li key={key}>
                {label}: {score(review.scores?.[key])}
                {before && after && before !== after
                  ? ` (first draft ${score(before.scores[key])})`
                  : ""}
              </li>
            ))}
            <li>Evidence audit: {review.review_status?.evidence === "optimized" ? "completed" : "unavailable"}</li>
            <li>HR verdict: {review.hr_verdict || "Unavailable"}</li>
          </ul>

          {issues.length > 0 && (
            <ul className="bullets">
              {issues.map((f: any, i: number) => (
                <li key={i}>
                  {f.reviewer} · {f.severity} · {f.where}: {f.problem} {f.action}
                </li>
              ))}
            </ul>
          )}

          {gaps.length > 0 && (
            <>
              <p className="label">Gaps in your records</p>
              <ul className="bullets">
                {gaps.map((f: any, i: number) => (
                  <li key={i}>{f.problem}</li>
                ))}
              </ul>
            </>
          )}

          <p className="label">
            Revision history: {review.drafts_compared} draft(s), stopped because{" "}
            {words(review.stopping_reason || "finished")}
          </p>
          <ul className="bullets">
            {(review.history ?? []).map((h: any) => (
              <li key={h.cycle}>
                Cycle {h.cycle}: {h.changes.join("; ") || "no accepted change"}
              </li>
            ))}
          </ul>
        </Card>
      )}

      {fallbacks.length > 0 && (
        <Card title="Fallbacks and incomplete steps">
          <ul className="bullets">
            {fallbacks.map((item: any, i: number) => (
              <li key={i}>
                {words(item.stage)}: {item.reason}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}
