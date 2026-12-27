<p align="center">
  <img src="docs/banner.svg" alt="ResumeIntel by ELAVYNOR" width="100%">
</p>

<h1 align="center">RESUMEINTEL</h1>

<p align="center"><strong>One-page resumes tailored to each job, built only from facts you saved.</strong></p>

<p align="center">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.139-009688?logo=fastapi&logoColor=white">
  <img alt="React 19" src="https://img.shields.io/badge/React-19-20232A?logo=react&logoColor=61DAFB">
  <img alt="TypeScript 6" src="https://img.shields.io/badge/TypeScript-6-3178C6?logo=typescript&logoColor=white">
  <img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-pipeline-8B5CF6">
  <img alt="Docker Compose" src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white">
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#first-resume">First resume</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#safety">Safety</a> ·
  <a href="#troubleshooting">Troubleshooting</a>
</p>

---

Save your details once. Paste a job description (or type only a job title), and ResumeIntel selects the most relevant skills and projects, writes the resume, reviews it, and exports an A4 PDF. The web app is titled **ResumeAI**.

## Features

| | |
| --- | --- |
| **Two ways to start** | A full job description, or a job title and experience level |
| **Evidence-linked writing** | Claims point back to your saved records; numbers and technologies are checked |
| **Four reviewers** | Evidence audit, ATS fit, recruiter and technical reviews, then targeted revisions |
| **One-page PDF** | Zooms or trims to fit, then checks page size, text, links and reading order |
| **With or without photo** | Two templates, ordered differently for freshers and experienced candidates |
| **Your choice of AI** | Google Gemini, Meta or OpenRouter, with your own key |
| **Private accounts** | Google Sign-In or password, with stored data and API keys encrypted |

## Install

You need an API key from at least one provider: [Gemini](https://aistudio.google.com/apikey), [Meta](https://llama.developer.meta.com/) or [OpenRouter](https://openrouter.ai/keys).

```bash
git clone https://github.com/ELAVYNOR/RESUMEINTEL.git
cd RESUMEINTEL
```

### Option 1: Docker

```bash
cp .env.example .env      # add your API key and OWNER_EMAIL
docker compose up --build
```

Open <http://localhost:8080>.

### Option 2: Local development

Needs Python 3.10 or later and Node.js 22.

```bash
python -m venv .venv
source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e .
resumeai setup                # Python, Chromium and npm packages; creates .env
# in .env, add your API key and set OWNER_EMAIL to your email
resumeai start
```

Open <http://localhost:5173>.

| Command | Action |
| --- | --- |
| `resumeai start` | Start backend and frontend |
| `resumeai start --background` | Start and return to the terminal |
| `resumeai status` | Show what is running |
| `resumeai stop` | Stop background servers |

The first generation needs internet access: ChromaDB downloads its embedding model once.

## First resume

On the sign-in screen, choose **Create account** and use the same email as `OWNER_EMAIL`.

1. Fill in **Profile**, **Contact**, **Education**, **Technical skills** and **Projects**. Add experience, certifications and achievements if you have them.
2. Open **Resume generator**.
3. Choose a provider and your profile type (fresher or experienced).
4. Paste a job description, or enter a job title.
5. Generate, read the review notes, then download the PDF.

Always read the result before sending it. Scores in the app are estimates, not the score of any employer's system.

## How it works

```mermaid
flowchart TD
    A[Job description or title] --> B[Snapshot your records as evidence]
    B --> C[Analyze job and match evidence]
    C --> D[Plan and write]
    D --> E[Evidence, ATS, HR and technical reviews]
    E -->|fixable findings| F[Revise]
    F --> E
    E --> G[Render A4 PDF]
    G --> H[Verify and publish]
```

The pipeline is a LangGraph state graph. It allows up to two drafts and two improvement cycles. Prompts and output schemas live in [`skills/`](skills/).

One resume takes many AI calls (roughly a dozen or more), so check your provider's limits and pricing.

### Tech stack

| Layer | Tools |
| --- | --- |
| Backend | Python, FastAPI, Pydantic, LangGraph, ChromaDB |
| AI | Gemini, Meta, OpenRouter |
| Documents | Jinja2, Playwright (Chromium), pypdf, pypdfium2 |
| Frontend | React, TypeScript, Vite, Tailwind CSS, Axios |
| Data | JSON files (local), PostgreSQL on Neon (production) |
| Deployment | Docker Compose, nginx |

### Project structure

```text
backend/
  ai/          pipeline, providers, matching, reviews
  api/         REST routes
  generator/   HTML and PDF rendering and verification
  resume/      resume assembly and skill selection
  security/    sign-in, API keys
  storage/     JSON and PostgreSQL storage, encryption
  qito/        AI request handling and caching
frontend/      React app
skills/        prompt library and JSON schemas
templates/     resume HTML and CSS
scripts/       maintenance and audit tools
tests/         backend (pytest) and frontend tests
```

## Configuration

Settings come from `.env`. Never commit it.

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_MODE` | `local` | `local` or `production` |
| `LLM_PROVIDER` | `gemini` | `gemini`, `meta` or `openrouter` |
| `GOOGLE_API_KEY`, `GOOGLE_MODEL` | | Gemini (local mode) |
| `META_API_KEY`, `META_MODEL` | | Meta (local mode) |
| `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | | OpenRouter (local mode) |
| `RESUME_MAX_IMPROVEMENTS` | `2` | Improvement cycles, 0 to 5 |
| `RESUME_TARGET_SCORE` | `90` | Review score to aim for |
| `DATABASE_URL`, `OWNER_EMAIL` | | Database, and whose data local mode mirrors |
| `APP_PORT` | `8080` | Docker port |

### Production

```bash
APP_MODE=production
DATABASE_URL=postgresql://...
GOOGLE_CLIENT_ID=...
SESSION_SECRET=...            # python -c "import secrets; print(secrets.token_urlsafe(48))"
KEY_ENCRYPTION_SECRET=...     # python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
ALLOWED_EMAILS=               # optional, comma separated
ALLOW_PASSWORD_SIGNUP=false
```

Serve the site over HTTPS. Users add their own AI keys in the app. Keep `KEY_ENCRYPTION_SECRET` backed up: without it, stored data cannot be decrypted.

## Safety

- **Local mode does not protect the API.** There is a sign-in screen, but the server accepts requests without it. Keep it on your own machine. Docker binds to `127.0.0.1` by default.
- **Your data goes to the AI provider you choose.** Job text and resume content are sent to it.
- **Encryption at rest** in production: Fernet for data, photos and API keys; scrypt for passwords.
- **Fabrication checks reduce errors, they do not remove them.** You are responsible for what you send.

With a production server running, you can audit it:

```bash
python scripts/security_audit.py http://localhost:8080
```

It creates two temporary accounts and deletes them afterwards.

## Development

```bash
pip install -r requirements-dev.txt
pytest                  # backend tests, from the project root

cd frontend
npm ci
npm test                # runs ../tests/frontend.test.mjs
npm run lint
npm run build
```

The backend tests use a fake model, so no API key is needed. `tests/test_skills.py` expects project data in `data/projects/projects.json`.

## Troubleshooting

| Problem | What to do |
| --- | --- |
| `Python packages missing` | Run `resumeai setup` with the virtual environment active |
| Port already in use | `resumeai start --port 5174 --backend-port 8001` |
| PDF generation fails | `playwright install chromium` (on Linux add `--with-deps`) |
| `Set OWNER_EMAIL` on sign-up | Add `OWNER_EMAIL` to `.env` and restart |
| Provider shows as unavailable | Check the key and model name in `.env`, then restart |
| `generated` directory error | Start with `resumeai start`, or create the folder first |

## Contributing

Create a branch, make your change, run the tests, and open a pull request.

---

<p align="center">by <strong>ELAVYNOR</strong></p>
