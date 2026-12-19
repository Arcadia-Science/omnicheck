"""Sanitize Markdown and preserve math and checklist line numbers."""

import re
import secrets
from html.parser import HTMLParser

import markdown

ALLOWED_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "strong", "em", "code", "pre",
                "blockquote", "table", "thead", "tbody", "tr", "th", "td", "a", "hr", "br", "sup", "sub", "del"}


class _Sanitizer(HTMLParser):
    """Allow only formatting tags and HTTP(S) links in rendered Markdown."""

    def __init__(self, maths: list[tuple[str, bool, str]], nonce: str):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.maths = maths
        self.placeholder = re.compile(rf"PCX{nonce}TASK(\d+)C([01])X|PCX{nonce}MATH(\d+)X")

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            return
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if re.match(r"https?://", href):
                self.out.append(f'<a href="{_esc(href)}" target="_blank" rel="noopener noreferrer">')
            else:
                self.out.append("<a>")
        else:
            self.out.append(f"<{tag}>")

    def handle_endtag(self, tag):
        if tag in ALLOWED_TAGS and tag not in ("br", "hr"):
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        # Only nonce-tagged placeholders can produce checkboxes and math.
        def widget(m: re.Match) -> str:
            if m.group(1) is not None:
                checked = " checked" if m.group(2) == "1" else ""
                return f'<input type="checkbox" class="task" data-line="{m.group(1)}"{checked} aria-label="Done">'
            tex, display, source = self.maths[int(m.group(3))]
            return (f'<span class="math{" display" if display else ""}" data-tex="{_esc(tex)}" '
                    f'data-source="{_esc(source)}">{_esc(source)}</span>')

        self.out.append(self.placeholder.sub(widget, _esc(data)))


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")


def _bullet(line: str) -> bool:
    return re.match(r"^[-*+]\s", line) is not None


TASK_ITEM = re.compile(r"^(\s*[-*+]\s+)(\[[ xX]]\s+)?")
MATH = re.compile(
    r"\$\$([\s\S]+?)\$\$"
    r"|\\\[([\s\S]+?)\\]"
    r"|\\\(([\s\S]+?)\\\)"
    r"|(?<![\\$])\$(?=[^\s$])((?:\\.|[^$\\\n])+?)(?<=[^\s\\])\$(?![\d$])"
)
CODE = re.compile(r"(```[\s\S]*?```|`[^`\n]+`)")


def _protect_math(text: str, maths: list[tuple[str, bool, str]], nonce: str) -> str:
    def stash(m: re.Match) -> str:
        display = m.group(1) is not None or m.group(2) is not None
        tex = next(g for g in m.groups() if g is not None).strip()
        maths.append((tex, display, m.group(0)))
        return f"PCX{nonce}MATH{len(maths) - 1}X"

    # Code spans and blocks keep their TeX as typed.
    return "".join(part if i % 2 else MATH.sub(stash, part) for i, part in enumerate(CODE.split(text)))


def render_markdown(text: str, tasks: bool = True) -> str:
    """Render sanitized HTML, optionally converting bullets to checkboxes."""
    nonce = secrets.token_hex(8)  # prevent input text from impersonating a placeholder
    lines, prev, in_fence = [], "", False
    for number, line in enumerate(text.split("\n")):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        task = TASK_ITEM.match(line) if tasks and not in_fence else None
        if task:
            done = "1" if (task.group(2) or "").strip().lower() == "[x]" else "0"
            line = f"{task.group(1)}PCX{nonce}TASK{number}C{done}X {line[task.end():]}"
        if LIST_ITEM.match(line) and prev.strip() and not prev.startswith((" ", "\t")) and (
            not LIST_ITEM.match(prev) or (not line.startswith(" ") and _bullet(line) != _bullet(prev))
        ):
            lines.append("")
        if LIST_ITEM.match(line):
            indent = len(line) - len(line.lstrip(" "))
            line = " " * (indent * 2) + line.lstrip(" ")
        lines.append(line)
        prev = line
    maths: list[tuple[str, bool, str]] = []
    html = markdown.markdown(_protect_math("\n".join(lines), maths, nonce), extensions=["tables", "sane_lists", "fenced_code"])
    s = _Sanitizer(maths, nonce)
    s.feed(html)
    s.close()
    return "".join(s.out)


def omnireport_view(text: str, title: str | None) -> str:
    """Blank the duplicate title line to preserve checkbox line numbers."""
    lines = text.split("\n")
    if title and len(lines) > 2 and lines[2].strip() == title.strip():
        lines[2] = ""
    return "\n".join(lines)


def review_view(text: str) -> str:
    """Hide the document title already shown in the page header."""
    first, sep, rest = text.partition("\n")
    return re.sub(r"^(# .+?) — .*$", r"\1", first) + sep + rest
