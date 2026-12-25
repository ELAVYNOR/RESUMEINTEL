"""Task-aware reasoning settings, sent only where the capability is documented."""
import re

MECHANICAL = frozenset({"title_profile"})
QUALITY = frozenset({
    "job_analysis", "evidence_matching", "skill_match", "resume_planning", "resume_drafting",
    "draft_audit", "ats_review", "hr_review", "technical_review", "draft_revision",
    "draft_decision", "final_review", "layout_review",
})
_ORDER = ("none", "minimal", "low", "medium", "high", "xhigh", "max")


def task_class(task: str) -> str:
    if task in MECHANICAL:
        return "mechanical"
    return "quality" if task in QUALITY else "standard"


def openrouter_effort(task: str, info: dict, configured: str, explicit: bool) -> str:
    supported = info.get("supported")
    if explicit:
        return configured if supported is None or "reasoning" in supported else ""
    if not supported or "reasoning" not in supported:
        return ""
    want = "medium" if task_class(task) == "quality" else "low"
    efforts = info.get("efforts")
    if efforts is None:
        return want
    usable = [e for e in efforts if e in _ORDER and e != "none"]
    if not usable:
        return ""
    rank = _ORDER.index(want)
    return min(usable, key=lambda e: (abs(_ORDER.index(e) - rank), -_ORDER.index(e)))


def meta_effort(task: str, configured: str, documented_api: bool) -> str:
    if configured:
        return configured
    return "low" if documented_api and task_class(task) == "mechanical" else ""


def gemini_thinking(task: str, model: str) -> str:
    if task_class(task) != "mechanical":
        return ""
    name = model.lower().removeprefix("models/")
    if re.match(r"gemini-2\.5-flash(?!.*image)", name):
        return "off"
    if re.match(r"gemini-3(\.\d+)?-(?!.*image)", name):
        return "low"
    return ""
