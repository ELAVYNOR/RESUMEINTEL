# backend/ai/snapshot.py
"""One consistent copy of the candidate's records, with stable evidence IDs.

Contact details, name, date of birth, nationality and photos are never turned
into evidence, so they are never sent to the model.
"""
import copy
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from backend.ai import diagnostics
from backend.ai.contracts import CandidateSnapshot, EvidenceRecord
from backend.storage import docstore
from backend.utils.urls import clean_links

ROOT_DIR = Path(__file__).resolve().parents[2]
PERSONAL = ROOT_DIR / "data" / "personal"
PROJECTS_FILE = ROOT_DIR / "data" / "projects" / "projects.json"

SKILL_CATEGORIES = ("languages", "ai_ml", "security", "databases",
                    "cs_fundamentals", "tools", "cloud", "soft_skills")
# Which fields identify a record. Editing other fields keeps the same ID.
IDENTITY = {
    "project": ("title", "github"),
    "experience": ("company", "position", "role", "start_date"),
    "education": ("degree", "specialization", "college"),
    "certification": ("title", "issuer"),
    "achievement": ("title", "date"),
}
BUDGET = {"max_projects": 3, "min_projects": 1, "bullets_per_project": 3,
          "bullets_per_experience": 4, "bullet_max_words": 32,
          "summary_min_words": 25, "summary_max_words": 55, "max_certifications": 3,
          "max_achievements": 3}
LIMITS = {"max_projects": (0, 3), "min_projects": (0, 3), "bullets_per_project": (1, 3),
          "bullets_per_experience": (1, 4), "bullet_max_words": (12, 45),
          "summary_min_words": (10, 60), "summary_max_words": (20, 80),
          "max_certifications": (0, 6), "max_achievements": (0, 6)}


@dataclass
class Snapshot:
    contract: CandidateSnapshot
    entities: dict = field(default_factory=dict)    # id -> {type, record, evidence ids}
    skill_pool: dict = field(default_factory=dict)  # category -> enabled skill names
    budget: dict = field(default_factory=dict)
    excluded_titles: list = field(default_factory=list)  # never sent to the model

    def of_type(self, kind: str) -> list[str]:
        return [key for key, entity in self.entities.items() if entity["type"] == kind]

    def evidence(self, entity_id: str | None = None) -> list[EvidenceRecord]:
        return [e for e in self.contract.evidence
                if entity_id is None or e.entity_id == entity_id]

    def evidence_ids(self, entity_id: str | None = None) -> set[str]:
        return {e.id for e in self.evidence(entity_id)}

    def text_of(self, entity_id: str) -> str:
        return " ".join(e.text for e in self.evidence(entity_id))


def restore_certifications(records: list, snapshot: "Snapshot") -> list:
    """Restore saved certificate records without trusting draft URLs."""
    free = [snapshot.entities[entity_id]["record"]
            for entity_id in snapshot.of_type("certification")]

    def facts(record):
        return {key: value for key, value in record.items() if key != "credential_url"}

    result = []
    for record in records or []:
        matches = [saved for saved in free if saved == record] or [
            saved for saved in free if facts(saved) == facts(record)
        ]
        if not matches:
            continue
        if any(saved.get("credential_url") != matches[0].get("credential_url")
               for saved in matches):
            result.append(facts(record))
            continue
        free.remove(matches[0])
        result.append(copy.deepcopy(matches[0]))
    return result


def _hash(value) -> str:
    text = json.dumps(value, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]


def _list(value) -> list[str]:
    if isinstance(value, str):
        value = value.replace("\n", ",").split(",")
    elif not isinstance(value, list):
        value = []
    return [str(v).strip() for v in value or [] if str(v).strip()]


def _lines(value) -> list[str]:
    if isinstance(value, str):
        value = value.split("\n")
    return [str(v).strip() for v in value or [] if str(v).strip()]


MANAGEMENT_FIELDS = ("id", "enabled", "excluded", "version", "eligible")


def is_eligible(record) -> bool:
    """Whether a saved record may be used for a generated resume."""
    return (isinstance(record, dict) and record.get("enabled", True) is True
            and record.get("excluded") is not True)


def eligible_projects(records) -> list[dict]:
    """Copies of selected projects without selection or API metadata."""
    return [{key: copy.deepcopy(value) for key, value in record.items()
             if key not in MANAGEMENT_FIELDS}
            for record in records or []
            if is_eligible(record) and str(record.get("title") or "").strip()]


def _title_names(title: str) -> set[str]:
    full = title.strip().casefold()
    short = re.split(r"\s+[–—|:-]\s+|:\s+", full)[0].strip()
    return {name for name in (full, short) if name}


def names_excluded_project(text: str, snapshot: "Snapshot") -> bool:
    """Detect an unselected project title in saved or generated free text."""
    allowed = set()
    for entity_id in snapshot.of_type("project"):
        allowed.update(_title_names(str(snapshot.entities[entity_id]["record"].get("title", ""))))
    lowered = str(text or "").casefold()
    return any(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", lowered)
               for title in snapshot.excluded_titles
               for name in _title_names(title) - allowed)


def enabled_skills(raw: dict) -> dict:
    result = {}
    for category in SKILL_CATEGORIES:
        data = (raw or {}).get(category)
        if isinstance(data, dict):
            if data.get("enabled", True) is not True:
                continue
            data = data.get("skills", [])
        names = []
        for skill in data or []:
            if isinstance(skill, dict):
                if skill.get("enabled", True) is not True:
                    continue
                skill = skill.get("name")
            if isinstance(skill, str) and skill.strip():
                names.append(skill.strip())
        if names:
            result[category] = list(dict.fromkeys(names))
    return result


def layout_budget(preferences: dict, profile_type: str, has_experience: bool = True) -> dict:
    """Defaults, then preferences.json "layout" values, kept within template limits."""
    budget = dict(BUDGET)
    if profile_type == "experienced" and has_experience:    # room for work history
        budget["max_projects"] = 2
    for name, value in ((preferences or {}).get("layout") or {}).items():
        if name in budget and isinstance(value, int):
            low, high = LIMITS[name]
            budget[name] = max(low, min(high, value))
    budget["min_projects"] = min(budget["min_projects"], budget["max_projects"])
    return budget


def _record_fields(kind: str, record: dict):
    """(field path, factual text, technologies, verified metric)."""
    technologies = _list(record.get("technologies"))
    if kind == "project":
        yield "title", str(record.get("title", "")), technologies, None
        for i, line in enumerate(_lines(record.get("highlights"))):
            yield f"highlights.{i}", line, technologies, None
        for i, line in enumerate(_lines(record.get("description"))):
            yield f"description.{i}", line, technologies, None
        for i, line in enumerate(_lines(record.get("metrics"))):
            yield f"metrics.{i}", line, technologies, line
        if record.get("architecture"):
            yield "architecture", str(record["architecture"]), technologies, None
    elif kind == "experience":
        role = record.get("position") or record.get("role") or ""
        yield "position", f"{role} at {record.get('company', '')}", technologies, None
        for i, line in enumerate(_lines(record.get("responsibilities"))):
            yield f"responsibilities.{i}", line, technologies, None
    else:
        names = {"education": ("degree", "specialization", "college", "end_date", "cgpa"),
                 "certification": ("title", "issuer", "issue_date"),
                 "achievement": ("title", "description", "date")}[kind]
        parts = [f"{n}: {record[n]}" for n in names if record.get(n)]
        if parts:
            yield "record", "; ".join(parts), [], None
    if technologies and kind in ("project", "experience"):
        yield "technologies", "Technologies: " + ", ".join(technologies), technologies, None


def build_snapshot(profile_type: str = "fresher") -> Snapshot:
    """Read the current user's records once. Excluded records are left out."""
    personal = docstore.read_all_personal()
    saved_projects = docstore.read(PROJECTS_FILE) or []
    projects = [clean_links(record) for record in eligible_projects(saved_projects)]
    preferences = docstore.read(PERSONAL / "preferences.json") or {}
    pool = enabled_skills(personal.get("skills") or {})

    entities, evidence, immutable = {}, [], {}

    def add(entity_id, kind, record, fields):
        revision = _hash(record)
        ids = []
        for path, text, technologies, metric in fields:
            item = EvidenceRecord(
                id=f"{entity_id}.{path}", source_type=kind, entity_id=entity_id,
                field_path=path, text=text, technologies=technologies,
                verified_metric=metric, revision=revision)
            evidence.append(item)
            ids.append(item.id)
        entities[entity_id] = {"type": kind, "record": copy.deepcopy(record), "evidence": ids}

    groups = {"project": projects, "experience": personal.get("experience"),
              "education": personal.get("education"),
              "certification": personal.get("certifications"),
              "achievement": personal.get("achievements")}
    for kind, records in groups.items():
        for record in records or []:
            if not is_eligible(record):
                continue
            base = f"{kind}-{_hash([record.get(n) for n in IDENTITY[kind]])}"
            entity_id, copy_number = base, 2
            while entity_id in entities:        # two records with the same identity
                entity_id, copy_number = f"{base}-{copy_number}", copy_number + 1
            add(entity_id, kind, record, _record_fields(kind, record))
            if kind in ("experience", "education", "certification"):
                immutable[entity_id] = {
                    k: v for k, v in record.items()
                    if k not in ("responsibilities", "highlights", "technologies")}

    for category, names in pool.items():
        add(f"skill-{category}", "skill", {"category": category, "skills": names},
            ((f"{i}", name, [name], None) for i, name in enumerate(names)))

    profile = personal.get("profile") or {}
    safe = {k: profile.get(k) for k in
            ("professional_title", "career_level", "years_of_experience") if profile.get(k)}
    if safe:
        add("profile", "profile", safe,
            ((k, f"{k.replace('_', ' ')}: {v}", [], None) for k, v in safe.items()))

    revision = _hash([personal, saved_projects, preferences])
    contract = CandidateSnapshot(
        run_id=diagnostics.run_id(), provenance="snapshot", status="optimized",
        user_scope=docstore.user_tag(), revision=revision, profile_type=profile_type,
        preferences=preferences, immutable_facts=immutable, evidence=evidence)
    has_experience = any(e["type"] == "experience" for e in entities.values())
    budget = layout_budget(preferences, profile_type, has_experience)
    if not has_experience and not any(e["type"] == "project" for e in entities.values()):
        # A thin profile gets a shorter summary instead of filler.
        budget["summary_min_words"] = min(budget["summary_min_words"], 12)
    excluded = [str(record.get("title") or "").strip() for record in saved_projects
                if isinstance(record, dict) and not is_eligible(record)]
    return Snapshot(contract, entities, pool, budget, [title for title in excluded if title])