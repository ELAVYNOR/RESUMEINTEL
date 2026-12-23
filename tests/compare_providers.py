"""Run the resume pipeline for each configured provider and write a report.

Run from the project root:

    python -m tests.compare_providers
    python -m tests.compare_providers meta
"""

import inspect
import sys
import time
import traceback
from pathlib import Path

import backend.ai.analyzer as analyzer_mod
import backend.ai.matcher as matcher_mod
import backend.ai.project_ranker as ranker_mod
import backend.ai.project_rewriter as rewriter_mod
import backend.ai.summary_generator as summary_mod
from backend.ai.analyzer import (
    analyze_job_description,
    provider_status,
    set_request_provider,
)
from backend.ai.matcher import match_skills
from backend.ai.project_ranker import rank_projects
from backend.ai.project_rewriter import rewrite_projects
from backend.ai.summary_generator import generate_summary

REPORT = Path("generated/provider_compare.md")
JOBS = {
    "Backend role (explicit skills)": """
Backend Developer Intern. Requirements: Python, FastAPI or Flask, REST API
design, SQL (PostgreSQL or MySQL), Git. You will build and test API endpoints,
work with databases and write clean, documented code. Good communication needed.
""",
    "ML role": """
Machine Learning Engineer (Fresher). Requirements: Python, scikit-learn,
pandas, NumPy, basic deep learning (TensorFlow or PyTorch). You will train and
evaluate models, clean data, and present results to the team.
""",
    "Vague role (no languages named)": """
Software Trainee. We are looking for a candidate with good programming skills,
good problem solving ability and good communication skills. You will work with
senior engineers on internal tools and learn our development process.
""",
}
MODULES = [analyzer_mod, matcher_mod, ranker_mod, rewriter_mod, summary_mod]


class Meter:
    def __init__(self):
        self.calls = 0
        self.seconds = 0.0
        self.failed_calls = 0


def install_meter(meter):
    originals = []
    for module in MODULES:
        original = getattr(module, "analyze", None)
        if original is None:
            continue
        originals.append((module, original))

        def wrapped(*args, __orig=original, **kwargs):
            started = time.perf_counter()
            meter.calls += 1
            try:
                return __orig(*args, **kwargs)
            except Exception:
                meter.failed_calls += 1
                raise
            finally:
                meter.seconds += time.perf_counter() - started

        setattr(module, "analyze", wrapped)
    return originals


def restore(originals):
    for module, original in originals:
        setattr(module, "analyze", original)


def timed_step(name, function, meter, results):
    calls_before, seconds_before = meter.calls, meter.seconds
    started = time.perf_counter()
    try:
        value = function()
        error = ""
    except Exception as error_value:
        value = None
        error = f"{type(error_value).__name__}: {str(error_value)[:300]}"
        traceback.print_exc()
    results.append({
        "step": name,
        "seconds": time.perf_counter() - started,
        "calls": meter.calls - calls_before,
        "error": error,
    })
    return value


def run_one(provider, job_text):
    token = set_request_provider(provider)
    meter = Meter()
    originals = install_meter(meter)
    steps, output = [], {}
    total_started = time.perf_counter()

    try:
        analysis = timed_step(
            "analysis",
            lambda: analyze_job_description(job_text),
            meter,
            steps,
        )
        output["analysis"] = analysis

        if analysis:
            timed_step("skill match", lambda: match_skills(analysis), meter, steps)

        ranking = timed_step(
            "project ranking",
            lambda: rank_projects(job_text),
            meter,
            steps,
        )
        top_projects = (ranking or {}).get("top_projects", [])[:2]
        if top_projects:
            output["summary"] = timed_step(
                "summary",
                lambda: generate_summary(job_text, top_projects),
                meter,
                steps,
            )
            rewrite_parameters = inspect.signature(rewrite_projects).parameters
            if "analysis" in rewrite_parameters:
                rewrite = lambda: rewrite_projects(job_text, top_projects, analysis)
            else:
                rewrite = lambda: rewrite_projects(job_text, top_projects)
            output["projects"] = timed_step(
                "project bullets",
                rewrite,
                meter,
                steps,
            )
    finally:
        restore(originals)
        set_request_provider(None)
        # Reset the context variable created for this run.
        analyzer_mod._request_provider.reset(token)

    output["steps"] = steps
    output["total_seconds"] = time.perf_counter() - total_started
    output["calls"] = meter.calls
    output["failed_calls"] = meter.failed_calls
    return output


def format_result(provider, job_name, result):
    lines = [f"### {provider.upper()} — {job_name}", ""]
    lines.append(
        f"Total **{result['total_seconds']:.1f}s**, "
        f"{result['calls']} AI calls, {result['failed_calls']} failed calls"
    )
    lines.extend(["", "| Step | Seconds | AI calls | Error |", "|---|---:|---:|---|"])
    for step in result["steps"]:
        lines.append(
            f"| {step['step']} | {step['seconds']:.1f} | "
            f"{step['calls']} | {step['error'] or '-'} |"
        )
    lines.append("")

    analysis = result.get("analysis") or {}
    if analysis:
        lines.append(f"Skills found: {', '.join(analysis.get('skills', [])[:12])}")
        lines.append("")

    summary = result.get("summary")
    if summary:
        text = summary.get("content", summary) if isinstance(summary, dict) else summary
        lines.append(f"Summary ({len(str(text).split())} words): {text}")
        lines.append("")

    for project in result.get("projects") or []:
        lines.append(f"**{project.get('title')}**")
        for highlight in project.get("highlights", []):
            lines.append(f"- {highlight} ({len(highlight.split())} words)")
        lines.append("")
    return "\n".join(lines)


def main():
    status = provider_status()
    wanted = [provider for provider in sys.argv[1:] if provider in ("gemini", "meta")]
    wanted = wanted or ["gemini", "meta"]
    providers = [provider for provider in wanted if status[provider]["available"]]
    skipped = [provider for provider in wanted if provider not in providers]

    parts = ["# Provider comparison", ""]
    for provider in providers:
        parts.append(f"- {provider}: model `{status[provider]['model']}`")
    for provider in skipped:
        parts.append(f"- {provider}: SKIPPED (key or model missing in .env)")
    parts.append("")

    for job_name, job_text in JOBS.items():
        for provider in providers:
            print(f"Running {provider} / {job_name} ...")
            parts.append(format_result(provider, job_name, run_one(provider, job_text)))

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(parts), encoding="utf-8")
    print(f"\nReport written to {REPORT}")


if __name__ == "__main__":
    main()
