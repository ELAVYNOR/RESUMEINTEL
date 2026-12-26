"""Certificate URLs from storage through the generated PDF."""
import shutil

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader

from backend import main
from backend.ai import diagnostics, final_review, snapshot as snap
from backend.api import certifications as api
from backend.generator import html_generator, pdf_generator, pdf_verify
from backend.resume import engine
from backend.storage import docstore, photo
from backend.utils.urls import web_url
from tests.test_project_selection import (
    PROJECT_TITLES as FIVE,
    pipeline_data as data,
    pipeline_modes as modes,
    select_projects as select,
)
from tests.test_stage2_matching import JOBS
from tests.test_stage6_api import ROOT, browser_factory

URL = "https://example.com/Badge/AbC?id=1&x=%20a%2Fb#Frag"
OTHER = "https://example.org/verify/XyZ"


def cert(title, issuer="Acme Institute", **more):
    return {"title": title, "issuer": issuer, "issue_date": "2025-03-01", **more}


@pytest.fixture
def certified(data):
    data["certifications"] = [
        cert("Python Practitioner", credential_url=URL),
        cert("Cloud Basics", "Other Org", credential_url=OTHER),
        cert("Network Basics"),
    ]
    return data


@pytest.fixture
def rendering(tmp_path, monkeypatch):
    try:
        with browser_factory() as playwright:
            playwright.chromium.launch().close()
    except Exception as error:
        pytest.skip(f"no browser: {type(error).__name__}")
    shutil.copytree(ROOT / "templates", tmp_path / "templates")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pdf_generator, "sync_playwright", browser_factory)
    monkeypatch.setattr(final_review, "load_personal_data", engine.load_personal_data)
    return tmp_path


def uris(pdf):
    found = []
    for reference in PdfReader(pdf).pages[0].get("/Annots") or []:
        action = reference.get_object().get("/A") or {}
        if action.get("/URI"):
            found.append(str(action["/URI"]))
    return found


@pytest.mark.parametrize("url", [
    "javascript:alert(1)", "data:text/html,x", "ftp://a.b/c", "example.com/x",
    "https://", "https://a b.com", " https://a.com", "https://a.com:bad", 7,
])
def test_unsafe_or_malformed_urls_are_rejected(url, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_MODE", "local")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = FastAPI()
    app.include_router(api.router)
    reply = TestClient(app).post(
        "/certifications/", json=cert("A", credential_url=url)
    )
    assert web_url(url) == "" and reply.status_code == 422
    assert not (tmp_path / "data").exists()


def test_urls_are_stored_exactly_and_are_optional(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_MODE", "local")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = FastAPI()
    app.include_router(api.router)
    client = TestClient(app)
    for record in (cert("A", credential_url=URL), cert("B", credential_url=""), cert("C")):
        assert client.post("/certifications/", json=record).status_code == 200
    assert [item.get("credential_url") for item in client.get("/certifications/").json()] == [
        URL, "", None,
    ]
    client.delete("/certifications/1")
    assert [item["title"] for item in client.get("/certifications/").json()] == ["A", "C"]


def test_drafts_cannot_change_swap_or_invent_links(certified, monkeypatch):
    modes(monkeypatch)
    certified["certifications"] = [
        cert("Same", credential_url=URL),
        cert("Same", issue_date="2024-01-01", credential_url=OTHER),
    ]
    current = snap.build_snapshot()
    first, second = certified["certifications"]
    restore = lambda rows: snap.restore_certifications(rows, current)
    assert restore([second, first]) == [second, first]
    assert restore([{**first, "credential_url": "https://evil.example"}]) == [first]
    assert restore([{**second, "credential_url": URL}]) == [second]
    assert restore([cert("Invented", credential_url=URL)]) == []

    certified["certifications"] = [
        cert("Twin", credential_url=URL),
        cert("Twin", credential_url=OTHER),
    ]
    current = snap.build_snapshot()
    unclear = snap.restore_certifications(
        [cert("Twin", credential_url="https://evil.example")], current
    )
    assert unclear == [cert("Twin")]


def test_cache_revision_and_final_apply_keep_stored_links(certified, monkeypatch):
    modes(monkeypatch)
    first = engine.generate_resume(JOBS["backend"])
    cached = engine.generate_resume(JOBS["backend"])
    assert first["resume"].certifications == cached["resume"].certifications
    links = {item["title"]: item.get("credential_url")
             for item in cached["resume"].certifications}
    assert links == {
        "Python Practitioner": URL,
        "Cloud Basics": OTHER,
        "Network Basics": None,
    }

    changed = {
        **cached["context"]["draft"],
        "certifications": [
            {**item, "credential_url": "https://evil.example"}
            for item in cached["resume"].certifications
        ],
    }
    applied = final_review.apply_draft(cached["resume"], changed, cached["context"])
    assert {item["title"]: item.get("credential_url")
            for item in applied.certifications} == links

    certified["certifications"][0]["credential_url"] = OTHER + "/new"
    updated = engine.generate_resume(JOBS["backend"])
    assert updated["resume"].certifications[0]["credential_url"] == OTHER + "/new"


@pytest.mark.parametrize("template", ["ats_one_page.html", "ats_one_page_photo.html"])
def test_templates_and_pdf_carry_the_links(certified, monkeypatch, rendering, template):
    modes(monkeypatch)
    certified["certifications"].append(
        cert("Legacy Unsafe", credential_url="javascript:alert(1)")
    )
    resume = engine.generate_resume(JOBS["backend"])["resume"]
    resume.certifications = certified["certifications"]
    picture = rendering / "me.png"
    Image.new("RGB", (60, 80), "gray").save(picture)
    monkeypatch.setattr(html_generator, "copy_default_photo", lambda path=None: picture.as_uri())

    html = html_generator.generate_html(
        resume, template_name=template, highlight_keywords=["Python"]
    )
    markup = html.read_text(encoding="utf-8")
    assert "javascript:" not in markup and "Legacy Unsafe" in markup
    assert 'href="https://example.com/Badge/AbC?id=1&amp;x=%20a%2Fb#Frag"' in markup

    measures = []
    [pdf] = pdf_generator.generate_pdfs([(html, "resume.pdf")], [], measures, 0)
    found = uris(pdf)
    assert found.count(URL) == 1 and found.count(OTHER) == 1
    report = pdf_verify.verify(pdf, measures[0]["measure"], False)
    status = {check["name"]: check["status"] for check in report["checks"]}
    assert status["certificate_links"] == "pass" and status["one_page"] == "pass"
    assert "Python Practitioner" in report["text"]
    assert "example.com/Badge" not in report["text"]

    rows = measures[0]["measure"]["certificates"]
    swapped = [{**rows[0], "url": OTHER}, {**rows[1], "url": URL}]
    bad = pdf_verify.verify(pdf, {**measures[0]["measure"], "certificates": swapped}, False)
    assert "certificate_links" in {check["name"] for check in pdf_verify.failed(bad)}


@pytest.mark.parametrize("mode", ["jd", "title", "default"])
def test_every_mode_keeps_links_and_project_selection(certified, monkeypatch, rendering, mode):
    job, title = modes(monkeypatch)[mode]()
    select(certified, *FIVE[3:])
    monkeypatch.setattr(photo, "available", lambda: False)
    with diagnostics.run():
        result = main.run_resume_pipeline(job, [], highlight=True, target_title=title)
    pdf = next((rendering / "generated" / "artifacts").rglob("resume.pdf"))
    assert URL in uris(pdf) and OTHER in uris(pdf)
    text = PdfReader(pdf).pages[0].extract_text().casefold()
    assert "network basics" in text
    assert not any(name.split()[0].casefold() in text for name in FIVE[:3])
    checks = result["verification"]["variants"][0]["checks"]
    assert {check["name"]: check["status"] for check in checks}["certificate_links"] == "pass"
    assert result["verification"]["variants"][0]["differences"] == []
