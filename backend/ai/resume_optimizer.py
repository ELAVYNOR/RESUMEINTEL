import copy
import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any, TypedDict

import chromadb
from langgraph.graph import END, START, StateGraph

from backend.ai.analyzer import active_provider, analyze_job_description
from backend.ai.ats_score import calculate_ats_score
from backend.ai.matcher import match_skills
from backend.ai.project_ranker import rank_projects
from backend.ai.keyword_guard import (
    MAX_BULLETS,
    display_technologies,
    fallback_bullets,
    proper_case,
    validate_bullets,
)
from backend.ai.project_rewriter import draft_projects, load_projects
from backend.ai.summary_generator import fallback_summary, generate_summary
from backend.storage import docstore
from backend.utils.timing import timed

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_FILES = (ROOT_DIR / "data" / "personal", ROOT_DIR / "data" / "projects")
CACHE_SIZE = 16
MAX_DRAFTS = 2
_cache: dict[tuple, dict] = {}
_cache_lock = threading.Lock()

# --- Vector RAG Indexer (ChromaDB) ---
_chroma_client = chromadb.Client()
_last_indexed: dict[str, float] = {}
_index_lock = threading.Lock()


def _data_stamp() -> float:
    """Changes whenever THIS user's data changes (files locally, database live)."""
    return docstore.data_stamp()


def _get_rag_collection():
    """Index projects into ChromaDB whenever JSON data updates."""
    stamp = _data_stamp()
    tag = docstore.user_tag()

    with _index_lock:
        collection = _chroma_client.get_or_create_collection(name=f"candidate_evidence_{tag}")
        if stamp <= _last_indexed.get(tag, 0.0) and collection.count() > 0:
            return collection

        if collection.count() > 0:
            existing = collection.get()["ids"]
            if existing:
                collection.delete(ids=existing)

        docs, metadatas, ids = [], [], []

        projects = docstore.read(ROOT_DIR / "data" / "projects" / "projects.json")
        if projects:
            for idx, proj in enumerate(projects):
                title = str(proj.get("title") or f"Project-{idx}").strip()
                techs = ", ".join(proj.get("technologies", []))
                for h_idx, highlight in enumerate(proj.get("highlights", [])):
                    docs.append(f"{title} ({techs}): {highlight}")
                    metadatas.append({"source": "project", "title": title})
                    ids.append(f"proj_{idx}_{h_idx}")
                if proj.get("architecture"):
                    docs.append(f"{title} Architecture ({techs}): {proj['architecture']}")
                    metadatas.append({"source": "project", "title": title})
                    ids.append(f"proj_{idx}_arch")

        if docs:
            collection.add(documents=docs, metadatas=metadatas, ids=ids)
        _last_indexed[tag] = stamp
        return collection


def retrieve_evidence(job_description: str, titles: list[str], top_k: int = 4) -> dict[str, list[str]]:
    """Top evidence chunks for EACH selected project."""
    collection = _get_rag_collection()
    if collection.count() == 0:
        return {}
    evidence_map: dict[str, list[str]] = {}
    for title in titles:
        results = collection.query(
            query_texts=[job_description],
            n_results=min(top_k, collection.count()),
            where={"title": title},
        )
        evidence_map[title] = results["documents"][0]
    return evidence_map


# --- LangGraph Agent State & Nodes ---
class ResumeGraphState(TypedDict):
    job_description: str
    analysis: dict[str, Any]
    evidence_map: dict[str, list[str]]
    skill_match: dict[str, Any]
    project_ranking: dict[str, Any]
    summary: str
    projects: list[dict[str, Any]]
    ats_score: dict[str, Any]
    selected: list[dict[str, Any]]
    drafts: dict[str, list]
    accepted: dict[str, list]
    critiques: dict[str, list]
    revision_count: int
    telemetry: dict[str, float]


def _node_analyze_jd(state: ResumeGraphState) -> dict:
    t0 = time.perf_counter()
    with timed("analysis"):
        analysis = analyze_job_description(state["job_description"])
    return {
        "analysis": analysis,
        "telemetry": {**state.get("telemetry", {}), "analysis_ms": round((time.perf_counter() - t0) * 1000, 1)},
    }


def _node_rag_retrieve(state: ResumeGraphState) -> dict:
    t0 = time.perf_counter()
    titles = [p["title"] for p in state["selected"]]
    evidence_map = retrieve_evidence(state["job_description"], titles)
    return {
        "evidence_map": evidence_map,
        "telemetry": {**state.get("telemetry", {}), "rag_retrieval_ms": round((time.perf_counter() - t0) * 1000, 1)},
    }


def _node_rank_and_match(state: ResumeGraphState) -> dict:
    t0 = time.perf_counter()
    with timed("ranking_and_matching"):
        project_ranking = rank_projects(state["job_description"])
        skill_match = match_skills(state["analysis"])
    by_title = {
        str(p.get("title") or "").strip(): p
        for p in (load_projects() or []) if isinstance(p, dict)
    }
    selected = [
        {**by_title[r["title"]], "title": r["title"]}
        for r in project_ranking["top_projects"] if r["title"] in by_title
    ]
    return {
        "project_ranking": project_ranking,
        "skill_match": skill_match,
        "selected": selected,
        "telemetry": {**state.get("telemetry", {}), "rank_match_ms": round((time.perf_counter() - t0) * 1000, 1)},
    }


def _saved_summary_text() -> str:
    try:
        doc = docstore.read(ROOT_DIR / "data" / "personal" / "summary.json")
    except Exception:
        return ""
    if isinstance(doc, dict):
        return str(doc.get("summary") or "").strip()
    return str(doc or "").strip()


def _saved_experience() -> list:
    doc = docstore.read(ROOT_DIR / "data" / "personal" / "experience.json")
    return doc if isinstance(doc, list) else []


def _node_generate_content(state: ResumeGraphState) -> dict:
    """Draft only the projects that do not yet have enough valid bullets."""
    t0 = time.perf_counter()
    pending = [
        p for p in state["selected"]
        if len(state["accepted"].get(p["title"], [])) < MAX_BULLETS
    ]
    with timed("rewrite"):
        drafts, errors = draft_projects(
            state["job_description"],
            pending,
            state["analysis"],
            state["evidence_map"],
            state["critiques"],
        )
    spent = state["telemetry"].get("generation_ms", 0)
    return {
        "drafts": drafts,
        "critiques": errors,
        "revision_count": state["revision_count"] + 1,
        "telemetry": {**state["telemetry"], "generation_ms": spent + round((time.perf_counter() - t0) * 1000, 1)},
    }


def _node_critic(state: ResumeGraphState) -> dict:
    accepted = dict(state["accepted"])
    critiques = dict(state["critiques"])
    for project in state["selected"]:
        title = project["title"]
        if title not in state["drafts"]:
            continue
        good, problems = validate_bullets(state["drafts"][title], project, state["analysis"])
        if len(good) >= len(accepted.get(title, [])):
            accepted[title] = good
        if len(good) < MAX_BULLETS:
            critiques[title] = problems
    return {"accepted": accepted, "critiques": critiques}


def _route_after_critic(state: ResumeGraphState) -> str:
    incomplete = any(
        len(state["accepted"].get(p["title"], [])) < MAX_BULLETS
        for p in state["selected"]
    )
    if incomplete and state["revision_count"] < MAX_DRAFTS:
        return "generate_content"
    return "finalize"


def _node_finalize(state: ResumeGraphState) -> dict:
    projects = []
    for project in state["selected"]:
        bullets = list(state["accepted"].get(project["title"], []))
        for extra in fallback_bullets(project):
            if len(bullets) >= MAX_BULLETS:
                break
            if extra not in bullets:
                bullets.append(extra)
        projects.append({
            **project,
            "title": proper_case(project["title"]),
            "highlights": bullets,
            "display_technologies": display_technologies(project, state["analysis"]),
            "reflection_attempts": state["revision_count"],
        })
    top = state["project_ranking"]["top_projects"]
    try:
        summary = generate_summary(state["job_description"], top, _saved_experience())
    except (RuntimeError, ValueError):
        summary = _saved_summary_text() or fallback_summary(top)
    return {"projects": projects, "summary": summary}


def _node_evaluate_ats(state: ResumeGraphState) -> dict:
    score_data = calculate_ats_score(state["skill_match"], state["project_ranking"])
    return {"ats_score": score_data}


def _build_optimizer_graph():
    builder = StateGraph(ResumeGraphState)
    builder.add_node("analyze_jd", _node_analyze_jd)
    builder.add_node("rank_and_match", _node_rank_and_match)
    builder.add_node("rag_retrieve", _node_rag_retrieve)
    builder.add_node("generate_content", _node_generate_content)
    builder.add_node("critic", _node_critic)
    builder.add_node("finalize", _node_finalize)
    builder.add_node("evaluate_ats", _node_evaluate_ats)

    builder.add_edge(START, "analyze_jd")
    builder.add_edge("analyze_jd", "rank_and_match")
    builder.add_edge("rank_and_match", "rag_retrieve")
    builder.add_edge("rag_retrieve", "generate_content")
    builder.add_edge("generate_content", "critic")
    builder.add_conditional_edges(
        "critic", _route_after_critic, ["generate_content", "finalize"]
    )
    builder.add_edge("finalize", "evaluate_ats")
    builder.add_edge("evaluate_ats", END)
    return builder.compile()


_OPTIMIZER_GRAPH = _build_optimizer_graph()


def optimize_resume(job_description: str) -> dict:
    key = (
        hashlib.sha256(job_description.strip().encode("utf-8")).hexdigest(),
        _data_stamp(),
        docstore.user_tag(),
        active_provider(),
    )
    with _cache_lock:
        if key in _cache:
            return copy.deepcopy(_cache[key])

    final_state = _OPTIMIZER_GRAPH.invoke(
        {
            "job_description": job_description,
            "revision_count": 0,
            "accepted": {},
            "critiques": {},
            "telemetry": {},
        }
    )

    result = {
        "analysis": final_state["analysis"],
        "skill_match": final_state["skill_match"],
        "project_ranking": final_state["project_ranking"],
        "summary": final_state["summary"],
        "projects": final_state["projects"],
        "ats_score": final_state["ats_score"],
        "telemetry": final_state["telemetry"],
    }

    with _cache_lock:
        if len(_cache) >= CACHE_SIZE:
            _cache.pop(next(iter(_cache)))
        _cache[key] = copy.deepcopy(result)

    return result
