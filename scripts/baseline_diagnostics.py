# scripts/baseline_diagnostics.py
"""Run the optimizer for several job descriptions with a MOCKED provider.

    python -m scripts.baseline_diagnostics [output.json]

No API key, network or saved user data is used. The candidate is synthetic.
"""
import hashlib
import json
import sys
from pathlib import Path

from backend.ai import analyzer, resume_optimizer
from backend.storage import docstore
from tests.fake_model import fake_analyze

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"

def load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def mock_analyze(summary_down=False):
    def draft_down(data):
        raise RuntimeError("mock provider timeout")

    return fake_analyze(override={"resume_drafting": draft_down} if summary_down else None)


def run(summary_down=False):
    candidate = load_fixture("stage1_candidate.json")
    docstore.read = lambda path: json.loads(json.dumps(candidate.get(Path(path).stem, {})))
    docstore.data_stamp = lambda: 1.0
    analyzer.analyze = mock_analyze(summary_down)
    resume_optimizer.retrieve_evidence = lambda *a, **k: {}
    resume_optimizer._cache.clear()

    report = {}
    for name, job in load_fixture("stage1_jobs.json").items():
        result = resume_optimizer.optimize_resume(job)
        summary = result["summary"]
        report[name] = {
            "summary_is_saved_text": summary == candidate["summary"]["summary"],
            "summary_hash": hashlib.sha256(summary.encode()).hexdigest()[:12],
            "projects": [p["title"] for p in result["projects"]],
            "cached": len(resume_optimizer._cache),
            "status": _status(),
        }
    return report


def _status():
    try:
        from backend.ai import diagnostics
    except ImportError:
        return "not reported"
    return diagnostics.last_status()


def main():
    report = {"healthy": run(False), "summary_call_fails": run(True)}
    text = json.dumps(report, indent=2)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
