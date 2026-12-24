# scripts/live_check.py
"""One real generation with the configured provider and keys.

Usage (from the backend folder):
    python scripts/live_check.py gemini "Backend intern. Required: Python, FastAPI."
    python scripts/live_check.py meta "..."
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import main  # noqa: E402
from backend.ai import diagnostics  # noqa: E402
from backend.ai.analyzer import provider_status, supports_vision, use_provider  # noqa: E402


def run(provider: str, job: str) -> None:
    if not provider_status()[provider]["available"]:
        sys.exit(f"BLOCKED: {provider} key or model is not configured.")
    with use_provider(provider), diagnostics.run():
        vision = supports_vision()
        result = main.run_resume_pipeline(job, [], highlight=True)
    report = result["diagnostics"]
    print(json.dumps({
        "provider": provider, "model": result["model"], "vision_supported": vision,
        "seconds": result["seconds"], "calls": len(report["llm_calls"]),
        "tokens": sum((u.get("input") or 0) + (u.get("output") or 0) for u in report["usage"]),
        "validation_failures": report["validation_failures"],
        "model_errors": report["model_errors"],
        "status": result["verification"]["status"], "checks": result["verification"]["checks"],
        "pdf": result["pdf"], "photo_pdf": result["photo_pdf"],
    }, indent=2))


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("gemini", "meta", "openrouter"):
        sys.exit(__doc__)
    from backend.storage import db
    try:
        run(sys.argv[1], sys.argv[2])
    finally:
        db.close_pool()
