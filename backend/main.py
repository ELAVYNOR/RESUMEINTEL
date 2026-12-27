import hashlib
import logging
import os
import time

from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.sessions import SessionMiddleware
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.ai import diagnostics
from backend.ai.budget import BudgetExhausted
from backend.qito.errors import ProviderError
from backend.ai.routes import router as ai_router
from backend.ai.skill_registry import registry
from backend.ai.analyzer import active_provider, provider_status, use_provider
from backend.api.achievements import router as achievements_router
from backend.api.certifications import router as certifications_router
from backend.api.contact import router as contact_router
from backend.api.education import router as education_router
from backend.api.experience import router as experience_router
from backend.api.personal import router as personal_router
from backend.api.summary import router as summary_router
from backend.api.projects import router as projects_router
from backend.api.schemas import (
    ConfirmedResumeRequest,
    DefaultResumeRequest,
    TitleResumeRequest,
)
from backend.api.skills import router as skills_router
from backend.ai.title_profile import (
    build_job_description_from_title,
    clean_title,
)
from backend.ai.default_profile import build_default_job_description
from backend.core.errors import register_error_handlers
from backend.data.personal_loader import load_personal_data
from backend.resume.engine import check_requested_level, generate_resume
from backend.resume.highlighter import collect_keywords
from backend.generator.html_generator import generate_html
from backend.generator.pdf_generator import generate_pdfs
from backend.generator.artifacts import discard, publish, user_lock
from backend.generator import history
from backend.ai import progress
from backend.ai.final_review import finalize
from backend.api.runs import build_runs_router
from backend.utils.timing import timed
from backend.security.auth import router as auth_router
from backend.security.config import is_production, require_production_secrets
from backend.security.deps import guard
from backend.security.keys import router as keys_router
from backend.storage import db, photo
from backend.storage.paths import generated_root, public_path


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(name)s %(message)s",
)

# Fail at start-up, not in the middle of a request, if a skill file is broken.
registry.validate()

PRODUCTION = is_production()
if PRODUCTION:
    require_production_secrets()

# Create the database tables if a database is configured (safe to repeat).
if db.enabled():
    try:
        db.init_schema()
    except Exception:
        if PRODUCTION:
            raise
        logging.getLogger(__name__).warning(
            "Database not reachable. Using the JSON files only."
        )

app = FastAPI(
    title="ResumeAI",
    version="1.0.0",
    # guard() runs before every route: sign-in, CSRF check, key loading.
    dependencies=[Depends(guard)],
    docs_url=None if PRODUCTION else "/docs",
    redoc_url=None,
    openapi_url=None if PRODUCTION else "/openapi.json",
)

register_error_handlers(app)

if PRODUCTION:
    app.add_middleware(
        SessionMiddleware,
        secret_key=os.environ["SESSION_SECRET"],
        session_cookie="resumeai_session",
        max_age=60 * 60 * 24 * 7,
        same_site="lax",
        # Keep true on the live HTTPS site. Set COOKIE_SECURE=false only to
        # test production mode over plain http://localhost.
        https_only=os.getenv("COOKIE_SECURE", "true").strip().lower() != "false",
    )

    @app.get("/generated/{file_path:path}")
    def serve_generated(file_path: str):
        """Generated files are private: only signed-in users can open them."""
        base = generated_root().resolve()   # this user's own folder
        target = (base / file_path).resolve()
        if base not in target.parents or not target.is_file():
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(target, headers={"Cache-Control": "no-store"})

else:
    Path("generated").mkdir(exist_ok=True)
    app.mount(
        "/generated",
        StaticFiles(directory="generated"),
        name="generated",
    )

    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["localhost", "127.0.0.1"] + [
            host.strip() for host in os.getenv("ALLOWED_HOSTS", "").split(",") if host.strip()
        ],
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5174",
            "http://127.0.0.1:5174",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.exception_handler(ProviderError)
def provider_error_response(_request, error: ProviderError) -> JSONResponse:
    """Routes without their own handling still answer with an actionable status."""
    failure = provider_failure(error)
    return JSONResponse(status_code=failure.status_code, content={"detail": failure.detail})


@app.exception_handler(BudgetExhausted)
def budget_exhausted_response(_request, error: BudgetExhausted) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": f"Generation stopped: {error}."})


app.include_router(auth_router)
app.include_router(keys_router)
app.include_router(achievements_router)
app.include_router(certifications_router)
app.include_router(contact_router)
app.include_router(education_router)
app.include_router(experience_router)
app.include_router(personal_router)
app.include_router(summary_router)
app.include_router(projects_router)
app.include_router(skills_router)
app.include_router(ai_router)
app.include_router(history.router)


@app.get("/")
def root():
    return {
        "status": "running",
        "message": "ResumeAI Backend"
    }


def pdf_keyword_score(verification: dict) -> float | None:
    """Weighted PDF keyword coverage; mandatory terms weigh three times more."""
    variants = verification.get("variants") or [{}]
    coverage = variants[0].get("coverage") or {}
    parts = [(coverage[name]["score"], weight)
             for name, weight in (("mandatory", 3), ("preferred", 1)) if name in coverage]
    total = sum(weight for _, weight in parts)
    return round(sum(score * weight for score, weight in parts) / total, 1) if total else None


def provider_failure(error: ProviderError) -> HTTPException:
    """Translate provider failures into actionable messages without leaking details."""
    kind = str(error.kind)
    status = 400
    detail = "The AI provider rejected the request. Check the model and settings."
    if kind == "authentication":
        detail = "The AI provider rejected your API key. Check the key and try again."
    elif kind == "permission":
        detail = "Your API key has no access to this model."
    elif kind == "quota":
        detail = "Your AI provider quota or credit is used up."
    elif kind.startswith("rate_limit"):
        status, detail = 429, "AI provider limit reached. Wait a minute and try again."
    elif kind in ("transient", "timeout", "network"):
        status, detail = 504, "The AI provider did not respond. Please try again."
    return HTTPException(status_code=status, detail=detail)


def run_resume_pipeline(
    job_description: str,
    confirmed_skills: list[str],
    highlight: bool,
    target_title: str | None = None,
    extra: dict | None = None,
    include_photo: bool = True,
    profile_type: str = "fresher",
):
    """Generate the resume files and build the API response.

    Shared by /generate (pasted job description) and /generate/title
    (job title only), so both return the same response shape.
    """
    started_at = time.perf_counter()

    # Only make the photo version if this user has uploaded a photo.
    include_photo = include_photo and photo.available()
    try:
        # Run resume generation and AI analysis only once.
        result = generate_resume(
            job_description,
            confirmed_skills=confirmed_skills,
            target_title=target_title,
            profile_type=profile_type,
        )
        resume = result["resume"]

        # Job keywords to bold. Empty when the user unticked the box,
        # in which case the HTML is generated exactly as before.
        keywords = (
            collect_keywords(result["analysis"]) if highlight else []
        )

        def render(current, layout=0):
            highlighted_keywords: list[str] = []
            with timed("html"):
                jobs = [(generate_html(
                    current,
                    template_name="ats_one_page.html",
                    highlight_keywords=keywords,
                    highlight_report=highlighted_keywords,
                    profile_type=profile_type,
                ), "resume.pdf")]
                if include_photo:
                    jobs.append((generate_html(
                        current,
                        template_name="ats_one_page_photo.html",
                        highlight_keywords=keywords,
                        profile_type=profile_type,
                    ), "resume_photo.pdf"))
            fits: list = []
            with timed("pdf"):
                pdfs = generate_pdfs(jobs, collect_keywords(result["analysis"]), fits,
                                     layout)
            return [{"name": pdf.stem, "html": html, "pdf": pdf,
                     "photo": pdf.stem == "resume_photo",
                     "highlighted": highlighted_keywords, **fit}
                    for (html, _), pdf, fit in zip(jobs, pdfs, fits)]

        with user_lock():
            progress.check()
            variants, verification = finalize(render, resume, result["context"])
            progress.check()                        # never publish a canceled run
            artifact_id, files = publish(variants)
            try:
                for item in verification["variants"]:
                    data = files[item["variant"]]["pdf"].read_bytes()
                    if hashlib.sha256(data).hexdigest() != item["sha256"]:
                        raise RuntimeError("Published PDF does not match the reviewed PDF.")
                progress.seal()
            except BaseException:
                discard(artifact_id)
                raise
            saved = False
            try:
                header = resume["header"] if isinstance(resume, dict) else resume.header
                if hasattr(header, "model_dump"):
                    header = header.model_dump()
                options = extra or {}
                mode = ("default" if options.get("default_resume")
                        else "title" if options.get("target_title") else "jd")
                role = (result.get("analysis") or {}).get("role")
                fallback = header.get("professional_title") if isinstance(header, dict) else ""
                history.record(
                    artifact_id,
                    "Default" if mode == "default"
                    else target_title or role or fallback or "Tailored resume",
                    mode=mode,
                    profile_type=profile_type,
                    skills=(result.get("skill_match") or {}).get("matching_skills"),
                )
                saved = True
            except Exception:
                logging.getLogger(__name__).exception("Could not record history")

        verification["artifact_id"] = artifact_id
        html_file, pdf_file = files["resume"]["html"], files["resume"]["pdf"]
        photo_html_file = files.get("resume_photo", {}).get("html")
        photo_pdf_file = files.get("resume_photo", {}).get("pdf")

        response = {
            "resume": resume,
            "validation": result["validation"],
            "recruiter_check": result["recruiter_check"],
            "ats_score": pdf_keyword_score(verification),
            "skill_score": result["ats_score"]["skill_score"],
            "project_score": result["ats_score"]["project_score"],
            "skill_match": result["skill_match"],
            "review": result.get("review"),
            "verification": verification,
            "title_check": result["title_check"],
            "skill_gap_recommendations": result[
                "skill_gap_recommendations"
            ],
            "top_projects": result["project_ranking"]["top_projects"],
            # Keywords that were actually bolded (empty when highlighting
            # is off or nothing matched).
            "highlighted_keywords": variants[0]["highlighted"],
            # Existing response fields — preserved.
            "html": public_path(html_file),
            "pdf": public_path(pdf_file),
            "pages": 1,
            "saved": saved,
            # New response fields for the photo version.
            "photo_html": public_path(photo_html_file) if photo_html_file else None,
            "photo_pdf": public_path(photo_pdf_file) if photo_pdf_file else None,
            "provider": active_provider(),
            "model": provider_status()[active_provider()]["model"],
            "seconds": round(time.perf_counter() - started_at, 1),
        }
        report = diagnostics.snapshot()
        if report:
            response["ai_status"] = report["status"]
            response["diagnostics"] = report

        if extra:
            response.update(extra)

        return response
    except HTTPException:
        raise
    except ProviderError as error:
        raise provider_failure(error) from error
    except BudgetExhausted as error:
        raise HTTPException(status_code=400, detail=f"Generation stopped: {error}.") from error
    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        ) from e
    except Exception as e:
        import logging

        logging.getLogger(__name__).exception(
            "Resume generation failed"
        )
        if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
            raise HTTPException(
                status_code=400,
                detail="AI provider limit reached. Wait a minute and try again.",
            ) from e
        raise HTTPException(
            status_code=500,
            detail="Unable to generate resume. Check backend logs.",
        ) from e


@app.post("/generate")
def generate(request: ConfirmedResumeRequest):
    try:
        with use_provider(request.provider), diagnostics.run(), progress.generation_cache():
            return run_resume_pipeline(
                request.job_description,
                confirmed_skills=request.confirmed_skills,
                highlight=request.highlight,
                include_photo=request.include_photo,
                profile_type=request.profile_type,
            )
    except HTTPException:
        raise
    except ProviderError as error:
        raise provider_failure(error) from error
    except BudgetExhausted as error:
        raise HTTPException(status_code=400, detail=f"Generation stopped: {error}.") from error
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/generate/title")
def generate_from_title(request: TitleResumeRequest):
    try:
        with use_provider(request.provider), diagnostics.run(), progress.generation_cache():
            title = clean_title(request.title)
            check_requested_level(title, load_personal_data())
            job_description = build_job_description_from_title(
                title,
                "Experienced (2 or more years)"
                if request.profile_type == "experienced" else request.level,
            )

            return run_resume_pipeline(
                job_description,
                confirmed_skills=[],
                highlight=request.highlight,
                target_title=title,
                extra={
                    "target_title": title,
                    "generated_job_description": job_description,
                },
                include_photo=request.include_photo,
                profile_type=request.profile_type,
            )
    except HTTPException:
        raise
    except ProviderError as error:
        raise provider_failure(error) from error
    except BudgetExhausted as error:
        raise HTTPException(status_code=400, detail=f"Generation stopped: {error}.") from error
    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        ) from e
    except Exception as e:
        import logging

        logging.getLogger(__name__).exception(
            "Job title profile generation failed"
        )
        raise HTTPException(
            status_code=500,
            detail="Unable to build a job profile for this title.",
        ) from e


@app.post("/generate/default")
def generate_default(request: DefaultResumeRequest):
    """General-purpose resume: no job description or title needed."""
    try:
        with use_provider(request.provider), diagnostics.run(), progress.generation_cache():
            job_description, title = build_default_job_description(request.profile_type)

            return run_resume_pipeline(
                job_description,
                confirmed_skills=[],
                highlight=request.highlight,
                target_title=title,
                extra={"default_resume": True, "target_title": title},
                include_photo=request.include_photo,
                profile_type=request.profile_type,
            )
    except HTTPException:
        raise
    except ProviderError as error:
        raise provider_failure(error) from error
    except BudgetExhausted as error:
        raise HTTPException(status_code=400, detail=f"Generation stopped: {error}.") from error
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logging.getLogger(__name__).exception("Default resume failed")
        raise HTTPException(
            status_code=500,
            detail="Unable to generate the default resume. Check backend logs.",
        ) from e


app.include_router(build_runs_router(
    {"jd": generate, "title": generate_from_title, "default": generate_default}
))


@app.on_event("shutdown")
def close_database_pool():
    from backend.storage import db
    db.close_pool()
