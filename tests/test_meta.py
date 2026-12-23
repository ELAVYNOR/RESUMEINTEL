"""Live check for the Meta API. Run from the project root:

    python -m tests.test_meta

It prints which settings it found, sends one tiny request and shows the answer.
"""
import json
import logging
import time

logging.basicConfig(level=logging.INFO, format="%(name)s %(message)s")

from backend.ai.meta_client import meta_generate, meta_settings


def main():
    s = meta_settings()
    print("model   :", s["model"] or "(missing META_MODEL)")
    print("base    :", s["base"])
    print("api key :", "found" if s["api_key"] else "(missing META_API_KEY)")
    print("reason  :", s["reasoning"] or "(not set)")
    print("json    :", "on" if s["json_mode"] else "off")

    started = time.perf_counter()
    answer = meta_generate(
        'Reply with only this JSON and nothing else: {"ok": true, "word": "ready"}',
        max_output_tokens=200,
        json_mode=True,
    )
    seconds = time.perf_counter() - started

    print("\nanswer  :", answer)
    print(f"time    : {seconds:.1f}s")

    text = answer.replace("```json", "").replace("```", "").strip()
    start, end = text.find("{"), text.rfind("}")
    try:
        parsed = json.loads(text[start:end + 1])
        print("JSON    : OK", parsed)
    except Exception:
        print("JSON    : answer is not valid JSON (the app can still read most answers, tell me this line)")


if __name__ == "__main__":
    main()