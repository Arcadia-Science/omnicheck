"""PDFium access for papers, figures and drafting uploads."""

import ctypes
import threading
from contextlib import closing, contextmanager
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image

# PDFium requires a process-wide lock for the full lifetime of each native object.
_lock = threading.Lock()


class PasswordProtected(ValueError):
    pass


@contextmanager
def open_pdf(source: bytes | Path):
    with _lock:
        try:
            document = pdfium.PdfDocument(source)
        except pdfium.PdfiumError as e:
            if e.err_code == raw.FPDF_ERR_PASSWORD:
                raise PasswordProtected("The PDF is password-protected. Save a copy without a password and use that.") from None
            raise
        with document:
            yield document


def _text_in(text_page, *bounds) -> str:
    # PDFium can leave U+0002 where it joined a word hyphenated across lines.
    return text_page.get_text_bounded(*bounds).replace("\r\n", "\n").replace("\x02", "")


def _page_links(page, text_page, number: int):
    """Read URI annotations and the visible text inside their rectangles."""
    position, link = ctypes.c_int(), raw.FPDF_LINK()
    while raw.FPDFLink_Enumerate(page, ctypes.byref(position), ctypes.byref(link)):
        action = raw.FPDFLink_GetAction(link)
        if not action or raw.FPDFAction_GetType(action) != raw.PDFACTION_URI:
            continue
        size = raw.FPDFAction_GetURIPath(page.pdf, action, None, 0)
        if size <= 1:
            continue
        buffer = ctypes.create_string_buffer(size)
        if raw.FPDFAction_GetURIPath(page.pdf, action, buffer, size) != size:
            continue
        uri = buffer.value.decode("utf-8", errors="replace")
        if not uri.lower().startswith(("https://", "http://")):
            continue
        rect = raw.FS_RECTF()
        label = ""
        if raw.FPDFLink_GetAnnotRect(link, ctypes.byref(rect)):
            label = " ".join(_text_in(text_page, rect.left, rect.bottom, rect.right, rect.top).split())
        if uri.rstrip("/") not in label:
            yield f"- Page {number}: {label} ({uri})"


def read_text(document, *, include_links: bool = False) -> tuple[str, str]:
    """Extract text and, for manuscript reviews, links behind the printed words."""
    pages, links = [], []
    for i in range(len(document)):
        with closing(document[i]) as page, closing(page.get_textpage()) as text_page:
            pages.append(_text_in(text_page))
            if include_links:
                links.extend(_page_links(page, text_page, i + 1))
    return "\n\n".join(pages).strip(), "\n".join(dict.fromkeys(links))


def page_count(data: bytes) -> int:
    with open_pdf(data) as document:
        return len(document)


def render_figure(data: bytes, max_edge: int) -> Image.Image:
    with open_pdf(data) as document, closing(document[0]) as page:
        scale = max_edge / max(*page.get_size(), 1)
        with closing(page.render(scale=scale, draw_annots=True)) as bitmap:
            # Detach the Pillow pixels before releasing the native bitmap.
            return bitmap.to_pil().convert("RGB")
