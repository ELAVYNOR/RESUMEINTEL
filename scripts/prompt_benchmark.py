# scripts/prompt_benchmark.py
"""Offline token benchmark: what the pipeline actually sends to a provider.

The real pipeline and QITO gateway run; only the provider dispatch is replaced
by the test fake model. No key, network or user data is used.

    python scripts/prompt_benchmark.py [--save DIR]

Token figures are UTF-8 byte estimates (QITO's own estimator), not provider
counts. --save writes every composed and sent prompt for external tokenizers.
"""
import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.update(APP_MODE="local", LLM_PROVIDER="gemini", GOOGLE_API_KEY="offline",
                  GOOGLE_MODEL="gemini-2.5-flash", DATABASE_URL="")

from backend.ai import analyzer, diagnostics, resume_optimizer  # noqa: E402
from backend.qito.context.tokens import estimate_tokens  # noqa: E402
from backend.storage import docstore  # noqa: E402
from tests.fake_model import fake_analyze, task_of  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"


def capture():
    """Run the fixture jobs and return [(task, composed, sent)]."""
    data = json.loads((FIXTURES / "stage1_candidate.json").read_text(encoding="utf-8"))
    jobs = json.loads((FIXTURES / "stage1_jobs.json").read_text(encoding="utf-8"))
    docstore.read = lambda path: json.loads(json.dumps(data.get(Path(path).stem, {})))
    docstore.data_stamp = lambda: "benchmark"
    docstore.user_tag = lambda: "benchmark"
    resume_optimizer.retrieve_evidence = lambda *a, **k: {}
    rows, composed = [], {}
    fake = fake_analyze()
    original_analyze = analyzer.analyze

    def analyze(prompt, **kwargs):
        composed[task_of(prompt)] = prompt
        return original_analyze(prompt, **kwargs)

    def dispatch(name, prompt, json_mode, max_output_tokens, image=None):
        task = diagnostics.current_task()
        rows.append((task, composed[task], prompt))
        return fake(prompt)

    analyzer.analyze, analyzer._run_provider = analyze, dispatch
    for job in jobs.values():
        with diagnostics.run():
            resume_optimizer.optimize_resume(job)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    rows = capture()
    totals = defaultdict(lambda: [0, 0, 0])
    for task, composed, sent in rows:
        row = totals[task]
        row[0] += 1
        row[1] += estimate_tokens(composed)
        row[2] += estimate_tokens(sent)
    print(f"{'task':<20}{'calls':>6}{'composed':>10}{'sent':>10}{'saved %':>9}")
    for task, (calls, before, after) in totals.items():
        print(f"{task:<20}{calls:>6}{before:>10}{after:>10}{100 * (before - after) / before:>9.1f}")
    calls, before, after = (sum(v[i] for v in totals.values()) for i in range(3))
    print(f"{'TOTAL':<20}{calls:>6}{before:>10}{after:>10}{100 * (before - after) / before:>9.1f}")
    if args.save:
        args.save.mkdir(parents=True, exist_ok=True)
        (args.save / "prompts.json").write_text(
            json.dumps([{"task": t, "composed": c, "sent": s} for t, c, s in rows]),
            encoding="utf-8")


if __name__ == "__main__":
    main()
