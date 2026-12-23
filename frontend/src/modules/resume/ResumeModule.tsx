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
  generateDefaultResume,
  generateResume,
  generateResumeFromTitle,
  getProviders,
  type ProfileType,
  type Provider,
  type ProviderStatus,
  type ResumeLevel,
} from "../../services/api";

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
      return localStorage.getItem("resumeai.provider") === "meta" ? "meta" : "gemini";
    } catch {
      return "gemini";
    }
  });
  const [providers, setProviders] = useState<ProviderStatus | null>(null);
  const [version, setVersion] = useState(0);
  const [keysOpen, setKeysOpen] = useState(false);
  const [loadingStep, setLoadingStep] = useState(0);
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
        setProvider((current) => (status[current].available ? current : status.default));
      })
      .catch(() => setProviders(null));
  }

  useEffect(refreshProviders, []);

  useEffect(() => {
    if (!loading) {
      setLoadingStep(0);
      return;
    }
    setLoadingStep(0);
    const timer = window.setInterval(() => {
      setLoadingStep((step) => Math.min(step + 1, 2));
    }, 1400);
    return () => window.clearInterval(timer);
  }, [loading]);

  const providerName = provider === "meta" ? "Meta" : "Gemini";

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

    setLoading(true);

    try {
      const data =
        mode === "default"
          ? await generateDefaultResume(provider, profileType)
          : mode === "title"
          ? await generateResumeFromTitle(title.trim(), level, highlight, provider, profileType)
          : await generateResume(jobDescription, highlight, provider, profileType);
      setResult(data);
      setVersion((v) => v + 1);
      toast.success("Resume generated.");
    } catch (err) {
      console.error(err);
      if (
        axios.isAxiosError(err) &&
        err.response?.status === 412 &&
        err.response.data?.detail?.code === "api_key_required"
      ) {
        toast.info("Add your API key to generate a resume.");
        setKeysOpen(true);
        return;
      }
      const detail =
        axios.isAxiosError(err) && typeof err.response?.data?.detail === "string"
          ? err.response.data.detail
          : null;
      const isBadRequest = axios.isAxiosError(err) && err.response?.status === 400;
      toast.error(
        detail && isBadRequest
          ? detail
          : "Unable to generate resume. Please check your information and try again."
      );
    } finally {
      setLoading(false);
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
              {(["gemini", "meta"] as Provider[]).map((name) => {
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
                        ? `Add the ${name === "meta" ? "META" : "GOOGLE"} key and model to .env`
                        : info?.model || undefined
                    }
                    onClick={() => chooseProvider(name)}
                  >
                    {name === "meta" ? "Meta" : "Gemini"}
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
              It is not tailored to any job. It uses your profile summary,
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
            {["Analyzing job keywords", "Ranking top projects", "Fitting to 1 page"].map((phase, index) => (
              <li
                key={phase}
                className={index < loadingStep ? "is-done" : index === loadingStep ? "is-active" : ""}
              >
                <span aria-hidden="true">{index < loadingStep ? "✓" : index === loadingStep ? "◌" : "○"}</span>
                {phase}
              </li>
            ))}
          </ol>
          <div className="skeleton" style={{ height: 14, width: "72%" }} />
          <div className="skeleton" style={{ height: 14, width: "94%" }} />
          <div className="skeleton" style={{ height: 14, width: "58%" }} />
        </div>
      )}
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
                { label: "ATS score", value: result.ats_score },
                { label: "Skill score", value: result.skill_score },
                { label: "Project score", value: result.project_score },
              ].map((score) => {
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

            <RecruiterCheck data={result.recruiter_check} />

            {result.provider && (
              <p className="label" style={{ marginTop: 16 }}>
                Generated with {result.provider === "meta" ? "Meta" : "Gemini"}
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
