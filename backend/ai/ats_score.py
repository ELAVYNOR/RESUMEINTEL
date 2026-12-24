# backend/ai/ats_score.py
def _coerce_score(value) -> int:
    try:
        if isinstance(value, str):
            value = value.strip().rstrip("%").strip()
        return max(0, min(100, int(float(value))))
    except (TypeError, ValueError):
        return 0


def calculate_ats_score(
    skill_match: dict,
    project_ranking: dict,
):
    """
    Calculate ATS score.

    Weightage:
    - Skill Match : 45%
    - Project Match : 45%
    - Resume Completeness Bonus : 10%
    """

    skill_score = _coerce_score((skill_match or {}).get("match_percentage", 0))

    projects = (project_ranking or {}).get("top_projects", [])

    coverage = (project_ranking or {}).get("coverage")
    if coverage is not None:      # share of job requirements the shown projects cover
        project_score = _coerce_score(coverage)
    elif projects:
        project_score = round(
            sum(_coerce_score(project.get("score", 0)) for project in projects)
            / len(projects)
        )
    else:
        project_score = 0

    # Bonus for strong profile
    bonus = 0

    if skill_score >= 70:
        bonus += 5

    if project_score >= 80:
        bonus += 5

    ats_score = round(
        (skill_score * 0.45)
        + (project_score * 0.45)
        + bonus
    )

    ats_score = min(100, ats_score)

    return {
        "ats_score": ats_score,
        "skill_score": skill_score,
        "project_score": project_score,
    }

# --- Stage 4: versioned review rubrics; totals are calculated here, not by the model ---
RUBRIC_VERSION = "1.0"
RUBRICS = {
    "ats": {"mandatory_coverage": 35, "preferred_coverage": 15, "evidence_alignment": 20,
            "structure": 20, "natural_terminology": 10},
    "hr": {"relevance": 20, "summary": 10, "skills": 10, "projects": 15, "experience": 15,
           "language": 10, "readability": 10, "credibility": 10},
    "technical": {"relevance": 25, "technical_correctness": 25, "implementation_depth": 20,
                  "contribution_clarity": 20, "communication": 10},
}


def weighted_score(dimensions: dict, rubric: str, not_applicable: set):
    """(total or None, used dimensions). A missing applicable dimension gives None."""
    weights = {k: w for k, w in RUBRICS[rubric].items() if k not in not_applicable}
    used = {k: float(dimensions[k]) for k in weights if k in dimensions}
    if not weights or len(used) != len(weights):
        return None, used
    total = sum(weights[k] * max(0.0, min(100.0, used[k])) for k in weights)
    return round(total / sum(weights.values()), 1), used
