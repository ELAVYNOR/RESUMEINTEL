import { useEffect, useRef, useState } from "react";
import axios from "axios";
import {
  AlignLeft, ArrowRight, Box, Briefcase, Check, CircleCheck, CircleMinus, CodeXml,
  Cloud, Database, Download, FileText, Folder, Info, KeyRound, Layers, Pencil, RefreshCw, Sparkles, Star,
  Trophy, TriangleAlert, Type, User,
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

import TextArea from "../../components/ui/TextArea";
import Input from "../../components/ui/Input";
import Select from "../../components/ui/Select";
import Button from "../../components/ui/Button";
import Chip from "../../components/ui/Chip";
import Ring from "../../components/ui/Ring";
import Toggle from "../../components/ui/Toggle";
import { CardHead, PageHead } from "../../components/PageKit";
import "../../components/apikeys.css";
import ApiKeysDialog from "../../components/ApiKeysDialog";
import ResumePreview from "../../components/ResumePreview";
import RecruiterCheck from "../../components/RecruiterCheck";
import "./generator.css";
import { useToast } from "../../context/ToastContext";
import { useApp } from "../../context/AppContext";
import { LIBRARY_CHANGED } from "../../utils/library";
import { hasPhoto } from "../../services/personal";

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

const MODES = {
  jd: ["Job description mode", "Paste the full job description and we'll tailor your resume by matching skills, keywords and experience."],
  title: ["Job title mode", "Enter or pick a role. A job description is written for it and your resume is tailored to that."],
  default: ["Default resume mode", "A general-purpose resume that is not tailored to any job: a short summary, your strongest skills, your experience and your top 3 projects."],
} as const;

const count = (reports: number | undefined, value: number | undefined) =>
  reports ? (value ?? 0).toLocaleString() : "Unavailable";

function scoreTone(value: number): "ok" | "accent" | "danger" {
  if (value >= 80) return "ok";
  if (value >= 60) return "accent";
  return "danger";
}

export default function ResumeModule() {
  const toast = useToast();
  const app = useApp();
  const [jobDescription, setJobDescription] = useState("");
  const [result, setResult] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [mode, setMode] = useState<"jd" | "title" | "default">("jd");
  const [title, setTitle] = useState("");
  const [level, setLevel] = useState<ResumeLevel>("Fresher");
  const [highlight, setHighlight] = useState(true);
  const [wantsPhoto, setWantsPhoto] = useState(() => {
    try {
      return localStorage.getItem("resumeai.includePhoto") !== "false";
    } catch {
      return true;
    }
  });
  const [photoUploaded, setPhotoUploaded] = useState(true);
  const includePhoto = wantsPhoto && photoUploaded;
  const [profileType, setProfileType] = useState<ProfileType>(() => {
    try {
      return localStorage.getItem("resumeai.profileType") === "experienced" ? "experienced" : "fresher";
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

  function choosePhoto(next: boolean) {
    setWantsPhoto(next);
    try {
      localStorage.setItem("resumeai.includePhoto", String(next));
    } catch {
      /* private window: choice just is not remembered */
    }
  }

  useEffect(() => {
    void hasPhoto().then(setPhotoUploaded);
  }, []);

  function refreshProviders() {
    getProviders()
      .then((status) => {
        setProviders(status);
        setProvider((current) =>
          localStorage.getItem("resumeai.provider") && status[current]?.available
            ? current
            : status.default
        );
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

  useEffect(() => {
    setStale(true);
  }, [jobDescription, title, level, mode, highlight, wantsPhoto, profileType, provider]);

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
        const fresh = view.events.filter((event) => event.sequence > last);
        if (fresh.length) {
          last = Math.max(...fresh.map((event) => event.sequence));
          setEvents((all) => mergeEvents(all, fresh, id));
        }
        if (view.terminal) {
          if (view.result) {
            setResult(view.result);
            setStale(false);
            setVersion((value) => value + 1);
            toast.success("Resume generated.");
            window.dispatchEvent(new Event(LIBRARY_CHANGED));
          } else if (view.status === "canceled") {
            toast.info("Generation canceled.");
          } else {
            fail(view.error?.status, view.error?.detail);
          }
          break;
        }
      } catch (error) {
        console.error(error);
        errors += 1;
        const gone = axios.isAxiosError(error) && error.response?.status === 404;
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
    } catch (error) {
      console.error(error);
      toast.error("Unable to cancel.");
    }
  }

  const providerName = provider === "openrouter" ? "OpenRouter" : provider === "meta" ? "Meta" : "Gemini";

  useEffect(() => {
    if (version > 0) resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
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

    const common = { provider, profile_type: profileType, highlight, include_photo: includePhoto };
    const payload =
      mode === "default"
        ? common
        : mode === "title"
          ? { ...common, title: title.trim(), level }
          : { ...common, job_description: jobDescription };

    try {
      const run = await startRun(mode, payload, `${Date.now()}-${Math.random().toString(36).slice(2)}`);
      runStorage(run.run_id);
      await follow(run.run_id);
    } catch (error) {
      console.error(error);
      busy.current = false;
      setLoading(false);
      if (axios.isAxiosError(error)) fail(error.response?.status, error.response?.data?.detail);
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
    window.open(`/${String(result.pdf).replace(/\\/g, "/").replace(/^\/+/, "")}`, "_blank");
  }

  function downloadPhotoPDF() {
    if (!result?.photo_pdf) return;
    window.open(`/${String(result.photo_pdf).replace(/\\/g, "/").replace(/^\/+/, "")}`, "_blank");
  }

  const ready = Boolean(result?.validation?.valid);
  const missingFields: string[] = result?.validation?.missing ?? [];
  const traced = Boolean(qito && (qito.dispatches > 0 || qito.trace.length > 0));
  const stat = (value: number | undefined) => (qito ? value ?? 0 : "—");
  const estimate = (value: number | undefined) =>
    traced ? (value ?? 0).toLocaleString() : "Not available";
  const tiles = [
    [Layers, stat(qito?.dispatches), "API dispatches traced", "violet"],
    [Database, stat(qito?.cache_hits), "validated cache hits", "green"],
    [RefreshCw, stat(qito?.retries), "retries", "amber"],
    [TriangleAlert, stat(qito?.failures), "failed attempts", "red"],
    [CircleCheck, stat(qito?.semantic_passes), "semantic passes", "green"],
    [Layers, stat(qito?.semantic_fallbacks), "full-context fallbacks", "amber"],
  ] as const;
  const accounting: [string, string][] = [
    ["Estimated input (before optimization)", estimate(qito?.before)],
    ["Estimated input (after optimization)", estimate(qito?.after)],
    ["Estimated text tokens saved", estimate(qito ? qito.before - qito.after : 0)],
    ["Provider-reported input tokens", count(qito?.input_reports, qito?.input)],
    ["Provider-reported output tokens", count(qito?.output_reports, qito?.output)],
    ["Provider-reported total tokens", count(qito?.total_reports, qito?.total)],
    ["Provider-reported reasoning tokens", count(qito?.reasoning_reports, qito?.reasoning)],
    ["Usage reports (input / output)", qito ? `${qito.input_reports} / ${qito.output_reports} of ${qito.dispatches}` : "Not available"],
    ["Without QITO (actual total)", "Not benchmarked"],
    ["Overall token savings", "Not measured"],
    ["Timings (end-to-end)", result?.seconds ? `${result.seconds} s` : "Not available"],
  ];

  return (
    <div className="pg pg-gen">
      <PageHead icon={Layers} title="Resume generator" text="Paste a job description, pick a role, or generate a default resume for general use." />

      <section className="pg-card gen-card">
        <CardHead icon={Layers} title="Generate your resume">
          <div className="gen-photo" data-on={includePhoto}>
            <Toggle checked={includePhoto} disabled={!photoUploaded || loading}
              onChange={(event) => choosePhoto(event.target.checked)}>
              Photo resume: {includePhoto ? "On" : "Off"}
            </Toggle>
            {!photoUploaded && <small>Add a photo in Profile to turn this on.</small>}
          </div>
        </CardHead>
        <div className="gen-input">
          <div>
            <div className="gen-modes" role="tablist" aria-label="Input type">
              {([["jd", AlignLeft, "Paste job description"], ["title", Type, "Enter job title"], ["default", Star, "Default resume"]] as const).map(([key, Icon, label]) => (
                <button key={key} type="button" role="tab" aria-selected={mode === key} onClick={() => setMode(key)}>
                  <Icon size={17} />
                  {label}
                </button>
              ))}
            </div>

            {mode === "default" ? (
              <p className="gen-note">Nothing to fill in. Click the generate button below.</p>
            ) : mode === "jd" ? (
              <TextArea
                rows={4}
                aria-label="Job description"
                value={jobDescription}
                onChange={(event) => setJobDescription(event.target.value)}
                placeholder="Paste the job description here..."
              />
            ) : (
              <div className="gen-title">
                <div className="gen-title__row">
                  <Input
                    aria-label="Job title"
                    value={title}
                    onChange={(event) => setTitle(event.target.value)}
                    placeholder="e.g. Backend Developer, Full Stack Developer, AEM Developer"
                    maxLength={80}
                  />
                  <Select aria-label="Experience level" value={level} onChange={(event) => setLevel(event.target.value as ResumeLevel)}>
                    <option value="Fresher">Fresher</option>
                    <option value="Junior">Junior (0-2 years)</option>
                  </Select>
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
            )}
          </div>
          <div className="gen-info">
            <Info size={24} />
            <div>
              <strong>{MODES[mode][0]}</strong>
              <p>{MODES[mode][1]}</p>
            </div>
          </div>
        </div>

        <div className="gen-options">
          <Toggle checked={highlight} onChange={(event) => setHighlight(event.target.checked)}>
            Bold the job keywords in the resume
          </Toggle>
          <div className="gen-group">
            <span>Profile type</span>
            <div role="tablist" aria-label="Resume type">
              {(["fresher", "experienced"] as ProfileType[]).map((type) => (
                <button key={type} type="button" role="tab" aria-selected={profileType === type} onClick={() => chooseProfileType(type)}>
                  {type === "fresher" ? <User size={15} /> : <Briefcase size={15} />}
                  {type === "fresher" ? "Fresher" : "Experienced"}
                </button>
              ))}
            </div>
          </div>
          <div className="gen-group">
            <span>AI provider</span>
            <div role="tablist" aria-label="AI provider">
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
          </div>
          <div className="gen-actions">
            <Button icon={<Sparkles size={16} />} onClick={generate} loading={loading}>
              {loading ? "Generating…" : `Generate with ${providerName}`}
            </Button>
            <Button variant="secondary" icon={<KeyRound size={15} />} onClick={() => setKeysOpen(true)}>
              API keys
            </Button>
          </div>
        </div>
      </section>

      {loading && (
        <div className="gen-progress" aria-live="polite">
          <ol>
            {events.map((event) => (
              <li
                key={event.task_id ?? `${event.stage}:${event.revision}`}
                className={event.state === "done" ? "is-done" : "is-active"}
              >
                <span aria-hidden="true">
                  {event.state === "done" ? "✓" : event.state === "failed" || event.state === "cancelled" ? "✕" : "◌"}
                </span>
                {STAGES[event.stage] ?? event.stage.replace(/_/g, " ")}
                {event.revision ? ` (revision ${event.revision})` : ""}
                {(event.attempt ?? 1) > 1 ? ` · pass ${event.attempt}` : ""}
                {event.state === "queued" ? " queued" : ""}
                {event.state === "failed" ? " unavailable" : ""}
                {event.state === "cancelled" ? " canceled" : ""}
              </li>
            ))}
          </ol>
          <div className="skeleton" style={{ height: 14, width: "72%" }} />
          <Button variant="secondary" size="sm" onClick={cancel} disabled={!runId || canceling}>
            {canceling ? "Canceling…" : "Cancel"}
          </Button>
        </div>
      )}

      <section className="pg-card gen-qito" aria-live="polite">
        <div className="gen-qito__top">
          <div>
            <CardHead icon={Layers} title="QITO · API optimization" text="Token compression, request optimization and cached responses." />
            <ol className="gen-flow">
              {([[FileText, "Prompt composition"], [Layers, "QITO optimization"], [Cloud, "Provider dispatch"], [CircleCheck, "Validated response/cache"]] as const).map(([Icon, label], index) => (
                <li key={label}>
                  {index > 0 && <ArrowRight size={20} aria-hidden="true" />}
                  <span><Icon size={28} />{label}</span>
                </li>
              ))}
            </ol>
          </div>
          <div className="gen-stats">
            {tiles.map(([Icon, value, label, tone]) => (
              <div key={label} data-tone={tone}>
                <Icon size={22} />
                <span><b>{value}</b>{label}</span>
              </div>
            ))}
          </div>
          <div className="gen-tokens">
            <strong><Layers size={15} />Token accounting</strong>
            <dl>
              {accounting.map(([label, value]) => (
                <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
              ))}
            </dl>
          </div>
        </div>
        <details className="gen-details">
          <summary>Live request trace</summary>
          {qito && traced ? (
            <ol>
              {qito.trace.map((event, index) => (
                <li key={index}>
                  {event.provider} · {event.kind === "retry" || event.kind === "failure"
                    ? `${event.kind}: ${event.task} attempt ${event.attempt} (${event.kind_of_failure}${event.status ? `, HTTP ${event.status}` : ""})`
                    : event.kind === "dispatch"
                      ? `${event.task}: ${event.before} → ${event.after} estimated`
                      : event.kind === "usage"
                        ? `reported input ${event.input ?? "unknown"}, output ${event.output ?? "unknown"}, total ${event.total ?? "unknown"}, reasoning ${event.reasoning ?? "unknown"}${event.model ? ` · ${event.model}` : ""}`
                        : `${event.kind} · ${event.task ?? ""}`}
                </li>
              ))}
            </ol>
          ) : (
            <p>Waiting for API activity</p>
          )}
        </details>
        <p className="gen-small"><Info size={14} />Estimates exclude images and provider overhead. No unoptimized API call is made. Retries are included; missing usage is not zero.</p>
      </section>

      <ApiKeysDialog open={keysOpen} onClose={() => setKeysOpen(false)} onChanged={refreshProviders} />

      {result ? (
        <div ref={resultsRef} className="gen-results" style={{ scrollMarginTop: 84 }}>
          <h2>Your results</h2>
          {stale && (
            <p className="label" role="status">
              Inputs changed after this resume was made. Generate again to update the files.
            </p>
          )}

          <section className="pg-card gen-ats">
            <div>
              <CardHead icon={FileText} title="ATS analysis">
                {ready ? (
                  <span className="badge badge--ok"><Check size={14} />Resume ready</span>
                ) : (
                  <span className="badge badge--warn"><Info size={14} />Needs information</span>
                )}
              </CardHead>
              <div className="gen-rings">
                {[
                  { label: "PDF keyword match", value: result.ats_score },
                  { label: "Skill score", value: result.skill_score },
                  { label: "Project score", value: result.project_score },
                ].filter((score) => score.value != null).map((score) => {
                  const numeric = Number(score.value);
                  return (
                    <div key={score.label}>
                      <Ring small size={88} stroke={8} value={numeric} tone={scoreTone(numeric)} />
                      <span>{score.label}</span>
                    </div>
                  );
                })}
              </div>
              {result.provider && (
                <p className="gen-small">
                  Generated with {result.provider === "openrouter" ? "OpenRouter" : result.provider === "meta" ? "Meta" : "Gemini"}
                  {result.model ? ` (${result.model})` : ""}
                  {result.seconds ? ` in ${result.seconds} s` : ""}
                </p>
              )}
              {result.ai_status === "fallback" && (
                <p className="gen-small" role="status">
                  Some parts did not come from the AI:{" "}
                  {result.diagnostics?.fallbacks
                    ?.map((item: { stage: string; reason: string }) =>
                      `${item.stage.replace(/_/g, " ")} (${item.reason})`)
                    .join(", ")}
                </p>
              )}
              {!ready && missingFields.length > 0 && (
                <div className="gen-chips">
                  <span className="label">Please complete these fields:</span>
                  {missingFields.map((field: string) => (
                    <Chip key={field} tone="warn">{field}</Chip>
                  ))}
                </div>
              )}
            </div>
            <RecruiterCheck data={result.recruiter_check} />
          </section>

          <ReviewPanel result={result} />

          {result.saved !== false && [
            { label: "Without Photo", file: result.pdf },
            { label: "With Photo", file: result.photo_pdf },
          ].filter((item) => item.file).map((item) => (
            <section className="pg-card gen-saved" key={item.label}>
              <CircleCheck size={40} />
              <div>
                <strong>Resume ({item.label}) Generated Successfully!</strong>
                <p>The resume has been saved to My Resumes ({item.label}).</p>
              </div>
              <Button variant="secondary" icon={<Folder size={16} />} onClick={() => app.setPage("resumes")}>
                View in Resumes
              </Button>
            </section>
          ))}

          <div className="gen-row gen-row--3">
            <section className="pg-card">
              <CardHead icon={CodeXml} title="Matched skills" />
              {skillMatch?.matching_skills?.length > 0 ? (
                <div className="gen-chips">
                  {skillMatch.matching_skills.map((skill: string) => (
                    <Chip key={skill} tone="ok">{skill}<Check size={12} /></Chip>
                  ))}
                </div>
              ) : (
                <p className="muted">No matching skills found.</p>
              )}
            </section>
            <section className="pg-card">
              <CardHead icon={CircleMinus} title="Missing skills" />
              {skillMatch?.missing_skills?.length > 0 ? (
                <div className="gen-chips">
                  {skillMatch.missing_skills.map((skill: string) => (
                    <Chip key={skill} tone="warn">{skill}</Chip>
                  ))}
                </div>
              ) : (
                <p className="gen-good"><CircleCheck size={18} />Nothing missing. Great match.</p>
              )}
            </section>
            <section className="pg-card">
              <CardHead icon={Sparkles} title="AI recommendations" />
              {skillMatch?.recommendations?.length > 0 ? (
                <ul className="gen-list">
                  {skillMatch.recommendations.map((item: string, index: number) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              ) : (
                <p className="muted">No recommendations for this job.</p>
              )}
            </section>
          </div>

          <div className="gen-row gen-row--2">
            <section className="pg-card">
              <CardHead icon={Trophy} title="Top ranked projects" />
              {topProjects?.length > 0 ? (
                <ol className="gen-ranked">
                  {topProjects.map((project: any, index: number) => (
                    <li key={project.title}>
                      <b>{index + 1}</b>
                      <span>{project.title}</span>
                      <em>Score: {project.score}</em>
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="muted">No ranked projects.</p>
              )}
            </section>
            {result.resume?.summary?.content && (
              <section className="pg-card">
                <CardHead icon={User} title="Professional summary" />
                <p className="gen-text">{result.resume.summary.content}</p>
              </section>
            )}
          </div>

          {result.highlighted_keywords?.length > 0 && (
            <section className="pg-card">
              <CardHead icon={Star} title="Highlighted keywords" text="These appear in bold on your resume." />
              <div className="gen-chips">
                {result.highlighted_keywords.map((keyword: string) => (
                  <Chip key={keyword} tone="accent">{keyword}</Chip>
                ))}
              </div>
            </section>
          )}

          {result.generated_job_description && (
            <section className="pg-card">
              <CardHead icon={Box} title="Generated job description">
                <Button variant="secondary" size="sm" icon={<Pencil size={14} />} onClick={editGeneratedJobDescription}>
                  Edit as job description
                </Button>
              </CardHead>
              <p className="gen-text">{result.generated_job_description}</p>
            </section>
          )}

          <section className="pg-card">
            <CardHead icon={FileText} title="Resume preview" />
            <div className="gen-previews" data-single={!(result.photo_html || result.photo_pdf)}>
              <div>
                <h3>Resume without photo</h3>
                <div className="gen-paper">
                  <ResumePreview html={result.html} version={version} />
                </div>
                <Button icon={<Download size={16} />} onClick={downloadPDF}>Download without photo</Button>
              </div>
              {(result.photo_html || result.photo_pdf) && (
                <div>
                  <h3>Resume with photo</h3>
                  <div className="gen-paper">
                    {result.photo_html
                      ? <ResumePreview html={result.photo_html} version={version} />
                      : <p className="muted">No preview was returned for the photo version.</p>}
                  </div>
                  <Button icon={<Download size={16} />} onClick={downloadPhotoPDF}>Download with photo</Button>
                </div>
              )}
            </div>
            {!result.html && (
              <p className="muted gen-good"><FileText size={16} />No preview was returned for this resume.</p>
            )}
          </section>
        </div>
      ) : (
        <p className="pg-card gen-empty">Your tailored one-page resume and ATS analysis will appear here.</p>
      )}
    </div>
  );
}
