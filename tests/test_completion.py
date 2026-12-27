# ======================================================================
# from test_step1_completion.py
# ======================================================================
"""Step 1 completion: merging, scheduling, gates, usage, artifacts and cancellation."""
import json
import threading
import time
from types import SimpleNamespace

import httpx
import pytest
from pypdf import PdfReader

from backend import main
from backend.ai import (analyzer, diagnostics, meta_client, openrouter_client, progress,
                        resume_optimizer, resume_writer, reviewers, runs)
from backend.ai.prompt_composer import compose
from backend.generator import artifacts
from backend.qito import capabilities, errors, scheduler
from backend.qito.resume_context import optimize_prompt
from backend.qito.semantic_context import shortlist
from tests.fake_model import data_of, fake_analyze, task_of
from tests.test_matching import candidate  # noqa: F401
from tests.test_writing import app_data  # noqa: F401
from tests.test_api import app, browser_factory, generate  # noqa: F401


@pytest.fixture()
def clean():
    scheduler.reset()
    capabilities.reset()
    resume_optimizer._cache.clear()
    yield
    progress.bind(None)
    scheduler.reset()
    capabilities.reset()


def bound():
    run = runs.Run("o", "r")
    progress.bind(run)
    return run


def settle():
    for _ in range(200):
        if not scheduler._live and not scheduler._background_live:
            return True
        time.sleep(0.01)
    return False


# ------------------------------------------------------------ B01 / T03 merging

def wanted(headline=False, summary=False, bullets=(), achievements=()):
    return {"headline": headline, "summary": summary, "bullets": {i: 2 for i in bullets},
            "achievements": list(achievements)}


def line(text):
    return {"text": text, "evidence_ids": ["e"]}


@pytest.mark.usefixtures("clean")
def test_each_worker_contributes_only_what_it_was_asked_for():
    merged = resume_writer.merge_answers([
        (wanted(headline=True, summary=True),
         {"headline": line("Right"), "summary": line("Good"),
          "projects": [{"id": "p1", "bullets": [line("stolen")]}]}),
        (wanted(bullets=["p1"]),
         {"headline": line("Wrong"), "summary": line(""), "extra": 1,
          "achievements": [{"id": "a", "description": "x", "evidence_ids": []}],
          "projects": [{"id": "p1", "bullets": [line("Built it."), line("built  it")]},
                       {"id": "p1", "bullets": [line("Tested it"), line(" ")]},
                       {"id": "other", "bullets": [line("no")]}]}),
    ])
    assert merged["headline"]["text"] == "Right" and merged["summary"]["text"] == "Good"
    assert [r["id"] for r in merged["projects"]] == ["p1"]
    assert [b["text"] for b in merged["projects"][0]["bullets"]] == ["Built it.", "Tested it"]
    assert set(merged) == {"headline", "summary", "projects"}


@pytest.mark.usefixtures("clean")
def test_empty_answers_add_nothing():
    asked = wanted(headline=True, summary=True, bullets=["p"], achievements=["a"])
    assert resume_writer.merge_answers([(asked, {}), (asked, {
        "headline": {"text": "  "}, "projects": [], "achievements": []})]) == {}


@pytest.mark.usefixtures("clean")
def test_one_failed_part_keeps_the_others(monkeypatch):
    snapshot = SimpleNamespace()
    groups = [wanted(headline=True), wanted(bullets=["p"])]
    monkeypatch.setattr(resume_writer, "pending", lambda *a: groups[0])
    monkeypatch.setattr(resume_writer, "candidate_level", lambda *a: "fresher")
    monkeypatch.setattr(resume_writer, "generation_groups", lambda *a: groups)

    def call(job, snap, plan, state, group, level, whole):
        if group["bullets"]:
            raise RuntimeError("down")
        return {"headline": line("Kept")}

    monkeypatch.setattr(resume_writer, "_draft_call", call)
    assert resume_writer.write(None, snapshot, {}, {}) == {"headline": line("Kept")}


# ------------------------------------------------------------------------ B03

def person(jobs=(), profile=None, education=(), projects=("Built a Python REST API",)):
    entities, texts = {}, {}
    for n, record in enumerate(jobs):
        entities[f"j{n}"] = {"type": "experience", "record": record}
        texts[f"j{n}"] = record.get("responsibilities", "")
    for n, text in enumerate(projects):
        entities[f"p{n}"], texts[f"p{n}"] = {"type": "project", "record": {}}, text
    for n, record in enumerate(education):
        entities[f"e{n}"], texts[f"e{n}"] = {"type": "education", "record": record}, ""
    if profile:
        entities["profile"] = {"type": "profile", "record": profile}
    return SimpleNamespace(
        entities=entities, text_of=texts.get,
        of_type=lambda kind: [k for k, v in entities.items() if v["type"] == kind],
        evidence=lambda i: [SimpleNamespace(text=texts.get(i, ""), technologies=[])],
        evidence_ids=lambda i: {f"{i}.0"})


def target(role="Backend Developer", level="senior", terms=("Python",)):
    return SimpleNamespace(role=role, level=level, requirements=[
        SimpleNamespace(term=t, aliases=[]) for t in terms])


def work(position, start, end, text="Wrote Python services", **more):
    return {"position": position, "start_date": start, "end_date": end,
            "responsibilities": text, **more}


@pytest.mark.usefixtures("clean")
@pytest.mark.parametrize("snapshot,level", [
    (person(), "fresher"),
    (person(profile={"professional_title": "Student"}, education=[{"end_date": "2099"}]),
     "fresher"),
    (person([work("Security Intern", "2025-01", "")]), "intern"),
    (person([work("Analyst", "2025-01", "2025-06", employment_type="Internship")]), "intern"),
    (person([work("Developer", "2023-01", "2024-06")]), "junior"),
    (person([work("Developer", "2018-01", "2022-12")]), "experienced"),
    (person([work("Senior Developer", "2018-01", "2023-12")]), "senior"),
    (person([work("Developer", "2014-01", "2021-12", "Led a Python team")]), "senior"),
    (person([work("Developer", "", "")]), "experienced"),
    (person([work("Chef", "2015-01", "2022-12", "Ran a kitchen")]), "career_transition"),
    (person(profile={"years_of_experience": "4 years"}), "experienced"),
])
def test_level_comes_from_the_candidate(snapshot, level):
    assert resume_writer.candidate_level(target(), snapshot) == level


@pytest.mark.usefixtures("clean")
def test_other_wording_is_not_a_career_change():
    job = work("Server Programmer", "2019-01", "2023-12", "Wrote services in Django")
    snapshot = person([job])
    assert resume_writer.candidate_level(target(), snapshot) == "career_transition"
    assert resume_writer.candidate_level(target(), snapshot, {"j0.0"}) == "experienced"
    assert resume_writer.candidate_level(target(terms=()), snapshot) == "experienced"
    same_field = person([work("Backend Programmer", "2019-01", "2023-12", "Django")])
    assert resume_writer.candidate_level(target(), same_field) == "experienced"


# ------------------------------------------------------------------ T04 / B02

@pytest.mark.usefixtures("clean")
def test_nested_and_simultaneous_work_stays_inside_the_bound(monkeypatch):
    monkeypatch.setattr(scheduler, "MAX_WORKERS", 4)
    names, results = set(), []

    def leaf():
        names.add(threading.current_thread().name)
        time.sleep(0.002)
        return 1

    def tree(depth):
        if not depth:
            return leaf()
        return sum(o.value for o in scheduler.run_all(
            {str(n): lambda: tree(depth - 1) for n in range(3)}).values())

    seen, stop = [0], threading.Event()

    def watch():
        while not stop.is_set():
            seen[0] = max(seen[0], scheduler._live)
            time.sleep(0.001)

    threading.Thread(target=watch, daemon=True).start()
    threads = [threading.Thread(target=lambda: results.append(tree(3))) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    stop.set()
    assert results == [27] * 6 and seen[0] <= 4 and settle()


@pytest.mark.usefixtures("clean")
def test_independent_jobs_run_together():
    gate = threading.Barrier(5, timeout=5)
    outcomes = scheduler.run_all({str(n): gate.wait for n in range(5)})
    assert all(o.ok for o in outcomes.values())


@pytest.mark.usefixtures("clean")
def test_one_helper_is_started_per_job(monkeypatch):
    started = []
    real = threading.Thread.start

    def start(thread):
        if thread.name == "qito-worker":
            started.append(thread)
        real(thread)

    monkeypatch.setattr(threading.Thread, "start", start)
    scheduler.run_all({"a": lambda: time.sleep(0.05), "b": lambda: time.sleep(0.05)})
    assert len(started) <= 2 and settle()


@pytest.mark.usefixtures("clean")
def test_blocking_calls_are_bounded_and_queued_ones_can_be_canceled(monkeypatch):
    monkeypatch.setattr(scheduler, "MAX_WORKERS", 1)
    run, release, sent = bound(), threading.Event(), []
    first = scheduler.submit(lambda: release.wait(5))
    threading.Timer(0.1, run.request_cancel).start()
    with pytest.raises(progress.Canceled):
        scheduler.abandonable(lambda: sent.append(1))
    assert scheduler._background_live == 1
    release.set()
    first.result(5)
    assert settle() and not sent


@pytest.mark.usefixtures("clean")
def test_nested_blocking_calls_do_not_deadlock(monkeypatch):
    monkeypatch.setattr(scheduler, "MAX_WORKERS", 1)
    bound()
    assert scheduler.abandonable(lambda: scheduler.abandonable(lambda: 7)) == 7


@pytest.mark.usefixtures("clean")
def test_context_reaches_workers():
    with diagnostics.run(), diagnostics.task("hr_review"):
        outcomes = scheduler.run_all({"a": diagnostics.current_task,
                                      "b": diagnostics.current_task})
    assert {o.value for o in outcomes.values()} == {"hr_review"}


# ------------------------------------------------------------------------ B07

@pytest.mark.usefixtures("clean")
def test_cooling_and_waiting_gates_are_not_evicted(monkeypatch):
    monkeypatch.setattr(scheduler, "_REGISTRY_SIZE", 2)
    cooling = scheduler.gate("p", "b", "cooling")
    cooling.throttled(60)
    waiting = scheduler.gate("p", "b", "waiting")
    waiting.waiting = 1
    for n in range(10):
        scheduler.gate("p", "b", f"idle-{n}")
    assert scheduler.gate("p", "b", "cooling") is cooling
    assert scheduler.gate("p", "b", "waiting") is waiting
    assert len(scheduler._gates) <= 4


@pytest.mark.usefixtures("clean")
def test_a_held_gate_is_never_split_and_recovers(monkeypatch):
    monkeypatch.setattr(scheduler, "_REGISTRY_SIZE", 1)
    held = scheduler.gate("p", "b", "a")
    scheduler.gate("p", "b", "other")
    held.throttled(0)
    assert scheduler.gate("p", "b", "a") is held and held.limit == 1
    with held.slot():
        pass
    held.succeeded()
    assert held.limit is None and held.waiting == 0


@pytest.mark.usefixtures("clean")
def test_no_dispatch_ceiling_before_a_provider_throttles():
    gate = scheduler.gate("p", "b", "m")
    gate.active = 1000
    with gate.slot():
        assert gate.active == 1001


# ------------------------------------------------------------------------ B05

def client(monkeypatch, name, handler):
    module = {"meta": meta_client, "openrouter": openrouter_client}[name]
    monkeypatch.setattr(module, "is_production", lambda: False)
    monkeypatch.setenv(f"{name.upper()}_API_KEY", "k")
    monkeypatch.setenv(f"{name.upper()}_MODEL", "vendor/next:x")
    monkeypatch.setattr(module, "_transport", httpx.MockTransport(handler))
    return getattr(module, f"{name}_generate")


@pytest.mark.usefixtures("clean")
@pytest.mark.parametrize("name", ["meta", "openrouter"])
@pytest.mark.parametrize("usage", [
    None, "n/a", [1], 5, {}, {"prompt_tokens": "9", "completion_tokens": -1},
    {"completion_tokens_details": "x"}, {"completion_tokens_details": [1]},
])
def test_bad_usage_never_loses_a_good_answer(monkeypatch, name, usage):
    body = {"choices": [{"message": {"content": "done"}}], "usage": usage}
    send = client(monkeypatch, name, lambda request: httpx.Response(200, json=body))
    with diagnostics.run():
        assert send("p") == "done"
        row = diagnostics.snapshot()["usage"][0]
    assert (row["input"], row["output"], row["total"], row["reasoning"]) == (None,) * 4


@pytest.mark.usefixtures("clean")
@pytest.mark.parametrize("name", ["meta", "openrouter"])
def test_a_refused_request_still_reports_its_usage_once(monkeypatch, name):
    body = {"error": {"message": "bad order"},
            "usage": {"prompt_tokens": 4, "completion_tokens": 2,
                      "completion_tokens_details": {"reasoning_tokens": 1}}}
    send = client(monkeypatch, name, lambda request: httpx.Response(400, json=body))
    with diagnostics.run():
        with pytest.raises(errors.ProviderError):
            send("p")
        rows = diagnostics.snapshot()["usage"]
    assert [(r["total"], r["reasoning"]) for r in rows] == [(6, 1)]


@pytest.mark.usefixtures("clean")
@pytest.mark.parametrize("name", ["meta", "openrouter"])
@pytest.mark.parametrize("body", [[1], "text", {"choices": "x"}, {"choices": [None]}])
def test_unexpected_shapes_are_contract_failures(monkeypatch, name, body):
    send = client(monkeypatch, name, lambda request: httpx.Response(200, json=body))
    with pytest.raises(errors.ProviderError) as caught:
        send("p")
    assert caught.value.kind == "invalid_response"


# ------------------------------------------------------------------------ B06

@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(artifacts, "out_dir", lambda _: tmp_path / "artifacts")
    monkeypatch.setattr(artifacts, "generated_root", lambda: tmp_path)
    (tmp_path / "artifacts").mkdir()
    source = tmp_path / "resume.pdf"
    source.write_text("x")
    return tmp_path / "artifacts", [{"name": "resume", "html": source, "pdf": source}]


@pytest.mark.usefixtures("clean")
def test_pruning_never_raises_or_removes_the_commit(folder, monkeypatch):
    root, variants = folder
    ids = [artifacts.publish(variants)[0] for _ in range(artifacts.KEEP + 3)]
    real = artifacts.shutil.rmtree

    def rmtree(path, ignore_errors=False):
        if not ignore_errors:
            raise PermissionError("locked")

    monkeypatch.setattr(artifacts.shutil, "rmtree", rmtree)
    with diagnostics.run():
        artifacts.prune(keep=ids[0])
        notes = diagnostics.snapshot()["notes"]
    assert notes[-1]["kind"] == "artifact_cleanup" and notes[-1]["failed"] == 3
    monkeypatch.setattr(artifacts.shutil, "rmtree", real)
    artifacts.prune(keep=ids[0])
    left = {p.name for p in root.iterdir()}
    assert ids[0] in left and len(left) == artifacts.KEEP


@pytest.mark.usefixtures("clean")
def test_pruning_survives_an_unreadable_folder(folder, monkeypatch):
    monkeypatch.setattr(artifacts, "out_dir", lambda _: folder[0] / "missing")
    artifacts.prune(keep="x")


@pytest.mark.usefixtures("clean")
def test_concurrent_pruning_keeps_every_commit_intact(folder):
    root, variants = folder
    failures = []

    def work():
        try:
            for _ in range(6):
                with artifacts.user_lock():
                    made, files = artifacts.publish(variants)
                    artifacts.prune(keep=made)
                    assert files["resume"]["pdf"].is_file()
        except BaseException as error:
            failures.append(error)

    threads = [threading.Thread(target=work) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert not failures and len(list(root.iterdir())) == artifacts.KEEP


@pytest.mark.usefixtures("clean")
def test_pipeline_succeeds_when_cleanup_fails(app, monkeypatch):  # noqa: F811
    def broken(*args, **kwargs):
        raise PermissionError("denied")

    monkeypatch.setattr(artifacts, "KEEP", 0)
    monkeypatch.setattr(artifacts.shutil, "rmtree", broken)
    monkeypatch.setattr(artifacts, "_remove", lambda path: ["PermissionError"])
    result = generate()
    assert PdfReader(result["pdf"]).pages


# ------------------------------------------------------------------ T01 / T02

@pytest.mark.usefixtures("clean")
@pytest.mark.parametrize("task", ["draft_audit", "draft_revision", "draft_decision"])
def test_repeated_skill_descriptions_are_sent_once(task):
    prompt = compose(task, data={"note": "## Inputs\nx\n\n## Inputs\nx"})
    result = optimize_prompt(prompt)
    head, sent = (p.split("\n## OUTPUT SCHEMA\n")[0].split("\n## SHARED")[1]
                  for p in (prompt, result.prompt))
    assert len(sent) < len(head) and set(sent.splitlines()) == set(head.splitlines())
    assert sent.count("## Procedure") == head.count("## Procedure")
    assert data_of(result.prompt) == data_of(prompt)


@pytest.mark.usefixtures("clean")
@pytest.mark.parametrize("task", ["ats_review", "hr_review"])
def test_distinct_instructions_are_untouched(task):
    prompt = compose(task, data={})
    before, after = (p.split("\n## OUTPUT SCHEMA\n")[0].split("\n## SHARED")[1]
                     for p in (prompt, optimize_prompt(prompt).prompt))
    assert before == after


@pytest.mark.usefixtures("clean")
def test_caller_text_is_never_rewritten():
    hostile = '<data>\n{\n  "a":    1,\n  "b":    [1, 2, 3, 4, 5, 6]\n}\n</data>\n## REQUEST\nx\nx'
    prompt = f"## TRUSTED INSTRUCTIONS\nTask: skill_match (version 1)\n\n## TASK\n{hostile}"
    assert optimize_prompt(prompt).prompt == prompt


def rows():
    items = [("a.0", "project", "Python service"), ("b.0", "project", "Runs on my laptop"),
             ("c.0", "project", "Cooking blog")]
    return {"requirements": [{"id": "r", "type": "skill", "term": "Python"}],
            "evidence": [{"id": i, "type": t, "text": x} for i, t, x in items],
            "retrieval_hints": {"r": ["a.0"]}}


RELATED = {i: (i[0], []) for i in ("a.0", "b.0", "c.0")}


@pytest.mark.usefixtures("clean")
def test_close_meaning_evidence_is_kept_without_shared_words():
    asked = []
    reduced = shortlist(rows(), RELATED, lambda texts: asked.extend(texts) or {"b.0", "zz"})
    assert [r["id"] for r in reduced["evidence"]] == ["a.0", "b.0"]
    assert asked == ["Python", "Python service"]


@pytest.mark.usefixtures("clean")
def test_no_index_keeps_the_full_context():
    assert shortlist(rows(), RELATED, resume_optimizer._no_index) is None
    assert shortlist(rows(), RELATED, lambda texts: {"a.0", "b.0", "c.0"}) is None


@pytest.mark.usefixtures("clean")
def test_neighbours_use_the_existing_index(monkeypatch):
    collection = SimpleNamespace(count=lambda: 2,
                                 query=lambda query_texts, n_results: {"ids": [["x"], ["y"]]})
    monkeypatch.setattr(resume_optimizer, "_get_rag_collection", lambda _: collection)
    assert resume_optimizer.related_evidence(None, ["q", "r"]) == {"x", "y"}
    assert resume_optimizer.related_evidence(None, []) == set()


# ------------------------------------------------------------------------ V06

def artifacts_made():
    from backend.storage.paths import out_dir
    root = out_dir("artifacts")
    return [p for p in root.iterdir()] if root.is_dir() else []


@pytest.mark.usefixtures("clean")
@pytest.mark.parametrize("stage", ["job_intelligence", "evidence_matching", "resume_drafting",
                                   "ats_review", "final_review"])
def test_cancel_at_a_model_stage_publishes_nothing(app, monkeypatch, stage):  # noqa: F811
    run, inner, seen = bound(), fake_analyze(), []

    def model(prompt, **kwargs):
        seen.append(task_of(prompt))
        if task_of(prompt) == stage:
            run.request_cancel()
        return inner(prompt, **kwargs)

    monkeypatch.setattr(analyzer, "analyze", model)
    with pytest.raises(progress.Canceled):
        generate()
    assert stage in seen and not artifacts_made()


@pytest.mark.usefixtures("clean")
@pytest.mark.parametrize("name", ["generate_pdfs", "publish"])
def test_cancel_during_rendering_or_publication(app, monkeypatch, name):  # noqa: F811
    run, real = bound(), getattr(main, name)

    def wrapped(*args, **kwargs):
        value = real(*args, **kwargs)
        run.request_cancel()
        return value

    monkeypatch.setattr(main, name, wrapped)
    with pytest.raises(progress.Canceled):
        generate()
    assert not artifacts_made()


@pytest.mark.usefixtures("clean")
def test_cancel_after_the_commit_keeps_the_result(app, monkeypatch):  # noqa: F811
    run, real = bound(), main.history.record

    def record(*args, **kwargs):
        run.request_cancel()
        real(*args, **kwargs)

    monkeypatch.setattr(main.history, "record", record)
    result = generate()
    run.finish("optimized", result=result)
    assert run.status == "optimized" and PdfReader(result["pdf"]).pages


# ------------------------------------------------------------------------ V07

@pytest.mark.usefixtures("clean")
@pytest.mark.parametrize("task", ["ats_review", "hr_review", "technical_review"])
def test_one_failed_reviewer_keeps_the_others(app, monkeypatch, task):  # noqa: F811
    inner, kept = fake_analyze(), []
    real = reviewers.review_draft

    def model(prompt, **kwargs):
        if task_of(prompt) == task:
            raise RuntimeError("reviewer down")
        return inner(prompt, **kwargs)

    def review(*args):
        kept.append(real(*args))
        return kept[-1]

    monkeypatch.setattr(analyzer, "analyze", model)
    monkeypatch.setattr(reviewers, "review_draft", review)
    result = generate()
    failed = next(n for n, t in reviewers.SCORERS.items() if t == task)
    assert kept[0][failed].status == "failed" and kept[0][failed].score is None
    assert all(kept[0][n].score is not None for n in reviewers.SCORERS if n != failed)
    assert result["ai_status"] != "optimized"


# ------------------------------------------------------------------------ V04

@pytest.mark.usefixtures("clean")
@pytest.mark.parametrize("name", ["meta", "openrouter", "gemini"])
def test_one_provider_and_model_through_a_whole_run(app, monkeypatch, name):  # noqa: F811
    inner, sent, hiccup = fake_analyze(), [], {"429": True, "json": True}
    from backend.ai import budget
    monkeypatch.setattr(budget, "retry_sleep", lambda _: None)

    def answer(prompt):
        if hiccup.pop("json", False):
            return "not json"
        return inner(prompt, json_mode=True)

    if name == "gemini":
        def content(model, contents, config):
            sent.append((name, model))
            if hiccup.pop("429", False):
                error = RuntimeError("429 retryDelay: '0s'")
                error.code = 429
                raise error
            prompt = contents if isinstance(contents, str) else contents[-1]
            return SimpleNamespace(text=answer(prompt), usage_metadata=None, candidates=[])

        monkeypatch.setattr(analyzer, "_get_client", lambda: SimpleNamespace(
            models=SimpleNamespace(generate_content=content)))
    else:
        def handler(request):
            body = json.loads(request.content)
            sent.append((request.url.host, body["model"]))
            if hiccup.pop("429", False):
                return httpx.Response(429, headers={"Retry-After": "0"})
            content = body["messages"][0]["content"]
            prompt = content if isinstance(content, str) else content[0]["text"]
            return httpx.Response(200, json={"choices": [
                {"message": {"content": answer(prompt)}, "finish_reason": "stop"}]})

        client(monkeypatch, name, handler)
        if name == "openrouter":
            monkeypatch.setattr(capabilities, "prefetch_openrouter", lambda base: None)
    prefix = {"gemini": "GOOGLE"}.get(name, name.upper())
    monkeypatch.setenv(f"{prefix}_API_KEY", "k")
    monkeypatch.setenv(f"{prefix}_MODEL", "vendor/next:x")
    monkeypatch.setattr(analyzer, "analyze", REAL_ANALYZE)
    token = analyzer.set_request_provider(name)
    try:
        result = generate()
    finally:
        analyzer._request_provider.reset(token)
    assert len(sent) > 5 and len(set(sent)) == 1 and sent[0][1] == "vendor/next:x"
    assert result["provider"] == name and not hiccup


REAL_ANALYZE = analyzer.analyze
