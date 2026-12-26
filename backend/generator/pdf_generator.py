# backend/generator/pdf_generator.py
"""Render resume HTML to a one-page A4 PDF.

Content is trimmed in a fixed order of importance before the text is allowed
to get small, and then scaled up or down to fill the page. Inside a block the
line with the fewest job keywords goes first, and every removal is recorded.
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

from backend.ai import budget, diagnostics, progress
from backend.storage.paths import out_dir

PAGE_MARGIN_MM = 9
USABLE_HEIGHT_PX = int((297 - 2 * PAGE_MARGIN_MM) * 96 / 25.4) - 8
USABLE_WIDTH_PX = int((210 - 2 * PAGE_MARGIN_MM) * 96 / 25.4)
READABLE_ZOOM = 0.94   # trim content rather than go below this
MIN_ZOOM = 0.78        # hard floor, used only when nothing is left to trim
MAX_ZOOM = 1.25

# Template-preserving layout corrections, applied only when a check failed.
LAYOUT_STYLES = {
    1: ".section{margin-top:6px!important}li,p,.row,.skill-value{overflow-wrap:anywhere}",
    2: (".section{margin-top:4px!important}li,p,.row,.skill-value{overflow-wrap:anywhere;"
        "line-height:1.2!important}ul{margin-top:1px!important;margin-bottom:1px!important}"
        "li{margin-bottom:0!important}.row,.project-header{flex-wrap:wrap}"),
}

_PREPARE = """() => {
    document.querySelectorAll('[data-extra]').forEach(e => e.hidden = false);
}"""

_HEIGHT = """(z) => {
    const c = document.querySelector('.container');
    c.style.zoom = z;
    return c.getBoundingClientRect().height;
}"""

# Removes ONE least important item per call and says what it was.
_TRIM_ONE = """(terms) => {
    const c = document.querySelector('.container');
    const all = s => [...c.querySelectorAll(s)];
    const hits = e => terms.filter(t => e.textContent.toLowerCase().includes(t)).length;
    const gone = (node, section, reason, material) => {
        const text = node.textContent.replace(/\\s+/g, ' ').trim();
        node.remove();
        return {section, reason, material, text};
    };
    const cut = (selector, keep) => {
        const blocks = all(selector);
        for (let i = blocks.length - 1; i >= 0; i--) {
            const items = [...blocks[i].querySelectorAll('li')];
            if (items.length > keep) {
                let worst = items.length - 1;
                for (let j = items.length - 2; j >= 0; j--)
                    if (hits(items[j]) < hits(items[worst])) worst = j;
                return gone(items[worst], selector.slice(1), 'one-page fit', hits(items[worst]) > 0);
            }
        }
        return null;
    };
    let r;
    if ((r = cut('.experience', 4))) return r;
    const awards = all('.section').find(s => /awards/i.test(s.querySelector('h2').textContent));
    if (awards) return gone(awards, 'achievements', 'one-page fit', false);
    if ((r = cut('.project', 2))) return r;
    if ((r = cut('.experience', 3))) return r;
    const soft = all('.skill-label').find(e => /soft skills/i.test(e.textContent));
    if (soft) {
        soft.nextElementSibling.remove();
        return gone(soft, 'skills', 'one-page fit', false);
    }
    const projects = all('.project');
    if (projects.length > 2)
        return gone(projects[projects.length - 1], 'project', 'one-page fit', true);
    if ((r = cut('.experience', 2))) return r;
    return cut('.project', 1);
}"""

_GAP = """(px) => {
    document.querySelectorAll('.section').forEach((s, i) => { if (i) s.style.marginTop = px + 'px'; });
    return document.querySelector('.container').getBoundingClientRect().height;
}"""

# What is on the fitted page, to compare with the PDF.
_MEASURE = """() => {
    const c = document.querySelector('.container');
    const all = s => [...c.querySelectorAll(s)];
    const zoom = parseFloat(c.style.zoom) || 1;
    const clean = e => e.textContent.replace(/\\s+/g, ' ').trim();
    const right = c.getBoundingClientRect().right;
    let font = 100;
    const overflow = [];
    all('*').forEach(e => {
        if (![...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) return;
        const box = e.getBoundingClientRect();
        if (!box.width) return;
        font = Math.min(font, parseFloat(getComputedStyle(e).fontSize) * zoom * 0.75);
        if (box.right > right + 2) overflow.push(clean(e).slice(0, 60));
    });
    const img = c.querySelector('img');
    return {
        blocks: all('h1, .title, li, p, .skill-value').map(clean).filter(Boolean),
        headings: all('h2').map(clean),
        links: all('a[href^="http"]').map(a => a.href),
        certificates: all('[data-section="certifications"] a[href]')
            .map(a => ({ title: clean(a), url: a.href })),
        overflow, min_font_pt: Math.round(font * 10) / 10,
        photo: img ? img.complete && img.naturalWidth > 0 : null,
    };
}"""


def fit_to_one_page(page, terms: tuple = ()) -> dict:
    limit = USABLE_HEIGHT_PX
    page.evaluate(_PREPARE)

    removed = []
    while page.evaluate(_HEIGHT, READABLE_ZOOM) > limit:
        item = page.evaluate(_TRIM_ONE, list(terms))
        if not item:
            break
        removed.append(item)

    lo, hi = MIN_ZOOM, MAX_ZOOM
    for _ in range(12):
        mid = (lo + hi) / 2
        if page.evaluate(_HEIGHT, mid) <= limit:
            lo = mid
        else:
            hi = mid
    zoom = round(lo - 0.002, 3)
    height = page.evaluate(_HEIGHT, zoom)

    # Short profiles: spread the leftover space between sections.
    sections = page.evaluate("() => document.querySelectorAll('.section').length")
    if sections > 1 and limit - height > 20:
        extra = min((limit - height) / (sections - 1) / zoom, 16)
        height = page.evaluate(_GAP, 8 + extra)
        if height > limit:
            height = page.evaluate(_GAP, 8)

    return {"zoom": zoom, "height_px": height, "fits": height <= limit,
            "trimmed": len(removed), "removed": removed}


def count_pdf_pages(pdf_file: Path) -> int:
    from pypdf import PdfReader

    return len(PdfReader(str(pdf_file)).pages)


def _validate_names(html_file: Path, output_name: str) -> Path:
    html_file = Path(html_file).resolve()
    if not html_file.is_file():
        raise FileNotFoundError(f"Resume HTML file not found: {html_file}")
    if Path(output_name).name != output_name:
        raise ValueError("output_name must be a filename, not a path")
    if not output_name.lower().endswith(".pdf"):
        raise ValueError("output_name must end with .pdf")
    return html_file


def _render_pdf(browser, html_file: Path, pdf_file: Path, terms: tuple = (),
                layout: int = 0) -> dict:
    page = browser.new_page(
        viewport={"width": USABLE_WIDTH_PX, "height": 1123},
        device_scale_factor=1,
    )
    try:
        # Rendering is mandatory: it gets the time left, never less than the floor.
        page.set_default_timeout(int(budget.call_timeout(30.0) * 1000))
        progress.check()
        page.goto(html_file.as_uri(), wait_until="networkidle")
        page.emulate_media(media="print")
        page.evaluate(
            """async () => {
                if (document.fonts) { await document.fonts.ready; }
                await Promise.all(Array.from(document.images).map((img) =>
                    img.complete ? Promise.resolve()
                    : new Promise((done) => {
                        img.addEventListener("load", done, { once: true });
                        img.addEventListener("error", done, { once: true });
                    })));
            }"""
        )
        if layout in LAYOUT_STYLES:
            page.add_style_tag(content=LAYOUT_STYLES[layout])
        fitted = fit_to_one_page(page, terms)
        zoom, removed = fitted["zoom"], fitted["removed"]
        while True:
            progress.check()
            page.pdf(
                path=str(pdf_file),
                format="A4",
                print_background=True,
                prefer_css_page_size=True,
                margin={side: f"{PAGE_MARGIN_MM}mm" for side in ("top", "bottom", "left", "right")},
            )
            if count_pdf_pages(pdf_file) == 1:
                break
            item = page.evaluate(_TRIM_ONE, list(terms))
            if not item:
                zoom = round(zoom - 0.03, 3)
                if zoom < MIN_ZOOM:
                    raise ValueError(
                        "Resume is still more than 1 page. Shorten the experience or project text."
                    )
                page.evaluate(_HEIGHT, zoom)
            else:
                removed.append(item)
        diagnostics.pdf(pdf_file.name, len(removed), zoom)
        measure = page.evaluate(_MEASURE)
        # Save the fitted page so the on-screen preview matches the PDF.
        html_file.write_text(page.content(), encoding="utf-8")
        return {"measure": measure, "removed": removed, "zoom": zoom}
    finally:
        page.close()


def generate_pdfs(jobs: list[tuple], terms: tuple = (), reports: list | None = None,
                  layout: int = 0) -> list[Path]:
    """reports, when given, receives one fit report per job."""
    checked = [
        (_validate_names(html_file, name), out_dir("pdf") / name)
        for html_file, name in jobs
    ]
    terms = tuple(str(t).lower() for t in terms if str(t).strip())
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            timeout=int(budget.call_timeout(30.0) * 1000))
        try:
            for html_file, pdf_file in checked:
                progress.check()
                report = _render_pdf(browser, html_file, pdf_file, terms, layout)
                if reports is not None:
                    reports.append(report)
        finally:
            browser.close()
    return [pdf_file for _, pdf_file in checked]


def generate_pdf(html_file: Path, output_name: str = "resume.pdf"):
    return generate_pdfs([(html_file, output_name)])[0]
