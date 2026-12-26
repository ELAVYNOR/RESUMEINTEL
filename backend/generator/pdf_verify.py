# backend/generator/pdf_verify.py
"""Deterministic checks of the PDF that will actually be downloaded."""
import hashlib
import unicodedata
from pathlib import Path

import pypdfium2 as pdfium
from pypdf import PdfReader

A4_POINTS = (595.3, 841.9)
MIN_FONT_PT = 6.5


def normalize(text: str) -> str:
    """Ignore wrapping, ligatures and case. Digits and words are all kept."""
    text = unicodedata.normalize("NFKC", str(text or "")).replace("\u00ad", "")
    return "".join(text.replace("\u200b", "").split()).casefold()


def _links(page) -> set:
    found = set()
    for reference in page.get("/Annots") or []:
        action = reference.get_object().get("/A") or {}
        if action.get("/URI"):
            found.add(str(action["/URI"]).rstrip("/").casefold())
    return found


def _linked_text(pdf_file: Path) -> dict:
    """Map each URL annotation to the text printed inside its clickable area."""
    areas = []
    for reference in PdfReader(str(pdf_file)).pages[0].get("/Annots") or []:
        annotation = reference.get_object()
        uri = (annotation.get("/A") or {}).get("/URI")
        if uri:
            areas.append((str(uri), [float(value) for value in annotation["/Rect"]]))

    found: dict = {}
    document = pdfium.PdfDocument(str(pdf_file))
    try:
        text_page = document[0].get_textpage()
        for uri, (x1, y1, x2, y2) in areas:
            found[uri] = found.get(uri, "") + text_page.get_text_bounded(
                left=min(x1, x2), bottom=min(y1, y2),
                right=max(x1, x2), top=max(y1, y2))
        text_page.close()
    finally:
        document.close()
    return found


def verify(pdf_file: Path, measure: dict, expect_photo: bool = False) -> dict:
    reader = PdfReader(str(pdf_file))
    page = reader.pages[0]
    text = "\n".join(p.extract_text() or "" for p in reader.pages)
    plain = normalize(text)
    checks = []

    def add(name, ok, evidence=""):
        checks.append({"name": name, "status": "pass" if ok else "fail", "evidence": evidence})

    add("one_page", len(reader.pages) == 1, f"{len(reader.pages)} page(s)")
    size = (float(page.mediabox.width), float(page.mediabox.height))
    add("a4_size", all(abs(a - b) < 3 for a, b in zip(size, A4_POINTS)),
        f"{size[0]:.0f} x {size[1]:.0f} pt")
    add("text_extraction", len(plain) > 100, f"{len(plain)} characters")

    missing = [b for b in measure.get("blocks", []) if normalize(b) not in plain]
    add("preview_matches_pdf", not missing, "; ".join(m[:60] for m in missing[:5]))

    position, ordered = 0, True
    for heading in measure.get("headings", []):
        found = plain.find(normalize(heading), position)
        ordered = ordered and found >= 0
        position = max(position, found)
    add("reading_order", ordered, ", ".join(measure.get("headings", [])))

    wanted = {u.rstrip("/").casefold() for u in measure.get("links", [])}
    lost = wanted - _links(page)
    add("links", not lost, ", ".join(sorted(lost)) or f"{len(wanted)} link(s)")
    certificates = measure.get("certificates", [])
    if certificates:
        linked = _linked_text(pdf_file)
        wrong = [item["url"] for item in certificates
                 if normalize(item["title"]) not in normalize(linked.get(item["url"], ""))]
        add("certificate_links", not wrong,
            ", ".join(wrong) or f"{len(certificates)} certificate link(s)")
    add("within_bounds", not measure.get("overflow"), ", ".join(measure.get("overflow", [])[:5]))
    font = measure.get("min_font_pt", 0)
    add("font_legible", font >= MIN_FONT_PT, f"smallest text {font} pt")
    if expect_photo:
        add("photo_loaded", measure.get("photo") is True)

    return {"checks": checks, "text": text, "page_count": len(reader.pages),
            "page_size": size, "sha256": hashlib.sha256(Path(pdf_file).read_bytes()).hexdigest()}


def failed(report: dict) -> list:
    return [c for c in report["checks"] if c["status"] == "fail"]
