# tests/fake_model.py
"""A stand-in for Gemini/Meta used by the tests. No key, network or user data."""
import json
import re

TERMS = ["Python", "LangGraph", "RAG", "Scikit-learn", "Docker", "Nmap", "Wireshark",
         "Linux", "SIEM", "FastAPI", "PostgreSQL", "REST API"]


def task_of(prompt):
    return re.search(r"Task: (\w+)", prompt).group(1)


def data_of(prompt):
    return json.loads(prompt.split("<data>\n", 1)[1].split("\n</data>", 1)[0])


def _job(data):
    text = data["job_description"]
    requirements = []
    for label, priority in (("Required:", "mandatory"), ("Preferred:", "preferred")):
        part = text.split(label, 1)[1].split(". ")[0] if label in text else ""
        for term in TERMS:
            if re.search(rf"(?<![\w-]){re.escape(term)}(?![\w-])", part):
                requirements.append({"id": f"r{len(requirements) + 1}", "text": term,
                                     "term": term, "priority": priority, "type": "skill",
                                     "queries": [f"experience with {term}"]})
    return {"role": text.split(".")[0].replace(" intern", "").strip()[:45], "level": "intern",
            "domain": "software", "requirements": requirements, "responsibilities": [],
            "keywords": [r["term"].lower() for r in requirements],
            "needed_categories": ["languages"]}


def _match(data):
    matches = []
    for r in data["requirements"]:
        ids = [e["id"] for e in data["evidence"]
               if re.search(rf"(?<![\w-]){re.escape(r['term'])}(?![\w-])", e["text"], re.I)]
        matches.append({"requirement_id": r["id"], "evidence_ids": ids[:8],
                        "match_type": "direct" if ids else "unknown", "rationale": "test"})
    return {"matches": matches}


def _plan(data):
    return {"target_positioning": data["job"]["role"],
            "projects": [{"id": p["id"], "reason": "rank"}
                         for p in data["projects"][:data["budget"]["max_projects"]]],
            "skills": {},
            "certifications": [c["id"] for c in data["certifications"]],
            "achievements": [a["id"] for a in data["achievements"]]}


def _bullets(record):
    lines = [e for e in record["evidence"]
             if ".highlights." in e["id"] or ".responsibilities." in e["id"]]
    return [{"text": e["text"], "evidence_ids": [e["id"]]} for e in lines]


def _draft(data):
    role = data["job"]["role"]
    cited = [data["background"][0]["id"]]
    wanted = data["requested"]
    answer = {
        "projects": [{"id": p["id"], "bullets": _bullets(p)} for p in data["projects"]],
        "experience": [{"id": x["id"], "bullets": _bullets(x)} for x in data["experience"]],
        "achievements": [{"id": a["id"], "description": "Recognised for this recorded work",
                          "evidence_ids": [a["evidence"][0]["id"]]}
                         for a in data["achievements"]],
    }
    if wanted["headline"]:
        answer["headline"] = {"text": f"Aspiring {role}", "evidence_ids": cited}
    if wanted["summary"]:
        answer["summary"] = {"evidence_ids": cited, "text": (
            f"Student preparing for {role} work through practical study and project building. "
            "Writes clear programs, checks results carefully and documents each step so that "
            "others can review and repeat the work.")}
    return answer


def _layout(data):
    return {
        **{key: data[key] for key in ("artifact_id", "variant", "content_hash")},
        "status": "ready",
        "checks": [],
        "findings": [],
        "unavailable_checks": ["visual"],
    }


def _final(data):
    return {
        **{key: data[key] for key in ("artifact_id", "draft_version", "content_hash")},
        "status": "ready",
        "differences": [],
        "findings": [],
        "candidate_gaps": [],
        "unavailable_checks": [],
        "summary": "ok",
    }


ANSWERS = {
    "layout_review": _layout,
    "final_review": _final,
    "job_intelligence": _job,
    "evidence_matching": _match,
    "resume_planning": _plan,
    "resume_drafting": _draft,
}


def _review(data):
    names = ("evidence_alignment", "structure", "natural_terminology", "relevance", "summary",
             "skills", "projects", "experience", "language", "readability", "credibility",
             "technical_correctness", "implementation_depth", "contribution_clarity",
             "communication")
    return {"dimensions": {n: 95 for n in names}, "findings": [], "strengths": ["clear"],
            "verdict": "ready"}


ANSWERS.update({
    "draft_audit": lambda data: {"claims": [], "findings": []},
    "ats_review": _review, "hr_review": _review, "technical_review": _review,
    "draft_revision": lambda data: {"revision_plan": [], "patches": []},
    "draft_decision": lambda data: {"preferred_draft_id": data["drafts"][-1]["draft_id"],
                                    "action": "accept", "reasons": ["test"]},
})


def fake_analyze(calls=None, override=None):
    """override: {task: function(data) -> answer dict or raise}."""
    def analyze(prompt, json_mode=False, max_output_tokens=1200):
        task = task_of(prompt)
        if calls is not None:
            calls.append(task)
        answer = {**ANSWERS, **(override or {})}[task]
        return json.dumps(answer(data_of(prompt)))
    return analyze
