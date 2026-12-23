import { useState } from "react";
import {
  ArrowRight, Check, CheckCircle2, FileDown, KeyRound, Lock, Menu, Plus,
  ShieldCheck, X, Briefcase, Sparkles,
} from "lucide-react";
import "./landing.css";

type Props = { onSignIn: () => void };

const STEPS = [
  { n: "01", title: "Fill in your profile once",
    text: "Contact details, skills, experience, education, projects and certificates. You write them one time and keep them in one place.",
    visual: "profile" },
  { n: "02", title: "Give it a job",
    text: "Paste a job description, type a job title, or skip both and make a general-purpose default resume.",
    visual: "job" },
  { n: "03", title: "Download a one-page PDF",
    text: "Your skills and best three projects are matched to the role, the text is fitted to one page, and you get a PDF with or without a photo.",
    visual: "pdf" },
] as const;

const FEATURES = [
  ["Skill matching", "Shows which skills the job asks for that you already have, and which ones are missing."],
  ["Project ranking", "Ranks your projects against the role and puts the three strongest on the page."],
  ["ATS score", "A score for skills, projects and overall fit, so you know before you apply."],
  ["Recruiter check", "Flags thin or missing sections the way a recruiter would notice them."],
  ["Honest by design", "It only uses skills and experience that are in your profile. It never invents either."],
  ["Exactly one page", "Content is fitted automatically. If it cannot fit, you are told what to shorten."],
] as const;

const FAQ = [
  ["Will it make things up about me?", "No. Resumes are built only from what you entered. The job description decides what to emphasise, not what is true."],
  ["Do I need my own AI key?", "Yes. You paste a Gemini or Meta API key once. It is stored encrypted on the server, tied to your account, and is never shown again or sent back to your browser."],
  ["Can I remove my key?", "Any time. Open API keys, press Remove, and it is deleted. You can also replace it with a new one."],
  ["Which formats can I download?", "A one-page PDF, with or without a profile photo."],
] as const;

const SECURITY = [
  "API keys are sent once over HTTPS, in the request body, never in a web address.",
  "They are encrypted on the server and tied to your account only.",
  "The browser never gets a key back. It only sees that one is saved and its last four characters.",
  "Remove or replace a key at any time.",
];

const TRUST = ["Zero data retention", "1-page auto-fit engine", "ATS-friendly formatting", "BYOK encrypted"];
const NAV = [["#how", "How it works"], ["#features", "Features"], ["#privacy", "Security"], ["#faq", "FAQ"]];

function StepVisual({ kind }: { kind: (typeof STEPS)[number]["visual"] }) {
  if (kind === "profile")
    return (
      <div className="mini">
        <div className="mini__row"><span className="mini__lbl">Skills</span>
          {["React", "TypeScript", "SQL"].map((s) => <span className="pill pill--ok" key={s}>{s}</span>)}
        </div>
        <div className="mini__field"><Briefcase size={13} /> Experience · 3 roles</div>
      </div>
    );
  if (kind === "job")
    return (
      <div className="mini">
        <div className="mini__lbl">Job description</div>
        <span className="ln w90" /><span className="ln w80" /><span className="ln w60" />
        <span className="pill pill--accent"><Sparkles size={11} /> Tailor</span>
      </div>
    );
  return (
    <div className="mini mini--center">
      <span className="dl"><FileDown size={16} /> resume.pdf</span>
      <span className="mini__lbl">1 page · ATS-friendly</span>
    </div>
  );
}

function Bento({ name }: { name: string }) {
  switch (name) {
    case "Skill matching":
      return (<div className="w-pills">
        {["React", "Node", "SQL"].map((s) => <span className="pill pill--ok" key={s}><Check size={11} />{s}</span>)}
        {["Docker", "AWS"].map((s) => <span className="pill pill--warn" key={s}>{s}</span>)}
      </div>);
    case "Project ranking":
      return (<div className="w-bars">
        {[["#1", 98], ["#2", 91], ["#3", 84]].map(([r, v]) => (
          <div className="bar" key={r}><span className="num">{r}</span>
            <i><b style={{ width: `${v}%` }} /></i><span className="num">{v}%</span></div>))}
      </div>);
    case "ATS score":
      return (<div className="w-bars">
        {[["Skills", 92], ["Projects", 88], ["Fit", 94]].map(([r, v]) => (
          <div className="bar bar--lbl" key={r}><span>{r}</span>
            <i><b style={{ width: `${v}%` }} /></i><span className="num">{v}</span></div>))}
      </div>);
    case "Recruiter check":
      return (<ul className="w-check">
        {["Readability", "Impact metrics", "Section balance"].map((s) => (
          <li key={s}>{s}<span className="pill pill--ok">Passed</span></li>))}
      </ul>);
    case "Honest by design":
      return (<div className="w-badge"><ShieldCheck size={20} />
        <div><b className="num">100%</b> profile-grounded<br /><small>Nothing invented</small></div></div>);
    default:
      return (<div className="w-page"><div className="w-page__sheet" /><span className="w-page__arrow" /><small className="num">1 / 1 page</small></div>);
  }
}

export default function Landing({ onSignIn }: Props) {
  const [menu, setMenu] = useState(false);

  return (
    <div className="lp">
      <header className="lp-nav">
        <a className="lp-brand" href="#top">ResumeAI</a>
        <nav aria-label="Primary">
          {NAV.map(([h, l]) => <a key={h} href={h}>{l}</a>)}
        </nav>
        <div className="lp-nav__cta">
          <button className="lp-ghost" onClick={onSignIn}>Sign in</button>
          <button className="lp-btn lp-btn--small" onClick={onSignIn}>Get started</button>
        </div>
        <button className="lp-burger" aria-label={menu ? "Close menu" : "Open menu"}
          aria-expanded={menu} onClick={() => setMenu((m) => !m)}>
          {menu ? <X size={20} /> : <Menu size={20} />}
        </button>
        {menu && (
          <div className="lp-drawer">
            {NAV.map(([h, l]) => <a key={h} href={h} onClick={() => setMenu(false)}>{l}</a>)}
            <button className="lp-btn" onClick={onSignIn}>Get started</button>
          </div>
        )}
      </header>

      <main id="top">
        {/* HERO */}
        <section className="hero">
          <div className="hero__copy">
            <p className="lp-eyebrow">Resume builder for job seekers</p>
            <h1>One profile.<br />A <em>resume</em> for every job.</h1>
            <p className="hero__lead">
              Stop rewriting your resume for each application. Keep your details in one place,
              add a job, and get a clean one-page PDF that highlights what that employer is looking for.
            </p>
            <div className="hero__actions">
              <button className="lp-btn" onClick={onSignIn}>Get started</button>
              <a className="lp-btn lp-btn--ghost" href="#how">See how it works <ArrowRight size={16} /></a>
            </div>
            <p className="hero__note">Sign in with Google. Bring your own Gemini or Meta API key.</p>
          </div>

          <div className="stage" aria-hidden="true">
            <div className="paper">
              <div className="paper__stamp"><b>ATS</b><span>sample</span></div>
              <div className="p-name">Your Name</div>
              <div className="p-role">Software Engineer</div>
              <span className="ln w70" />
              <div className="p-h">Experience</div>
              <span className="ln w90" /><span className="ln w80" /><span className="ln w60" />
              <div className="p-h">Skills</div>
              <span className="ln w85" /><span className="ln w50" />
              <div className="p-h">Projects</div>
              <span className="ln w90" /><span className="ln w75" /><span className="ln w65" />
            </div>

            <div className="dark-card">
              <svg viewBox="0 0 80 80" className="ring" role="img" aria-label="94 percent ATS match">
                <circle cx="40" cy="40" r="32" className="ring__bg" />
                <circle cx="40" cy="40" r="32" className="ring__fg" pathLength={100} />
                <text x="40" y="45" textAnchor="middle" className="ring__t">94%</text>
              </svg>
              <div>
                <div className="dark-card__title">ATS match score</div>
                <span className="pill pill--dark"><Check size={11} /> Skills matched</span>
                <span className="pill pill--dark"><Check size={11} /> Recruiter check passed</span>
              </div>
            </div>
          </div>
        </section>

        <div className="strip" aria-label="Highlights">
          {TRUST.map((t) => <span key={t}><CheckCircle2 size={14} /> {t}</span>)}
        </div>

        {/* HOW */}
        <section id="how" className="block">
          <p className="lp-eyebrow">How it works</p>
          <h2>Three steps, no formatting.</h2>
          <ol className="steps">
            {STEPS.map((s) => (
              <li key={s.n}>
                <span className="steps__n">{s.n}</span>
                <div><h3>{s.title}</h3><p>{s.text}</p></div>
                <StepVisual kind={s.visual} />
              </li>
            ))}
          </ol>
        </section>

        {/* FEATURES */}
        <section id="features" className="block block--tint">
          <p className="lp-eyebrow">What you get</p>
          <h2>Built around how hiring actually works.</h2>
          <div className="bento">
            {FEATURES.map(([term, text]) => (
              <article className="bento__card" key={term}>
                <Bento name={term} />
                <h3>{term}</h3>
                <p>{text}</p>
              </article>
            ))}
          </div>
        </section>

        {/* SECURITY */}
        <section id="privacy" className="block">
          <div className="secure">
            <div>
              <span className="secure__badge"><Lock size={20} /></span>
              <p className="lp-eyebrow">Privacy &amp; security</p>
              <h2>Your key is yours.</h2>
              <p className="secure__lead"><KeyRound size={14} /> Bring your own key. We never show it back to you.</p>
            </div>
            <ul>
              {SECURITY.map((t) => (<li key={t}><Check size={16} />{t}</li>))}
            </ul>
          </div>
        </section>

        {/* FAQ */}
        <section id="faq" className="block block--tint">
          <p className="lp-eyebrow">Questions</p>
          <h2>Before you start.</h2>
          <div className="faq">
            {FAQ.map(([q, a]) => (
              <details key={q}>
                <summary>{q}<Plus size={18} className="faq__ico" /></summary>
                <p>{a}</p>
              </details>
            ))}
          </div>
        </section>

        <section className="closing">
          <h2>Your next application, ready in minutes.</h2>
          <button className="lp-btn lp-btn--light" onClick={onSignIn}>Sign in to start</button>
        </section>
      </main>

      <footer className="lp-foot">
        <div><b className="lp-brand">ResumeAI</b><span>Made for people applying for their next role.</span></div>
        <nav aria-label="Footer">{NAV.map(([h, l]) => <a key={h} href={h}>{l}</a>)}</nav>
        <span>© {new Date().getFullYear()} ResumeAI</span>
      </footer>
    </div>
  );
}
