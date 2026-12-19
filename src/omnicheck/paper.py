"""Convert manuscripts and their figures into model inputs."""

import base64
import codecs
import io
import re
import shutil
import tempfile
import unicodedata
import zipfile
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import unquote

from PIL import Image, UnidentifiedImageError

from .pdf import PasswordProtected, open_pdf, page_count, read_text, render_figure

MAX_EDGE = 1568  # maximum image dimension in pixels
PAPER_SUFFIXES = {".md", ".markdown", ".qmd", ".rmd", ".myst", ".tex", ".txt", ".docx"}
IMAGE_SUFFIXES = [".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf", ".tif", ".tiff", ".bmp"]
MAX_INCLUDE_DEPTH = 10
MAX_INCLUDED_FILES = 200
MAX_BIBLIOGRAPHY_CHARS = 100_000  # cited LaTeX references
MAX_ZIP_BYTES = 500_000_000
MAX_ZIP_FILES = 5000
# Leave room for base64 expansion and other inputs within the 32 MB request limit.
MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 100
MAX_DOCUMENT_BYTES = 64 * 1024**2
PDF_LINKS = "\n\n--- LINKS IN THE PDF ---\n\n"
CONVERT_ADVICE = {
    ".doc": "Older Word files (.doc) can't be read. In Word, choose File → Save As → Word Document (.docx)",
    ".rtf": "Rich Text files can't be read. Open it in Word and save it as a Word Document (.docx)",
    ".odt": "OpenDocument files can't be read. In LibreOffice or Google Docs, save or download it as Word (.docx)",
    ".pages": "Pages files can't be read. In Pages, choose File → Export To → Word (.docx)",
    ".gdoc": "That's a shortcut to a Google Doc, not the document. In Google Docs, choose File → Download → Microsoft Word (.docx)",
    ".html": "Web pages can't be read. Save the page as PDF, or download the source document as Word (.docx)",
    ".htm": "Web pages can't be read. Save the page as PDF, or download the source document as Word (.docx)",
    ".pptx": "Slides can't be read as a paper. Export the deck as a PDF",
    ".key": "Slides can't be read as a paper. Export the deck as a PDF",
}


def format_advice(name: str, accepted: str) -> str:
    """Explain how to convert an unsupported file."""
    advice = CONVERT_ADVICE.get(Path(name).suffix.lower())
    return f"{advice}." if advice else f"That format isn't supported. Use {accepted}."


def name_key(name: str) -> str:
    """Normalize upload names so figure references match the saved files."""
    return re.sub(r"[^\w.\- ]", "_", unicodedata.normalize("NFC", name))
PDF_PRIVATE_LINK = ("This PDF has a private link (a share-link token or private protocol). The app hides it in its own copy "
                    "of the text, but the PDF goes to the model as it is. To keep the link out, remove it, or upload Word or Markdown.")


def hide_token(url: str) -> str:
    url = re.sub(r"https?://(?:www\.)?protocols\.io/private/[^\s<>\"')]+", "Private protocol", url, flags=re.I)
    url = re.sub(r"(https?://)[^/?#@\s<>\"']+@", r"\1", url, flags=re.I)  # a user:token@ in a pasted link
    return re.sub(r"([?&](?:access_token|api_key|token)=)[^&#\s]+", r"\1…", url, flags=re.I)


def _hide_private_links(doc: "Document", pdf: bool = False) -> "Document":
    """Redact private links from extracted text. Warn if the original PDF also goes to the model."""
    text = hide_token(doc.plain_text)
    if text == doc.plain_text:
        return doc
    parts = [{**p, "text": hide_token(p["text"])} if p["type"] == "text" else p for p in doc.parts]
    return replace(doc, parts=parts, plain_text=text, notes=doc.notes + ([PDF_PRIVATE_LINK] if pdf else []))


class _PDFLimitExceeded(ValueError):
    pass


@dataclass
class Document:
    """Model-ready content plus the plain text used for cross-document checks."""

    title: str
    parts: list[dict]
    plain_text: str
    notes: list[str] = field(default_factory=list)
    identity: tuple[str, ...] | None = None  # resolved linked asset and revision, independent of the supplied URL

    @property
    def image_count(self) -> int:
        return sum(1 for p in self.parts if p["type"] == "image")

    def without_images(self) -> "Document":
        """Use extracted text for PDFs and label omitted figures."""
        parts = []
        for i, p in enumerate(self.parts):
            if p["type"] == "document":  # extracted text includes PDF links
                parts.append({"type": "text", "text": self.plain_text})
            elif p["type"] == "text" and not p["text"].startswith(PDF_LINKS):
                before_image = i + 1 < len(self.parts) and self.parts[i + 1]["type"] == "image"
                label = re.fullmatch(r"\[([^\n]+)\]", p["text"].strip()) if before_image else None
                parts.append({"type": "text", "text": f"[Figure not sent: {label[1]}]"} if label else p)
                if before_image and not label:
                    parts.append({"type": "text", "text": "[Figure not sent]"})
        return replace(self, parts=parts)


def _as_cp1252(e: UnicodeDecodeError) -> tuple[str, int]:
    return e.object[e.start:e.end].decode("cp1252", errors="replace"), e.end


codecs.register_error("omnicheck.cp1252", _as_cp1252)


def decode_text(data: bytes, name: str, notes: list[str] | None = None, *, partial: bool = False) -> str:
    """Decode UTF-8 or BOM-marked UTF-16. Use cp1252 for invalid UTF-8 bytes only.
    For partial reads, ignore an incomplete final character."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return codecs.getincrementaldecoder("utf-16")(errors="replace").decode(data, final=not partial)
    try:
        return codecs.getincrementaldecoder("utf-8-sig")().decode(data, final=not partial)
    except UnicodeDecodeError:
        if notes is not None:
            notes.append(f"{name} isn't entirely UTF-8, so some characters were read as Windows text. "
                         "Check that symbols like ° and µ came through.")
        return codecs.getincrementaldecoder("utf-8-sig")(errors="omnicheck.cp1252").decode(data, final=not partial)


# Images


MAX_IMAGE_ENCODED_BYTES = 3_750_000  # 5 MB as base64, Anthropic's per-image cap


def encode_image(data: bytes, suffix: str) -> tuple[str, str]:
    """Return the media type and base64 data after resizing. Use page one for PDF figures."""
    suffix = suffix.lower()
    if suffix == ".pdf":
        img = render_figure(data, MAX_EDGE)
    else:
        # Never invoke Ghostscript or other external interpreters for uploaded figures.
        img = Image.open(io.BytesIO(data), formats=["PNG", "JPEG", "WEBP", "GIF", "TIFF", "BMP"])
    img.seek(0)  # first frame of an animation
    img.thumbnail((MAX_EDGE, MAX_EDGE))
    out = io.BytesIO()
    if img.mode.startswith("I") or img.mode == "F":  # scale high-bit-depth images before conversion to avoid clipping
        img = img.convert("F")
        lo, hi = img.getextrema()
        img = img.point(lambda v: (v - lo) * 255 / ((hi - lo) or 1)).convert("L")
    if img.mode in ("RGBA", "LA", "P", "L", "1"):
        img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "L")
        img.save(out, format="PNG", optimize=True)
        media_type = "image/png"
    else:
        img.convert("RGB").save(out, format="JPEG", quality=90)
        media_type = "image/jpeg"
    if media_type == "image/png" and out.tell() > MAX_IMAGE_ENCODED_BYTES:
        # Even resized PNGs may exceed the encoded size limit.
        out = io.BytesIO()
        rgb = (Image.alpha_composite(Image.new("RGBA", img.size, "white"), img).convert("RGB")
               if img.mode == "RGBA" else img.convert("RGB"))
        rgb.save(out, format="JPEG", quality=90)
        media_type = "image/jpeg"
    return media_type, base64.b64encode(out.getvalue()).decode("ascii")


class ImageBudget:
    def __init__(self, max_images: int, max_bytes: int):
        self.max_images, self.max_bytes = max_images, max_bytes
        self.count = self.bytes = 0

    def admit(self, size: int) -> str | None:
        """None if the image fits, otherwise why it was skipped."""
        if self.count >= self.max_images:
            return f"over the {self.max_images}-image limit"
        if self.bytes + size > self.max_bytes:
            return f"over the {self.max_bytes // 1_000_000} MB image limit"
        self.count += 1
        self.bytes += size
        return None


def _missing(label: str, why: str) -> list[dict]:
    """Mark an unavailable image so reviewers can skip it."""
    return [{"type": "text", "text": f"[Image could not be loaded: {label} ({why})]"}]


def image_part(raw: bytes, suffix: str, label: str, budget: ImageBudget) -> list[dict]:
    """Pair an image with its label or explain why it was skipped."""
    try:
        media_type, data = encode_image(raw, suffix)
    except Exception as exc:
        kind = suffix.lower().removeprefix(".x-")
        if suffix.lower() in (".eps", ".ps"):
            why = "EPS can't be read on this computer; save it as PNG, JPEG, or PDF"
        elif kind.lstrip(".") in ("emf", "wmf", "emz", "wmz"):  # embedded Office drawings
            why = ("a Windows drawing (EMF or WMF), which can't be read. In Word, copy the figure, delete it, and use "
                   "Paste Special → Picture (PNG) in its place")
        elif kind.lstrip(".") in ("svg", "svgz"):
            why = "SVG can't be read; export a PNG or PDF copy and use that"
        elif kind.lstrip(".") in ("heic", "heif"):
            why = "HEIC photos can't be read; export it as JPEG or PNG"
        elif isinstance(exc, Image.DecompressionBombError):
            why = "too large to read; export a copy under about 150 megapixels"
        elif isinstance(exc, UnidentifiedImageError):
            why = "unsupported format; save it as PNG, JPEG, or PDF"
        else:
            why = f"unreadable ({type(exc).__name__}); save it as PNG, JPEG, or PDF"
        return _missing(label, why)
    skipped = budget.admit(len(data))
    if skipped:
        return [{"type": "text", "text": f"[Image skipped: {label} ({skipped})]"}]
    marker = {"type": "text", "text": f"[{label}]"}
    if suffix.lower() == ".pdf" and (pages := page_count(raw)) > 1:
        marker["note"] = f"{label} is a {pages}-page PDF; only its first page was sent."
    return [marker, {"type": "image", "media_type": media_type, "data": data}]


# Figure resolution


class _Resolver:
    """Resolve figures by relative path, search directory, or uploaded filename.
    Try supported extensions for references without a recognized suffix."""

    def __init__(self, base: Path, extra_files: list[Path], root: Path | None = None, alone: bool = False):
        self.root = None if alone else (root or base).resolve()
        self.dirs = [base.resolve()]
        self.extra_files = {f.resolve() for f in extra_files}
        self.referenced: set[Path] = set()
        self.by_name = {}
        for f in extra_files:
            self.by_name.setdefault(f.name.lower(), f)
            self.by_name.setdefault(f.stem.lower(), f)
        for f in extra_files:  # match original references to sanitized upload names
            self.by_name.setdefault(name_key(f.name).lower(), f)
            self.by_name.setdefault(name_key(f.stem).lower(), f)

    def allows(self, path: Path) -> bool:
        resolved = path.resolve()
        return (self.root is not None and resolved.is_relative_to(self.root)) or resolved in self.extra_files

    def resolve(self, ref: str) -> Path | None:
        ref = ref.strip().strip("<>\"'")
        for written in dict.fromkeys([ref, unquote(ref)]):
            for d in self.dirs:
                candidate = d / written
                # A dotted name such as model_v2.1 may still need an extension.
                options = [candidate] if candidate.suffix else []
                if candidate.suffix.lower() not in IMAGE_SUFFIXES:
                    options.extend(Path(f"{candidate}{suffix}") for suffix in IMAGE_SUFFIXES)
                for option in options:
                    if self.allows(option) and option.is_file():
                        return option
        ref = unquote(ref)
        for written in (ref, name_key(Path(ref).name)):
            found = self.by_name.get(Path(written).name.lower())
            if found:
                return found
        return None


def _assemble(title: str, segments: list, notes: list[str] | None = None) -> Document:
    """Combine text and figure segments into a document."""
    parts = [{"type": "text", "text": "--- DOCUMENT START ---\n\n"}]
    notes = list(notes or [])
    plain = []
    for seg in segments:
        if isinstance(seg, str):
            if seg.strip():
                parts.append({"type": "text", "text": seg})
                plain.append(seg)
        else:
            if len(seg) == 1:
                notes.append(seg[0]["text"])
            elif note := seg[0].pop("note", None):
                notes.append(note)
            parts.extend([{**seg[0], "text": f"\n{seg[0]['text']}\n"}, *seg[1:]])
            plain.append(seg[0]["text"])
    parts.append({"type": "text", "text": "\n\n--- DOCUMENT END ---"})
    return Document(title=title, parts=parts, plain_text="\n".join(plain), notes=notes or [])


def _near(label: str, text: str, end: int) -> str:
    """Add nearby text to locate an unnamed figure."""
    before = [line.strip(" #*_>|") for line in re.sub(r"<[^>]+>|!\[[^\]]*\]\([^)]*\)", " ", text[max(0, end - 2000):end]).splitlines()]
    words = next((line for line in reversed(before) if len(line) > 3 and not line.startswith(("![", "embedded-image"))), "")
    if not words:
        return label
    words = " ".join(words.split())
    return f'{label}, after "…{words[-60:].lstrip()}"' if len(words) > 60 else f'{label}, after "{words}"'


def _split_on_images(text: str, refs: list[tuple[int, str | None, str | None]], resolver, budget):
    """Insert images or omission markers after references.
    Each reference gives its end offset, source path, and label."""
    segments, pos = [], 0
    add = segments.append
    for end, ref, alt in refs:
        add(text[pos:end])
        pos = end
        if ref is None:
            add(_missing(alt or "image", "its reference has no definition"))
            continue
        embedded = re.match(r"data:[\w.+-]+/([\w.+-]+);base64,(.+)", ref, re.DOTALL)
        if embedded:
            label = alt or f"Embedded image {sum(1 for s in segments if isinstance(s, list)) + 1}"
            try:
                raw = base64.b64decode(embedded.group(2))
            except ValueError:
                add(_missing(_near(label, text, end), "damaged embedded data"))
                continue
            part = image_part(raw, "." + embedded.group(1).split("+")[0], label, budget)
            if len(part) == 1 and part[0]["text"].startswith("[Image could not be loaded"):
                part = image_part(raw, "." + embedded.group(1).split("+")[0], _near(label, text, end), budget)
            add(part)
            continue
        label = alt or Path(ref).name
        if re.match(r"https?://", ref):  # never fetch remote images
            continue
        path = resolver.resolve(ref)
        if path is None:
            missing = unquote(ref.strip().strip("<>\"'"))
            add(_missing(label, "file not found" if Path(missing).name == label else f"file not found: {missing}"))
            continue
        resolver.referenced.add(path.resolve())
        if path.stat().st_size > MAX_DOCUMENT_BYTES:
            add(_missing(label, "over the 64 MB figure limit"))
            continue
        add(image_part(path.read_bytes(), path.suffix, label, budget))
    add(text[pos:])
    return segments


# Titles

# Ignore section headings when inferring the title.
SECTION_NAMES = re.compile(r"(?:\d+[.)]?\s*)?(?:abstract|summary|introduction|background|purpose|overview|keywords|"
                           r"(?:materials and )?methods|results(?: and discussion)?|discussion|conclusions?|references|"
                           r"acknowledge?ments|author contributions|supplementary (?:materials|information))[:.]?", re.I)
# PDF metadata may name the generating application.
PLACEHOLDER_TITLE = re.compile(r"microsoft (?:word|powerpoint) - |^untitled\b|^document\d*$|\.(?:docx?|pptx?|tex|pdf)$", re.I)


def _is_section_name(heading: str) -> bool:
    return bool(SECTION_NAMES.fullmatch(heading.strip(" *_")))


def _first_line(text: str) -> str:
    """Find a short title line outside front matter, images, and headings."""
    text = re.sub(r"^---\n.*?\n---\n", "", text, flags=re.DOTALL)
    for line in text.splitlines():
        line = re.sub(r"<[^>]+>|!\[[^\]]*\]\([^)]*\)", "", line).strip(" #*_")
        if line:
            return line if len(line) <= 200 and not _is_section_name(line) else ""
    return ""


# Markdown

# Angle brackets allow spaces in paths. Alt text supports one level of nested brackets.
_MD_ALT = r"(?:[^\[\]]|\[[^\[\]]*\])*"
_MD_SHORTCUT_ALT = r"(?:[^\[\]\n]|\[[^\[\]\n]*\])+"
MD_IMAGE = re.compile(
    rf"!\[(?P<alt>{_MD_ALT})\]\(\s*(?:<(?P<aref>[^>\n]+)>|(?P<ref>(?:[^()\s<>]|\([^()\s<>]*\))+|[^)\s<>]+))(?:\s+[\"'][^\"']*[\"'])?\s*\)"
    rf"|!\[(?P<ralt>{_MD_ALT})\]\[(?P<rref>[^\]]*)\]"
    rf"|!\[(?P<shortcut_alt>{_MD_SHORTCUT_ALT})\](?![\[(])"  # shortcut reference: ![Fig] with a [Fig]: definition
    r"|<img\b[^>]*?\bsrc\s*=\s*[\"'](?P<src>[^\"']+)[\"'][^>]*>"
    r"|^[ \t]*(?:`{3,}|:{3,})\{(?:figure|image)\}[ \t]+(?P<myst>\S+)"
    r"|^[ \t]*:src:[ \t]+(?P<srcopt>\S+)",
    re.MULTILINE,
)
MD_REF_LINK = re.compile(r"(?<!!)\[([^\]\n]+)\]\[([^\]\n]*)\]")
# Keep bibliography entries such as "[1]: https://doi.org/… Smith J. 2020."
MD_REF_DEF = re.compile(r"^[ \t]{0,3}\[(?!\^)([^\]\n]+)\]:[ \t]*(?:<([^>\n]+)>|([^\s<>]+))"
                        r"(?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^)\n]*\)))?[ \t]*(?:\n|\Z)", re.MULTILINE)


def _load_markdown(path: Path, resolver: _Resolver, budget: ImageBudget, text: str | None = None,
                   notes: list[str] | None = None) -> Document:
    notes = list(notes or [])
    if text is None:
        text = decode_text(path.read_bytes(), path.name, notes)
    text = text.replace("\r\n", "\n")
    title = None
    front = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if front:
        t = re.search(r"^title:\s*[\"']?(.+?)[\"']?\s*$", front.group(1), re.MULTILINE)
        title = t.group(1) if t else None
    if not title:
        heading = re.search(r"^#\s+(.+?)\s*#*\s*$", text, re.MULTILINE)
        if not heading:
            title = path.stem
        elif _is_section_name(heading.group(1)):
            title = _first_line(text) or path.stem
        else:
            title = heading.group(1)

    # Remove link definitions, including base64 images in Google Docs exports.
    def is_definition(m: re.Match) -> bool:
        target = m.group(2) or m.group(3)
        return bool(re.match(r"https?://|data:|mailto:|#", target) or "/" in target or re.search(r"\.\w{2,5}$", target))

    definitions = {m.group(1).strip().lower(): m.group(2) or m.group(3) for m in MD_REF_DEF.finditer(text) if is_definition(m)}
    text = MD_REF_DEF.sub(lambda m: "" if is_definition(m) else m.group(0), text)
    # Replace inline base64 data with short image names.
    embedded: dict[str, str] = {}

    def stash(m: re.Match) -> str:
        name = f"embedded-image-{len(embedded) + 1}"
        embedded[name] = m.group(0)
        return name

    text = re.sub(r"data:[\w.+-]+/[\w.+-]+;base64,[A-Za-z0-9+/=\s]+?(?=\)|>|\"|')", stash, text)
    # Expand only defined reference links. Preserve bracket pairs like counts[i][j].
    def inline(m: re.Match) -> str:
        url = definitions.get((m.group(2) or m.group(1)).strip().lower())
        if url is None:
            return m.group(0)
        return f"[{m.group(1)}]({url})" if re.match(r"https?://", url) else m.group(1)

    text = MD_REF_LINK.sub(inline, text)

    refs = []
    for m in MD_IMAGE.finditer(text):
        if m.group("shortcut_alt") is not None:
            ref = definitions.get(m.group("shortcut_alt").strip().lower())
            if ref is not None:  # without a definition, "![note]" is just text
                refs.append((m.end(), ref, m.group("shortcut_alt").strip()))
        elif m.group("ralt") is not None:
            key = (m.group("rref") or m.group("ralt")).strip().lower()
            ref = definitions.get(key)
            refs.append((m.end(), ref, m.group("ralt").strip()))
        else:
            ref = m.group("aref") or m.group("ref") or m.group("src") or m.group("myst") or m.group("srcopt")
            refs.append((m.end(), embedded.get(ref, ref), (m.group("alt") or "").strip()))
    return _assemble(title, _split_on_images(text, refs, resolver, budget), notes)


# LaTeX

TEX_INCLUDE = re.compile(
    r"\\(?:input|include|subfile)\s*\{(?P<name>[^}]+)\}"
    r"|\\input\s+(?P<bare>[^\s{}\\%]+)"  # \input chapter, without braces
    # \import resolves from the main folder, \subimport from the current file.
    r"|\\(?P<sub>sub)?(?:import|inputfrom|includefrom)\*?\s*\{(?P<dir>[^}]*)\}\s*\{(?P<file>[^}]+)\}")
# Only count conditionals closed by \fi when tracking nesting.
TEX_IF = re.compile(r"\\(?:(?P<open>if(?!thenelse)[a-zA-Z]*)(?![a-zA-Z])(?!\s*\{)|(?P<else>else)(?![a-zA-Z])|(?P<fi>fi)(?![a-zA-Z]))")
TEX_IFFALSE = re.compile(r"\\iffalse(?![a-zA-Z])")
TEX_DOCCLASS = re.compile(r"\\documentclass\s*(?:\[[^\]]*\]\s*)?\{(?P<cls>[^}]+)\}")
TEX_SUB_CLASSES = {"subfiles", "standalone"}
TEX_GRAPHICS = re.compile(r"\\include(?P<svg>svg)?(?(svg)|graphics)\*?\s*(?:\[[^\]]*\]\s*){0,2}\{(?P<ref>[^}]+)\}")
TEX_GRAPHICSPATH = re.compile(r"\\graphicspath\s*\{((?:\s*\{[^}]*\})+)\s*\}")
# Percent signs in verbatim text are literal.
TEX_VERBATIM = re.compile(r"\\begin\{(verbatim\*?|Verbatim|lstlisting|minted)\}.*?\\end\{\1\}"
                          r"|\\verb\*?([^\sa-zA-Z*])[^\n]*?\2", re.DOTALL)
TEX_BIB = re.compile(r"\\(?:bibliography|addbibresource)\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}")
TEX_CITE = re.compile(r"\\[a-zA-Z]*cite[a-zA-Z]*\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^}]+)\}")


def _read_source(path: Path, notes: list[str] | None = None) -> str:
    if path.stat().st_size > MAX_DOCUMENT_BYTES:
        raise ValueError(f"{path.name} exceeds the 64 MB source file limit.")
    return decode_text(path.read_bytes(), path.name, notes)


def _drop_false_blocks(text: str) -> str:
    r"""Remove comment environments and balanced \iffalse blocks, keeping any \else branch."""
    text = re.sub(r"\\begin\{comment\}.*?\\end\{comment\}", "", text, flags=re.DOTALL)
    out, pos = [], 0
    while start := TEX_IFFALSE.search(text, pos):
        depth, live, end = 1, None, None
        for m in TEX_IF.finditer(text, start.end()):
            if m["open"]:
                depth += 1
            elif m["fi"]:
                depth -= 1
                if not depth:
                    end = m
                    break
            elif depth == 1 and live is None:
                live = m.end()
        if end is None:
            break
        out += [text[pos:start.start()], text[live:end.start()] if live is not None else ""]
        pos = end.end()
    return "".join(out) + text[pos:]


def _strip_tex_comments(text: str) -> str:
    r"""Strip LaTeX comments and disabled blocks, preserving \% and verbatim text."""
    def uncomment(s: str) -> str:
        s = re.sub(r"^[ \t]*%[^\n]*\n?", "", s, flags=re.MULTILINE)
        return re.sub(r"(?<!\\)((?:\\\\)*)%[^\n]*", r"\1", s)  # a % after an even number of backslashes

    out, pos = [], 0
    for m in TEX_VERBATIM.finditer(text):
        out += [uncomment(text[pos:m.start()]), m.group(0)]
        pos = m.end()
    return _drop_false_blocks("".join(out + [uncomment(text[pos:])]))


def _bibliography(text: str, main: Path, resolver: "_Resolver", notes: list[str]) -> str:
    """Prefer the compiled bibliography, falling back to cited entries from local .bib files."""
    names = [n.strip() for m in TEX_BIB.finditer(text) for n in m.group(1).split(",") if n.strip()]
    if not names:
        return ""
    bbl = main.with_suffix(".bbl")
    if resolver.allows(bbl) and bbl.is_file():
        found = _read_source(bbl, notes)
    else:
        cited = {k.strip() for m in TEX_CITE.finditer(text) for k in m.group(1).split(",")}
        entries = []
        for name in names:
            target = resolver.dirs[0] / name
            target = target if target.suffix else target.with_suffix(".bib")
            if not (resolver.allows(target) and target.is_file()):
                notes.append(f"Bibliography file not found: {name}. The model sees citation keys, not the references.")
                continue
            for entry in re.split(r"(?m)^(?=[ \t]*@)", _read_source(target, notes)):
                key = re.match(r"\s*@\w+\s*\{\s*([^,\s]+)", entry)
                if key and (key.group(1) in cited or "*" in cited):
                    entries.append(entry.strip())
        found = "\n\n".join(entries)
    if len(found) > MAX_BIBLIOGRAPHY_CHARS:
        notes.append(f"Bibliography cut to {MAX_BIBLIOGRAPHY_CHARS:,} characters; later references aren't sent to the model.")
        found = found[:MAX_BIBLIOGRAPHY_CHARS]
    return f"\n\n--- BIBLIOGRAPHY ---\n\n{found}\n" if found.strip() else ""


def _tex_file(target: Path) -> Path:
    r"""Resolve \input with an optional .tex extension, including dotted names like sec1.2."""
    if target.suffix.lower() == ".tex":
        return target
    tex = Path(f"{target}.tex")
    return target if target.suffix and target.is_file() and not tex.is_file() else tex


def _expand_tex(path: Path, resolver: _Resolver, seen: set, depth: int, notes: list[str]) -> str:
    """Inline manuscript files, with path, cycle, and size guards."""
    if depth > MAX_INCLUDE_DEPTH:
        notes.append(f"Stopped following \\input at depth {MAX_INCLUDE_DEPTH}: {path.name}")
        return ""
    text = _strip_tex_comments(_read_source(path, notes).replace("\r\n", "\n"))

    def sub(m: re.Match) -> str:
        if m["file"]:
            folder, file = m["dir"].strip(), m["file"].strip()
            name = f"{folder.rstrip('/')}/{file}" if folder else file
            target = (path.parent if m["sub"] else resolver.dirs[0]) / folder / file
        else:
            name = (m["name"] or m["bare"]).strip()
            target = resolver.dirs[0] / name
        target = _tex_file(target)
        if not resolver.allows(target):
            notes.append(f"Included file is outside the manuscript folder: {name}")
            return m.group(0)
        key = target.resolve()
        if key in seen:
            return m.group(0)
        if len(seen) >= MAX_INCLUDED_FILES:
            notes.append(f"Stopped following \\input after {MAX_INCLUDED_FILES} files")
            return m.group(0)
        if not target.is_file():
            notes.append(f"Included file not found: {name}")
            return m.group(0)
        seen.add(key)
        return f"--- begin {name} ---\n{_expand_tex(target, resolver, seen, depth + 1, notes)}\n--- end {name} ---"

    return TEX_INCLUDE.sub(sub, text)


def _load_latex(path: Path, resolver: _Resolver, budget: ImageBudget) -> Document:
    notes: list[str] = []
    text = _expand_tex(path, resolver, {path.resolve()}, 0, notes)
    title = path.stem
    t = re.search(r"\\title\s*(?:\[[^\]]*\])?\s*\{", text)
    if t:  # balanced braces, so \title{A \emph{B} C} isn't cut short
        depth, i = 1, t.end()
        while i < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        raw = re.sub(r"\\[a-zA-Z]+\*?\s*(?:\[[^\]]*\])?", "", text[t.end() : i - 1]).replace("{", "").replace("}", "")
        title = re.sub(r"\s+", " ", raw).strip() or title
    for m in TEX_GRAPHICSPATH.finditer(text):
        for d in re.findall(r"\{([^}]*)\}", m.group(1)):
            resolver.dirs.append(path.parent / d)
    refs = [(m.end(), m.group("ref") + (".svg" if m["svg"] and not m.group("ref").lower().endswith(".svg") else ""), None)
            for m in TEX_GRAPHICS.finditer(text)]
    segments = _split_on_images(text, refs, resolver, budget)
    return _assemble(title, segments + [_bibliography(text, path, resolver, notes)], notes)


# Archive handling


def validate_archive(archive: Path) -> None:
    """Bound ZIP and Word expansion before a document parser reads their XML."""
    with zipfile.ZipFile(archive) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_FILES or sum(i.file_size for i in infos) > MAX_ZIP_BYTES:
            raise ValueError(f"{archive.name} is too large to unpack (over {MAX_ZIP_FILES} files or 500 MB)")


def zip_entry_problem(exc: Exception) -> str:
    """Describe why an archive entry could not be read."""
    if isinstance(exc, NotImplementedError):
        return "it uses a compression method this app can't read. Re-create the ZIP with your computer's built-in tool"
    if isinstance(exc, RuntimeError):  # zipfile's "password required"
        return "it's password-protected"
    if isinstance(exc, zipfile.BadZipFile):
        return "it's damaged"
    return "its name clashes with another file or folder in the ZIP, or isn't allowed on this computer"


def _safe_extract(archive: Path, dest: Path, notes: list[str] | None = None) -> list[Path]:
    """Extract only inside dest and report skipped entries."""
    validate_archive(archive)
    with zipfile.ZipFile(archive) as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        out = []
        for info in infos:
            target = (dest / info.filename).resolve()
            if not target.is_relative_to(dest.resolve()) or "__MACOSX" in info.filename:
                continue
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            except (NotImplementedError, RuntimeError, zipfile.BadZipFile, OSError) as exc:
                if notes is not None:
                    notes.append(f"Skipped {info.filename} in {archive.name}: {zip_entry_problem(exc)}.")
                if target.is_file():
                    target.unlink()
                continue
            out.append(target)
    return out


def _pick_main(files: list[Path]) -> Path:
    candidates = [f for f in files if f.suffix.lower() in PAPER_SUFFIXES and not f.name.startswith(".")]
    candidates = [f for f in candidates if not f.name.lower().startswith("readme")] or candidates
    tex_sources = {f: _strip_tex_comments(_read_source(f)) for f in candidates if f.suffix.lower() == ".tex"}
    tex_main = [
        f for f, src in tex_sources.items()
        if (m := TEX_DOCCLASS.search(src)) and m.group("cls").strip().lower() not in TEX_SUB_CLASSES
    ]
    docx = [f for f in candidates if f.suffix.lower() == ".docx"]
    if not tex_main and len(docx) == 1:
        return docx[0]
    if len(tex_main) == 1:
        return tex_main[0]
    for name in ("main.tex", "paper.tex", "index.md", "index.qmd", "paper.md", "main.md"):
        for f in tex_main or candidates:
            if f.name == name:
                return f
    if len(tex_main) > 1:
        candidate_paths = {c.resolve() for c in candidates}

        def includes(f: Path) -> set[Path]:
            me = f.resolve()
            found = set()
            for m in TEX_INCLUDE.finditer(tex_sources[f]):
                target = (f.parent / m["dir"].strip() / m["file"].strip()) if m["file"] else (f.parent / (m["name"] or m["bare"]).strip())
                resolved = _tex_file(target).resolve()
                if resolved != me and resolved in candidate_paths:
                    found.add(resolved)
            return found

        included_by = {f: includes(f) for f in tex_main}
        parents = [f for f in tex_main if included_by[f]]
        if len(parents) == 1:
            return parents[0]
        if len(parents) > 1:
            all_included = set().union(*included_by.values())
            roots = [f for f in parents if f.resolve() not in all_included]
            if len(roots) == 1:
                return roots[0]
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        pdfs = [f.name for f in files if f.suffix.lower() == ".pdf"]
        raise ValueError("This ZIP has no Word, Markdown, LaTeX, or text file to read as the paper."
                         + (" To review a PDF, upload the PDF itself, not a ZIP." if pdfs else ""))
    shown = tex_main if len(tex_main) > 1 else candidates
    names = ", ".join(sorted(f.name for f in shown)[:6]) + (", …" if len(shown) > 6 else "")
    target = "main.tex" if tex_main else "index.md"
    raise ValueError(
        f"Couldn't tell which file is the paper. The ZIP has {len(shown)} possible main files ({names}). Rename the paper's "
        f"main file to {target}, or take the others (such as a response letter or template) out of the ZIP, and upload it again."
    )


def load_paper(path: str | Path, extra_files: list[Path] = (), limits: dict | None = None,
               *, alone: bool = False, _root: Path | None = None) -> Document:
    """Load a paper and its figures. In a shared folder, set alone to restrict
    external references to the supplied extra_files."""
    limits = limits or {}
    path = Path(path)
    if path.suffix.lower() not in {".pdf", ".zip"} and path.stat().st_size > MAX_DOCUMENT_BYTES:
        raise ValueError(f"{path.name} exceeds the 64 MB document limit.")
    budget = ImageBudget(limits.get("max_images", 40), limits.get("max_image_bytes_total", 20_000_000))
    extra_files = [Path(f) for f in extra_files]
    if path.suffix.lower() == ".zip":
        workdir = Path(tempfile.mkdtemp(prefix="omnicheck-paper-"))
        try:
            notes: list[str] = []
            files = _safe_extract(path, workdir, notes)
            doc = load_paper(_pick_main(files), extra_files + files, limits, _root=workdir)
            return replace(doc, notes=notes + doc.notes)
        except zipfile.BadZipFile:
            raise ValueError(f"Couldn't read {path.name}. Is it a valid ZIP file? A password-protected file can't be read.") from None
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
    if path.suffix.lower() == ".pdf":
        return _hide_private_links(_load_pdf(path), pdf=True)
    if path.suffix.lower() not in PAPER_SUFFIXES:
        raise ValueError(format_advice(path.name, "Word (.docx), Markdown (.md, .qmd, .Rmd), LaTeX (.tex), PDF, or a ZIP"))
    resolver = _Resolver(path.parent, extra_files, _root, alone and _root is None)
    if path.suffix.lower() == ".tex":
        doc = _load_latex(path, resolver, budget)
    elif path.suffix.lower() == ".docx":
        from .word import docx_to_markdown

        try:
            notes = []
            doc = _load_markdown(path, resolver, budget, docx_to_markdown(path, notes), notes)
        except zipfile.BadZipFile:
            raise ValueError(f"Couldn't read {path.name}. Is it a valid Word file? A password-protected file can't be read.") from None
    else:
        doc = _load_markdown(path, resolver, budget)
    if not doc.plain_text.strip() and not doc.image_count:
        raise ValueError(f"No text found in {path.name}.")
    if extra_files and _root is None:  # ZIP members aren't individually selected figures
        unused = [f.name for f in extra_files if f.resolve() not in resolver.referenced]
        if unused:
            example = r"\includegraphics{plot.png}" if path.suffix.lower() == ".tex" else "![Figure](plot.png)"
            doc.notes.append(f"These uploads won’t be sent because no figure reference matched them: {', '.join(unused)}. "
                             f"Use the matching filename in a reference like {example}, then upload the revised paper.")
    return _hide_private_links(doc)


def _load_pdf(path: Path) -> Document:
    """Keep the PDF and its links alongside extracted text for text-only requests."""
    if path.stat().st_size > MAX_PDF_BYTES:
        raise ValueError(f"{path.name} is over {MAX_PDF_BYTES // 2**20} MB. Try exporting it with smaller images, or "
                         "without appended supplementary material.")
    data = path.read_bytes()
    try:
        with open_pdf(data) as pdf:
            pages = len(pdf)
            if pages > MAX_PDF_PAGES:
                raise _PDFLimitExceeded(f"{path.name} has {pages} pages; the limit is {MAX_PDF_PAGES}. If supplementary "
                                        "material is appended, upload the main text on its own, or use the Word or LaTeX version.")
            title = pdf.get_metadata_value("Title").strip()
            text, links = read_text(pdf, include_links=True)
    except _PDFLimitExceeded:
        raise
    except PasswordProtected:
        raise ValueError(f"{path.name} is password-protected. Save a copy without a password and upload that.") from None
    except Exception as e:
        raise ValueError(f"Couldn't read {path.name}. Is it a valid PDF?") from e
    if not text:
        raise ValueError(f"No text found in {path.name}. Scanned PDFs need selectable text.")
    if PLACEHOLDER_TITLE.search(title):
        title = ""
    title = title or next((line.strip() for line in text.splitlines() if line.strip()), path.stem)
    part = {"type": "document", "media_type": "application/pdf", "data": base64.standard_b64encode(data).decode(),
            "filename": path.name, "pages": pages, "detail": "high"}
    if not links:
        return Document(title=title, parts=[part], plain_text=text)
    links = PDF_LINKS + links
    return Document(title=title, parts=[part, {"type": "text", "text": links}], plain_text=text + links)
