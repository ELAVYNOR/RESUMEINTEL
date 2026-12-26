# backend/ai/resume_optimizer.py
"""The LangGraph pipeline: analyse, match, plan, write, check, assemble."""
import copy
import hashlib
import json
import logging
import threading
import time
import uuid
from functools import partial
from typing import Any, TypedDict

import chromadb
from langgraph.graph import END, START, StateGraph

from backend.ai import diagnostics, improver, progress, resume_writer, reviewers
from backend.ai.budget import BudgetExhausted
from backend.ai.analyzer import (
    active_provider, analyze_job, provider_status, to_legacy_analysis, with_context)
from backend.ai.ats_score import calculate_ats_score
from backend.ai.contracts import ResumeDraft, RunResult
from backend.ai.json_contract import ContractError
from backend.ai.keyword_guard import display_technologies, proper_case
from backend.ai.matcher import legacy_skill_match, mentions, names_of, semantic_match
from backend.ai.project_ranker import coverage, rank_entities
from backend.ai.skill_registry import registry
from backend.ai.snapshot import build_snapshot, names_excluded_project
from backend.ai.strategy import build_plan
from backend.ai.summary_generator import fallback_summary
from backend.ai.versioning import generation_stamp
from backend.resume.skill_selector import add_confirmed, norm
from backend.resume.tailor import _newest_first, display_title
from backend.qito import scheduler
from backend.qito.errors import TruncationError
from backend.qito.timing import measure
from backend.storage import docstore

CACHE_SIZE = 16
MAX_DRAFTS = 2
HINTS_PER_REQUIREMENT = 4
NEIGHBOURS = 6
_cache: dict[tuple, dict] = {}
_cache_lock = threading.Lock()

# --- Vector RAG Indexer (ChromaDB) ---
_chroma_client = chromadb.Client()
_index_lock = threading.RLock()


def _data_stamp() -> float:
    """Changes whenever THIS user's data changes (files locally, database live)."""
    return docstore.data_stamp()


def _get_rag_collection(snapshot):
    """Sync this user's index with the snapshot: add, update and delete by ID."""
    tag = docstore.user_tag()
    with _index_lock:
        collection = _chroma_client.get_or_create_collection(
            name=f"candidate_evidence_{tag}", metadata={"hnsw:space": "cosine"}
        )
        stored = collection.get(include=["metadatas"]) if collection.count() else {"ids": [], "metadatas": []}
        have = {i: (m or {}).get("revision") for i, m in zip(stored["ids"], stored["metadatas"])}
        current = {e.id: e for e in snapshot.contract.evidence}

        stale = [i for i, revision in have.items()
                 if i not in current or current[i].revision != revision]
        if stale:
            collection.delete(ids=stale)
        fresh = [e for i, e in current.items() if i not in have or i in stale]
        if fresh:
            collection.add(
                ids=[e.id for e in fresh],
                documents=[f"{e.text} {', '.join(e.technologies)}".strip() for e in fresh],
                metadatas=[{"entity_id": e.entity_id, "source_type": e.source_type,
                            "revision": e.revision} for e in fresh],
            )
        return collection


def _current(ids, snapshot) -> list:
    """Drop anything the index returns that this run's records do not contain."""
    if snapshot is None:
        return list(ids)
    allowed = snapshot.evidence_ids()
    return [item for item in ids if item in allowed]


def retrieve_evidence(job, snapshot, top_k: int = HINTS_PER_REQUIREMENT) -> dict[str, list[str]]:
    """Semantic search for each requirement: {requirement id: [evidence ids]}."""
    with _index_lock:
        collection = _get_rag_collection(snapshot)
        if collection.count() == 0 or not job.requirements:
            return {}
        results = collection.query(
            query_texts=[" ; ".join([r.text, *r.queries]) for r in job.requirements],
            n_results=min(top_k, collection.count()),
        )
    return {r.id: _current(ids, snapshot)
            for r, ids in zip(job.requirements, results["ids"])}


def exact_hints(job, snapshot) -> dict[str, list[str]]:
    """Name and alias matches, which need no search model."""
    return {
        r.id: [e.id for e in snapshot.contract.evidence if mentions(e, names_of(r))]
        for r in job.requirements
    }


def related_evidence(snapshot, texts: list, top_k: int = NEIGHBOURS) -> set:
    """IDs closest in meaning to any of the texts, from the existing index."""
    with _index_lock:
        collection = _get_rag_collection(snapshot)
        if not texts:
            return set()
        count = collection.count()
        if not count:
            raise RuntimeError("empty semantic index")
        results = collection.query(query_texts=texts, n_results=min(top_k, count))
    rows = results.get("ids")
    if not isinstance(rows, list) or len(rows) != len(texts) or any(not row for row in rows):
        raise RuntimeError("incomplete semantic retrieval")
    return set(_current((item for ids in rows for item in ids), snapshot))


def _no_index(texts):
    raise RuntimeError("semantic index unavailable")


class ResumeGraphState(TypedDict, total=False):
    job_description: str
    profile_type: str
    snapshot: Any
    index: Any
    semantic_index: bool
    job: Any
    analysis: dict[str, Any]
    hints: dict[str, list[str]]
    report: Any
    skill_match: dict[str, Any]
    project_ranking: dict[str, Any]
    plan: dict[str, Any]
    plan_contract: Any
    selected: list[dict[str, Any]]
    writing: dict[str, Any]
    accepted: dict[str, list]
    missing_sections: bool
    answer: dict[str, Any]
    draft_errors: list[str]
    revision_count: int
    summary: str
    projects: list[dict[str, Any]]
    draft: dict[str, Any]
    run: dict[str, Any]
    ats_score: dict[str, Any]
    telemetry: dict[str, float]
    pending: Any
    target_title: str
    confirmed: list
    started: float
    versions: list
    cycles: int
    stop_reason: str
    history: list
    review: dict[str, Any]


def allow_confirmed(snapshot, confirmed: list) -> None:
    """Skills the user confirmed count as saved skills (source: the user)."""
    for category, names in add_confirmed({}, confirmed).items():
        pool = snapshot.skill_pool.get(category, [])
        snapshot.skill_pool[category] = list(dict.fromkeys(pool + names))


def _timed(state, name: str, started: float) -> dict:
    spent = state.get("telemetry", {}).get(name, 0)
    return {**state.get("telemetry", {}),
            name: round(spent + (time.perf_counter() - started) * 1000, 1)}


def _node_analyze_jd(state: ResumeGraphState) -> dict:
    t0 = time.perf_counter()
    snapshot = state.get("snapshot") or build_snapshot(state["profile_type"])
    index = scheduler.submit(lambda: _get_rag_collection(snapshot))
    job, extra = analyze_job(state["job_description"], state["profile_type"])
    return {"snapshot": snapshot, "index": index, "job": job, "analysis": to_legacy_analysis(job, extra),
            "telemetry": _timed(state, "analysis_ms", t0)}


def _node_rag_retrieve(state: ResumeGraphState) -> dict:
    t0 = time.perf_counter()
    job, snapshot = state["job"], state["snapshot"]
    hints = exact_hints(job, snapshot)
    semantic = True
    index = state.get("index")
    if index is not None:
        try:
            scheduler.join(index)
        except Exception as error:
            logging.getLogger("resumeai.rag").warning(
                "Index prewarm failed (%s)", type(error).__name__)
    try:
        with measure("retrieval"):
            found = retrieve_evidence(job, snapshot)
        for requirement_id, ids in found.items():
            hints[requirement_id] = list(dict.fromkeys(hints.get(requirement_id, []) + ids))
    except Exception as error:  # the search model cannot load: exact matching still works
        semantic = False
        logging.getLogger("resumeai.rag").exception("Evidence retrieval failed")
        diagnostics.fallback("evidence_retrieval", f"exact matching only ({type(error).__name__})")
    diagnostics.note("retrieval", {
        "records": len(snapshot.contract.evidence),
        "hits": {key: len(value) for key, value in hints.items()},
    })
    return {"hints": hints, "semantic_index": semantic,
            "telemetry": _timed(state, "rag_retrieval_ms", t0)}


def _node_rank_and_match(state: ResumeGraphState) -> dict:
    t0 = time.perf_counter()
    job, snapshot = state["job"], state["snapshot"]
    neighbours = (partial(related_evidence, snapshot) if state.get("semantic_index", True)
                  else _no_index)
    report, extra = semantic_match(job, snapshot, state["hints"], neighbours=neighbours)
    skill_match = legacy_skill_match(job, report, snapshot, extra.get("recommendations", []))
    gaps = {norm(skill) for skill in skill_match.get("missing_skills", [])}
    invalid = [skill for skill in state.get("confirmed", [])
               if isinstance(skill, str) and skill.strip() and norm(skill) not in gaps]
    if invalid:
        raise ValueError("Confirmed skills must come from the missing-skills list: "
                         + ", ".join(invalid))
    ranked = rank_entities("project", job, report, snapshot)
    diagnostics.note("ranking", {"projects": [{"id": r["id"], "score": r["score"]} for r in ranked]})
    ranking = {"ranked_projects": ranked, "top_projects": ranked[:snapshot.budget["max_projects"]]}
    return {"report": report, "skill_match": skill_match, "project_ranking": ranking,
            "telemetry": _timed(state, "rank_match_ms", t0)}


def _node_strategy(state: ResumeGraphState) -> dict:
    t0 = time.perf_counter()
    snapshot, job, report = state["snapshot"], state["job"], state["report"]
    ranked = state["project_ranking"]["ranked_projects"]
    contract, plan = build_plan(job, report, snapshot, ranked, state["analysis"])
    # Confirmations are added before review, and only for reported gaps.
    missing = {norm(s) for s in state["skill_match"].get("missing_skills", [])}
    confirmed = [s for s in state.get("confirmed", []) if norm(s) in missing]
    if confirmed:
        allow_confirmed(snapshot, confirmed)
        plan["skills"] = add_confirmed(plan["skills"], confirmed)
        diagnostics.note("confirmed_skills", {"count": len(confirmed)})
    plan["matched_evidence"] = sorted({i for match in report.matches
                                       for i in match.evidence_ids})
    by_id = {r["id"]: r for r in ranked}
    ranking = {
        "ranked_projects": ranked,
        "top_projects": [by_id[i] for i in plan["projects"]],
        "coverage": coverage(plan["projects"] + plan["experience"]
                             + [f"skill-{c}" for c in plan["skills"]], job, report, snapshot),
    }
    selected = [{"id": i, "title": i, "needed": resume_writer.needed(snapshot, i)}
                for i in plan["projects"] + plan["experience"]
                if resume_writer.saved_lines(snapshot, i)]
    return {"plan": plan, "plan_contract": contract, "project_ranking": ranking,
            "selected": selected, "writing": resume_writer.empty_state(),
            "telemetry": _timed(state, "strategy_ms", t0)}


def _node_generate_content(state: ResumeGraphState) -> dict:
    """Ask for everything that has not yet passed the checks."""
    t0 = time.perf_counter()
    errors = list(state.get("draft_errors", []))
    writing = state["writing"]
    try:
        answer = resume_writer.write(state["job"], state["snapshot"], state["plan"], writing)
    except BudgetExhausted:
        raise
    except (ContractError, RuntimeError, ValueError) as error:
        if isinstance(error, (ContractError, TruncationError)):
            writing = {**writing, "split": True}
        diagnostics.validation_failure("resume_draft", [type(error).__name__])
        errors.append(type(error).__name__)
        answer = {}
    return {"answer": answer, "draft_errors": errors, "writing": writing,
            "revision_count": state["revision_count"] + 1,
            "telemetry": _timed(state, "generation_ms", t0)}


def _node_critic(state: ResumeGraphState) -> dict:
    snapshot, plan = state["snapshot"], state["plan"]
    writing = resume_writer.review(state["answer"], snapshot, plan, state["analysis"],
                                   copy.deepcopy(state["writing"]))
    left = resume_writer.pending(snapshot, plan, writing)
    return {"writing": writing, "accepted": writing["bullets"],
            "missing_sections": bool(left["headline"] or left["summary"] or left["achievements"])}


def _route_after_critic(state: ResumeGraphState) -> str:
    incomplete = state.get("missing_sections", False) or any(
        len(state["accepted"].get(item.get("id", item.get("title")), [])) < item.get("needed", 1)
        for item in state["selected"]
    )
    if incomplete and state["revision_count"] < MAX_DRAFTS:
        return "generate_content"
    return "finalize"


def _node_finalize(state: ResumeGraphState) -> dict:
    """Assemble the canonical draft. Immutable facts come from the saved records."""
    snapshot, plan, writing = state["snapshot"], state["plan"], state["writing"]
    analysis, attempts = state["analysis"], state["revision_count"]
    claims: dict[str, list[str]] = {}

    def record(entity_id):
        return copy.deepcopy(snapshot.entities[entity_id]["record"])

    def bullets_for(entity_id):
        items = resume_writer.fill_bullets(snapshot, entity_id, writing)
        for n, item in enumerate(items):
            claims[f"{entity_id}.bullet.{n}"] = item["evidence_ids"]
        return [item["text"] for item in items]

    projects = []
    for entity_id in plan["projects"]:
        saved = record(entity_id)
        projects.append({
            **saved,
            "id": entity_id,
            "title": proper_case(saved["title"]),
            "highlights": bullets_for(entity_id),
            "display_technologies": display_technologies(saved, analysis),
            "reflection_attempts": attempts,
        })

    experience = []
    for entity_id in plan["experience"]:
        saved = record(entity_id)
        if resume_writer.saved_lines(snapshot, entity_id):
            saved["highlights"] = bullets_for(entity_id)
        experience.append(saved)

    if writing["summary"]:
        summary = writing["summary"]["text"]
        claims["summary"] = writing["summary"]["evidence_ids"]
    else:
        top = state["project_ranking"]["top_projects"]
        saved_summary = ""
        if len(state.get("draft_errors", [])) >= attempts:       # no draft call ever worked
            doc = docstore.read_all_personal().get("summary") or {}
            saved_summary = str(doc.get("summary", "") if isinstance(doc, dict) else doc).strip()
            if names_excluded_project(saved_summary, snapshot):
                saved_summary = ""
        summary = saved_summary or fallback_summary(top)
        diagnostics.fallback("summary", f"{'saved' if saved_summary else 'template'} summary used")

    headline = ""
    if writing["headline"]:
        headline = writing["headline"]["text"]
        claims["headline"] = writing["headline"]["evidence_ids"]
    else:
        diagnostics.fallback("headline", "saved headline used")

    # Reviewers must see the title that will really be printed.
    profile = docstore.read_all_personal().get("profile") or {}
    target = state.get("target_title")
    shown = target or display_title(
        profile.get("professional_title"), headline, analysis,
        [record(i) for i in snapshot.of_type("education")],
        [record(i) for i in snapshot.of_type("experience")], snapshot.contract.profile_type)
    if target or shown != headline:
        claims.pop("headline", None)        # the user's own title is not edited

    achievements = []
    for entity_id in plan["achievements"]:
        saved = record(entity_id)
        written = writing["achievements"].get(entity_id)
        if written:
            saved["description"] = written["text"]
            claims[f"{entity_id}.description"] = written["evidence_ids"]
        else:
            diagnostics.fallback("achievements", "saved description used")
        achievements.append(saved)

    draft = ResumeDraft(
        run_id=diagnostics.run_id(), provenance="resume_drafting",
        status="partial" if diagnostics.fallback_count() else "optimized",
        draft_id=uuid.uuid4().hex, headline=shown, summary=summary,
        skills=plan["skills"], experience=_newest_first(experience), projects=projects,
        education=[record(i) for i in snapshot.of_type("education")],
        certifications=[record(i) for i in plan["certifications"]],
        achievements=achievements, claim_evidence=claims,
    )

    return {"projects": projects, "summary": summary, "draft": draft.model_dump()}


def _node_review(state: ResumeGraphState) -> dict:
    """Stage 4: audit and three independent reviews of the latest draft."""
    t0 = time.perf_counter()
    snapshot = state["snapshot"]
    versions = list(state.get("versions", []))
    draft = state["draft"] if not versions else state["pending"]
    reports = reviewers.review_draft(draft, state["job"], state["report"], snapshot,
                                     state["analysis"])
    versions.append({"draft": draft, "reports": reports,
                     "items": reviewers.review_items(draft, snapshot)})
    reason = improver.stop_reason(versions, state.get("cycles", 0), state["started"])
    return {"versions": versions, "stop_reason": reason,
            "telemetry": _timed(state, "review_ms", t0)}


def _route_after_review(state: ResumeGraphState) -> str:
    return "decide" if state["stop_reason"] else "improve"


def _node_improve(state: ResumeGraphState) -> dict:
    """Stage 5: one bounded round of targeted edits."""
    t0 = time.perf_counter()
    cycle = state.get("cycles", 0) + 1
    history = list(state.get("history", []))
    pending, reason = None, ""
    try:
        pending, record = improver.revise(state["versions"][-1], state["job"],
                                          state["snapshot"], state["analysis"])
        history.append({"cycle": cycle, **record})
        hashes = [improver.content_hash(v["draft"]) for v in state["versions"]]
        if pending is None:
            reason = "no_valid_change"
        elif improver.content_hash(pending) in hashes:
            pending, reason = None, "repeated_draft"
    except BudgetExhausted:
        raise
    except Exception as error:     # keep the best draft already verified
        diagnostics.partial("draft_revision", f"revision unavailable ({type(error).__name__})")
        reason = "model_unavailable"
    return {"pending": pending, "cycles": cycle, "history": history, "stop_reason": reason,
            "telemetry": _timed(state, "improve_ms", t0)}


def _route_after_improve(state: ResumeGraphState) -> str:
    return "decide" if state["stop_reason"] else "review"


def _node_decide(state: ResumeGraphState) -> dict:
    """Select the best verified draft and record why the work stopped."""
    t0 = time.perf_counter()
    snapshot, versions = state["snapshot"], state["versions"]
    verified = [v for v in versions if not reviewers.blockers(v["reports"])]
    decision = (improver.compare(verified, state["job"])
                if improver.can_break_tie(verified) else None)
    best = improver.select_best(versions, (decision or {}).get("preferred_draft_id", ""))

    if best is None:            # no factually acceptable draft: restore saved wording
        closest = min(versions, key=lambda v: len(reviewers.blockers(v["reports"])))
        restored = improver.restore_saved(closest, snapshot,
                                          state["project_ranking"]["top_projects"],
                                          state["analysis"])
        if restored is None:
            raise ValueError("The resume did not pass the fact check. "
                             "Please try again or check your saved records.")
        diagnostics.fallback("fact_check", "unsupported lines replaced with saved wording")
        draft, items = restored
        best = {"draft": {**draft, "status": "partial"}, "items": items,
                "reports": closest["reports"], "restored": True}

    draft, reports = best["draft"], best["reports"]
    complete = all(r.status == "optimized" for r in reports.values())
    status = "partial" if diagnostics.fallback_count() or not complete else "optimized"
    draft = {**draft, "status": status}

    provider = active_provider()
    loaded = {d.id: d.version for task in (
        "job_intelligence", "evidence_matching", "resume_planning", "resume_drafting",
        "draft_audit", "ats_review", "hr_review", "technical_review",
        "draft_revision", "draft_decision") for d in registry.documents_for(task)}
    unresolved = [f.rationale for r in reports.values() for f in r.findings
                  if f.severity != "minor"]
    run = RunResult(
        run_id=draft["run_id"], provenance="optimizer", status=status,
        selected_draft_id=draft["draft_id"], reviews=list(reports.values()),
        iterations=state.get("cycles", 0), provider=provider,
        model=provider_status()[provider]["model"] or "unknown", skill_versions=loaded,
        latency_ms=sum(state["telemetry"].values()),
        token_usage=(diagnostics.snapshot() or {}).get("usage", []),
        unresolved=list(dict.fromkeys(state["report"].gaps + unresolved)),
        stopping_reason=state["stop_reason"], history=state.get("history", []),
    )
    diagnostics.note("decision", {"stopping_reason": state["stop_reason"],
                                  "drafts": len(versions)})

    review = _public_review(run, best, versions, decision)
    by_id = {p["id"]: p for p in state["projects"]}
    projects = [{**by_id[p["id"]], **p} for p in draft["projects"]]
    return {"draft": draft, "projects": projects, "summary": draft["summary"],
            "run": run.model_dump(), "review": review,
            "telemetry": _timed(state, "decide_ms", t0)}


def _public_review(run, best: dict, versions: list, decision: dict | None) -> dict:
    """The review result for the API: readable labels, no evidence or item IDs."""
    labels = {i["item_id"]: i["label"] for i in best["items"]}
    reports = best["reports"]
    findings = [{"reviewer": name, "severity": f.severity, "category": f.category,
                 "where": labels.get(f.item_id) or (
                     f.item_id.title() if f.item_id in reviewers.SECTIONS else "Resume"),
                 "problem": f.rationale, "action": f.action}
                for name, report in reports.items() for f in report.findings]
    if best.get("restored"):
        findings = [f for f in findings if f["severity"] != "blocker"]
    return {
        "status": run.status,
        "draft_id": best["draft"]["draft_id"],
        "content_hash": improver.content_hash(best["draft"]),
        "versions": [{
            "revision": n, "content_hash": improver.content_hash(v["draft"]),
            "draft_id": v["draft"]["draft_id"],
            "scores": {s: v["reports"][s].score for s in reviewers.SCORERS},
            "selected": v["draft"]["draft_id"] == best["draft"]["draft_id"],
        } for n, v in enumerate(versions)],
        "stopping_reason": run.stopping_reason,
        "improvement_cycles": run.iterations,
        "drafts_compared": len(versions),
        "rubric_version": reports["ats"].rubric_version,
        "scores": {n: reports[n].score for n in reviewers.SCORERS},
        "review_status": {n: r.status for n, r in reports.items()},
        "hr_verdict": reports["hr"].verdict,
        "strengths": list(dict.fromkeys(s for r in reports.values() for s in r.strengths)),
        "findings": findings,
        "history": [{"cycle": h["cycle"], "changes": [a["reason"] for a in h["applied"]],
                     "rejected": len(h["rejected"])} for h in run.history],
        "recommendation": (decision or {}).get("action", ""),
        "note": "Scores are internal estimates, not an employer's ATS result.",
    }


def _node_evaluate_ats(state: ResumeGraphState) -> dict:
    return {"ats_score": calculate_ats_score(state["skill_match"], state["project_ranking"])}


def _build_optimizer_graph():
    builder = StateGraph(ResumeGraphState)
    steps = {
        "analyze_jd": _node_analyze_jd,
        "rag_retrieve": _node_rag_retrieve,
        "rank_and_match": _node_rank_and_match,
        "strategy": _node_strategy,
        "generate_content": _node_generate_content,
        "critic": _node_critic,
        "finalize": _node_finalize,
        "review": _node_review,
        "improve": _node_improve,
        "decide": _node_decide,
        "evaluate_ats": _node_evaluate_ats,
    }
    def tracked(name, node):
        def step(state):
            revision = state.get("cycles", 0)
            progress.emit(name, revision=revision)
            result = node(state)
            progress.emit(name, "done", revision=revision)
            return result
        return step

    for name, node in steps.items():
        builder.add_node(name, tracked(name, node))

    builder.add_edge(START, "analyze_jd")
    builder.add_edge("analyze_jd", "rag_retrieve")
    builder.add_edge("rag_retrieve", "rank_and_match")
    builder.add_edge("rank_and_match", "strategy")
    builder.add_edge("strategy", "generate_content")
    builder.add_edge("generate_content", "critic")
    builder.add_conditional_edges(
        "critic", _route_after_critic, ["generate_content", "finalize"]
    )
    builder.add_edge("finalize", "review")
    builder.add_conditional_edges("review", _route_after_review, ["improve", "decide"])
    builder.add_conditional_edges("improve", _route_after_improve, ["review", "decide"])
    builder.add_edge("decide", "evaluate_ats")
    builder.add_edge("evaluate_ats", END)
    # Improvement rounds add graph steps beyond LangGraph's default limit.
    return builder.compile().with_config({"recursion_limit": 60})


_OPTIMIZER_GRAPH = _build_optimizer_graph()


def _cache_key(job_description: str, profile_type: str, target_title: str = "",
               confirmed: tuple = ()) -> tuple:
    return (
        hashlib.sha256(job_description.strip().encode("utf-8")).hexdigest(),
        _data_stamp(),
        docstore.user_tag(),
        profile_type,
        target_title,
        confirmed,
        *generation_stamp(),
    )


def preview_match(job_description: str) -> tuple[dict, dict]:
    """Run the same analysis and evidence matching that resume generation uses."""
    with diagnostics.run():
        state = {
            "job_description": job_description,
            "profile_type": "fresher",
            "snapshot": build_snapshot("fresher"),
            "confirmed": [],
            "telemetry": {},
        }
        for node in (_node_analyze_jd, _node_rag_retrieve, _node_rank_and_match):
            state.update(node(state))
        return state["analysis"], state["skill_match"]


def optimize_resume(job_description: str, profile_type: str = "fresher",
                    target_title: str = "", confirmed: tuple = ()) -> dict:
    with diagnostics.run():
        confirmed = tuple(sorted(confirmed or ()))
        stamp_key = _cache_key(job_description, profile_type, target_title or "", confirmed)
        snapshot = build_snapshot(profile_type)
        key = (*stamp_key, snapshot.contract.revision)
        with _cache_lock:
            if key in _cache:
                diagnostics.cache_hit("optimizer")
                return copy.deepcopy(_cache[key])

        fallbacks_before = diagnostics.fallback_count()
        final_state = _OPTIMIZER_GRAPH.invoke({
            "job_description": job_description,
            "snapshot": snapshot,
            "profile_type": profile_type,
            "target_title": target_title or "",
            "confirmed": list(confirmed),
            "started": time.monotonic(),
            "revision_count": 0,
            "telemetry": {},
        })

        for name, ms in final_state["telemetry"].items():
            diagnostics.stage(name.removesuffix("_ms"), ms)

        result = {name: final_state.get(name) for name in (
            "analysis", "skill_match", "project_ranking", "summary", "projects",
            "ats_score", "telemetry", "draft", "run", "review")}

        # For the checks on the rendered PDF (never sent to the browser).
        result["context"] = {
            name: final_state[name].model_dump()
            for name in ("job", "report") if name in final_state
        }
        result["context"]["snapshot"] = final_state.get("snapshot") or snapshot

        # A result with fallbacks is not cached: the next try can succeed.
        if diagnostics.fallback_count() == fallbacks_before:
            with _cache_lock:
                if len(_cache) >= CACHE_SIZE:
                    _cache.pop(next(iter(_cache)))
                _cache[key] = copy.deepcopy(result)

        return result
