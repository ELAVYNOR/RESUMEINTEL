# backend/ai/contracts.py
"""Versioned contracts shared by all six stages.

Unknown fields, missing fields, wrong enum values and non-finite numbers are
rejected. Evidence IDs stay internal and are never printed on the resume.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"
# Search aids are used for retrieval only; do not burden writers or reviewers with them.
RETRIEVAL_ONLY = {"requirements": {"__all__": {"queries", "source_types"}}}

Status = Literal["optimized", "partial", "fallback", "failed", "canceled"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class StageOutput(Contract):
    schema_version: str = SCHEMA_VERSION
    run_id: str = Field(min_length=1)
    provenance: str = Field(min_length=1, description="Stage or model that produced it.")
    status: Status


class EvidenceRecord(Contract):
    id: str = Field(min_length=1)
    source_type: Literal["profile", "skill", "experience", "education",
                         "certification", "achievement", "project"]
    entity_id: str = Field(min_length=1)
    field_path: str
    text: str
    technologies: list[str] = Field(default_factory=list)
    verified_metric: str | None = None
    revision: str


class CandidateSnapshot(StageOutput):
    user_scope: str
    revision: str
    profile_type: Literal["fresher", "experienced"]
    preferences: dict
    immutable_facts: dict
    evidence: list[EvidenceRecord]


class Requirement(Contract):
    id: str = Field(min_length=1)
    text: str
    priority: Literal["mandatory", "preferred", "inferred"]
    type: str
    term: str = ""
    aliases: list[str] = Field(default_factory=list)
    queries: list[str] = Field(default_factory=list)
    source_types: list[str] = Field(default_factory=list)
    rationale: str = ""
    uncertain: bool = False


class JobAnalysis(StageOutput):
    role: str
    level: str
    domain: str
    requirements: list[Requirement]
    responsibilities: list[str]
    preferences: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)


class Match(Contract):
    requirement_id: str
    evidence_ids: list[str]
    match_type: Literal["direct", "transferable", "partial", "unknown"]
    rationale: str


class MatchReport(StageOutput):
    matches: list[Match]
    gaps: list[str] = Field(default_factory=list)


class ResumePlan(StageOutput):
    target_positioning: str
    section_order: list[str]
    selected_entity_ids: list[str]
    evidence_ids: list[str]
    keyword_mapping: dict[str, list[str]]
    layout_budget: dict[str, int]


class ResumeDraft(StageOutput):
    draft_id: str
    parent_id: str | None = None
    headline: str
    summary: str
    skills: dict[str, list[str]]
    experience: list[dict]
    projects: list[dict]
    education: list[dict]
    certifications: list[dict]
    achievements: list[dict]
    claim_evidence: dict[str, list[str]]


class Finding(Contract):
    severity: Literal["blocker", "major", "minor"]
    item_id: str
    rationale: str
    action: str
    evidence_ids: list[str] = Field(default_factory=list)
    category: Literal["factual", "presentation", "candidate_gap"] = "presentation"


class ReviewReport(StageOutput):
    reviewer: str
    rubric_version: str
    draft_id: str
    evidence_hash: str = ""
    score: float | None = Field(default=None, ge=0, le=100)
    dimension_scores: dict[str, float] = Field(default_factory=dict)
    findings: list[Finding] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    verdict: str = ""


class RunResult(StageOutput):
    selected_draft_id: str | None
    reviews: list[ReviewReport] = Field(default_factory=list)
    iterations: int = Field(ge=0)
    provider: str
    model: str
    skill_versions: dict[str, str]
    latency_ms: float | None = None
    token_usage: list[dict] = Field(default_factory=list)
    unresolved: list[str] = Field(default_factory=list)
    stopping_reason: str = ""
    history: list[dict] = Field(default_factory=list)


def check_references(report: MatchReport, requirement_ids: set, evidence_ids: set) -> None:
    """Reject IDs that do not exist in the current analysis and snapshot."""
    unknown = [m.requirement_id for m in report.matches if m.requirement_id not in requirement_ids]
    unknown += [e for m in report.matches for e in m.evidence_ids if e not in evidence_ids]
    if unknown:
        raise ValueError("Unknown IDs: " + ", ".join(sorted(set(unknown))))
