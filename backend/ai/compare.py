# backend/ai/compare.py
"""Reconcile the approved draft, the resume object, the HTML and the PDF text.

Everything is compared inside its own section and record. Differences are
listed in a fit report: section, item_id, expected, observed, reason, material
and disposition ("defect", "trimmed_to_fit" or "review").
"""
import copy
import difflib
import json
import re
import unicodedata
import uuid
from collections import Counter

from bs4 import BeautifulSoup

from backend.generator.html_generator import month_year
from backend.utils.urls import web_url

HEADINGS = {
    "summary": "summary", "internships": "experience", "workexperience": "experience",
    "technicalskills": "skills", "projects": "projects", "education": "education",
    "certifications": "certifications", "extracurriculars&awards": "achievements",
}
SKILL_LABELS = {
    "languages": "Languages", "ai_ml": "AI/ML", "tools": "Tools", "databases": "Databases",
    "security": "Security", "cs_fundamentals": "CS Fundamentals", "cloud": "Cloud",
    "soft_skills": "Soft Skills",
}
ANCHORS = {"experience": ("position", "role", "company"), "projects": ("title",),
           "education": ("degree",), "certifications": ("title",), "achievements": ("title",)}
CSS = {"experience": ".experience", "projects": ".project", "education": ".education",
       "certifications": ".cert", "achievements": ".cert"}
_PUNCTUATION = str.maketrans({"\u2013": "-", "\u2014": "-", "\u2212": "-", "\u2019": "'",
                              "\u2018": "'", "\u201c": '"', "\u201d": '"', "\u2022": " "})


def squash(text) -> str:
    """Ignore wrapping, ligatures and case. Digits and punctuation are kept."""
    text = unicodedata.normalize("NFKC", str(text or "")).translate(_PUNCTUATION)
    return "".join(text.replace("\u00ad", "").replace("\u200b", "").split()).casefold()


def has_token(text: str, name: str) -> bool:
    """Whole-token match: Java is not in JavaScript, SQL is not in MySQL, C is not C++."""
    clean = unicodedata.normalize("NFKC", str(text or "")).translate(_PUNCTUATION)
    words = unicodedata.normalize("NFKC", str(name or "")).split()
    if not words:
        return False
    pattern = r"\s*".join(re.escape(w) for w in words)
    return bool(re.search(rf"(?<![\w+#]){pattern}(?![\w+#])", clean, re.I))


def split_pdf(text: str, headings: list) -> dict:
    """{"header": ..., "summary": ..., "skills": ...} from the extracted lines."""
    wanted = [(squash(h), HEADINGS.get(squash(h))) for h in headings or []]
    sections, current, position = {"header": []}, "header", 0
    for line in str(text or "").splitlines():
        key = squash(line)
        match = next((n for n in range(position, len(wanted)) if wanted[n][0] == key), None)
        if match is not None and wanted[match][1]:
            current, position = wanted[match][1], match + 1
            sections[current] = []
            continue
        sections[current].append(line)
    return {name: "\n".join(lines) for name, lines in sections.items()}


def skill_rows(section: str, categories) -> dict:
    """{category: [printed skill, ...]} from the skills grid text."""
    joined = " ".join(str(section).split())
    found = []
    for category in categories:
        label = SKILL_LABELS.get(category, category)
        match = re.search(rf"(?<![\w/]){re.escape(label)}\s*:", joined, re.I)
        if match:
            found.append((match.start(), match.end(), category))
    found.sort()
    rows = {}
    for n, (_, end, category) in enumerate(found):
        stop = found[n + 1][0] if n + 1 < len(found) else len(joined)
        rows[category] = [p.strip() for p in re.split(r",(?![^()]*\))", joined[end:stop])
                          if p.strip()]
    return rows


def _printed_skill(name: str, row: list) -> bool:
    if "," in name:
        return has_token(", ".join(row), name)
    return squash(name) in {squash(item) for item in row}


def _anchor(section: str, record: dict) -> str:
    return next((str(record[k]) for k in ANCHORS[section] if record.get(k)), "")


def _month(value) -> str:
    return month_year(str(value)[:7]) if value else ""


def record_fields(section: str, record: dict) -> dict:
    """The single-line facts the template prints for one record."""
    get = record.get
    if section == "projects":
        tech = ""
        if get("technologies"):
            tech = ", ".join(get("display_technologies") or get("technologies")[:6])
        fields = {"title": get("title"), "technologies": tech}
    elif section == "experience":
        fields = {"position": get("position") or get("role"), "company": get("company"),
                  "location": get("location"), "start_date": month_year(get("start_date")),
                  "end_date": month_year(get("end_date")) or "Present"}
    elif section == "education":
        fields = {"degree": get("degree"), "specialization": get("specialization"),
                  "college": get("college"), "location": get("location"),
                  "university": get("university"), "cgpa": get("cgpa"),
                  "start_date": month_year(get("start_date")),
                  "end_date": month_year(get("end_date"))}
    elif section == "certifications":
        fields = {"title": get("title"), "issuer": str(get("issuer") or "").strip(),
                  "issue_date": _month(get("issue_date"))}
    else:
        fields = {"title": get("title"), "description": str(get("description") or "").strip(),
                  "date": _month(get("date"))}
    return {key: str(value) for key, value in fields.items() if value}


def bullets(section: str, record: dict) -> list:
    if section not in ("projects", "experience"):
        return []
    lines = record.get("highlights")
    if not lines and section == "experience":
        lines = str(record.get("responsibilities") or "").split("\n")
    return [str(line).strip() for line in lines or [] if str(line).strip()]


def record_ids(draft: dict, ids: dict | None, section: str) -> list:
    given = (ids or {}).get(section) or []
    return [record.get("id") or (given[n] if n < len(given) and given[n] else f"{section}.{n}")
            for n, record in enumerate(draft.get(section) or [])]


def record_blocks(section: str, records: list, text: str) -> list:
    """The squashed PDF text belonging to each record ("" when it is not printed)."""
    plain = squash(text)
    positions, cursor = [], 0
    for record in records:
        anchor = squash(_anchor(section, record))
        found = plain.find(anchor, cursor) if anchor else -1
        positions.append(found)
        if found >= 0:
            cursor = found + len(anchor)
    blocks = []
    for found in positions:
        if found < 0:
            blocks.append("")
            continue
        end = min([p for p in positions if p > found], default=len(plain))
        blocks.append(plain[found:end])
    return blocks


def fitted_draft(draft: dict, text: str, ids: dict | None = None,
                 headings: list | None = None) -> dict:
    """The approved draft reduced to what really is in the PDF."""
    sections = split_pdf(text, headings) if headings else {}
    sectioned = len(sections) > 1
    part = (lambda name: sections.get(name, "")) if sectioned else (lambda name: text)
    plain = squash(text)
    new = copy.deepcopy(draft)
    old = draft.get("claim_evidence", {})
    claims = new.setdefault("claim_evidence", {})

    for section in ("projects", "experience", "education", "certifications", "achievements"):
        if section not in new or (not sectioned and section in ("education", "certifications")):
            continue
        records = new[section]
        blocks = record_blocks(section, records, part(section))
        entities = record_ids(draft, ids, section)
        kept = []
        for record, block, entity in zip(records, blocks, entities):
            if _anchor(section, record) and not block:
                claims.pop(f"{entity}.description", None)
                for n in range(len(record.get("highlights") or [])):
                    claims.pop(f"{entity}.bullet.{n}", None)
                continue
            lines = record.get("highlights") or []
            if section in ("projects", "experience") and lines:
                haystack = block
                keep = [n for n, line in enumerate(lines)
                        if squash(line.rstrip(" .")) in haystack]
                for n in range(len(lines)):
                    claims.pop(f"{entity}.bullet.{n}", None)
                for new_n, n in enumerate(keep):
                    if f"{entity}.bullet.{n}" in old:
                        claims[f"{entity}.bullet.{new_n}"] = old[f"{entity}.bullet.{n}"]
                record["highlights"] = [lines[n] for n in keep]
            kept.append(record)
        new[section] = kept

    skills = new.get("skills", {})
    rows = skill_rows(part("skills"), skills) if sectioned else {}
    for category, names in list(skills.items()):
        seen, keep = set(), []
        for name in names:
            printed = (_printed_skill(name, rows.get(category, [])) if sectioned
                       else has_token(text, name))
            if printed and squash(name) not in seen:
                seen.add(squash(name))
                keep.append(name)
        if keep:
            skills[category] = keep
        else:
            del skills[category]
            claims.pop(f"skills.{category}", None)

    if sectioned:
        if new.get("summary") and squash(new["summary"]) not in squash(part("summary")):
            new["summary"] = ""
            claims.pop("summary", None)
        if new.get("headline") and squash(new["headline"]) not in squash(part("header")):
            new["headline"] = ""
            claims.pop("headline", None)
    elif not plain:
        new["summary"] = ""

    if new != draft:
        state = json.dumps([draft.get("draft_id"), new], sort_keys=True, default=str)
        new["parent_id"] = draft.get("draft_id")
        new["draft_id"] = uuid.uuid5(uuid.NAMESPACE_OID, state).hex
    return new


class _Report(list):
    def __init__(self, removed: list):
        super().__init__()
        self.removed = [(r.get("section"), squash(r.get("text")), bool(r.get("material")))
                        for r in removed or []]

    def add(self, section, item_id, expected, observed, reason, material=True,
            disposition="defect"):
        self.append({"section": section, "item_id": item_id, "expected": expected,
                     "observed": observed, "reason": reason, "material": material,
                     "disposition": disposition})

    def missing(self, section, item_id, expected, reason="missing", category=""):
        """A trim recorded by the renderer explains a missing line; nothing else does."""
        names = {"projects": ("project",), "certifications": ()}.get(section, (section,))
        for name, text, material in self.removed:
            if name in names and (squash(expected) in text or (
                    category == "soft_skills" and "softskills" in text)):
                self.add(section, item_id, expected, "", "removed_to_fit_one_page", material,
                         "trimmed_to_fit")
                return
        self.add(section, item_id, expected, "", reason)


def _html_sections(html: str):
    soup = BeautifulSoup(html, "html.parser")
    sections = {}
    for block in soup.select(".section"):
        heading = block.find("h2")
        key = HEADINGS.get(squash(heading.get_text())) if heading else None
        if key:
            sections[key] = block
    return soup, sections


def _compare_object(report, draft: dict, resume) -> None:
    printed_title = str(resume.header.get("professional_title") or "")
    if squash(printed_title) != squash(draft.get("headline")):
        report.add("headline", "headline", draft.get("headline", ""), printed_title,
                   "resume_differs_from_draft")
    content = str((resume.summary or {}).get("content", ""))
    if squash(content) != squash(draft.get("summary")):
        report.add("summary", "summary", draft.get("summary", ""), content,
                   "resume_differs_from_draft")
    for category in sorted(set(draft.get("skills", {})) | set(resume.skills or {})):
        want = [squash(x) for x in draft.get("skills", {}).get(category, [])]
        have = [squash(x) for x in (resume.skills or {}).get(category, [])]
        if want != have:
            report.add("skills", f"skills.{category}",
                       ", ".join(draft.get("skills", {}).get(category, [])),
                       ", ".join((resume.skills or {}).get(category, [])),
                       "resume_differs_from_draft")
    for section in ANCHORS:
        want = draft.get(section) or []
        have = getattr(resume, section) or []
        if section == "projects":
            want = want[:3]
        shape = [[record_fields(section, r), bullets(section, r)] for r in want]
        real = [[record_fields(section, r), bullets(section, r)] for r in have]
        if shape != real:
            report.add(section, section, json.dumps(shape, default=str)[:300],
                       json.dumps(real, default=str)[:300], "resume_differs_from_draft")


def reconcile(draft: dict, resume, header: dict, html: str, text: str, headings: list,
              removed: list, fresher: bool = True, ids: dict | None = None) -> list:
    """header: the authoritative saved profile and contact fields."""
    report = _Report(removed)
    _compare_object(report, draft, resume)
    soup, shown = _html_sections(html)
    pdf = split_pdf(text, headings)
    everything = squash(text)

    head = squash(pdf.get("header", ""))
    name = f"{header.get('first_name') or ''} {header.get('last_name') or ''}".strip()
    facts = {"name": name, "headline": draft.get("headline"), "email": header.get("email"),
             "phone": header.get("phone"), "city": header.get("city"),
             "state": header.get("state")}
    for key in ("github", "linkedin", "portfolio"):
        value = str(header.get(key) or "")
        facts[key] = re.sub(r"https?://|www\.", "", value).strip("/")
    for key, value in facts.items():
        if value and squash(value) not in head:
            report.missing("header", key, str(value),
                           "misplaced" if squash(value) in everything else "missing")

    summary = str(draft.get("summary") or "")
    node = shown.get("summary")
    observed = " ".join(node.find("p").get_text("").split()) if node and node.find("p") else ""
    if squash(summary) != squash(observed):
        reason = "missing" if not observed else (
            "unsupported_addition" if not summary else "changed_value")
        report.add("summary", "summary", summary, observed, reason)
    elif summary and squash(summary) not in squash(pdf.get("summary", "")):
        report.missing("summary", "summary", summary)

    rows = skill_rows(pdf.get("skills", ""), SKILL_LABELS)
    for category, names in draft.get("skills", {}).items():
        for skill in names:
            if not _printed_skill(skill, rows.get(category, [])):
                report.missing("skills", f"skills.{category}", skill, category=category)
    for category, row in rows.items():
        wanted = draft.get("skills", {}).get(category, [])
        for item in row:
            if not any(squash(item) == squash(w) or ("," in w and item in w) for w in wanted):
                report.add("skills", f"skills.{category}", "", item, "unsupported_addition")
        for item, count in Counter(squash(i) for i in row).items():
            if count > 1:
                report.add("skills", f"skills.{category}", "", item, "duplicate_claim")

    for section in ANCHORS:
        if section == "achievements" and not fresher:
            continue
        records = draft.get(section) or []
        if section == "projects":
            records = records[:3]
        entities = record_ids({section: records}, ids, section)
        node = shown.get(section)
        nodes = node.select(CSS[section]) if node else []
        blocks = record_blocks(section, records, pdf.get(section, ""))
        used = set()
        for record, entity, block in zip(records, entities, blocks):
            fields = record_fields(section, record)
            anchor = squash(_anchor(section, record))
            index = next((n for n, x in enumerate(nodes)
                          if n not in used and anchor
                          and anchor in squash(x.get_text(""))
                          and all(squash(value) in squash(x.get_text(""))
                                  for key, value in fields.items()
                                  if key in ("company", "college", "issuer"))), None)
            if index is None:
                report.missing(section, entity, _anchor(section, record))
                continue
            used.add(index)
            inside = squash(nodes[index].get_text(""))
            for key, value in fields.items():
                if squash(value) not in inside:
                    report.add(section, entity, value, nodes[index].get_text(" ", strip=True)[:200],
                               f"changed_{key}")
                elif squash(value) not in block:
                    report.missing(section, entity, value,
                                   "misplaced" if squash(value) in everything else "missing")
            hrefs = {a.get("href") for a in nodes[index].find_all("a")}
            for key in ("github", "live_demo"):
                if section == "projects" and record.get(key) and record[key] not in hrefs:
                    report.add(section, entity, str(record[key]), "", "missing_link")
            if section == "certifications":
                url = web_url(record.get("credential_url"))
                if url and url not in hrefs:
                    report.add(section, entity, url, "", "missing_link")
                for other in hrefs - {url}:
                    report.add(section, entity, url, str(other), "unsupported_addition")

            lines = [" ".join(li.get_text("").split()) for li in nodes[index].find_all("li")]
            left = list(lines)
            for line in bullets(section, record):
                same = next((x for x in left if squash(x) == squash(line)), None)
                if same is not None:
                    left.remove(same)
                    if squash(line.rstrip(" .")) not in block:
                        report.missing(section, entity, line,
                                       "misplaced" if squash(line) in everything else "missing")
                    continue
                close = difflib.get_close_matches(line, left, n=1, cutoff=0.7)
                if close:
                    left.remove(close[0])
                    report.add(section, entity, line, close[0], "changed_value")
                else:
                    report.missing(section, entity, line)
            for line in left:
                report.add(section, entity, "", line, "unsupported_addition")
        for n, extra in enumerate(nodes):
            if n not in used:
                report.add(section, f"{section}.{n}", "", extra.get_text(" ", strip=True)[:200],
                           "unsupported_addition")

    approved = Counter(squash(line) for section in ("projects", "experience")
                       for record in draft.get(section) or [] for line in bullets(section, record))
    printed = Counter(squash(li.get_text("")) for li in soup.find_all("li"))
    for line, count in printed.items():
        if count > 1:
            extra = count > approved.get(line, 0)
            report.add("all", "duplicate", "", line, "duplicate_claim", extra,
                       "defect" if extra else "review")
    return list(report)


def defects(report: list) -> list:
    return [r for r in report if r["material"] and r["disposition"] == "defect"]
