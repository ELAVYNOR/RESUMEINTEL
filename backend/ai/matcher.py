# backend/ai/matcher.py
import json
from pathlib import Path

from backend.ai import diagnostics
from backend.ai.contracts import Match, MatchReport, check_references
from backend.ai.json_contract import ContractError
from backend.ai.llm import generate_json
from backend.ai.keyword_guard import has_word
from backend.storage import docstore


ROOT_DIR = Path(__file__).resolve().parents[2]

SKILLS_FILE = ROOT_DIR / "data" / "personal" / "skills.json"
PROJECTS_FILE = ROOT_DIR / "data" / "projects" / "projects.json"


SKILL_MATCH_PROMPT = """
You are an expert ATS Resume Reviewer and Technical Recruiter.

You will receive:

1. Candidate Resume Skills
2. Candidate Resume Projects
3. Job Requirements

Your task is to identify:

1. Which job requirements are genuinely supported by the candidate.
2. Which job requirements are missing.
3. Which EXISTING candidate skills should be emphasized in the
   final resume.

==================================================
PROGRAMMING LANGUAGES — STRICT RULE
==================================================

Programming languages must be handled strictly.

A programming language can ONLY be considered a candidate skill
if it is explicitly present in the Candidate Resume Skills.

Example:

Candidate languages:

Python
SQL
HTML
CSS

Job requires:

Java
C++
C
Python

Correct:

matching_skills:
Python

missing_skills:
Java
C++
C

Do NOT add:

Java
C++
C

Do not infer programming languages from frameworks.

React does NOT mean JavaScript.

Node.js does NOT mean JavaScript.

FastAPI does NOT mean Python should be inferred if Python is not
explicitly present in the candidate's languages.

==================================================
CANDIDATE SKILLS
==================================================

Candidate skills explicitly listed in Resume Skills are valid
candidate skills.

Examples:

Python
SQL
FastAPI
React
Node.js
Express
MongoDB
Git
Microsoft Azure
Problem Solving

==================================================
PROJECT TECHNOLOGIES
==================================================

Technologies explicitly listed inside Candidate Resume Projects
may also be considered candidate-supported skills.

Examples from the supplied projects include:

PostgreSQL
Scikit-learn
SHAP
Machine Learning
Vision AI
Razorpay
FFmpeg
Whisper
Ollama
Gemini API
TensorFlow
OpenCV
Faster-Whisper
Piper TTS
Stellar Blockchain

Only use a project technology if it is explicitly present in the
supplied project data.

Never invent project technologies.

The Job Requirements JSON may contain:

- "skills": explicitly stated technical requirements.
- "inferred_skills": likely relevant skills inferred from the job title, responsibilities, and technical context.
- "keywords": relevant ATS terms.
- "responsibilities": the main duties of the role.

Follow this decision process:

1. If explicit technical skills are present and sufficient, prioritize those skills when matching the candidate.
2. If explicit skills are missing or incomplete, use "inferred_skills" and relevant keywords to identify additional skills that fit the role.
3. If both explicit and inferred skills exist, consider both, but prioritize explicit requirements and the strongest role-relevant inferred requirements.
4. Match these requirements against the candidate's supplied skills and project technologies. Programming languages must still follow the strict programming-language rules below.
5. Inferred job requirements are NOT proof that the candidate has those skills. Only mark a skill as matching when the candidate's supplied data supports it.
6. Do not list every candidate skill. Return only the strongest, relevant, evidence-supported skills in "additional_resume_skills", with a maximum of 10.
7. Do not claim that an inferred skill was explicitly required by the employer. Missing or unsupported skills must not be added to the resume.

==================================================
MATCHING SKILLS
==================================================

"matching_skills" contains job requirements that are genuinely
supported by the candidate.

Example:

Job:
Python
SQL
Java
Algorithms

Candidate:
Python
SQL

Return:

matching_skills:
Python
SQL

missing_skills:
Java
Algorithms

Do not put unsupported requirements into matching_skills.

==================================================
MISSING SKILLS
==================================================

"missing_skills" contains job requirements that are not genuinely
supported by the candidate's supplied data.

Missing skills are ONLY for analysis.

They must NEVER be added to the candidate's resume.

==================================================
ADDITIONAL RESUME SKILLS
==================================================

"additional_resume_skills" contains EXISTING candidate skills
that are relevant to the job and should be emphasized in the
Technical Skills section.

These may come from:

1. Candidate Resume Skills
2. Explicit project technologies

Do NOT return every candidate skill.

Only return skills that are relevant to the current job.

Maximum 10 skills.

Examples:

If the job emphasizes backend development and the candidate has:

Python
FastAPI
React
PostgreSQL
Tailwind CSS
Git

then relevant additional resume skills could be:

FastAPI
PostgreSQL
Git

Do not include Tailwind CSS just because it exists.

==================================================
CS FUNDAMENTALS
==================================================

Do NOT infer CS fundamentals from technologies alone.

Python does NOT automatically prove:

Algorithms
Data Structures
Operating Systems
Complexity Analysis

FastAPI does NOT automatically prove:

Distributed Systems
System Design
Microservices

MongoDB does NOT automatically prove:

Relational Databases

Only mark these as matching if the candidate's supplied skills
or project information explicitly supports them.

==================================================
SOFT SKILLS
==================================================

Only use soft skills explicitly present in candidate data.

For example:

Candidate:
Problem Solving
Analytical Thinking
Quick Learner

If the job asks for problem solving, it can match.

Do NOT add:

Communication
Leadership
Teamwork

unless supported by candidate data.

==================================================
MATCHING SCORE
==================================================

Calculate match_percentage based on genuinely supported job
requirements.

Do not artificially increase the score.

==================================================
MATCHING CS FUNDAMENTALS
==================================================

Return "matching_cs_fundamentals" as a list of CS fundamentals
that are both relevant to the job and explicitly supported by
the candidate's supplied skills or project data.

Candidate-listed examples include:
- Data Structures
- Algorithms
- DBMS
- Operating Systems
- OOP
- Computer Networks
- Computer Architecture

Do not infer a fundamental from a programming language,
framework, or database technology alone.

Never include a required fundamental that the candidate
does not have evidence for.

Missing fundamentals belong in "missing_skills", not in
"matching_cs_fundamentals".

==================================================
OUTPUT
==================================================

Return ONLY valid JSON.

Return exactly:

{{
    "matching_skills": [],
    "matching_cs_fundamentals": [],
    "missing_skills": [],
    "additional_resume_skills": [],
    "match_percentage": 0,
    "recommendations": []
}}

Important:

Do NOT return ordered_skills.

Do NOT return all candidate skills.

Do NOT add missing skills to additional_resume_skills.

Do NOT invent skills.

==================================================
CANDIDATE RESUME SKILLS
==================================================

{resume_skills}

==================================================
CANDIDATE RESUME PROJECTS
==================================================

{resume_projects}

==================================================
JOB REQUIREMENTS
==================================================

{job_skills}
"""


def load_resume_skills() -> dict:
    """Load only enabled skill categories and individual skills."""
    raw_skills = docstore.read(SKILLS_FILE)

    if not isinstance(raw_skills, dict):
        raise ValueError("skills.json must contain a JSON object.")

    enabled_skills = {}

    for category, category_data in raw_skills.items():
        # Backward compatibility with the old format.
        if isinstance(category_data, list):
            enabled_skills[category] = [
                skill.strip()
                for skill in category_data
                if isinstance(skill, str) and skill.strip()
            ]
            continue

        if not isinstance(category_data, dict):
            continue

        # Skip the entire category when disabled.
        if category_data.get("enabled", True) is not True:
            continue

        skills = category_data.get("skills", [])

        if not isinstance(skills, list):
            continue

        category_skills = []

        for skill in skills:
            if not isinstance(skill, dict):
                continue

            # Skip an individually disabled skill.
            if skill.get("enabled", True) is not True:
                continue

            name = skill.get("name")

            if isinstance(name, str) and name.strip():
                category_skills.append(name.strip())

        enabled_skills[category] = category_skills

    return enabled_skills


def load_resume_projects() -> list:

    return docstore.read(PROJECTS_FILE)


def match_skills(job_requirements: dict) -> dict:

    resume_skills = load_resume_skills()
    resume_projects = load_resume_projects()

    prompt = SKILL_MATCH_PROMPT.format(
        resume_skills=json.dumps(
            resume_skills, ensure_ascii=False, separators=(",", ":")
        ),
        resume_projects=json.dumps(
            resume_projects, ensure_ascii=False, separators=(",", ":")
        ),
        job_skills=json.dumps(
            job_requirements, ensure_ascii=False, separators=(",", ":")
        )
    )

    result = generate_json("skill_match", prompt, max_output_tokens=1500)

    result.setdefault(
        "matching_skills",
        []
    )

    result.setdefault(
        "matching_cs_fundamentals",
        []
    )

    result.setdefault(
        "missing_skills",
        []
    )

    result.setdefault(
        "additional_resume_skills",
        []
    )

    result.setdefault(
        "match_percentage",
        0
    )

    result.setdefault(
        "recommendations",
        []
    )

    # AI sometimes returns "85%" or "85.0" — coerce to a clamped int.
    raw_score = result.get("match_percentage", 0)
    try:
        if isinstance(raw_score, str):
            raw_score = raw_score.strip().rstrip("%").strip()
        result["match_percentage"] = max(0, min(100, int(float(raw_score))))
    except (TypeError, ValueError):
        result["match_percentage"] = 0

    return result


# --------------------------------------------------
# Stage 2: evidence-linked matching
# --------------------------------------------------

PRIORITY_WEIGHT = {"mandatory": 3.0, "preferred": 2.0, "inferred": 1.0}
MATCH_STRENGTH = {"direct": 1.0, "transferable": 0.5, "partial": 0.35, "unknown": 0.0}


def names_of(requirement) -> list[str]:
    return [name for name in [requirement.term, *requirement.aliases] if name]


def mentions(record, names: list[str]) -> bool:
    text = " ".join([record.text, *record.technologies])
    return any(has_word(text, name) for name in names)


def semantic_match(job, snapshot, hints: dict, neighbours=None):
    """Match requirements to evidence IDs and return a validated report."""
    requirements = {requirement.id: requirement for requirement in job.requirements}
    records = {evidence.id: evidence for evidence in snapshot.contract.evidence}

    def check(answer):
        problems = []
        for match in answer["matches"]:
            if match["requirement_id"] not in requirements:
                problems.append("matches: unknown_requirement_id")
            if any(evidence_id not in records for evidence_id in match["evidence_ids"]):
                problems.append("matches: unknown_evidence_id")
            if match["match_type"] != "unknown" and not match["evidence_ids"]:
                problems.append("matches: match_without_evidence")
        if problems:
            raise ContractError(
                "Matching used unknown or missing IDs.", sorted(set(problems))
            )

    if requirements and records:
        data = {
            "requirements": [requirement.model_dump() for requirement in job.requirements],
            "evidence": [
                {"id": item.id, "type": item.source_type, "text": item.text}
                for item in records.values()
            ],
            "retrieval_hints": hints,
            "profile_type": snapshot.contract.profile_type,
        }
        import os
        from backend.ai import progress
        from backend.qito.semantic_context import complete_direct, shortlist

        related = {item.id: (item.entity_id, item.technologies) for item in records.values()}
        reduced = (shortlist(data, related, neighbours)
                   if os.getenv("QITO_SEMANTIC_FILTER", "0") == "1" else None)
        answer = None
        if reduced is not None:
            progress.metric({"kind": "semantic_pass", "provider": "qito", "task": "evidence_matching"})
            try:
                trial = generate_json(
                    "evidence_matching", data=reduced, max_output_tokens=4000, check=check
                )
                if complete_direct(trial, reduced) and all(
                    mentions(records[evidence_id], names_of(requirements[row["requirement_id"]]))
                    for row in trial["matches"]
                    for evidence_id in row["evidence_ids"]
                ):
                    answer = trial
            except ContractError:
                pass
            if answer is None:
                progress.metric({"kind": "semantic_fallback", "provider": "qito", "task": "evidence_matching"})
        if answer is None:
            answer = generate_json(
                "evidence_matching", data=data, max_output_tokens=4000, check=check
            )
    else:
        answer = {"matches": []}

    found = {}
    for item in answer["matches"]:
        requirement = requirements[item["requirement_id"]]
        kind = item["match_type"]
        evidence_ids = list(dict.fromkeys(item["evidence_ids"]))
        if (
            kind == "direct"
            and requirement.type == "skill"
            and requirement.term
            and not any(
                mentions(records[evidence_id], names_of(requirement))
                for evidence_id in evidence_ids
            )
        ):
            kind = "transferable"
            diagnostics.validation_failure("matching", ["direct_downgraded"])
        found[requirement.id] = Match(
            requirement_id=requirement.id,
            evidence_ids=evidence_ids if kind != "unknown" else [],
            match_type=kind,
            rationale=item["rationale"],
        )

    matches = [
        found.get(requirement.id)
        or Match(
            requirement_id=requirement.id,
            evidence_ids=[],
            match_type="unknown",
            rationale="No evidence found.",
        )
        for requirement in job.requirements
    ]
    gaps = [
        requirements[match.requirement_id].text
        for match in matches
        if match.match_type == "unknown"
    ]
    report = MatchReport(
        run_id=diagnostics.run_id(),
        provenance="evidence_matching",
        status="optimized",
        matches=matches,
        gaps=gaps,
    )
    check_references(report, set(requirements), set(records))
    return report, answer


def legacy_skill_match(job, report, snapshot, recommendations: list[str]) -> dict:
    """Adapt evidence-backed matches for existing API and scoring consumers."""
    by_id = {match.requirement_id: match for match in report.matches}
    pool = {
        name.casefold(): (category, name)
        for category, names in snapshot.skill_pool.items()
        for name in names
    }
    matching, fundamentals, missing, used = [], [], [], []
    got = total = 0.0

    for requirement in job.requirements:
        match = by_id[requirement.id]
        weight = PRIORITY_WEIGHT[requirement.priority]
        total += weight
        got += weight * MATCH_STRENGTH[match.match_type]
        label = requirement.term or requirement.text
        if match.match_type == "direct":
            is_fundamental = pool.get(label.casefold(), ("", ""))[0] == "cs_fundamentals"
            (fundamentals if is_fundamental else matching).append(label)
        elif requirement.priority != "inferred" and requirement.type == "skill":
            missing.append(label)
        for evidence in snapshot.contract.evidence:
            if evidence.id in match.evidence_ids:
                used += [
                    technology for technology in evidence.technologies
                    if technology.casefold() in pool
                ]

    return {
        "matching_skills": list(dict.fromkeys(matching)),
        "matching_cs_fundamentals": list(dict.fromkeys(fundamentals)),
        "missing_skills": list(dict.fromkeys(missing)),
        "additional_resume_skills": list(dict.fromkeys(used))[:10],
        "match_percentage": round(100 * got / total) if total else 0,
        "recommendations": recommendations,
    }
