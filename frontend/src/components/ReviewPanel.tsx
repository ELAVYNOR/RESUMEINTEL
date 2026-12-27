import { CircleCheck, CircleMinus, CircleX, Layers, ShieldCheck, Users } from "lucide-react";
import { CardHead } from "./PageKit";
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

const PILLS: Record<string, string> = {
  verified: "Verified",
  limited: "Limited review",
  needs_revision: "Needs revision",
  failed: "Failed",
};

const TILES = ["deterministic", "evidence", "content_review", "visual_review"];

const tone = (value: unknown) =>
  typeof value !== "number" ? "none" : value >= 85 ? "ok" : "warn";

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
  const after = versions.find((version: any) => version.selected);
  const gaps = (review?.findings ?? []).filter((finding: any) => finding.category === "candidate_gap");
  const issues = (review?.findings ?? []).filter((finding: any) => finding.category !== "candidate_gap");

  return (
    <>
      {final && (
        <section className="pg-card gen-verify">
          <div>
            <CardHead icon={ShieldCheck} title="Final verification">
              <span className="gen-pill" data-state={final.status}>{PILLS[final.status] ?? final.status}</span>
            </CardHead>
            <p className="gen-small">{VERDICTS[final.status] ?? final.status}</p>
            <div className="gen-checks">
              {Object.entries(final.checks ?? {})
                .filter(([name]) => TILES.includes(name))
                .map(([name, state]) => (
                  <span key={name} data-state={state}>
                    {state === "pass"
                      ? <CircleCheck size={20} />
                      : state === "fail"
                        ? <CircleX size={20} />
                        : <CircleMinus size={20} />}
                    {words(name)} {words(state)}
                  </span>
                ))}
            </div>
          </div>
          <div>
            <strong>Reviewer scores</strong>
            <div className="gen-scores">
              {Object.entries(NAMES).map(([key, label]) => {
                const value = (final.variants[0]?.score_set ?? final.scores?.selected)
                  ?.scores?.[key as keyof ScoreSet["scores"]]?.score;
                return (
                  <span key={key} data-tone={tone(value)}>
                    {label}<b>{score(value)}</b>
                  </span>
                );
              })}
            </div>
          </div>
          <details className="gen-details">
            <summary>Full verification report</summary>
            <ul className="bullets">
              {Object.entries(final.checks ?? {}).map(([name, state]) => (
                <li key={name}>{words(name)}: {words(state)}</li>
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
              {(final.correction_log ?? []).map((entry, index) => (
                <li key={`correction-${index}`}>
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
                    <li key={name}>{name} keywords found in the PDF: {value.score}%</li>
                  ))}
                  {item.removed.map((entry, index) => (
                    <li key={index}>
                      Removed to fit one page ({entry.section}): {entry.text}
                    </li>
                  ))}
                  {(item.fit_report ?? [])
                    .filter((finding) => finding.disposition === "defect" && finding.material)
                    .map((finding, index) => (
                      <li key={`defect-${index}`}>
                        {finding.section}: {words(finding.reason)}
                        {finding.expected ? `, expected "${finding.expected}"` : ""}
                        {finding.observed ? `, found "${finding.observed}"` : ""}
                      </li>
                    ))}
                  {(item.final_review?.findings ?? []).map((finding, index) => (
                    <li key={`final-finding-${index}`}>
                      Final HR ({finding.severity}): {finding.correction}
                    </li>
                  ))}
                  {(item.layout_review?.findings ?? []).map((finding) => (
                    <li key={`layout-${finding.id}`}>
                      Layout ({finding.severity}, {finding.section}): {finding.correction}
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
          </details>
        </section>
      )}

      <div className="gen-row gen-row--feedback">
        {review && (
          <section className="pg-card">
            <CardHead icon={Users} title="Pre-render reviewer feedback" text={review.note} />
            <div className="gen-chips">
              <span className="gen-pill" data-state={review.review_status?.evidence === "optimized" ? "verified" : "limited"}>
                Evidence audit {review.review_status?.evidence === "optimized" ? "completed" : "unavailable"}
              </span>
              <span className="gen-pill" data-state={!review.hr_verdict ? "none" : /^(pass|approve|shortlist|hire)/i.test(review.hr_verdict) ? "verified" : "needs_revision"}>
                HR verdict: {review.hr_verdict || "Unavailable"}
              </span>
            </div>
            <details className="gen-details">
              <summary>All reviewer notes</summary>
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
                  {issues.map((finding: any, index: number) => (
                    <li key={index}>
                      {finding.reviewer} · {finding.severity} · {finding.where}: {finding.problem} {finding.action}
                    </li>
                  ))}
                </ul>
              )}

              {gaps.length > 0 && (
                <>
                  <p className="label">Gaps in your records</p>
                  <ul className="bullets">
                    {gaps.map((finding: any, index: number) => (
                      <li key={index}>{finding.problem}</li>
                    ))}
                  </ul>
                </>
              )}

              <p className="label">
                Revision history: {review.drafts_compared} draft(s), stopped because{" "}
                {words(review.stopping_reason || "finished")}
              </p>
              <ul className="bullets">
                {(review.history ?? []).map((history: any) => (
                  <li key={history.cycle}>
                    Cycle {history.cycle}: {history.changes.join("; ") || "no accepted change"}
                  </li>
                ))}
              </ul>
            </details>
          </section>
        )}

        {fallbacks.length > 0 && (
          <section className="pg-card">
            <CardHead icon={Layers} title="Fallbacks and incomplete steps" />
            <ul className="gen-list gen-scroll">
              {fallbacks.map((item: any, index: number) => (
                <li key={index}>{words(item.stage)}: {item.reason}</li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </>
  );
}
