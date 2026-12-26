import { useEffect, useRef, useState } from "react";
import axios from "axios";
import {
  AlignLeft,
  Check,
  Download,
  FileText,
  Info,
  KeyRound,
  Pencil,
  Sparkles,
  Star,
  Type,
} from "lucide-react";

import {
  getProviders,
  type ProfileType,
  type Provider,
  type ProviderStatus,
  type ResumeLevel,
} from "../../services/api";
import { cancelRun, getRun, startRun, type RunEvent, type QitoMetrics } from "../../services/runs";
import { mergeEvents } from "../../utils/progress";
import ReviewPanel from "../../components/ReviewPanel";

import Container from "../../components/ui/Container";
import SectionHeader from "../../components/ui/SectionHeader";
import Card from "../../components/ui/Card";
import Field from "../../components/ui/Field";
import TextArea from "../../components/ui/TextArea";
import Input from "../../components/ui/Input";
import Select from "../../components/ui/Select";
import Button from "../../components/ui/Button";
import Chip from "../../components/ui/Chip";
import Ring from "../../components/ui/Ring";
import Toggle from "../../components/ui/Toggle";
import "../../components/apikeys.css";
import ApiKeysDialog from "../../components/ApiKeysDialog";
import ResumePreview from "../../components/ResumePreview";
import RecruiterCheck from "../../components/RecruiterCheck";
import { useToast } from "../../context/ToastContext";

const ROLE_SUGGESTIONS = [
  "Software Engineer",
  "Backend Developer",
  "Full Stack Developer",
  "AI/ML Engineer",
  "Python Developer",
  "AEM Developer",
];

const RUN_KEY = "resumeai.runId";

const STAGES: Record<string, string> = {
  queued: "Queued",
  analyze_jd: "Job analyst",
  rag_retrieve: "Evidence retrieval",
  rank_and_match: "Matching agent",
  strategy: "Resume planner",
  generate_content: "Writer",
  critic: "Writing checks",
  finalize: "Assembling draft",
  review: "Reviewers",
  draft_audit: "Evidence auditor",
  ats_review: "ATS reviewer",
  hr_review: "HR reviewer",
  technical_review: "Technical reviewer",
  improve: "Improver",
  decide: "Draft selection",
  evaluate_ats: "Scoring",
  rendering: "Rendering PDF",
  pdf_verification: "Checking the PDF",
  layout_review: "Layout reviewer",
  final_review: "Final HR reviewer",
  final_correction: "Final correction",
  verification: "Verification",
};

function runStorage(value?: string | null): string | null {
  try {
    if (value === undefined) return sessionStorage.getItem(RUN_KEY);
    if (value === null) sessionStorage.removeItem(RUN_KEY);
    else sessionStorage.setItem(RUN_KEY, value);
  } catch {
    /* storage blocked: a refresh simply cannot resume */
  }
  return null;
}

function scoreTone(value: number): "ok" | "accent" | "danger" {
  if (value >= 80) return "ok";
  if (value >= 60) return "accent";
  return "danger";
}

export default function ResumeModule() {
  const toast = useToast();

  const [jobDescription, setJobDescription] = useState("");
  const [result, setResult] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [mode, setMode] = useState<"jd" | "title" | "default">("jd");
  const [title, setTitle] = useState("");
  const [level, setLevel] = useState<ResumeLevel>("Fresher");
  const [highlight, setHighlight] = useState(true);
  const [profileType, setProfileType] = useState<ProfileType>(() => {
    try {
      return localStorage.getItem("resumeai.profileType") === "experienced"
        ? "experienced"
        : "fresher";
    } catch {
      return "fresher";
    }
  });
  const [provider, setProvider] = useState<Provider>(() => {
    try {
      const saved = localStorage.getItem("resumeai.provider");
      return saved === "meta" || saved === "openrouter" ? saved : "gemini";
    } catch {
      return "gemini";
    }
  });
  const [providers, setProviders] = useState<ProviderStatus | null>(null);
  const [version, setVersion] = useState(0);
  const [keysOpen, setKeysOpen] = useState(false);
  const [qito, setQito] = useState<QitoMetrics | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [runId, setRunId] = useState<string | null>(null);
  const [canceling, setCanceling] = useState(false);
  const [stale, setStale] = useState(false);
  const busy = useRef(false);
  const follower = useRef(0);
  const alive = useRef(true);
  const resultsRef = useRef<HTMLDivElement>(null);
  const skillMatch = result?.skill_match;
  const topProjects = result?.top_projects;

  function chooseProvider(next: Provider) {
    setProvider(next);
    try {
      localStorage.setItem("resumeai.provider", next);
    } catch {
      /* private window: choice just is not remembered */
    }
  }

  function chooseProfileType(next: ProfileType) {
    setProfileType(next);
    try {
      localStorage.setItem("resumeai.profileType", next);
    } catch {
      /* private window: choice just is not remembered */
    }
  }

  function refreshProviders() {
    getProviders()
      .then((status) => {
        setProviders(status);
        setProvider((current) => (localStorage.getItem("resumeai.provider") && status[current]?.available ? current : status.default));
      })
      .catch(() => setProviders(null));
  }

  useEffect(refreshProviders, []);

  useEffect(() => {
    alive.current = true;
    const saved = runStorage();
    if (saved && !busy.current) void follow(saved);
    return () => {
      alive.current = false;
    };
  }, []);

  // Editing the inputs makes the shown files out of date.
  useEffect(() => {
    setStale(true);
  }, [jobDescription, title, level, mode, highlight, profileType, provider]);

  function fail(status: number | undefined, detail: any) {
    if (status === 412 && detail?.code === "api_key_required") {
      toast.info("Add your API key to generate a resume.");
      setKeysOpen(true);
      return;
    }
    toast.error(
      typeof detail === "string" && [400, 409, 429, 504].includes(status ?? 0)
        ? detail
        : "Unable to generate resume. Please check your information and try again."
    );
  }

  // Poll one run until it ends. Events are ordered by sequence number.
  async function follow(id: string) {
    busy.current = true;
    setLoading(true);
    setRunId(id);
    setEvents([]);
    setQito(null);
    let last = 0;
    let errors = 0;
    const mine = ++follower.current;
    const current = () => alive.current && follower.current === mine;

    while (current()) {
      try {
        const view = await getRun(id, last);
        errors = 0;
        if (!current()) break;
        setQito(view.qito ?? null);
        setCanceling(view.status === "canceling");
        const fresh = view.events.filter((e) => e.sequence > last);
        if (fresh.length) {
          last = Math.max(...fresh.map((event) => event.sequence));
          setEvents((all) => mergeEvents(all, fresh, id));
        }
        if (view.terminal) {
          if (view.result) {
            setResult(view.result);
            setStale(false);
            setVersion((v) => v + 1);
            toast.success("Resume generated.");
          } else if (view.status === "canceled") {
            toast.info("Generation canceled.");
          } else {
            fail(view.error?.status, view.error?.detail);
          }
          break;
        }
      } catch (err) {
        console.error(err);
        errors += 1;
        const gone = axios.isAxiosError(err) && err.response?.status === 404;
        if (gone || errors >= 10) {
          toast.error("Lost the connection to this generation.");
          break;
        }
      }
      await new Promise((done) => window.setTimeout(done, 1200));
    }

    if (!current()) return;
    runStorage(null);
    busy.current = false;
    setRunId(null);
    setCanceling(false);
    setLoading(false);
  }

  async function cancel() {
    if (!runId) return;
    try {
      const view = await cancelRun(runId);
      setCanceling(view.status === "canceling");
    } catch (err) {
      console.error(err);
      toast.error("Unable to cancel.");
    }
  }

  const providerName = provider === "openrouter" ? "OpenRouter" : provider === "meta" ? "Meta" : "Gemini";

  // Bring the results into view after each successful generation.
  useEffect(() => {
    if (version > 0) {
      resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [version]);

  async function generate() {
    if (mode === "title" && !title.trim()) {
      toast.info("Enter a job title first.");
      return;
    }

    if (providers && !providers[provider].available) {
      toast.info(`Add your ${providerName} API key to generate a resume.`);
      setKeysOpen(true);
      return;
    }

    if (busy.current) return;
    busy.current = true;
    setLoading(true);

    const common = { provider, profile_type: profileType };
    const payload =
      mode === "default"
        ? common
        : mode === "title"
        ? { ...common, title: title.trim(), level, highlight }
        : { ...common, job_description: jobDescription, highlight };

    try {
      const run = await startRun(mode, payload, `${Date.now()}-${Math.random().toString(36).slice(2)}`);
      runStorage(run.run_id);
      await follow(run.run_id);
    } catch (err) {
      console.error(err);
      busy.current = false;
      setLoading(false);
      if (axios.isAxiosError(err)) fail(err.response?.status, err.response?.data?.detail);
      else fail(undefined, null);
    }
  }

  function editGeneratedJobDescription() {
    if (!result?.generated_job_description) return;

    setJobDescription(result.generated_job_description);
    setMode("jd");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function downloadPDF() {
    if (!result?.pdf) return;

    window.open(
      `/${String(result.pdf).replace(/\\/g, "/").replace(/^\/+/, "")}`,
      "_blank"
    );
  }

  function downloadPhotoPDF() {
    if (!result?.photo_pdf) return;

    window.open(
      `/${String(result.photo_pdf).replace(/\\/g, "/").replace(/^\/+/, "")}`,
      "_blank"
    );
  }

  const ready = Boolean(result?.validation?.valid);
  const missingFields: string[] = result?.validation?.missing ?? [];

  return (
    <Container>
      <SectionHeader
        title="Resume generator"
        subtitle="Paste a job description, pick a role, or generate a default resume for general use."
      />

      <div className={`workspace${result ? "" : " workspace--solo"}`}>
        <div className="workspace__controls">
      <Card
        title={
          mode === "jd"
            ? "Job description"
            : mode === "title"
            ? "Job title"
            : "Default resume"
        }
        action={
          <div className="segmented" role="tablist" aria-label="Input type">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "jd"}
              onClick={() => setMode("jd")}
            >
              <AlignLeft size={16} />
              Paste job description
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={mode === "title"}
              onClick={() => setMode("title")}
            >
              <Type size={16} />
              Enter job title
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={mode === "default"}
              onClick={() => setMode("default")}
            >
              <Star size={16} />
              Default resume
            </button>
          </div>
        }
        footer={
          <>
            <Toggle
              disabled={mode === "default"}
              checked={highlight}
              onChange={(e) => setHighlight(e.target.checked)}
            >
              Bold the job keywords in the resume
            </Toggle>

            <span style={{ flex: 1 }} />

            <div className="segmented" role="tablist" aria-label="Resume type">
              {(["fresher", "experienced"] as ProfileType[]).map((type) => (
                <button
                  key={type}
                  type="button"
                  role="tab"
                  aria-selected={profileType === type}
                  onClick={() => chooseProfileType(type)}
                >
                  {type === "fresher" ? "Fresher" : "Experienced"}
                </button>
              ))}
            </div>

            <div className="segmented" role="tablist" aria-label="AI provider">
              {(["gemini", "meta", "openrouter"] as Provider[]).map((name) => {
                const info = providers?.[name];
                const missing = providers !== null && !info?.available;

                return (
                  <button
                    key={name}
                    type="button"
                    role="tab"
                    aria-selected={provider === name}
                    disabled={missing}
                    title={
                      missing
                        ? `Add the ${name === "openrouter" ? "OPENROUTER" : name === "meta" ? "META" : "GOOGLE"} key and model to .env`
                        : info?.model || undefined
                    }
                    onClick={() => chooseProvider(name)}
                  >
                    {name === "openrouter" ? "OpenRouter" : name === "meta" ? "Meta" : "Gemini"}
                  </button>
                );
              })}
            </div>

            <Button
              size="lg"
              icon={<Sparkles size={18} />}
              onClick={generate}
              loading={loading}
            >
              {loading ? "Generating…" : `Generate with ${providerName}`}
            </Button>
          </>
        }
      >
        {mode === "default" ? (
          <div className="stack">
            <p className="prose">
              A general-purpose resume you can use anywhere, with no edits.
              It is not tailored to any job. It uses a short summary written from your details,
              your strongest technical skills, your experience and your top
              3 projects.
            </p>
            <p className="muted">
              Nothing to fill in. Click the generate button below.
            </p>
          </div>
        ) : mode === "jd" ? (
          <Field label="Job description" hint="Paste the full posting for the best match.">
            <TextArea
              rows={10}
              value={jobDescription}
              onChange={(e) => setJobDescription(e.target.value)}
              placeholder="Paste the complete job description here..."
            />
          </Field>
        ) : (
          <div className="form-grid">
            <Field label="Job title" wide>
              <Input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Backend Developer, Full Stack Developer, AEM Developer"
                maxLength={80}
              />
            </Field>

            <div className="span-2">
              <div className="label" style={{ marginBottom: 8 }}>
                Popular roles
              </div>

              <div className="chip-picker">
                {ROLE_SUGGESTIONS.map((role) => (
                  <button
                    key={role}
                    type="button"
                    className={title === role ? "chip chip--accent" : "chip"}
                    onClick={() => setTitle(role)}
                  >
                    {title === role && <Check size={14} />}
                    {role}
                  </button>
                ))}
              </div>
            </div>

            <Field label="Experience level">
              <Select
                value={level}
                onChange={(e) => setLevel(e.target.value as ResumeLevel)}
              >
                <option value="Fresher">Fresher</option>
                <option value="Junior">Junior (0-2 years)</option>
              </Select>
            </Field>
          </div>
        )}

      </Card>
      {loading && (
        <div className="gen-progress" aria-live="polite">
          <ol>
            {events.map((e) => (
              <li
                key={e.task_id ?? `${e.stage}:${e.revision}`}
                className={e.state === "done" ? "is-done" : "is-active"}
              >
                <span aria-hidden="true">
                  {e.state === "done" ? "✓" : e.state === "failed" || e.state === "cancelled" ? "✕" : "◌"}
                </span>
                {STAGES[e.stage] ?? e.stage.replace(/_/g, " ")}
                {e.revision ? ` (revision ${e.revision})` : ""}
                {(e.attempt ?? 1) > 1 ? ` · pass ${e.attempt}` : ""}
                {e.state === "queued" ? " queued" : ""}
                {e.state === "failed" ? " unavailable" : ""}
                {e.state === "cancelled" ? " canceled" : ""}
              </li>
            ))}
          </ol>
          <div className="skeleton" style={{ height: 14, width: "72%" }} />
          <Button variant="secondary" size="sm" onClick={cancel} disabled={!runId || canceling}>
            {canceling ? "Canceling…" : "Cancel"}
          </Button>
        </div>
      )}
      <section className="gen-progress" aria-live="polite">
        <strong>QITO · API optimization</strong>
        <p>{qito?.dispatches ? `${qito.dispatches} API dispatches traced` : "Waiting for API activity"}</p>
        {qito && <>
          <p>Validated cache hits: {qito.cache_hits ?? 0}</p><p>Retried attempts: {qito.retries ?? 0} · Failed attempts: {qito.failures ?? 0}</p><p>Semantic passes: {qito.semantic_passes ?? 0} · Full-context fallbacks: {qito.semantic_fallbacks ?? 0}</p>
        </>}
        {qito && (qito.dispatches > 0 || qito.trace.length > 0) && <>
          <p>Without prompt compression (estimated text input): {qito.before.toLocaleString()}</p>
          <p>With prompt compression (estimated text input): {qito.after.toLocaleString()}</p>
          <p>Estimated text tokens saved: {(qito.before - qito.after).toLocaleString()}</p>
          <p>Provider-reported input: {qito.input_reports ? qito.input.toLocaleString() : "Unavailable"} ({qito.input_reports}/{qito.dispatches} reports)</p>
          <p>Provider-reported output: {qito.output_reports ? qito.output.toLocaleString() : "Unavailable"} ({qito.output_reports}/{qito.dispatches} reports)</p>
          <p>Actual total tokens: {qito.total_reports ? qito.total?.toLocaleString() : "Unavailable"} ({qito.total_reports ?? 0}/{qito.dispatches} reports)</p>
          <p>Reported reasoning tokens: {qito.reasoning_reports ? qito.reasoning?.toLocaleString() : "Unavailable"} ({qito.reasoning_reports ?? 0}/{qito.dispatches} reports; not added to total)</p>
          <p>Without QITO (actual total): Not benchmarked</p>
          <p>Overall token savings: Not measured</p>
          <small>Estimates exclude images and provider overhead. No unoptimized API call is made. Retries are included; missing usage is not zero.</small>
          <details><summary>Live request trace</summary>
            <ol>{qito.trace.map((event, index) => <li key={index}>
              {event.provider} · {event.kind === "retry" || event.kind === "failure" ? `${event.kind}: ${event.task} attempt ${event.attempt} (${event.kind_of_failure}${event.status ? `, HTTP ${event.status}` : ""})` : event.kind === "dispatch" ? `${event.task}: ${event.before} → ${event.after} estimated` : event.kind === "usage" ? `reported input ${event.input ?? "unknown"}, output ${event.output ?? "unknown"}, total ${event.total ?? "unknown"}, reasoning ${event.reasoning ?? "unknown"}${event.model ? ` · ${event.model}` : ""}` : `${event.kind} · ${event.task ?? ""}`}
            </li>)}</ol>
          </details>
        </>}
      </section>
      <div className="keys-row">
        <Button variant="secondary" size="sm" icon={<KeyRound size={14} />} onClick={() => setKeysOpen(true)}>
          API keys
        </Button>
      </div>
      <ApiKeysDialog open={keysOpen} onClose={() => setKeysOpen(false)} onChanged={refreshProviders} />
        </div>

      {result ? (
        <div className="workspace__results">
          <div ref={resultsRef} className="stack section-gap" style={{ scrollMarginTop: 84 }}>
          <h2 className="section-title">Your results</h2>
          {stale && (
            <p className="label" role="status">
              Inputs changed after this resume was made. Generate again to update the files.
            </p>
          )}

          <Card
            title="ATS analysis"
            action={
              ready ? (
                <span className="badge badge--ok">
                  <Check size={14} />
                  Resume ready
                </span>
              ) : (
                <span className="badge badge--warn">
                  <Info size={14} />
                  Needs information
                </span>
              )
            }
          >
            <div className="score-row">
              {[
                { label: "PDF keyword match", value: result.ats_score },
                { label: "Skill score", value: result.skill_score },
                { label: "Project score", value: result.project_score },
              ].filter((score) => score.value != null).map((score) => {
                const numeric = Number(score.value);

                return (
                  <div className="score" key={score.label}>
                    <Ring
                      small
                      size={112}
                      stroke={9}
                      value={numeric}
                      tone={scoreTone(numeric)}
                    />
                    <span className="score__label">{score.label}</span>
                  </div>
                );
              })}
            </div>

            {result.ai_status === "fallback" && (
              <p className="label" role="status" style={{ marginTop: 16 }}>
                Some parts did not come from the AI:{" "}
                {result.diagnostics?.fallbacks
                  ?.map((item: { stage: string; reason: string }) =>
                    `${item.stage.replace(/_/g, " ")} (${item.reason})`)
                  .join(", ")}
              </p>
            )}

            <RecruiterCheck data={result.recruiter_check} />

            {result.provider && (
              <p className="label" style={{ marginTop: 16 }}>
                Generated with {result.provider === "openrouter" ? "OpenRouter" : result.provider === "meta" ? "Meta" : "Gemini"}
                {result.model ? ` (${result.model})` : ""}
                {result.seconds ? ` in ${result.seconds} s` : ""}
              </p>
            )}

            {!ready && missingFields.length > 0 && (
              <div style={{ marginTop: 24 }}>
                <p className="label" style={{ marginBottom: 8 }}>
                  Please complete these fields:
                </p>

                <div className="chips">
                  {missingFields.map((field: string) => (
                    <Chip key={field} tone="warn">
                      {field}
                    </Chip>
                  ))}
                </div>
              </div>
            )}
          </Card>

          <ReviewPanel result={result} />

          <div className="result-grid">
            <Card
              title="Matched skills"
              description="Skills from your profile that the job asks for."
            >
              {skillMatch?.matching_skills?.length > 0 ? (
                <div className="chips">
                  {skillMatch.matching_skills.map((skill: string) => (
                    <Chip key={skill} tone="ok">
                      {skill}
                    </Chip>
                  ))}
                </div>
              ) : (
                <p className="muted">No matching skills found.</p>
              )}
            </Card>

            <Card
              title="Missing skills"
              description="Asked for by the job but not on your profile."
            >
              {skillMatch?.missing_skills?.length > 0 ? (
                <div className="chips">
                  {skillMatch.missing_skills.map((skill: string) => (
                    <Chip key={skill} tone="warn">
                      {skill}
                    </Chip>
                  ))}
                </div>
              ) : (
                <p className="muted">Nothing missing. Great match.</p>
              )}
            </Card>

            <Card title="AI recommendations">
              {skillMatch?.recommendations?.length > 0 ? (
                <ul className="bullets">
                  {skillMatch.recommendations.map(
                    (item: string, index: number) => (
                      <li key={index}>{item}</li>
                    )
                  )}
                </ul>
              ) : (
                <p className="muted">No recommendations for this job.</p>
              )}
            </Card>

            <Card
              title="Top ranked projects"
              description="The projects used on your resume."
            >
              {topProjects?.length > 0 ? (
                <ol className="ranked">
                  {topProjects.map((project: any, index: number) => {
                    const score = Number(project.score);
                    const width = Number.isFinite(score)
                      ? Math.min(100, Math.max(0, score <= 1 ? score * 100 : score))
                      : 0;

                    return (
                      <li key={project.title}>
                        <span className="ranked__n">{index + 1}</span>

                        <div>
                          <div className="ranked__title">{project.title}</div>
                          <div className="ranked__bar">
                            <span style={{ width: `${width}%` }} />
                          </div>
                        </div>

                        <span className="ranked__score">{project.score}</span>
                      </li>
                    );
                  })}
                </ol>
              ) : (
                <p className="muted">No ranked projects.</p>
              )}
            </Card>
          </div>

          {result.highlighted_keywords?.length > 0 && (
            <Card
              title="Highlighted keywords"
              description="These appear in bold on your resume."
            >
              <div className="chips">
                {result.highlighted_keywords.map((keyword: string) => (
                  <Chip key={keyword} tone="accent">
                    {keyword}
                  </Chip>
                ))}
              </div>
            </Card>
          )}

          {result.resume?.summary?.content && (
            <Card title="Professional summary">
              <p className="prose">{result.resume.summary.content}</p>
            </Card>
          )}

          {result.generated_job_description && (
            <Card
              title="Generated job description"
              action={
                <Button
                  variant="secondary"
                  size="sm"
                  icon={<Pencil size={14} />}
                  onClick={editGeneratedJobDescription}
                >
                  Edit as job description
                </Button>
              }
            >
              <p className="prose">{result.generated_job_description}</p>
            </Card>
          )}

          <Card
            title="Resume preview"
            action={
              <div className="toolbar">
                <Button
                  variant="secondary"
                  size="sm"
                  icon={<Download size={14} />}
                  onClick={downloadPDF}
                >
                  Download without photo
                </Button>

                <Button
                  size="sm"
                  icon={<Download size={14} />}
                  onClick={downloadPhotoPDF}
                >
                  Download with photo
                </Button>
              </div>
            }
          >
            <div className="preview-grid">
              <div>
                <h3 className="preview-title">Resume without photo</h3>
                <div className="paper-canvas">
                  <ResumePreview html={result.html} version={version} />
                </div>
              </div>

              {result.photo_html && (
                <div>
                  <h3 className="preview-title">Resume with photo</h3>
                  <div className="paper-canvas">
                    <ResumePreview html={result.photo_html} version={version} />
                  </div>
                </div>
              )}
            </div>

            {!result.html && (
              <p className="muted" style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <FileText size={16} />
                No preview was returned for this resume.
              </p>
            )}
          </Card>
          </div>
        </div>
      ) : (
        <aside className="workspace__empty" aria-hidden="true">
          <div className="workspace__sheet" />
          <p>Your tailored one-page resume and ATS analysis will appear here.</p>
        </aside>
      )}
      </div>
    </Container>
  );
}
