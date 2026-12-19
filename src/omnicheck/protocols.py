"""Convert protocols.io records and shared HTML fields to Markdown."""

import html
import json
import re
from html.parser import HTMLParser

IMAGE_MARKER = re.compile(r"\x00IMG:(\d+)\x00")

UNIT_OVERRIDES = {
    "x g": "× g",
    "Room temperature": "room temperature",
    "ng/μl": "ng/µL",
    "ng/µl": "ng/µL",
    "mg/ml": "mg/mL",
    "µg/ml": "µg/mL",
    "μg/ml": "µg/mL",
}
KEEP_PARENS = re.compile(r"^%\s*\(")
STYLE_MARKERS = {
    "bold": ("**", "**"),
    "italic": ("*", "*"),
    "code": ("`", "`"),
    "sub": ("<sub>", "</sub>"),
    "sup": ("<sup>", "</sup>"),
    "superscript": ("<sup>", "</sup>"),
    "subscript": ("<sub>", "</sub>"),
}
STYLE_ORDER = ["bold", "italic", "code", "sub", "subscript", "sup", "superscript"]
ENDS_WORDISH = re.compile(r"[\w)}]\n?$")
QUANTITIES = ("amount", "concentration", "temperature")  # entity types whose value is under the same key


class _HTMLToMarkdown(HTMLParser):
    """Render links, headings, lists, and table cells while preserving subscripts and superscripts."""

    HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
    BLOCKS = {"p", "div", "ul", "ol", "table", "blockquote", "pre"}
    INLINE = {"strong": "**", "b": "**", "em": "*", "i": "*", "code": "`"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.link: tuple[str, int] | None = None  # href, and where its text starts in out
        self.heading = self.skip = 0  # inside a heading; inside <script> or <style>
        self.cells = 0  # in this table row

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag == "a" and dict(attrs).get("href"):
            self.link = (dict(attrs)["href"], len(self.out))
        elif tag == "li":
            self.out.append("\n- ")
        elif tag == "br":
            self.out.append("\n")
        elif tag == "tr":
            self.out.append("\n")
            self.cells = 0
        elif tag in ("td", "th"):
            self.out.append(" | " if self.cells else "")
            self.cells += 1
        elif tag in self.HEADINGS:
            self.out.append("\n\n**")
            self.heading += 1
        elif tag in self.BLOCKS:
            self.out.append("\n\n")
        elif tag in self.INLINE and not self.heading:
            self.out.append(self.INLINE[tag])
        elif tag in ("sub", "sup"):
            self.out.append(f"<{tag}>")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(self.skip - 1, 0)
        elif tag == "a" and self.link:
            href, start = self.link
            text = "".join(self.out[start:]).strip()
            self.out[start:] = [href if not text or text == href else f"{text} ({href})"]
            self.link = None
        elif tag in self.HEADINGS and self.heading:
            self.out.append("**\n\n")
            self.heading -= 1
        elif tag in self.BLOCKS:
            self.out.append("\n\n")
        elif tag in self.INLINE and not self.heading:
            self.out.append(self.INLINE[tag])
        elif tag in ("sub", "sup"):
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_markdown(value) -> str:
    parser = _HTMLToMarkdown()
    parser.feed(str(value or "").replace("\r", ""))
    parser.close()
    s = "".join(parser.out).replace("\xa0", " ")
    s = re.sub(r"[ \t]+\n", "\n", s)
    s = re.sub(r"\n[ \t]+", "\n", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def parse_protocol_uri(link: str) -> str:
    """The URI slug of a protocols.io link, keeping any /vN version suffix."""
    m = re.search(r"protocols\.io/(?:view|edit|private|run)/([^/?#\s]+(?:/v\d+)?)", link, re.I)
    return m.group(1) if m else ""


def _utf16_units(text: str) -> list[str]:
    """Match Draft.js UTF-16 offsets by padding each astral character with an empty slot."""
    units = []
    for ch in text:
        units.append(ch)
        if ord(ch) > 0xFFFF:
            units.append("")
    return units


class Renderer:
    def __init__(self, units: list | None):
        self.unit_names = {str(u.get("id")): u.get("name") for u in (units or [])}
        self.images: list[dict] = []
        self.warnings: list[str] = []

    def warn(self, msg: str) -> None:
        if msg not in self.warnings:
            self.warnings.append(msg)

    def unit(self, unit_id) -> str:
        name = self.unit_names.get(str(unit_id))
        if name is None:
            self.warn(f"Unknown unit id {unit_id}")
            return f"<unit {unit_id}>"
        if name in UNIT_OVERRIDES:
            return UNIT_OVERRIDES[name]
        m = re.search(r"\(([^)]+)\)\s*$", name)
        if m and not KEEP_PARENS.match(name):
            return m.group(1)
        return name

    @staticmethod
    def duration(seconds) -> str:
        if not seconds:
            return ""
        total = int(float(seconds))
        h, rem = divmod(total, 3600)
        m, s = divmod(rem, 60)
        return " ".join(x for x in (f"{h} h" if h else "", f"{m} min" if m else "", f"{s} s" if s else "") if x)

    @staticmethod
    def quantity(value, unit: str) -> str:
        if unit == "room temperature":
            return f"{value} (room temperature)" if value else "room temperature"
        return f"{_s(value)} {unit}".strip()

    @staticmethod
    def catalog(item: dict, maker_key: str) -> str:
        maker = item.get(maker_key)
        if isinstance(maker, dict):
            maker = maker.get("name")
        bits = [
            maker,
            f"cat. # {item['sku']}" if item.get("sku") else "",
            f"RRID: {item['rrid']}" if item.get("rrid") else "",
            f"CAS {item['cas_number']}" if item.get("cas_number") else "",
        ]
        return "; ".join(b for b in bits if b)

    def entity(self, entity: dict) -> str | None:
        etype = entity.get("type")
        d = entity.get("data") or {}
        label = f"{d['label']}: " if d.get("label") else ""
        if etype in QUANTITIES:
            return f"{{{label}{self.quantity(d.get(etype), self.unit(d.get('unit')))}}}"
        if etype == "duration":
            return f"{{{label}{self.duration(d.get('duration'))}}}"
        if etype == "centrifuge":
            bits = [self.quantity(d.get("centrifuge"), self.unit(d.get("unit")))]
            temp_unit = self.unit(d["temperatureUnit"]) if d.get("temperatureUnit") else ""
            if d.get("temperature") not in (None, "") or temp_unit == "room temperature":
                bits.append(self.quantity(d.get("temperature"), temp_unit))
            bits.append(self.duration(d.get("duration")))
            return f"{{centrifuge: {label}{', '.join(b for b in bits if b)}}}"
        if etype == "shaker":
            bits = [self.quantity(d.get("shaker"), self.unit(d.get("unit"))) if d.get("shaker") not in (None, "") else ""]
            temp_unit = self.unit(d["temperatureUnit"]) if d.get("temperature") not in (None, "") and d.get("temperatureUnit") else ""
            if temp_unit:
                bits.append(self.quantity(d.get("temperature"), temp_unit))
            bits.append(self.duration(d.get("duration")))
            return f"{{shaking: {label}{', '.join(b for b in bits if b)}}}"
        if etype == "protocols":
            uri = f" (https://www.protocols.io/view/{d['uri']})" if d.get("uri") else ""
            return f"{{linked protocol: {_s(d.get('title'))}{uri}}}"
        if etype == "result":
            body = " ".join(self.draft_or_text(d).split())
            return f"{{expected result: {body}}}" if body else None
        if etype == "reagents":
            cat = self.catalog(d, "vendor")
            return f"{{reagent: {_s(d.get('name'))}{'; ' + cat if cat else ''}}}"
        if etype == "equipment":
            name = _s(d.get("name")) + (f" ({d['type']})" if d.get("type") else "")
            cat = self.catalog(d, "brand")
            return f"{{equipment: {name}{'; ' + cat if cat else ''}}}"
        if str(etype).upper() == "LINK" or etype in ("notes", "tables", "image", "images", "IMAGE"):
            return None
        self.warn(f"Unhandled inline entity type '{etype}' (rendered generically)")
        return f"{{{etype}: {d.get('name') or d.get('title') or d.get('url') or ''}}}"


    @staticmethod
    def wrap(text: str, styles: set) -> str:
        if not text.strip() or not styles:
            return text
        lead = text[: len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()) :]
        core = text.strip()
        for style in reversed([s for s in STYLE_ORDER if s in styles]):
            open_, close = STYLE_MARKERS[style]
            core = f"{open_}{core}{close}"
        return f"{lead}{core}{trail}"

    def styled(self, units: list[str], styles: list[set], i: int, j: int) -> str:
        """Group adjacent text with identical formatting."""
        out = []
        while i < j:
            k = i
            while k < j and styles[k] == styles[i]:
                k += 1
            out.append(self.wrap("".join(units[i:k]), styles[i]))
            i = k
        return "".join(out)

    def inline(self, block: dict, entity_map: dict) -> str:
        units = _utf16_units(block.get("text") or "")
        n = len(units)
        styles = [set() for _ in range(n)]
        for r in block.get("inlineStyleRanges") or []:
            style = str(r.get("style")).lower()
            if style not in STYLE_MARKERS:
                if style != "underline":
                    self.warn(f"Unhandled inline style '{r.get('style')}'")
                continue
            for i in range(r["offset"], min(n, r["offset"] + r["length"])):
                styles[i].add(style)
        ents = [None] * n
        for r in block.get("entityRanges") or []:
            for i in range(r["offset"], min(n, r["offset"] + r["length"])):
                ents[i] = str(r["key"])

        out, i = [], 0
        while i < n:  # entities can span style changes
            j = i + 1
            while j < n and ents[j] == ents[i]:
                j += 1
            text = self.styled(units, styles, i, j)
            entity = entity_map.get(ents[i]) if ents[i] is not None else None
            rendered = self.entity(entity) if entity else None
            if rendered is not None:
                # Restore the spacing that protocols.io adds around components in the browser.
                if out and ENDS_WORDISH.search(out[-1]):
                    rendered = " " + rendered
                if j < n and re.match(r"\w", units[j] or " "):
                    rendered += " "
                out.append(rendered)
            elif entity and str(entity.get("type")).upper() == "LINK":
                out.append(f"[{text}]({(entity.get('data') or {}).get('url', '')})")
            else:
                out.append(text)
            i = j
        return "".join(out)

    def table(self, data: dict) -> str:
        titles = data.get("colTitles") or []
        rows = data.get("data") or []
        meta = data.get("cellsMeta") or {}
        width = max([len(titles), *(len(r) for r in rows)]) if (titles or rows) else 0
        if not width:
            return ""

        def cell(r: int, c: int, value) -> str:
            cls = meta.get(f"{chr(65 + c)}_{r + 1}") or {}
            cls = cls.get("className", "") if isinstance(cls, dict) else ""
            v = html.unescape(_s(value)).replace("|", "\\|").replace("\n", " ").strip()
            return self.wrap(v, {s for s in ("bold", "italic") if f"_dt-{s}" in cls})

        header = [titles[c] if c < len(titles) else "" for c in range(width)]
        lines = ["| " + " | ".join(map(str, header)) + " |", "|" + "---|" * width]
        for r, row in enumerate(rows):
            lines.append("| " + " | ".join(cell(r, c, row[c]) if c < len(row) else "" for c in range(width)) + " |")
        if data.get("mergeCells"):
            self.warn("Table has merged cells; rendered unmerged")
        if data.get("legend"):
            lines += ["", f"Table legend: {self.draft_or_text(data['legend'])}"]
        return "\n".join(lines)

    def image(self, d: dict) -> str:
        n = len(self.images) + 1
        url = d.get("source") or d.get("url") or d.get("src") or ""
        is_video = bool(d.get("is_video"))
        self.images.append({"n": n, "url": url, "is_video": is_video})
        kind = "Video" if is_video else "Image"
        caption = " ".join(self.draft_or_text(d.get("legend")).split())
        name = f" ({d['original_name']})" if d.get("original_name") else ""
        return f"**{kind} {n}**{name}\n\n\x00IMG:{n}\x00\n\nCaption: {caption or 'none'}"

    def atomic(self, block: dict, entity_map: dict) -> str:
        for r in block.get("entityRanges") or []:
            entity = entity_map.get(str(r["key"]))
            if not entity:
                continue
            etype, d = entity.get("type"), entity.get("data") or {}
            if etype == "tables":
                return self.table(d)
            if etype in ("notes", "result"):
                body = self.draft_or_text(d)  # rich text, or (in some protocols) a string of it
                body = f"Expected result:\n{body}" if etype == "result" and body else body
                return "\n".join(f"> {line}" if line else ">" for line in body.splitlines())
            if str(etype).lower() in ("image", "images"):
                return self.image(d)
            rendered = self.entity(entity)
            if rendered:
                return rendered
            self.warn(f"Unhandled atomic entity type '{etype}'")
        return self.inline(block, entity_map)

    def draft(self, doc: dict) -> str:
        entity_map = {str(k): v for k, v in (doc.get("entityMap") or {}).items()}
        lines, counters, prev = [], {}, None
        for block in doc.get("blocks") or []:
            btype = block.get("type") or "unstyled"
            depth = block.get("depth") or 0
            if btype == "atomic":
                text = self.atomic(block, entity_map)
            else:
                # A literal ">" at line start would otherwise parse as a blockquote.
                text = re.sub(r"^>", r"\\>", self.inline(block, entity_map).rstrip())
            indent = "  " * depth
            if btype == "unordered-list-item":
                lines.append(f"{indent}- {text}")
            elif btype == "ordered-list-item":
                if prev != "ordered-list-item":
                    counters = {}
                counters[depth] = counters.get(depth, 0) + 1
                lines.append(f"{indent}{counters[depth]}. {text}")
            elif btype.startswith("header-"):
                level = {"one": 3, "two": 4, "three": 5}.get(btype.split("-", 1)[1], 5)
                lines.append(f"\n{'#' * level} {text}\n")
            elif btype == "blockquote":
                lines.append(f"> {text}")
            elif btype == "code-block":
                lines.append(f"    {text}")
            else:
                if btype not in ("unstyled", "atomic", "paragraph") and not btype.startswith("align-"):
                    self.warn(f"Unhandled block type '{btype}' (rendered as paragraph)")
                lines += ["", text]
            prev = btype
        out = "\n".join(lines)
        out = re.sub(r"[ \t]+\n", "\n", out)
        return re.sub(r"\n{3,}", "\n\n", out).strip()

    def draft_or_text(self, value) -> str:
        """Decode a Draft.js field, HTML, or plain text."""
        if not value:
            return ""
        if isinstance(value, str) and value.lstrip().startswith("{"):
            try:
                parsed = json.loads(value)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict) and "blocks" in parsed:
                return self.draft(parsed)
        if isinstance(value, dict) and "blocks" in value:
            return self.draft(value)
        return html_to_markdown(json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value)

    def step(self, step: dict, case: str = "") -> list[str]:
        """Include the case label because step numbers repeat across branches."""
        critical = step.get("critical")
        critical = critical if isinstance(critical, list) else [critical] if isinstance(critical, dict) else []
        tags = [_s(c.get("title")) for c in critical if isinstance(c, dict)]
        tags = ([f"case {case}"] if case else []) + tags
        label = f"**Step {step.get('number')}**" + (f" ({', '.join(tags)})" if tags else "")
        return [label, "", self.draft_or_text(step.get("step")), ""]

    def branching_steps(self, steps: list[dict]) -> list[str]:
        """Follow previous_id chains from each case and restart numbering per branch.
        Append unreachable steps with a conversion warning."""
        by_id = {str(s.get("id")): s for s in steps}
        starts = {str(c.get("first_step_id")) for s in steps for c in s.get("cases") or [] if isinstance(c, dict)}
        after: dict[str, list[dict]] = {}
        for s in steps:
            if str(s.get("id")) not in starts:
                after.setdefault(str(s.get("previous_id") or 0), []).append(s)
        seen: set[str] = set()
        out: list[str] = []

        def chain(first: dict | None, case: str) -> None:
            current_section, step = None, first
            while step is not None and str(step.get("id")) not in seen:
                seen.add(str(step.get("id")))
                section = html_to_markdown(step.get("section"))
                if section and section != current_section:
                    out.extend([f"### {section}" + (f" (case {case})" if case else ""), ""])
                    current_section = section
                out.extend(self.step(step, case))
                cases = [c for c in step.get("cases") or [] if isinstance(c, dict)]
                if cases:
                    out.extend([f"*Step {step.get('number')}{f' (case {case})' if case else ''} branches into "
                                f"{len(cases)} alternative cases. Follow one. Each case's steps are listed in full below, "
                                "numbered as on protocols.io.*", ""])
                    for k, c in enumerate(cases, 1):
                        name = html_to_markdown(c.get("title")) or f"Case {k}"
                        short = html_to_markdown(c.get("short_title"))
                        label = f"{case}.{k}" if case else str(k)
                        heading = f"### Case {label} of step {step.get('number')}: {name}"
                        out.extend([heading + (f" ({short})" if short and short != name else ""), ""])
                        description = self.draft_or_text(c.get("description"))
                        if description:
                            out.extend([description, ""])
                        first = by_id.get(str(c.get("first_step_id")))
                        if first is None:
                            self.warn(f"Case {label} of step {step.get('number')} ({name}): its steps weren't in the export")
                        chain(first, label)
                    current_section = None
                nexts = [s for s in after.get(str(step.get("id")), []) if str(s.get("id")) not in seen]
                if len(nexts) > 1:
                    self.warn(f"Step {step.get('number')} is followed by {len(nexts)} steps outside any case; they're shown in step order")
                step = nexts[0] if nexts else None
                if cases and step is not None:
                    out.extend(["### After the cases", ""])

        roots = after.get("0", []) or [s for s in steps if str(s.get("previous_id") or 0) not in by_id]
        chain(roots[0] if roots else None, "")
        rest = [s for s in steps if str(s.get("id")) not in seen]
        if rest:
            self.warn(f"{len(rest)} step(s) couldn't be placed in the protocol's order or cases; they're listed under 'Unplaced steps'")
            out.extend(["### Unplaced steps", ""])
            for s in rest:
                out.extend(self.step(s))
        return out

    def protocol(self, protocol: dict, steps: list) -> tuple[str, str]:
        title = html_to_markdown(protocol.get("title_html") or protocol.get("title"))
        out = [f"# Protocol: {title}", ""]
        if protocol.get("url"):
            out.append(f"Source: {protocol['url']}")
        if protocol.get("doi"):
            out.append(f"DOI: {protocol['doi']}")
        out.append("")

        def authors(items) -> str:
            lines = []
            for a in items or []:
                name = a.get("name") or " ".join(x for x in (a.get("first_name"), a.get("last_name")) if x)
                lines.append(f"- {name}{' (' + a['affiliation'] + ')' if a.get('affiliation') else ''}")
            return "\n".join(lines)

        def materials(items) -> str:
            lines = []
            for m in items or []:
                cat = self.catalog(m, "vendor")
                lines.append(f"- {_s(m.get('name'))}{' (' + cat + ')' if cat else ''}")
            return "\n".join(lines)

        sections = [
            ("Authors", authors(protocol.get("authors"))),
            ("Abstract", self.draft_or_text(protocol.get("description"))),
            ("Guidelines", self.draft_or_text(protocol.get("guidelines"))),
            ("Before start", self.draft_or_text(protocol.get("before_start"))),
            ("Materials", "\n\n".join(x for x in (materials(protocol.get("materials")),
                                                  self.draft_or_text(protocol.get("materials_text"))) if x)),
            ("Safety warnings", self.draft_or_text(protocol.get("warning"))),
            ("Ethics statement", self.draft_or_text(protocol.get("ethics_statement"))),
        ]
        for heading, body in sections:
            if body:
                out += [f"## {heading}", "", body, ""]

        out += ["## Steps", ""]
        steps = [s for s in steps or [] if isinstance(s, dict)]
        if any(s.get("cases") for s in steps):
            out += self.branching_steps(steps)
        else:
            def step_key(step) -> list[int]:
                return [int(p) if p.isdecimal() else 0 for p in str(step.get("number") or "0").split(".")]

            current = None
            for step in sorted(steps, key=step_key):
                section = html_to_markdown(step.get("section"))
                if section and section != current:
                    out += [f"### {section}", ""]
                    current = section
                out += self.step(step)

        funders = "\n".join(
            f"- {f.get('name') or json.dumps(f)}" if isinstance(f, dict) else f"- {f}"
            for f in protocol.get("funders") or []
        )
        tail = [
            ("Troubleshooting", self.draft_or_text(protocol.get("troubleshooting_items"))),
            ("Protocol references", self.draft_or_text(protocol.get("protocol_references"))),
            ("Citation", self.draft_or_text(protocol.get("manuscript_citation"))),
            ("Acknowledgements", self.draft_or_text(protocol.get("acknowledgements"))),
            ("Funders", funders),
            ("Disclaimer", self.draft_or_text(protocol.get("disclaimer"))),
        ]
        for heading, body in tail:
            if body:
                out += [f"## {heading}", "", body, ""]
        return title, re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


def _s(v) -> str:
    return "" if v is None else str(v)


def render_protocol(protocol: dict, steps: list) -> dict:
    """{title, markdown (with image markers), plain_text, images, warnings}."""
    r = Renderer(protocol.get("units"))
    title, markdown = r.protocol(protocol, steps)
    plain = IMAGE_MARKER.sub(lambda m: f"[Protocol image {m.group(1)}]", markdown)
    return {"title": title, "markdown": markdown, "plain_text": plain, "images": r.images, "warnings": r.warnings}
