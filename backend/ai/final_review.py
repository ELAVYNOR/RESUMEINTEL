# backend/ai/final_review.py
"""Stage 6: check, review and if needed correct the rendered resume.

The backend, not the model, sets identifiers and the verification status.
A correction is a transaction: it is rendered and reviewed as a candidate and
committed only when nothing gets worse; otherwise the previous files return.
"""
import copy
import hashlib
import json
import os
import re
import shutil
import tempfile
from collections.abc import Set as AbstractSet
from functools import partial
from pathlib import Path

from backend.ai import budget, compare, diagnostics, improver, progress, reviewers
from backend.ai.analyzer import active_provider, provider_status, supports_vision
from backend.ai.ats_score import RUBRIC_VERSION
from backend.ai.contracts import RETRIEVAL_ONLY, JobAnalysis, MatchReport
from backend.ai.json_contract import ContractError
from backend.ai.keyword_guard import has_word
from backend.ai.llm import _settings, generate_json
from backend.ai.matcher import names_of
from backend.ai.resume_optimizer import allow_confirmed
from backend.ai.skill_registry import registry
from backend.ai.snapshot import build_snapshot, restore_certifications
from backend.data.personal_loader import load_personal_data
from backend.generator import page_image, pdf_verify
from backend.qito import scheduler
from backend.qito.response_cache import VALIDATOR_VERSION
from backend.storage import docstore
from backend.utils.urls import clean_links

PRIVATE = page_image.PRIVATE
MAX_LAYOUT_LEVEL = 2
CHECK_CATEGORY = {
    "one_page": "content", "font_legible": "content", "within_bounds": "layout",
    "links": "template", "certificate_links": "template",
    "preview_matches_pdf": "extraction", "reading_order": "extraction",
    "text_extraction": "extraction", "a4_size": "infrastructure",
    "photo_loaded": "infrastructure",
}
CONTENT_WORDS = r"shorten|too long|too much|dense|density|crowded|wording|reduce (the )?text"


def score_tolerance() -> float:
    """RESUME_SCORE_TOLERANCE: points a reviewer score may drop on a correction."""
    try:
        return max(0.0, min(10.0, float(os.getenv("RESUME_SCORE_TOLERANCE", "2"))))
    except ValueError:
        return 2.0


def fingerprint(value) -> str:
    """Canonical SHA-256 of content plus everything that shaped the review of it."""
    provider = active_provider()
    text = json.dumps({
        "content": value, "rubric": RUBRIC_VERSION, "skills": registry.fingerprint(),
        "provider": provider, "model": provider_status()[provider]["model"],
        "settings": _settings(provider), "validator": VALIDATOR_VERSION,
    }, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def redact(text: str, header: dict) -> str:
    for key in PRIVATE:
        value = str(header.get(key) or "").strip()
        if len(value) > 2:
            text = re.sub(re.escape(value), "[redacted]", text, flags=re.I)
    return re.sub(r"\S+@\S+|https?://\S+|\+?\d[\d\s-]{8,}\d", "[redacted]", text)


def _budget(calls: int) -> bool:
    progress.check()
    return budget.available(calls)


def _ask(task: str, data: dict, evidence: AbstractSet[str] = frozenset(),
         image: bytes | None = None):
    """One validated review, or None when it is unavailable."""
    if not _budget(1):
        diagnostics.partial(task, budget.exhausted(1))
        return None

    def check(answer):
        problems = [k for k in ("artifact_id", "content_hash", "variant", "draft_version")
                    if k in data and (k in answer or k != "variant") and answer.get(k) != data[k]]
        for finding in answer.get("findings", []):
            if not set(finding.get("evidence_ids") or []) <= evidence:
                problems.append("unknown_evidence_id")
        if problems:
            raise ContractError("The review does not match this artifact.", problems)

    progress.emit(task)
    try:
        answer = generate_json(task, data=data, max_output_tokens=2500, check=check,
                               **({"image": image} if image else {}))
    except budget.BudgetExhausted:
        raise
    except Exception as error:
        diagnostics.partial(task, f"review unavailable ({type(error).__name__})")
        answer = None
    progress.emit(task, "done" if answer else "failed")
    return answer


def fitted_draft(draft: dict, text: str, ids: dict | None = None,
                 headings: list | None = None) -> dict:
    """The approved draft reduced to what really is in the PDF."""
    return compare.fitted_draft(draft, text, ids, headings)


def extracted_coverage(job: JobAnalysis, text: str) -> dict:
    """ATS keyword coverage measured on the extracted PDF text."""
    result = {}
    for priority in ("mandatory", "preferred"):
        group = [r for r in job.requirements if r.priority == priority and r.term]
        if group:
            shown = [r for r in group if any(has_word(text, n) for n in names_of(r))]
            result[priority] = {"score": round(100 * len(shown) / len(group), 1),
                                "not_in_pdf": [r.term for r in group if r not in shown]}
    return result


def _materials(context: dict):
    key = (context["profile_type"], tuple(context["confirmed"]))
    memo = context.setdefault("_materials", {})
    if key not in memo:
        memo[key] = _build_materials(context)
    return memo[key]


def _build_materials(context: dict):
    job = JobAnalysis.model_validate(context["job"])
    report = MatchReport.model_validate(context["report"])
    snapshot = (copy.deepcopy(context["snapshot"]) if context.get("snapshot")
                else build_snapshot(context["profile_type"]))
    allow_confirmed(snapshot, context["confirmed"])
    return job, report, snapshot


def _profile_header() -> dict:
    """Authoritative saved name and contact facts."""
    personal = load_personal_data()
    return clean_links({**(personal.get("profile") or {}), **(personal.get("contact") or {})})


def _entity_ids(draft: dict, snapshot) -> dict:
    return {
        "experience": reviewers.entity_ids(draft.get("experience") or [], "experience",
                                           snapshot, ("highlights",)),
        "education": reviewers.entity_ids(draft.get("education") or [], "education",
                                          snapshot, ()),
        "certifications": reviewers.entity_ids(draft.get("certifications") or [],
                                               "certification", snapshot, ()),
        "achievements": reviewers.entity_ids(draft.get("achievements") or [], "achievement",
                                             snapshot, ("description",)),
    }


def score_set(scores: dict, content_hash, draft_version, rubric_version, **more) -> dict:
    """A labelled score set. A missing score stays None and is marked unavailable."""
    values = {n: (scores or {}).get(n) for n in reviewers.SCORERS}
    return {"content_hash": content_hash, "draft_version": draft_version,
            "reviewers": list(reviewers.SCORERS), "rubric_version": rubric_version,
            "available": all(v is not None for v in values.values()),
            "scores": {n: {"score": v, "available": v is not None} for n, v in values.items()},
            **more}


def _earlier_scores(context: dict) -> dict:
    review = context.get("review") or {}
    versions = review.get("versions") or []
    picked = {"initial": versions[0] if versions else None,
              "selected": next((v for v in versions if v.get("selected")), None)}
    return {name: score_set(v["scores"], v.get("content_hash"), v.get("draft_id"),
                            review.get("rubric_version")) if v else None
            for name, v in picked.items()}


def aggregate(checks: dict, actionable: bool) -> str:
    """verified only when every applicable check ran and passed."""
    if checks.get("deterministic") == "fail" or checks.get("evidence") == "fail":
        return "failed"
    if actionable or "fail" in checks.values():
        return "needs_revision"
    return "limited" if "unavailable" in checks.values() else "verified"


def _combine(values: list) -> str:
    for state in ("fail", "unavailable", "pass"):
        if state in values:
            return state
    return "not_applicable" if values else "unavailable"


def layout_issues(entries: list) -> list:
    """Deterministic failures and layout findings, each with a correction type."""
    issues = []
    for entry in entries:
        for check in pdf_verify.failed(entry):
            issues.append({"variant": entry["variant"], "category": CHECK_CATEGORY.get(
                check["name"], "layout"), "section": "", "severity": "blocker",
                "source": "measured", "evidence": f"{check['name']}: {check['evidence']}",
                "correction": f"Fix the failed check {check['name']}."})
        for finding in (entry.get("layout_review") or {}).get("findings", []):
            if finding["severity"] == "minor":
                continue
            category = finding.get("type") or (
                "content" if re.search(CONTENT_WORDS, finding["correction"], re.I) else "layout")
            issues.append({"variant": entry["variant"], "category": category,
                           "section": finding["section"].casefold(),
                           "severity": finding["severity"], "source": "review",
                           "evidence": finding["evidence"],
                           "correction": finding["correction"]})
    return issues


def _parallel(jobs: dict, stages: dict | None = None) -> dict:
    """Run independent reviews; a failed check is unavailable, not a pass."""
    if not jobs:
        return {}
    labels = {f"{key[0] if isinstance(key, tuple) else key}-{n}": key
              for n, key in enumerate(jobs)}
    outcomes = scheduler.run_all(
        {label: jobs[key] for label, key in labels.items()},
        stages={label: (stages or {}).get(key) for label, key in labels.items()})
    result = {}
    for label, outcome in outcomes.items():
        if not outcome.ok:
            diagnostics.partial(label.rsplit("-", 1)[0],
                                f"review unavailable ({type(outcome.error).__name__})")
        result[labels[label]] = outcome.value
    return result


def _recheck(draft: dict, job, report, snapshot, analysis: dict) -> dict:
    reports = reviewers.review_draft(draft, job, report, snapshot, analysis)
    return {
        "scores": {name: reports[name].score for name in reviewers.SCORERS},
        "evidence": reports["evidence"].status,
        "rubric_version": RUBRIC_VERSION,
        "blockers": [f.rationale for f in reviewers.blockers(reports)],
    }


def _layout(data: dict, image) -> tuple:
    return _ask("layout_review", data, image=image), bool(image)


def _inspect(resume, context: dict, variants: list, seen: dict) -> dict:
    draft = context["draft"]
    job, report, snapshot = _materials(context)
    evidence = [{"id": e.id, "text": e.text} for e in snapshot.contract.evidence]
    ids = {e["id"] for e in evidence}
    records = _entity_ids(draft, snapshot)
    header = _profile_header()
    fresher = context["profile_type"] != "experienced"
    base = fingerprint([docstore.user_tag(), context["job"], context["report"],
                        context.get("analysis"), context["profile_type"],
                        context["confirmed"], context["findings"],
                        reviewers.evidence_hash(snapshot)])
    vision = supports_vision()

    out, corrections, states = [], [], {k: [] for k in
                                        ("deterministic", "evidence", "content_review",
                                         "visual_review")}
    revise = False
    prepared, jobs = [], {}
    for variant in variants:
        progress.emit("pdf_verification", message=variant["name"])
        checked = pdf_verify.verify(variant["pdf"], variant["measure"], variant["photo"])
        text = checked.pop("text")
        headings = variant["measure"].get("headings", [])
        fitted = fitted_draft(draft, text, records, headings)
        sha = checked["sha256"]
        content = improver.content_hash(fitted)
        html = Path(variant["html"]).read_text(encoding="utf-8") if variant.get("html") else ""
        fit_report = compare.reconcile(draft, resume, header, html, text, headings,
                                       variant["removed"], fresher, records) if html else []
        entry = {"variant": variant["name"], "artifact_id": sha, "content_hash": content,
                 "draft_version": fitted["draft_id"], "removed": variant["removed"],
                 "min_font_pt": variant["measure"].get("min_font_pt"),
                 "coverage": extracted_coverage(job, text), "fit_report": fit_report,
                 "differences": compare.defects(fit_report), **checked}
        states["deterministic"].append(
            "fail" if pdf_verify.failed(checked) or entry["differences"] or not html else "pass")

        # Reviewer scores belong to content, so identical content is scored once.
        recheck_key = ("recheck", content, base)
        if recheck_key not in seen and recheck_key not in jobs:
            if _budget(4):
                jobs[recheck_key] = partial(
                    _recheck, fitted, job, report, snapshot, context["analysis"])
            else:
                seen[recheck_key] = None
                diagnostics.partial("final_recheck", budget.exhausted(4))

        # Layout judgments are bound to this exact file and are never shared.
        layout_key = ("layout", sha, variant["name"], content, base)
        if layout_key not in seen and layout_key not in jobs:
            image = page_image.masked_page_png(variant["pdf"], header) if vision else None
            jobs[layout_key] = partial(_layout, {
                "artifact_id": sha, "variant": variant["name"], "content_hash": content,
                "page_count": checked["page_count"], "page_size": list(checked["page_size"]),
                "checks": checked["checks"], "min_font_pt": variant["measure"]["min_font_pt"],
                "sections": headings, "removed": variant["removed"],
                "fit_report": fit_report, "image_attached": bool(image),
                "extracted_text": redact(text, header)}, image)

        final_key = ("final", sha, variant["name"], content, fitted["draft_id"], base)
        if final_key not in seen and final_key not in jobs:
            jobs[final_key] = partial(_ask, "final_review", {
                "artifact_id": sha, "draft_version": fitted["draft_id"],
                "content_hash": content,
                "approved": [{k: i[k] for k in ("item_id", "section", "text", "evidence_ids")}
                             for i in reviewers.review_items(draft, snapshot)],
                "records": {name: draft.get(name) or [] for name in
                            ("education", "certifications", "achievements")},
                "extracted_text": redact(text, header),
                "job": job.model_dump(include={"role", "level", "requirements"},
                                      exclude=RETRIEVAL_ONLY),
                "evidence": evidence, "layout_checks": checked["checks"],
                "removed": variant["removed"], "fit_report": fit_report,
                "prior_findings": context["findings"]}, ids)
        prepared.append((entry, recheck_key, layout_key, final_key))

    results = _parallel(
        jobs, {key: "layout_review" if key[0] == "layout" else "final_review"
               for key in jobs if key[0] != "recheck"})
    for key, value in results.items():
        if key[0] == "layout" and value is None:
            results[key] = (None, vision)
    seen.update(results)

    # Merge in variant order, independent of which reviewer finishes first.
    for entry, recheck_key, layout_key, final_key in prepared:
        recheck = entry["recheck"] = seen[recheck_key]
        entry["final_scores"] = (recheck or {}).get("scores", {})
        entry["score_set"] = score_set(entry["final_scores"], entry["content_hash"],
                                       entry["draft_version"], RUBRIC_VERSION,
                                       variant=entry["variant"],
                                       artifact_id=entry["artifact_id"])
        if recheck and recheck["blockers"]:
            states["evidence"].append("fail")
        else:
            states["evidence"].append(
                "pass" if recheck and recheck["evidence"] == "optimized" else "unavailable")

        layout, saw_image = seen[layout_key]
        entry["layout_review"] = layout
        if not vision:
            visual, why = "unavailable", "the configured model has no image input"
        elif not saw_image:
            visual, why = "unavailable", "the page image could not be masked safely"
        elif not layout or layout["status"] == "limited" or any(
                "visual" in u.casefold() for u in layout["unavailable_checks"]):
            visual, why = "unavailable", "the image review did not complete"
        else:
            visual = "fail" if layout["status"] == "revise" else "pass"
            why = ""
        entry["visual_review"] = {"status": visual, "reason": why}
        states["visual_review"].append(visual)
        revise = revise or bool(layout and layout["status"] == "revise")

        final = entry["final_review"] = seen[final_key]
        if not final or final["status"] == "limited":
            states["content_review"].append("unavailable")
        elif final["status"] == "revise":
            states["content_review"].append("fail")
            revise = True
            corrections += [f for f in final["findings"] if f["severity"] != "minor"]
        else:
            states["content_review"].append("pass")
        if not layout:
            states["content_review"].append("unavailable")
        out.append(entry)

    for key, value in results.items():
        if (value is None or (key[0] == "layout" and value[0] is None)
                or (key[0] == "recheck" and
                    (value["evidence"] != "optimized" or None in value["scores"].values()))):
            seen.pop(key, None)

    checks = {name: _combine(values) for name, values in states.items()}
    title = context.get("title_check") or {}
    status = aggregate(checks, revise or title.get("status") == "unsupported")
    return {"status": status, "checks": checks, "variants": out, "corrections": corrections,
            "layout_issues": layout_issues(out), "title_check": title,
            "unavailable_checks": [f"{name.replace('_', ' ')}" for name, value in checks.items()
                                   if value == "unavailable"]}


def _section_items(items: list, section: str) -> list:
    """The longest editable bullets of the section a layout finding names."""
    bullets = [i for i in items if ".bullet." in i["item_id"]]
    matched = [i for i in bullets if i["section"][:6] in section] or bullets
    return sorted(matched, key=lambda i: len(i["text"]), reverse=True)[:3]


def content_findings(context: dict, outcome: dict) -> list:
    """(reviewer, item_id, instruction) for the writer."""
    _, _, snapshot = _materials(context)
    items = reviewers.review_items(context["draft"], snapshot)
    result = [("hr", f["item_id"], f["correction"]) for f in outcome["corrections"]]
    for issue in outcome["layout_issues"]:
        if issue["category"] == "content":
            result += [("layout", i["item_id"],
                        f"{issue['correction']} Keep every fact and its evidence.")
                       for i in _section_items(items, issue["section"])]
    return list(dict.fromkeys(result))


def _correct(context: dict, findings: list) -> dict | None:
    """One bounded writer edit. Returns a candidate draft; nothing is committed."""
    job, _, snapshot = _materials(context)
    draft = context["draft"]
    items = reviewers.review_items(draft, snapshot)
    reports = {}
    for name in (*reviewers.SCORERS, "layout"):
        reports[name] = reviewers._report(name, draft, "optimized", [
            {"severity": "major", "item_id": item_id, "rationale": text, "action": text}
            for reviewer, item_id, text in findings if reviewer == name])
    progress.emit("final_correction", revision=1)
    try:
        new, _ = improver.revise({"draft": draft, "items": items, "reports": reports},
                                 job, snapshot, context["analysis"])
    except budget.BudgetExhausted:
        raise
    except Exception as error:
        diagnostics.partial("final_correction", f"unavailable ({type(error).__name__})")
        return None
    return new


def apply_draft(resume, draft: dict, context: dict):
    """A copy of the resume carrying exactly the draft's selection, order and text."""
    _, _, snapshot = _materials(context)
    new = resume.model_copy(deep=True)
    if not context["target_title"] and draft.get("headline"):
        new.header["professional_title"] = draft["headline"]
    new.summary["content"] = draft["summary"]
    new.skills = copy.deepcopy(draft["skills"])
    existing = {p.get("id"): p for p in resume.projects}
    project_ids = set(snapshot.of_type("project"))
    new.projects = [copy.deepcopy({
        **snapshot.entities[p["id"]]["record"],
        **existing.get(p.get("id"), {}), **p}) for p in draft["projects"]
        if p.get("id") in project_ids][:3]
    for name in ("experience", "education", "certifications", "achievements"):
        if name in draft:
            setattr(new, name, copy.deepcopy(draft[name]))
    new.certifications = restore_certifications(new.certifications, snapshot)
    return new


def _evidence_used(outcome: dict, draft: dict) -> set:
    return {e for ids in draft.get("claim_evidence", {}).values() for e in ids}


def regression(old: dict, new: dict, old_draft: dict, new_draft: dict) -> str:
    """Why the candidate must be rejected, or "" to accept it."""
    old_entries = {e["variant"]: e for e in old["variants"]}
    if set(old_entries) != {e["variant"] for e in new["variants"]}:
        return "a variant is missing"
    tolerance = score_tolerance()
    had_blockers = old["checks"].get("evidence") == "fail"
    for entry in new["variants"]:
        before = old_entries[entry["variant"]]
        name = entry["variant"]
        failed = {c["name"] for c in pdf_verify.failed(entry)}
        if failed - {c["name"] for c in pdf_verify.failed(before)}:
            return f"{name}: new failed checks {', '.join(sorted(failed))}"
        known = {(d["section"], d["item_id"], d["reason"], d["expected"])
                 for d in before["fit_report"] if d["material"]}
        fresh = [d for d in entry["fit_report"] if d["material"]
                 and (d["section"], d["item_id"], d["reason"], d["expected"]) not in known]
        lost_count = sum(bool(r.get("material")) for r in entry["removed"]) > sum(
            bool(r.get("material")) for r in before["removed"])
        if lost_count or any(d["disposition"] == "defect" for d in fresh):
            return f"{name}: new material omission or change"
        if (entry.get("min_font_pt") or 0) < (before.get("min_font_pt") or 0) - 0.5:
            return f"{name}: text became smaller"
        old_check, new_check = before.get("recheck"), entry.get("recheck")
        if before["content_hash"] == entry["content_hash"]:
            continue
        if not old_check or not new_check:
            return f"{name}: reviewer reports unavailable"
        if len(new_check["blockers"]) > len(old_check["blockers"]):
            return f"{name}: factual regression"
        for scorer in reviewers.SCORERS:
            a, b = old_check["scores"].get(scorer), new_check["scores"].get(scorer)
            if a is None or b is None:
                return f"{name}: {scorer} score unavailable"
            if b < a - tolerance:
                return f"{name}: {scorer} score fell from {a} to {b}"
    if _evidence_used(old, old_draft) - _evidence_used(new, new_draft) and not had_blockers:
        return "supported evidence was dropped"
    order = ("unavailable", "pass")
    for key, value in new["checks"].items():
        if old["checks"].get(key) in order and (
                value == "fail" or (old["checks"][key] == "pass" and value != "pass")):
            return f"{key} became {value}"

    def problems(outcome):
        return (len(outcome["corrections"]) + len(outcome["layout_issues"])
                + sum(len(e["differences"]) for e in outcome["variants"]))

    if problems(new) >= problems(old):
        return "the problems were not reduced"
    return ""


class Backup:
    """Keep the current files so a rejected candidate can be undone."""

    def __init__(self, variants: list):
        self.folder = tempfile.TemporaryDirectory()
        self.files = []
        for n, variant in enumerate(variants):
            for kind in ("html", "pdf"):
                source = variant.get(kind)
                if source and Path(source).is_file():
                    copy_path = Path(self.folder.name) / f"{n}-{kind}"
                    shutil.copy2(source, copy_path)
                    self.files.append((copy_path, Path(source)))

    def restore(self):
        for saved, target in self.files:
            shutil.copy2(saved, target)

    def close(self):
        self.folder.cleanup()


def _first_render(render, resume, context: dict, log: list):
    """(variants, resume draft level). A page overflow is corrected before giving up."""
    try:
        return render(resume), 0
    except ValueError as error:
        if "page" not in str(error):
            raise
        first = error
    for level in range(1, MAX_LAYOUT_LEVEL + 1):
        progress.check()
        try:
            variants = render(resume, layout=level)
            log.append({"type": "layout", "status": "applied", "reason": f"level {level}"})
            return variants, level
        except ValueError:
            continue
    if improver.limits()["max_cycles"] and _budget(1):
        outcome = {"corrections": [], "layout_issues": [
            {"category": "content", "section": "",
             "correction": "Shorten this line so the resume fits one page."}]}
        new = _correct(context, content_findings(context, outcome))
        if new:
            old = context["draft"]
            job, report, snapshot = _materials(context)
            if not _budget(8):
                raise first
            both = _parallel({
                name: partial(reviewers.review_draft, version, job, report, snapshot,
                              context["analysis"])
                for name, version in (("before", old), ("after", new))
            })
            before, after = both["before"], both["after"]
            if before is None or after is None:
                raise first
            old_ids = _evidence_used({}, old)
            new_ids = _evidence_used({}, new)
            if (old_ids - new_ids or reviewers.blockers(after)
                    or after["evidence"].status != "optimized"
                    or any(before[name].score is None or after[name].score is None
                           or after[name].score < before[name].score - score_tolerance()
                           for name in reviewers.SCORERS)):
                raise first
            candidate = apply_draft(resume, new, context)
            variants = render(candidate, layout=MAX_LAYOUT_LEVEL)
            for name in type(resume).model_fields:
                setattr(resume, name, getattr(candidate, name))
            context["draft"] = new
            log.append({"type": "content", "status": "applied", "reason": "shortened to fit"})
            return variants, MAX_LAYOUT_LEVEL
    raise first


def finalize(render, resume, context: dict):
    """render(resume, layout=0) -> variants. Returns (variants, verification)."""
    seen: dict = {}
    log: list = []
    progress.emit("rendering")
    variants, level = _first_render(render, resume, context, log)
    outcome = _inspect(resume, context, variants, seen)
    tried: set = set()
    content_done = False

    for round_number in range(1, improver.limits()["max_cycles"] + 1):
        categories = {i["category"] for i in outcome["layout_issues"]}
        use_layout = bool(categories & {"layout", "template"}) and level < MAX_LAYOUT_LEVEL
        findings = [] if use_layout else content_findings(context, outcome)
        if not use_layout and (not findings or content_done):
            break
        next_level = level + 1 if use_layout else level
        kind = "layout" if use_layout else "content"
        signature = (kind, next_level, tuple(sorted(f[1] for f in findings)),
                     context["draft"]["draft_id"])
        if signature in tried:
            break
        tried.add(signature)
        needed = 2 * len(variants) if use_layout else improver.CALLS_PER_CYCLE + 8
        if not _budget(needed):
            log.append({"type": kind, "status": "skipped", "reason": budget.exhausted(needed)})
            diagnostics.partial("final_correction", budget.exhausted(needed))
            break

        new_draft = context["draft"] if use_layout else _correct(context, findings)
        if new_draft is None:
            content_done = True
            log.append({"type": kind, "status": "rejected", "reason": "no valid change"})
            continue
        candidate = resume if use_layout else apply_draft(resume, new_draft, context)
        candidate_context = {**context, "draft": new_draft}
        backup, committed, reason = Backup(variants), False, ""
        try:
            progress.emit("rendering", revision=round_number)
            new_variants = render(candidate, layout=next_level)
            result = _inspect(candidate, candidate_context, new_variants, seen)
            reason = regression(outcome, result, context["draft"], new_draft)
            committed = not reason
        except budget.BudgetExhausted:
            raise
        except (ValueError, RuntimeError, OSError) as error:
            reason = f"render failed ({type(error).__name__})"
        finally:
            if not committed:
                backup.restore()
            backup.close()
        if committed:
            if candidate is not resume:
                for name in type(resume).model_fields:
                    setattr(resume, name, getattr(candidate, name))
            context["draft"] = new_draft
            variants, outcome, level = new_variants, result, next_level
        elif use_layout:
            level = next_level              # try the next, stronger layout step
        else:
            content_done = True
        log.append({"type": kind, "status": "applied" if committed else "rejected",
                    "reason": reason})

    statuses = {entry["status"] for entry in log}
    outcome["correction"] = ("applied" if "applied" in statuses
                             else "rejected" if log else "not_needed")
    outcome["correction_log"] = log
    outcome["draft_version"] = context["draft"]["draft_id"]
    earlier = _earlier_scores(context)
    changes = [f"{e['type']} correction {e['status']}" for e in log]
    changes += sorted({f"{r['section']} shortened to fit one page"
                       for v in outcome["variants"] for r in v["removed"]})
    outcome["scores"] = {**earlier, "final": [v["score_set"] for v in outcome["variants"]],
                         "changes": changes}
    progress.emit("verification", "done", message=outcome["status"])
    return variants, outcome
