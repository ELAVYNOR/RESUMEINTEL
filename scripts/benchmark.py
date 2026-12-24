# scripts/benchmark.py
"""Fixed jobs against your saved records with a LIVE provider (uses your API key).

Baseline:  python scripts/benchmark.py --provider gemini --improvements 0
Upgraded:  python scripts/benchmark.py --provider gemini --improvements 2
Repeat with --provider meta. Read the drafts yourself: scores are estimates.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

JOBS = {
    "ai_ml": "AI/ML Engineer intern. Required: Python, Machine Learning, RAG. Preferred: LangGraph, Docker.",
    "cybersecurity": "Cybersecurity Analyst intern. Required: Linux, Nmap, Wireshark. Preferred: SIEM, Python.",
    "backend": "Backend Developer. Required: Python, FastAPI, SQL. Preferred: Docker, PostgreSQL.",
    "full_stack": "Full Stack Developer. Required: JavaScript, React, REST API. Preferred: PostgreSQL, Git.",
    "unrelated": "Retail Store Associate. Required: cash handling, customer service, inventory counting.",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=("gemini", "meta", "openrouter"), default="gemini")
    parser.add_argument("--improvements", type=int, default=2)
    args = parser.parse_args()
    os.environ["RESUME_MAX_IMPROVEMENTS"] = str(args.improvements)

    from backend.ai import diagnostics
    from backend.ai.analyzer import use_provider
    from backend.resume.engine import generate_resume

    rows = {}
    for name, job in JOBS.items():
        started = time.perf_counter()
        with use_provider(args.provider), diagnostics.run():
            try:
                result = generate_resume(job)
            except Exception as error:
                rows[name] = {"error": type(error).__name__}
                continue
            report = diagnostics.snapshot()
        resume, review = result["resume"], result["review"] or {}
        rows[name] = {
            "seconds": round(time.perf_counter() - started, 1),
            "model_calls": len(report["llm_calls"]),
            "tokens": sum((u.get("input") or 0) + (u.get("output") or 0)
                          for u in report["usage"]),
            "fallbacks": len(report["fallbacks"]),
            "scores": review.get("scores"),
            "findings": len(review.get("findings", [])),
            "missing_skills": result["skill_match"].get("missing_skills"),
            "title": resume.header.get("professional_title"),
            "summary": resume.summary["content"],
            "skills": resume.skills,
            "projects": [p["title"] for p in resume.projects],
        }
    out = Path("generated") / f"benchmark_{args.provider}_{args.improvements}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(rows, indent=2, default=str), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
