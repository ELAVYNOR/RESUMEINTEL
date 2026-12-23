"""Check that analyze() uses the provider chosen in .env.

Run from the project root:

    python -m tests.test_provider
"""

import logging
import time

logging.basicConfig(level=logging.INFO, format="%(name)s %(message)s")

from backend.ai.analyzer import active_provider, analyze, provider_status


def main():
    print("status  :", provider_status())
    print("using   :", active_provider())

    started = time.perf_counter()
    answer = analyze(
        'Reply with only this JSON: {"ok": true}',
        max_output_tokens=200,
    )
    print("answer  :", answer)
    print(f"time    : {time.perf_counter() - started:.1f}s")


if __name__ == "__main__":
    main()
