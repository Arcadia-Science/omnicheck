"""Convert Word manuscripts to Markdown and export rendered reviews to Word."""

import html
import io
import re
import shutil
import zipfile
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

import mammoth
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor

from .paper import validate_archive

STYLE_MAP = """
p[style-name='Title'] => h1:fresh
p[style-name='Subtitle'] => h2:fresh
"""
INLINE = {"strong": "**", "b": "**", "em": "*", "i": "*", "s": "~~", "sup": "<sup>", "sub": "<sub>"}
CLOSE = {"sup": "</sup>", "sub": "</sub>"}


class _ToMarkdown(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.lists: list[list] = []  # [kind, counter]
        self.table_depth = 0
        self.backlink = False  # footnote backlink
        self.link: tuple[str, int] | None = None  # URL and starting offset in out

    def _write(self, text: str) -> None:
        self.out.append(text)

    def handle_starttag(self, tag, attrs):
        # Keep HTML for merged cells, nested tables, and embedded figures.
        if tag == "table":
            if not self.table_depth:
                self._write("\n\n")
            self.table_depth += 1
        if self.table_depth:
            self._write(self.get_starttag_text())
            return
        a = dict(attrs)
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._write("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "p" and self.lists:  # a list item's second paragraph needs a space
            self._write("" if self.out[-1].endswith(" ") else " ")
        elif tag == "p":
            self._write("\n\n")
        elif tag == "a" and a.get("href", "").startswith(("#footnote-ref", "#endnote-ref")):
            self.backlink = True
        elif tag == "a" and a.get("href", "").startswith(("http://", "https://")):
            self.link = (a["href"], len(self.out))
        elif tag in INLINE:
            self._write(INLINE[tag])
        elif tag == "br":
            self._write("\n")
        elif tag == "img":
            alt = " ".join((a.get("alt") or "").split()).replace("[", "(").replace("]", ")")
            self._write(f"\n\n![{alt}]({a.get('src', '')})\n\n")
        elif tag in ("ul", "ol"):
            if not self.lists:
                self._write("\n")
            self.lists.append([tag, 0])
        elif tag == "li" and self.lists:
            self.lists[-1][1] += 1
            kind, n = self.lists[-1]
            self._write("\n" + "  " * (len(self.lists) - 1) + ("- " if kind == "ul" else f"{n}. "))

    def handle_endtag(self, tag):
        if self.table_depth:
            self._write(f"</{tag}>")
            if tag == "table":
                self.table_depth -= 1
                if not self.table_depth:
                    self._write("\n\n")
            return
        if tag == "a":
            self.backlink = False
            if self.link:
                href, start = self.link
                text = "".join(self.out[start:])
                # Avoid wrapping bare URLs and linked figures in another link.
                if text.strip() and text.strip().rstrip("/") != href.rstrip("/") and "![" not in text:
                    self.out[start:] = [f"[{text}]({href})"]
                self.link = None
        elif tag in INLINE:
            self._write(CLOSE.get(tag, INLINE[tag]))
        elif tag in ("ul", "ol") and self.lists:
            self.lists.pop()
            if not self.lists:
                self._write("\n\n")

    def handle_data(self, data):
        if self.table_depth:
            self._write(escape(data, quote=False))
        elif not self.backlink:
            self._write(data)


MATH_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
BODY_PARTS = ("word/document.xml", "word/footnotes.xml", "word/endnotes.xml")
# Mammoth silently skips charts and SmartArt.
DRAWINGS = {"chart": re.compile(r'uri="http://schemas\.(?:openxmlformats\.org/drawingml/2006/chart|microsoft\.com/office/drawing/2014/chartex)"'),
            "SmartArt graphic": re.compile(r'uri="http://schemas\.openxmlformats\.org/drawingml/2006/diagram"'),
            # Linked pictures are stored outside the document.
            "linked picture": re.compile(r'<a:blip\b(?![^>]*\br:embed=)[^>]*\br:link=')}
# Translate conversion warnings and omit empty markers.
ELEMENT_WORDS = {"w:contentPart": "ink drawings", "w:altChunk": "embedded documents", "w:subDoc": "subdocuments",
                 "w:dir": "right-to-left text", "w:bdo": "right-to-left text"}
EMPTY_ELEMENTS = {"w:permStart", "w:permEnd"}
ATTRS = r"(?:\s+[\w:.-]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*\s*"  # allow > inside attribute values


def _local(el) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _child(el, name: str):
    return next((c for c in el if _local(c) == name), None)


def _group(s: str) -> str:
    return s if re.fullmatch(r"[\w.]+|.", s) else f"({s})"


def _math_text(el) -> str:
    """Render Office math as linear text, including fractions and scripts."""
    def part(name: str) -> str:
        child = _child(el, name)
        return _math_text(child) if child is not None else ""

    def prop(props: str, name: str, default: str) -> str:
        found = _child(_child(el, props), name) if _child(el, props) is not None else None
        return default if found is None else found.get(f"{{{MATH_NS}}}val", default)

    name = _local(el)
    if name == "t":
        return el.text or ""
    if name == "f":
        return f"{_group(part('num'))}/{_group(part('den'))}"
    if name in ("sSup", "sSub", "sSubSup", "sPre"):
        scripts = (f"_{_group(part('sub'))}" if name != "sSup" else "") + (f"^{_group(part('sup'))}" if name != "sSub" else "")
        return scripts + part("e") if name == "sPre" else part("e") + scripts
    if name == "rad":
        degree = part("deg")
        return f"{f'root({degree})' if degree else '√'}({part('e')})"
    if name == "d":
        inner = prop("dPr", "sepChr", "|").join(_math_text(c) for c in el if _local(c) == "e")
        return prop("dPr", "begChr", "(") + inner + prop("dPr", "endChr", ")")
    if name == "nary":
        sub, sup = part("sub"), part("sup")
        return (prop("naryPr", "chr", "∫") + (f"_{_group(sub)}" if sub else "") + (f"^{_group(sup)}" if sup else "")
                + " " + part("e"))
    if name == "func":
        arg = part("e")
        return part("fName") + (arg if arg.startswith("(") else f"({arg})")
    if name in ("limLow", "limUpp"):
        return part("e") + ("_" if name == "limLow" else "^") + _group(part("lim"))
    if name == "acc":
        return part("e") + prop("accPr", "chr", "̂")
    if name == "m":
        rows = (", ".join(_math_text(e) for e in row if _local(e) == "e") for row in el if _local(row) == "mr")
        return "[" + "; ".join(rows) + "]"
    if name == "eqArr":
        return "; ".join(_math_text(c) for c in el if _local(c) == "e")
    return "".join(_math_text(c) for c in el if not _local(c).endswith("Pr"))  # Pr: formatting properties


def _equations_and_fields_as_text(xml: str) -> tuple[str, int]:
    """Replace equations and simple fields with text. Return the XML and equation count."""
    declared = dict(re.findall(r'xmlns:([\w.-]+)="([^"]*)"', xml))
    wrapper = "<root " + " ".join(f'xmlns:{p}="{escape(u)}"' for p, u in declared.items()) + ">{}</root>"
    w = next((p for p, u in declared.items() if u == WORD_NS), "w")
    count = 0

    def run(text: str) -> str:
        return f'<{w}:r><{w}:t xml:space="preserve">{escape(text, quote=False)}</{w}:t></{w}:r>'

    def equation(m: re.Match) -> str:
        nonlocal count
        count += 1
        try:
            text = _math_text(ElementTree.fromstring(wrapper.format(m.group(0)))[0])
        except ElementTree.ParseError:
            text = html.unescape(re.sub(r"<[^>]+>", "", m.group(0)))
        return run(f"[equation: {' '.join(text.split())}]")

    for m in (prefix for prefix, uri in declared.items() if uri == MATH_NS):
        omath = re.compile(rf"<{m}:oMath\b{ATTRS}/>|<{m}:oMath\b{ATTRS}>.*?</{m}:oMath>", re.DOTALL)

        def display(para: re.Match, omath=omath) -> str:  # one paragraph per display equation
            return f"<{w}:r><{w}:br/></{w}:r>".join(equation(e) for e in omath.finditer(para.group(1)))

        xml = re.sub(rf"<{m}:oMathPara\b{ATTRS}>(.*?)</{m}:oMathPara>", display, xml, flags=re.DOTALL)
        xml = omath.sub(equation, xml)
    xml = re.sub(rf"<{w}:fldSimple\b{ATTRS}/>|</?{w}:fldSimple\b{ATTRS}>", "", xml)
    return xml, count


def _readable_docx(path: Path) -> tuple[bytes | None, int, bool, dict[str, int]]:
    """Return the optional rewritten document, equation count, tracked-change flag,
    and count of unsupported charts and SmartArt graphics."""
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        changed, count, tracked = {}, 0, False
        drawings = dict.fromkeys(DRAWINGS, 0)
        for name in BODY_PARTS:
            if name in names:
                xml = zf.read(name).decode("utf-8")
                for kind, pattern in DRAWINGS.items():
                    drawings[kind] += len(pattern.findall(xml))
                if not tracked:
                    w = next((p for p, u in re.findall(r'xmlns:([\w.-]+)="([^"]*)"', xml) if u == WORD_NS), "w")
                    if re.search(rf"<{re.escape(w)}:(?:ins|del)(?=[\s>/])", xml):
                        tracked = True
                if "oMath" in xml or "fldSimple" in xml:
                    changed[name], n = _equations_and_fields_as_text(xml)
                    count += n
        if "word/comments.xml" in names and re.search(rb"<w:comment\b", zf.read("word/comments.xml")):
            drawings["comment"] = 1
        if not changed:
            return None, 0, tracked, drawings
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dest:
            for info in zf.infolist():
                if info.filename in changed:
                    dest.writestr(info.filename, changed[info.filename])
                else:
                    with zf.open(info) as src, dest.open(info.filename, "w") as dst:
                        shutil.copyfileobj(src, dst)
    return out.getvalue(), count, tracked, drawings


def docx_to_markdown(path: Path, notes: list[str] | None = None) -> str:
    """Convert a manuscript and append conversion warnings to notes."""
    validate_archive(path)
    rewritten, equations, tracked_changes, drawings = _readable_docx(path)
    with io.BytesIO(rewritten) if rewritten else open(path, "rb") as f:
        result = mammoth.convert_to_html(f, style_map=STYLE_MAP)
    if notes is not None:
        if tracked_changes:
            notes.append("This Word file has tracked changes. They were read as accepted: insertions kept, deletions left out. "
                         "To review a different version, accept or reject the changes in Word first.")
        if equations:
            notes.append(f"Sent {equations} Word equation{'s' if equations > 1 else ''} as plain text, marked [equation: …]. "
                         "Complex equations may not read exactly as typeset.")
        comments = drawings.pop("comment", 0)
        linked = drawings.pop("linked picture", 0)
        left_out = [f"{n} {kind}{'s' if n > 1 else ''}" for kind, n in drawings.items() if n]
        if left_out:
            notes.append(f"Left out {' and '.join(left_out)}, which can't be converted. To include one, "
                         "paste it into the document as a picture.")
        if linked:
            notes.append(f"Left out {linked} picture{'s' if linked > 1 else ''} linked to {'files' if linked > 1 else 'a file'} "
                         "outside the document (inserted with Link to File). To include one, insert the picture itself: "
                         "Insert → Pictures, without Link to File.")
        if comments:
            notes.append("This Word file has comments. They were left out, so the model won't see them.")
        skipped = [m.message.rsplit(": ", 1)[-1] for m in result.messages
                   if m.message.startswith("An unrecognised element was ignored")]
        words = sorted(dict.fromkeys(ELEMENT_WORDS[n] for n in skipped if n in ELEMENT_WORDS))
        if any(n not in ELEMENT_WORDS and n not in EMPTY_ELEMENTS for n in skipped):
            words.append("other content")
        if words:
            notes.append(f"Some Word content couldn't be converted, so the model won't see it ({', '.join(words)}).")
    html_text = result.value
    parser = _ToMarkdown()
    parser.feed(html_text)
    parser.close()
    text = "".join(parser.out)
    lines = [line.rstrip() for line in text.split("\n")]
    out, blank = [], 0
    for line in lines:
        blank = blank + 1 if not line else 0
        if blank <= 1:
            out.append(line)
    return "\n".join(out).strip() + "\n"


MONO = "Courier New"
RUN_FORMATS = {"strong": "bold", "b": "bold", "em": "italic", "i": "italic", "s": "strike", "del": "strike",
               "sup": "superscript", "sub": "subscript"}


class _ToDocx(HTMLParser):
    """Translate sanitized HTML into Word paragraphs, lists, tables, and formatted runs."""

    def __init__(self, doc):
        super().__init__(convert_charrefs=True)
        self.doc, self.para = doc, None
        self.inline: list[str] = []
        self.lists: list[str] = []  # "ul" or "ol", per level
        self.quote = self.pre = False
        self.link: tuple[str, list] | None = None  # href, and the runs inside it
        self.rows: list[list[str]] | None = None  # a table's cells, as text
        self.cell: list[str] | None = None

    def _paragraph(self, style=None):
        self.para = self.doc.add_paragraph(style=style)

    def handle_starttag(self, tag, attrs):
        if re.fullmatch(r"h[1-6]", tag):
            self._paragraph(f"Heading {tag[1]}")
        elif tag in ("ul", "ol"):
            self.lists.append(tag)
            self.para = None
        elif tag == "li":
            kind = "Number" if self.lists and self.lists[-1] == "ol" else "Bullet"
            level = min(len(self.lists), 3)
            self._paragraph(f"List {kind}" + (f" {level}" if level > 1 else ""))
        elif tag == "p" and not (self.lists and self.para is not None and not self.para.text):  # an item's first paragraph is the item
            self._paragraph("List Paragraph" if self.lists else "Quote" if self.quote else None)
        elif tag == "blockquote":
            self.quote = True
        elif tag == "pre":
            self.pre = True
            self._paragraph()
        elif tag == "br" and self.para is not None:
            self.para.add_run().add_break()
        elif tag == "a":
            self.link = (dict(attrs).get("href") or "", [])
        elif tag in RUN_FORMATS or tag == "code":
            self.inline.append(tag)
        elif tag == "table":
            self.rows = []
        elif tag == "tr" and self.rows is not None:
            self.rows.append([])
        elif tag in ("td", "th"):
            self.cell = []

    def handle_endtag(self, tag):
        if re.fullmatch(r"h[1-6]", tag) or tag in ("p", "li", "pre"):
            self.para, self.pre = None, self.pre and tag != "pre"
        elif tag in ("ul", "ol") and self.lists:
            self.lists.pop()
            self.para = None
        elif tag == "blockquote":
            self.quote = False
        elif tag == "a" and self.link:
            href, runs = self.link
            self.link = None
            if runs and href.startswith(("http://", "https://")):
                link = OxmlElement("w:hyperlink")
                link.set(qn("r:id"), runs[0].part.relate_to(href, RELATIONSHIP_TYPE.HYPERLINK, is_external=True))
                runs[0]._r.addprevious(link)
                for run in runs:
                    link.append(run._r)
        elif tag in self.inline:
            del self.inline[len(self.inline) - 1 - self.inline[::-1].index(tag)]
        elif tag in ("td", "th") and self.cell is not None and self.rows:
            self.rows[-1].append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "table" and self.rows is not None:
            rows, self.rows = [r for r in self.rows if r], None
            if rows:
                table = self.doc.add_table(rows=len(rows), cols=max(len(r) for r in rows), style="Table Grid")
                for i, row in enumerate(rows):
                    for j, text in enumerate(row):
                        table.cell(i, j).paragraphs[0].add_run(text).bold = i == 0
            self.para = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)
            return
        if self.pre:
            data = data.rstrip("\n")
        else:
            data = re.sub(r"\s+", " ", data)
            if self.para is None and not data.strip():
                return
        if self.para is None:
            self._paragraph("Quote" if self.quote else None)
        if not self.pre and (not self.para.text or self.para.text.endswith("\n")):  # a paragraph's or line's start
            data = data.lstrip()
        run = self.para.add_run(data)
        for tag in self.inline:
            if tag in RUN_FORMATS:
                setattr(run.font, RUN_FORMATS[tag], True)
        if self.pre or "code" in self.inline:
            run.font.name = MONO
        if self.link:
            run.font.underline, run.font.color.rgb = True, RGBColor(0x05, 0x63, 0xC1)
            self.link[1].append(run)


def html_to_docx(html: str, title: str = "") -> bytes:
    doc = Document()
    doc.core_properties.title = title
    parser = _ToDocx(doc)
    parser.feed(html)
    parser.close()
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
