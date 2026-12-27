# ======================================================================
# from test_project_selection.py
# ======================================================================
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.ai import (
    analyzer,
    default_profile,
    final_review,
    matcher,
    project_ranker,
    project_rewriter,
    resume_optimizer,
    snapshot,
)
from backend.api import projects as api
from backend.resume import engine
from backend.storage import docstore
from tests.fake_model import fake_analyze, task_of
from tests.test_matching import JOBS  # noqa: F401

PROJECT_TITLES = ["Alpha Scan", "Bravo Risk", "Charlie Rag", "Delta Api", "Echo Store"]


def project(title, **extra):
    word = title.split()[0]
    return {
        "title": title,
        "github": f"https://github.com/example/{word.lower()}",
        "technologies": ["Python", "FastAPI"],
        "highlights": [f"Built the {word}marker service in Python with FastAPI."],
        "keywords": ["Python"],
        **extra,
    }


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_MODE", "local")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = FastAPI()
    app.include_router(api.router)
    return TestClient(app)


def saved():
    return json.loads(Path(api.FILE).read_text(encoding="utf-8"))


def test_project_crud_preserves_identity_selection_and_unedited_fields(client):
    assert client.post("/projects/", json=project("Alpha", metrics=["3 checks"])).status_code == 200
    item = client.get("/projects/").json()[0]
    assert item["id"] and item["eligible"] and item["version"]
    assert client.patch(f"/projects/{item['id']}/selection", json={"enabled": False}).status_code == 200

    updated = client.put(
        f"/projects/{item['id']}",
        params={"version": item["version"]},
        json={"title": "Alpha Two", "github": "https://github.com/example/alpha-two"},
    )
    assert updated.status_code == 200
    [record] = saved()
    assert record["id"] == item["id"] and record["enabled"] is False
    assert record["metrics"] == ["3 checks"]
    assert record["title"] == "Alpha Two"
    assert "version" not in record and "eligible" not in record

    fresh = client.get("/projects/").json()[0]
    assert client.put(f"/projects/{item['id']}", params={"version": item["version"]},
                      json={"title": "Stale"}).status_code == 409
    assert client.delete(f"/projects/{item['id']}", params={"version": fresh["version"]}).status_code == 200
    assert saved() == []


@pytest.mark.parametrize("body", [{}, {"enabled": "false"}, {"enabled": 0}, {"enabled": None}])
def test_selection_requires_a_boolean_and_does_not_change_invalid_records(client, body):
    client.post("/projects/", json=project("Alpha"))
    ref = client.get("/projects/").json()[0]["id"]
    before = saved()
    assert client.patch(f"/projects/{ref}/selection", json=body).status_code == 422
    assert saved() == before


def test_legacy_selection_defaults_and_explicit_exclusion(client):
    docstore.write(api.FILE, [
        project("Alpha"),
        project("Bravo", excluded=True, featured=True),
        project("Charlie", enabled=False),
    ])
    before = saved()
    assert [item["eligible"] for item in client.get("/projects/").json()] == [True, False, False]
    assert saved() == before
    bravo = client.get("/projects/").json()[1]
    assert client.patch(f"/projects/{bravo['id']}/selection", json={"enabled": True}).status_code == 200
    assert saved()[1]["enabled"] is True and "excluded" not in saved()[1]


def test_snapshot_and_index_filter_only_selected_evidence(monkeypatch):
    personal = {
        "profile": {}, "skills": {}, "summary": {}, "education": [],
        "experience": [], "certifications": [], "achievements": [],
    }
    records = [project("Selected"), project("Unselected", enabled=False)]
    monkeypatch.setattr(docstore, "read_all_personal", lambda: personal)
    monkeypatch.setattr(docstore, "read", lambda path: records if Path(path).stem == "projects"
                        else {})
    current = snapshot.build_snapshot()

    assert [current.entities[item]["record"]["title"] for item in current.of_type("project")] == [
        "Selected"
    ]
    record = current.entities[current.of_type("project")[0]]["record"]
    assert not {"enabled", "excluded", "id", "version", "eligible"} & record.keys()
    allowed = next(iter(current.evidence_ids()))
    assert resume_optimizer._current([allowed, "project-stale.title"], current) == [allowed]
    assert snapshot.names_excluded_project("I built Unselected.", current)
    assert not snapshot.names_excluded_project("I built a Python service.", current)


@pytest.fixture
def pipeline_data(monkeypatch):
    fixture = Path(__file__).parent / "fixtures" / "stage1_candidate.json"
    store = json.loads(fixture.read_text(encoding="utf-8"))
    store["projects"] = [project(title) for title in PROJECT_TITLES]
    store["preferences"] = {}
    prompts, indexed = [], []

    def read(path):
        return json.loads(json.dumps(store.get(Path(path).stem, {})))

    base = fake_analyze()

    def recording(prompt, *args, **kwargs):
        prompts.append(prompt)
        return base(prompt, *args, **kwargs)

    def retrieve(job, candidate, top_k=4):
        indexed.extend(item.text for item in candidate.contract.evidence)
        return {}

    monkeypatch.setattr(docstore, "read", read)
    monkeypatch.setattr(docstore, "data_stamp", lambda: 1.0)
    monkeypatch.setattr(docstore, "user_tag", lambda: "project-selection-test")
    monkeypatch.setattr(analyzer, "analyze", recording)
    monkeypatch.setattr(resume_optimizer, "retrieve_evidence", retrieve)
    resume_optimizer._cache.clear()
    store["_prompts"], store["_indexed"] = prompts, indexed
    return store


def select_projects(store, *titles):
    for record in store["projects"]:
        record["enabled"] = record["title"] in titles


def _pipeline_personal():
    return {
        key: docstore.read(Path(f"{key}.json"))
        for key in ("profile", "contact", "skills", "summary", "education",
                    "experience", "certifications", "achievements")
    }


def pipeline_modes(monkeypatch):
    monkeypatch.setattr(docstore, "read_all_personal", _pipeline_personal)
    monkeypatch.setattr(engine, "load_personal_data", _pipeline_personal)
    monkeypatch.setattr(default_profile, "load_personal_data", _pipeline_personal)
    return {
        "jd": lambda: (JOBS["backend"], None),
        "title": lambda: (JOBS["backend"], "Backend Developer Intern"),
        "default": default_profile.build_default_job_description,
    }


def _resume_project_names(result):
    return {item["title"].casefold() for item in result["resume"].projects}


def _assert_unselected_not_exposed(store, titles, result_text=""):
    text = " ".join([*store["_prompts"], *store["_indexed"], result_text]).casefold()
    assert store["_prompts"]
    for title in titles:
        assert title.casefold() not in text
        assert f"{title.split()[0]}marker".casefold() not in text


@pytest.mark.parametrize("mode", ["jd", "title", "default"])
@pytest.mark.parametrize("selected", [3, 1, 0, 5])
def test_generated_resume_only_uses_selected_projects(
    pipeline_data, monkeypatch, mode, selected
):
    get_job, title = pipeline_modes(monkeypatch)[mode]()
    select_projects(pipeline_data, *PROJECT_TITLES[:selected])
    result = engine.generate_resume(get_job, target_title=title)
    assert _resume_project_names(result) <= {
        name.casefold() for name in PROJECT_TITLES[:selected]
    }
    assert len(result["resume"].projects) == min(selected, 3)
    _assert_unselected_not_exposed(
        pipeline_data, PROJECT_TITLES[selected:],
        json.dumps([result["resume"].model_dump(), result["project_ranking"]], default=str),
    )


def test_featured_project_does_not_override_selection(pipeline_data, monkeypatch):
    pipeline_modes(monkeypatch)
    select_projects(pipeline_data, *PROJECT_TITLES[1:])
    pipeline_data["projects"][0]["featured"] = True
    result = engine.generate_resume(JOBS["backend"])
    _assert_unselected_not_exposed(
        pipeline_data, PROJECT_TITLES[:1],
        json.dumps(result["resume"].model_dump(), default=str),
    )


def test_selection_revision_invalidates_optimizer_cache(pipeline_data, monkeypatch):
    pipeline_modes(monkeypatch)
    result = resume_optimizer.optimize_resume(JOBS["backend"])
    removed = result["projects"][0]["title"]
    select_projects(pipeline_data, *[title for title in PROJECT_TITLES if title != removed])
    pipeline_data["_prompts"].clear()
    resume_optimizer._cache.clear()
    engine.generate_resume(JOBS["backend"])
    select_projects(pipeline_data, *PROJECT_TITLES)
    engine.generate_resume(JOBS["backend"])
    pipeline_data["_prompts"].clear()
    pipeline_data["_indexed"].clear()
    select_projects(pipeline_data, *PROJECT_TITLES[3:])
    result = engine.generate_resume(JOBS["backend"])
    assert _resume_project_names(result) <= {title.casefold() for title in PROJECT_TITLES[3:]}
    _assert_unselected_not_exposed(pipeline_data, PROJECT_TITLES[:3])


def test_saved_summary_and_stale_draft_cannot_restore_unselected_project(
    pipeline_data, monkeypatch
):
    pipeline_modes(monkeypatch)
    old = resume_optimizer.optimize_resume(JOBS["backend"])
    removed = old["projects"][0]["title"]
    select_projects(pipeline_data, *[title for title in PROJECT_TITLES if title != removed])
    current = snapshot.build_snapshot()
    assert snapshot.names_excluded_project(f"I built {removed}.", current)
    assert not snapshot.names_excluded_project("I build web services.", current)

    stale = {**old, "context": {**old["context"], "snapshot": current}}
    monkeypatch.setattr(engine, "optimize_resume", lambda *args, **kwargs: stale)
    result = engine.generate_resume(JOBS["backend"])
    assert removed.casefold() not in _resume_project_names(result)
    corrected = final_review.apply_draft(result["resume"], old["draft"], result["context"])
    assert removed not in [item["title"] for item in corrected.projects]


def test_final_review_reuses_the_generation_snapshot(pipeline_data, monkeypatch):
    pipeline_modes(monkeypatch)
    select_projects(pipeline_data, *PROJECT_TITLES[:2])
    result = engine.generate_resume(JOBS["backend"])
    select_projects(pipeline_data, *PROJECT_TITLES[2:])
    _, _, used = final_review._materials(result["context"])
    assert {
        used.entities[item]["record"]["title"] for item in used.of_type("project")
    } == set(PROJECT_TITLES[:2])


def test_one_generation_keeps_its_original_selection(pipeline_data, monkeypatch):
    pipeline_modes(monkeypatch)
    select_projects(pipeline_data, *PROJECT_TITLES[:2])
    base = analyzer.analyze

    def toggle_during_generation(prompt, *args, **kwargs):
        select_projects(pipeline_data, *PROJECT_TITLES[2:])
        return base(prompt, *args, **kwargs)

    monkeypatch.setattr(analyzer, "analyze", toggle_during_generation)
    result = engine.generate_resume(JOBS["backend"])
    assert _resume_project_names(result) <= {title.casefold() for title in PROJECT_TITLES[:2]}
    _, _, used = final_review._materials(result["context"])
    assert {
        used.entities[item]["record"]["title"] for item in used.of_type("project")
    } == set(PROJECT_TITLES[:2])
    _assert_unselected_not_exposed(pipeline_data, PROJECT_TITLES[2:])


def test_fallback_summary_cannot_restore_an_unselected_project(pipeline_data, monkeypatch):
    pipeline_modes(monkeypatch)
    select_projects(pipeline_data, *PROJECT_TITLES[3:])
    pipeline_data["summary"] = {"summary": "Creator of Alpha Scan and other tools."}
    base = analyzer.analyze

    def fail_resume_writing(prompt, *args, **kwargs):
        if task_of(prompt) in ("resume_drafting", "resume_planning"):
            pipeline_data["_prompts"].append(prompt)
            raise RuntimeError("model unavailable")
        return base(prompt, *args, **kwargs)

    monkeypatch.setattr(analyzer, "analyze", fail_resume_writing)
    result = engine.generate_resume(JOBS["backend"])
    assert "alpha scan" not in result["resume"].summary["content"].casefold()
    _assert_unselected_not_exposed(pipeline_data, PROJECT_TITLES[:3])


def test_standalone_project_tools_only_use_selected_records(pipeline_data, monkeypatch):
    select_projects(pipeline_data, *PROJECT_TITLES[:2])
    prompts = []

    def answer(task, prompt=None, **kwargs):
        prompts.append(prompt or json.dumps(kwargs.get("data")))
        return {
            "score": 50, "reason": "", "matched_skills": [],
            "matched_keywords": [], "highlights": [], "matching_skills": [],
        }

    monkeypatch.setattr(project_ranker, "generate_json", answer)
    monkeypatch.setattr(project_rewriter, "generate_json", answer)
    monkeypatch.setattr(matcher, "generate_json", answer)
    ranking = project_ranker.rank_projects("Python role")
    assert {item["title"] for item in ranking["ranked_projects"]} == set(PROJECT_TITLES[:2])
    project_rewriter.rewrite_projects(
        "Python role", [{"title": title} for title in PROJECT_TITLES]
    )
    matcher.match_skills({"required": ["Python"]})
    assert not any(title.split()[0] in " ".join(prompts) for title in PROJECT_TITLES[2:])
    assert [item["title"] for item in matcher.load_resume_projects()] == PROJECT_TITLES[:2]
    select_projects(pipeline_data)
    assert project_ranker.rank_projects("Python role")["ranked_projects"] == []


def test_project_selection_rules_are_in_active_skills():
    from backend.ai.skill_registry import registry

    registry.validate()
    for task, phrase in (
        ("resume_planning", "Use project evidence only from the supplied"),
        ("resume_drafting", "with none supplied, mention no project"),
    ):
        assert phrase in " ".join(document.body for document in registry.documents_for(task))
    assert "Examples from the supplied projects" not in matcher.SKILL_MATCH_PROMPT


def test_rag_sync_removes_unselected_project_evidence(pipeline_data, monkeypatch):
    rows = {}

    class Collection:
        def count(self):
            return len(rows)

        def get(self, include):
            return {"ids": list(rows), "metadatas": list(rows.values())}

        def delete(self, ids):
            for key in ids:
                rows.pop(key)

        def add(self, ids, documents, metadatas):
            rows.update(zip(ids, metadatas))

    monkeypatch.setattr(
        resume_optimizer._chroma_client, "get_or_create_collection",
        lambda **kwargs: Collection(),
    )
    resume_optimizer._get_rag_collection(snapshot.build_snapshot())
    select_projects(pipeline_data, PROJECT_TITLES[0])
    current = snapshot.build_snapshot()
    resume_optimizer._get_rag_collection(current)
    assert set(rows) == current.evidence_ids()


# ======================================================================
# from test_certification_links.py
# ======================================================================
"""Certificate URLs from storage through the generated PDF."""
import json
import shutil
import time
from contextlib import nullcontext

from bs4 import BeautifulSoup

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader

from backend import main
from backend.ai import diagnostics, final_review, snapshot as snap
from backend.api import certifications as api_certification_links
from backend.generator import html_generator, pdf_generator, pdf_verify
from backend.resume import engine
from backend.storage import docstore, photo
from backend.utils.urls import web_url

from tests.test_matching import JOBS  # noqa: F401
from tests.test_api import ROOT, browser_factory  # noqa: F401

URL = "https://example.com/Badge/AbC?id=1&x=%20a%2Fb#Frag"
OTHER = "https://example.org/verify/XyZ"


def cert(title, issuer="Acme Institute", **more):
    return {"title": title, "issuer": issuer, "issue_date": "2025-03-01", **more}


@pytest.fixture
def certified(pipeline_data):
    pipeline_data["certifications"] = [
        cert("Python Practitioner", credential_url=URL),
        cert("Cloud Basics", "Other Org", credential_url=OTHER),
        cert("Network Basics"),
    ]
    return pipeline_data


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
    app.include_router(api_certification_links.router)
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
    app.include_router(api_certification_links.router)
    client = TestClient(app)
    for record in (cert("A", credential_url=URL), cert("B", credential_url=""), cert("C")):
        assert client.post("/certifications/", json=record).status_code == 200
    assert [item.get("credential_url") for item in client.get("/certifications/").json()] == [
        URL, "", None,
    ]
    client.delete("/certifications/1")
    assert [item["title"] for item in client.get("/certifications/").json()] == ["A", "C"]


def test_drafts_cannot_change_swap_or_invent_links(certified, monkeypatch):
    pipeline_modes(monkeypatch)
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
    pipeline_modes(monkeypatch)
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
    pipeline_modes(monkeypatch)
    certified["certifications"].append(
        cert("Legacy Unsafe", credential_url="javascript:alert(1)")
    )
    resume = engine.generate_resume(JOBS["backend"])["resume"]
    google = json.loads((ROOT / "data/personal/certifications.json").read_text(encoding="utf-8"))[0]
    fallback = "https://example.org/verify/no-issuer"
    resume.certifications = certified["certifications"] + [
        google, cert("No Issuer", "  ", credential_url=fallback),
    ]
    picture = rendering / "me.png"
    Image.new("RGB", (60, 80), "gray").save(picture)
    monkeypatch.setattr(html_generator, "copy_default_photo", lambda path=None: picture.as_uri())

    html = html_generator.generate_html(
        resume, template_name=template, highlight_keywords=["Python"]
    )
    markup = html.read_text(encoding="utf-8")
    assert "javascript:" not in markup and "Legacy Unsafe" in markup
    assert 'href="https://example.com/Badge/AbC?id=1&amp;x=%20a%2Fb#Frag"' in markup

    soup = BeautifulSoup(markup, "html.parser")
    links = soup.select('[data-section="certifications"] a')
    credly = google["credential_url"]
    assert [(a.get_text(strip=True), a["href"]) for a in links] == [
        ("Acme Institute", URL),
        ("Other Org", OTHER),
        ("Google", credly),
        ("No Issuer", fallback),
    ]
    assert not links[2].find_parent("strong")

    measures = []
    [pdf] = pdf_generator.generate_pdfs([(html, "resume.pdf")], [], measures, 0)
    found = uris(pdf)
    assert found.count(URL) == 1 and found.count(OTHER) == 1
    assert found.count(credly) == found.count(fallback) == 1
    linked = pdf_verify._linked_text(pdf)
    assert "Google" in linked[credly] and "Certificate" not in linked[credly]
    assert "No Issuer" in linked[fallback]
    report = pdf_verify.verify(pdf, measures[0]["measure"], False)
    status = {check["name"]: check["status"] for check in report["checks"]}
    assert status["certificate_links"] == "pass" and status["one_page"] == "pass"
    assert pdf_verify.normalize(google["title"]) in pdf_verify.normalize(report["text"])
    assert "Python Practitioner" in report["text"]
    assert "example.com/Badge" not in report["text"]

    rows = measures[0]["measure"]["certificates"]
    swapped = [{**rows[0], "url": OTHER}, {**rows[1], "url": URL}]
    bad = pdf_verify.verify(pdf, {**measures[0]["measure"], "certificates": swapped}, False)
    assert "certificate_links" in {check["name"] for check in pdf_verify.failed(bad)}


@pytest.mark.parametrize("mode", ["jd", "title", "default"])
def test_every_mode_keeps_links_and_project_selection(certified, monkeypatch, rendering, mode):
    job, title = pipeline_modes(monkeypatch)[mode]()
    select_projects(certified, *PROJECT_TITLES[3:])
    monkeypatch.setattr(photo, "available", lambda: False)
    with diagnostics.run():
        result = main.run_resume_pipeline(job, [], highlight=True, target_title=title)
    pdf = next((rendering / "generated" / "artifacts").rglob("resume.pdf"))
    assert URL in uris(pdf) and OTHER in uris(pdf)
    text = PdfReader(pdf).pages[0].extract_text().casefold()
    assert "network basics" in text
    assert not any(name.split()[0].casefold() in text for name in PROJECT_TITLES[:3])
    checks = result["verification"]["variants"][0]["checks"]
    assert {check["name"]: check["status"] for check in checks}["certificate_links"] == "pass"
    assert result["verification"]["variants"][0]["differences"] == []


@pytest.mark.parametrize("value", [True, False, None])
def test_default_highlight_request(monkeypatch, value):
    fields = {} if value is None else {"highlight": value}
    request = main.DefaultResumeRequest(
        provider="meta",
        profile_type="experienced",
        include_photo=False,
        **fields,
    )
    expected = value is not False
    assert request.highlight is expected and request.provider == "meta"
    monkeypatch.setattr(main, "use_provider", lambda provider: nullcontext())
    monkeypatch.setattr(
        main,
        "build_default_job_description",
        lambda profile: ("JD", "Developer"),
    )
    monkeypatch.setattr(main, "run_resume_pipeline", lambda job, **options: options)
    options = main.generate_default(request)
    assert options["highlight"] is expected
    assert options["profile_type"] == "experienced"
    assert options["include_photo"] is False


@pytest.mark.parametrize("profile", ["fresher", "experienced"])
@pytest.mark.parametrize("mode", ["default", "title", "jd"])
@pytest.mark.parametrize("enabled", [True, False])
def test_run_rendering(pipeline_data, rendering, monkeypatch, profile, mode, enabled):
    from tests.fake_model import ANSWERS

    analyze = ANSWERS["job_intelligence"]

    def analyze_default(inputs):
        text = inputs["job_description"].replace("Requirements:", "Required:")
        return analyze({**inputs, "job_description": text})

    monkeypatch.setitem(ANSWERS, "job_intelligence", analyze_default)
    pipeline_modes(monkeypatch)
    for key in ("education", "certifications"):
        pipeline_data[key] = json.loads((ROOT / f"data/personal/{key}.json").read_text(encoding="utf-8"))
    select_projects(pipeline_data, PROJECT_TITLES[0])
    project = pipeline_data["projects"][0]
    project["live_demo"] = "https://example.org/demo"
    picture = rendering / "me.png"
    Image.new("RGB", (60, 80), "gray").save(picture)
    monkeypatch.setattr(photo, "available", lambda: True)
    monkeypatch.setattr(html_generator, "ASSETS_DIR", rendering)
    monkeypatch.setattr(main, "use_provider", lambda provider: nullcontext())
    monkeypatch.setattr(main, "load_personal_data", engine.load_personal_data)
    monkeypatch.setattr(
        main,
        "build_job_description_from_title",
        lambda *args: JOBS["backend"],
    )

    payload = {
        "highlight": enabled,
        "profile_type": profile,
        "include_photo": True,
    }
    if mode == "jd":
        payload["job_description"] = JOBS["backend"]
    if mode == "title":
        payload["title"] = "Backend Developer"

    app = FastAPI()
    app.include_router(main.build_runs_router({
        "default": main.generate_default,
        "jd": main.generate,
        "title": main.generate_from_title,
    }))
    client = TestClient(app)
    response = client.post("/generate/runs", json={"mode": mode, "payload": payload})
    assert response.status_code == 202
    view = response.json()
    deadline = time.monotonic() + 90
    while not view["terminal"] and time.monotonic() < deadline:
        time.sleep(0.1)
        view = client.get("/generate/runs/" + view["run_id"]).json()
    assert view["result"], view.get("error")

    result = view["result"]
    assert bool(result["highlighted_keywords"]) is enabled
    credly = pipeline_data["certifications"][0]["credential_url"]
    for prefix in ("", "photo_"):
        html = rendering / result[prefix + "html"]
        pdf = rendering / result[prefix + "pdf"]
        soup = BeautifulSoup(html.read_text(encoding="utf-8"), "html.parser")
        assert bool(soup.select("strong.kw")) is enabled
        assert soup.select_one(".education strong")
        assert soup.select_one(".education .dates")
        cgpa = soup.select_one(".education .cgpa")
        assert cgpa and "dates" not in cgpa["class"]
        assert "Oriental College of Technology, CGPA: 7.42" in cgpa.parent.get_text()
        github = soup.select_one(".project-link svg.project-icon").parent
        assert github.get_text(strip=True) == "GitHub"
        assert github["href"] == project["github"]
        assert soup.select_one('[data-section="certifications"] a').get_text(strip=True) == "Google"
        urls = uris(pdf)
        assert len(PdfReader(pdf).pages) == 1
        assert urls.count(credly) == 1
        assert project["github"] in urls
        assert project["live_demo"] in urls
        assert "Google" in pdf_verify._linked_text(pdf)[credly]
