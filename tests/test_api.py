# ======================================================================
# from test_stage6_api.py
# ======================================================================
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
from tests.test_matching import JOBS, candidate  # noqa: F401
from tests.test_writing import app_data  # noqa: F401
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


# ======================================================================
# from test_dashboard_history.py
# ======================================================================
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.generator import history
from backend.storage import docstore


def test_history_seeds_published_artifacts_and_records_latest(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_MODE", "local")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    artifact = Path("generated/artifacts/0123456789abcdef")
    (artifact / "html").mkdir(parents=True)
    (artifact / "pdf").mkdir(parents=True)
    (artifact / "html/resume.html").write_text("<h1>Resume</h1>", encoding="utf-8")
    (artifact / "pdf/resume.pdf").write_bytes(b"%PDF")

    app = FastAPI()
    app.include_router(history.router)
    client = TestClient(app)
    seeded = client.get("/generate/history").json()
    assert seeded and seeded[0]["id"] == "0123456789abcdef"
    assert seeded[0]["title"] == "General"
    assert seeded[0]["html"] == "/generated/artifacts/0123456789abcdef/html/resume.html"
    assert seeded[0]["pdf"] == "/generated/artifacts/0123456789abcdef/pdf/resume.pdf"

    history.record("fedcba9876543210", "Backend Developer")
    latest = client.get("/generate/history").json()[0]
    assert latest["id"] == "fedcba9876543210"
    assert latest["title"] == "Backend Developer"
    assert latest["html"] is None
    assert latest["pdf"] is None

    delete = client.delete("/generate/history/fedcba9876543210")
    assert delete.status_code == 200
    assert client.get("/generate/history").json()[0]["id"] == "0123456789abcdef"


def test_resumes_are_kept_and_versions_deleted_separately(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_MODE", "local")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    ident = "0123456789abcdef"
    base = Path("generated/artifacts") / ident
    for kind in ("html", "pdf"):
        (base / kind).mkdir(parents=True)
        for name in ("resume", "resume_photo"):
            (base / kind / f"{name}.{kind}").write_text("x", encoding="utf-8")
    app = FastAPI()
    app.include_router(history.router)
    client = TestClient(app)
    history.record(ident, "Default", mode="default", profile_type="fresher", skills=["Python"])
    for number in range(150):
        history.record(f"{number:016x}", "Other")
    url = f"/generate/history/{ident}"
    find = lambda: next((item for item in client.get("/generate/history").json()
                         if item["id"] == ident), None)
    assert len(client.get("/generate/history").json()) == 151
    assert find()["photo_pdf"].endswith("resume_photo.pdf")

    assert client.patch(url, json={"title": "Mine", "variant": "resume_photo"}).status_code == 200
    assert find()["names"] == {"resume_photo": "Mine"}
    assert client.patch(url, json={"title": "   "}).status_code == 422
    assert client.delete(url, params={"variant": "other"}).status_code == 404

    client.delete(url, params={"variant": "resume"})
    assert find()["pdf"] is None and find()["photo_pdf"]
    client.delete(url, params={"variant": "resume_photo"})
    assert find() is None and not base.exists()


def test_history_rejects_invalid_ids(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_MODE", "local")
    app = FastAPI()
    app.include_router(history.router)
    client = TestClient(app)
    assert client.delete("/generate/history/../resume").status_code in (404, 422)
    assert client.delete("/generate/history/not-a-real-id").status_code == 404


# ======================================================================
# from test_errors.py
# ======================================================================
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.core.errors import GENERIC_MESSAGE, register_error_handlers


def make_client():
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/boom")
    def boom():
        raise RuntimeError("secret database password is hunter2")

    @app.get("/missing")
    def missing():
        raise HTTPException(status_code=404, detail="Not found")

    return TestClient(app, raise_server_exceptions=False)


def test_unexpected_error_is_generic_and_does_not_leak():
    response = make_client().get("/boom")
    assert response.status_code == 500
    assert response.json() == {"detail": GENERIC_MESSAGE}
    assert "hunter2" not in response.text


def test_http_exceptions_pass_through_unchanged():
    response = make_client().get("/missing")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not found"}


def test_ai_route_failure_does_not_leak_details(monkeypatch):
    from backend.ai import routes
    from backend.main import app

    def explode(_text):
        raise RuntimeError("API key sk-123 rejected")

    monkeypatch.setattr(routes, "analyze_job_description", explode)
    client = TestClient(app, raise_server_exceptions=False)
    response = client.post(
        "/ai/job-description/analyze",
        json={"job_description": "Python developer needed"},
    )
    assert response.status_code == 500
    assert "sk-123" not in response.text


@pytest.mark.parametrize("include", [False, True])
@pytest.mark.parametrize("endpoint,request_type,fields", [
    ("generate", "ConfirmedResumeRequest", {"job_description": JOBS["backend"]}),
    ("generate_from_title", "TitleResumeRequest", {"title": "Backend Developer"}),
    ("generate_default", "DefaultResumeRequest", {}),
])
def test_photo_switch_on_every_endpoint(monkeypatch, endpoint, request_type, fields, include):
    from backend.api import schemas

    seen = {}
    monkeypatch.setattr(main, "run_resume_pipeline",
                        lambda *args, **kwargs: seen.update(kwargs) or {})
    monkeypatch.setattr(main, "use_provider", lambda name: contextlib.nullcontext())
    monkeypatch.setattr(main, "check_requested_level", lambda *args: None)
    monkeypatch.setattr(main, "load_personal_data", dict)
    monkeypatch.setattr(main, "build_job_description_from_title", lambda *args: "job")
    monkeypatch.setattr(main, "build_default_job_description", lambda *args: ("job", "Title"))
    getattr(main, endpoint)(getattr(schemas, request_type)(include_photo=include, **fields))
    assert seen["include_photo"] is include


def test_switched_off_makes_no_photo_files(app, monkeypatch):
    monkeypatch.setattr(photo, "available", lambda: True)
    result = generate(include_photo=False)
    assert result["photo_html"] is None and result["photo_pdf"] is None
    assert not list(Path("generated").rglob("resume_photo*"))
