# tests/test_stage6_api.py
"""API response contract and titles through real PDF rendering (model mocked).

Needs a browser. Set RESUME_TEST_CHROME to a Chrome path if Playwright's own
Chromium is not installed. The tests are skipped when no browser starts.
"""
import contextlib
import json
import os
import shutil
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright
from pypdf import PdfReader

from backend import main
from backend.ai import diagnostics, final_review
from backend.generator import pdf_generator
from backend.storage import photo
from tests.test_stage2_matching import JOBS, candidate  # noqa: F401
from tests.test_stage3_writing import app_data  # noqa: F401
from backend.resume import engine

ROOT = Path(__file__).resolve().parents[1]


@contextlib.contextmanager
def browser_factory():
    with sync_playwright() as playwright:
        launch, path = playwright.chromium.launch, os.getenv("RESUME_TEST_CHROME")
        if path:
            playwright.chromium.launch = lambda **kw: launch(executable_path=path, **kw)
        yield playwright


@pytest.fixture
def app(app_data, tmp_path, monkeypatch):  # noqa: F811
    try:
        with browser_factory() as playwright:
            playwright.chromium.launch().close()
    except Exception as error:
        pytest.skip(f"no browser: {type(error).__name__}")
    shutil.copytree(ROOT / "templates", tmp_path / "templates")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pdf_generator, "sync_playwright", browser_factory)
    monkeypatch.setattr(final_review, "load_personal_data", engine.load_personal_data)
    monkeypatch.setattr(photo, "available", lambda: False)
    return app_data


def generate(**more):
    with diagnostics.run():
        return main.run_resume_pipeline(JOBS["backend"], [], highlight=True, **more)


def test_response_contract(app):
    result = generate()
    json.dumps(result["verification"])
    check = result["verification"]
    assert {"status", "checks", "variants", "scores", "title_check", "correction",
            "correction_log", "draft_version", "unavailable_checks", "artifact_id"} <= set(check)
    assert {"initial", "selected", "final", "changes"} <= set(check["scores"])
    assert check["status"] == "limited" and not check["variants"][0]["differences"]
    entry = check["variants"][0]
    assert {"artifact_id", "content_hash", "draft_version", "checks", "removed", "fit_report",
            "final_scores", "score_set", "visual_review"} <= set(entry)
    assert result["pdf"].startswith("generated/") and result["pages"] == 1
    assert result["title_check"] == check["title_check"]


@pytest.mark.parametrize("title,status", [
    (None, "ok"),                                  # saved or checked draft title
    ("Backend Developer", "target_role"),          # explicit, relevant
])
def test_title_reaches_the_pdf(app, title, status):
    result = generate(target_title=title)
    shown = result["resume"].header["professional_title"]
    text = PdfReader(result["pdf"]).pages[0].extract_text()
    assert shown in text and result["title_check"]["status"] == status


def test_saved_student_title_and_senior_title(app):
    app["profile"]["professional_title"] = "B.Tech Student"
    result = generate()
    assert result["resume"].header["professional_title"] in PdfReader(
        result["pdf"]).pages[0].extract_text()
    assert result["title_check"]["status"] != "unsupported"
    with pytest.raises(Exception, match="level you have not held"):
        generate(target_title="Senior Backend Developer")
