# backend/generator/page_image.py
"""A masked PNG of the actual PDF page for visual layout review.

Personal text and embedded pictures are painted over at their exact positions,
so the layout geometry stays visible. The image is kept in memory only.
"""
import io
import logging
import re
from pathlib import Path



SCALE = 2.0                      # 144 dpi
PRIVATE = ("first_name", "last_name", "full_name", "email", "phone", "city", "state",
           "github", "linkedin", "portfolio")
MASK = (120, 120, 120)
log = logging.getLogger("resumeai.page_image")


def _shown(value: str) -> str:
    """How the template prints a value (links lose their scheme and www)."""
    return re.sub(r"^https?://|^www\.|/+$", "", re.sub(r"^https?://", "", value.strip()))


def masked_page_png(pdf_file: Path, header: dict, scale: float = SCALE) -> bytes | None:
    """None when a personal value is on the page but cannot be located for masking."""
    try:
        import pypdfium2 as pdfium
        import pypdfium2.raw as pdfium_c
        from PIL import ImageDraw
    except ImportError:
        return None
    document = None
    try:
        document = pdfium.PdfDocument(str(pdf_file))
        page = document[0]
        _, height = page.get_size()
        textpage = page.get_textpage()
        boxes = []
        for key in PRIVATE:
            value = _shown(str(header.get(key) or ""))
            if not value:
                continue
            found = False
            searcher = textpage.search(value, match_case=False, match_whole_word=False)
            while True:
                match = searcher.get_next()
                if not match:
                    break
                found = True
                start, count = match
                for number in range(textpage.count_rects(start, count)):
                    boxes.append(textpage.get_rect(number))
            if not found:
                return None
        for item in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE], max_depth=4):
            boxes.append(item.get_bounds() if hasattr(item, "get_bounds") else item.get_pos())
        image = page.render(scale=scale).to_pil().convert("RGB")
        draw = ImageDraw.Draw(image)
        for left, bottom, right, top in boxes:
            draw.rectangle([left * scale - 2, (height - top) * scale - 2,
                            right * scale + 2, (height - bottom) * scale + 2], fill=MASK)
        buffer = io.BytesIO()
        image.save(buffer, "PNG", optimize=True)
        return buffer.getvalue()
    except Exception as error:
        log.warning("masked page image unavailable (%s)", type(error).__name__)
        return None
    finally:
        if document is not None:
            document.close()
