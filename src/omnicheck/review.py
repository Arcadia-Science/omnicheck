"""Fill reviewer prompts and turn model responses into Markdown and summaries."""

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .llm import Usage
from .sources import hide_token

PLACEHOLDER = re.compile(r"\{\{[a-zA-Z_][a-zA-Z0-9_]*\}\}")
META = re.compile(r"===REVIEW_META===\s*(?:```(?:json)?)?\s*(\{[\s\S]*?\})\s*(?:```)?\s*$")
LIST_MARKER = re.compile(r"^([-*+]|\d+[.)])\s+")


@dataclass
class Outcome:
    """Review output, provenance, and any failure details."""

    cfg: dict
    input_type: str  # pub, protocol, zenodo, or code
    doc_title: str
    link: str | None = None
    source_text: str | None = None  # source material for cross-checking
    body: str = ""  # review text without the meta block
    meta: dict | None = None
    counts: dict = field(default_factory=dict)
    console: str = ""
    markdown: str = ""
    error: str | None = None
    incomplete: str | None = None
    prompt_hash: str | None = None
    model: str | None = None  # model used after fallback
    file: Path | None = None
    usage: Usage = field(default_factory=Usage)
    identity: tuple[str, ...] | None = None
    not_loaded: bool = False  # input failure before the review started

    @property
    def ok(self) -> bool:
        return not self.error and bool(self.body)

    @property
    def state(self) -> str:
        if self.ok:
            return "finished"
        if self.file:
            return "failed"
        return "not run" if self.error else "pending"

    @property
    def name(self) -> str:
        label = check_name(self.cfg, bool(self.link))
        return f"{label}: {self.doc_title}" if self.link else label


def check_name(cfg: dict, linked: bool = False) -> str:
    """Use the singular item label for linked documents when available."""
    label = (linked and cfg.get("item_label")) or cfg.get("label") or cfg["tag"]
    return re.sub(r"\s+review$", "", label, flags=re.I)


def link_line(link: str) -> str:
    """Format a redacted URL or local path under the review heading."""
    shown = hide_token(link)
    return f"<{shown}>" if shown.startswith("http") else f"`{shown}`"


def numbered(labels: list[str]) -> list[str]:
    """Number repeated check labels in input order."""
    seen: dict[str, int] = {}
    out = []
    for label in labels:
        seen[label] = seen.get(label, 0) + 1
        out.append(f"{label} #{seen[label]}" if labels.count(label) > 1 else label)
    return out


def fill_prompt(template: str, additional_details: str) -> tuple[str, str]:
    """Validate the template and return the filled prompt and its short hash."""
    text = template.lstrip("\ufeff").replace("\r\n", "\n")
    details = f"<AuthorContext>\n{additional_details.strip()}\n</AuthorContext>" if (additional_details or "").strip() else ""
    values = {"{{additionalDetails}}": details}
    # Substitute once to preserve literal braces in author notes.
    unresolved = sorted(set(PLACEHOLDER.findall(text)) - set(values))
    if unresolved:
        raise ValueError(f"the prompt has placeholders the app can't fill: {', '.join(unresolved)}. Remove them, or restore the default prompt")
    text = PLACEHOLDER.sub(lambda m: values[m.group(0)], text)
    return text, hashlib.sha256(text.encode()).hexdigest()[:14]


def split_meta(text: str) -> tuple[str, dict | None]:
    """Separate the trailing REVIEW_META JSON from the review body."""
    m = META.search(text)
    if not m:
        return text, None
    try:
        meta = json.loads(m.group(1))
    except json.JSONDecodeError:
        meta = None
    return text[: m.start()].rstrip(), meta if isinstance(meta, dict) else None


def tally(body: str) -> dict:
    """Count status markers directly from the visible review."""
    t = {"failCount": 0, "warningCount": 0, "passCount": 0}
    for raw in body.split("\n"):
        line = LIST_MARKER.sub("", raw.strip()).lstrip("*_ ")
        if line.startswith("❌"):
            t["failCount"] += 1
        elif line.startswith(("⚠️", "⚠")):
            t["warningCount"] += 1
        elif line.startswith("✅"):
            t["passCount"] += 1
    return t


def missing_sections(text: str, prompt: str) -> list[str]:
    """Check for requested H2 sections, falling back to H3 if there are no H2s."""
    output_format = re.search(r"<OutputFormat>(.*?)</OutputFormat>", prompt, re.DOTALL)
    instructions = output_format.group(1) if output_format else prompt
    def key(heading: str) -> str:  # ignore numbering and emphasis, and treat "&" as "and"
        cleaned = re.sub(r"^[\W\d_]+|[\W_]+$", "", heading)
        return re.sub(r"\s+", " ", re.sub(r"\s*&\s*", " and ", cleaned)).casefold()

    expected = dict.fromkeys(re.findall(r"`##[ \t]+([^`\n]+)`", instructions))
    headings = list(re.finditer(r"^##[ \t]+(\S.*?)[ \t]*$", text, re.MULTILINE))
    if not headings:
        headings = list(re.finditer(r"^###[ \t]+(\S.*?)[ \t]*$", text, re.MULTILINE))
    present = {key(h.group(1)) for h in headings}
    return [heading for heading in expected if key(heading) not in present]


def finish(outcome: Outcome, text: str, incomplete: str | None, prompt: str = "") -> Outcome:
    """Populate the outcome from the model response."""
    cfg = outcome.cfg
    body, meta = split_meta(text)
    missing = missing_sections(body, prompt)
    if not re.search(r"^#{2,3}[ \t]+\S", body, re.MULTILINE) or (missing and not incomplete):
        reason = f"the model omitted required sections: {', '.join(missing)}" if missing else "the model did not return a structured review"
        failed(outcome, reason)
        outcome.incomplete = incomplete
        outcome.markdown += f"\n## Model response\n\n{hide_token(body)}\n"
        return outcome
    meta_text = meta.get("summary").strip() if meta and isinstance(meta.get("summary"), str) else ""
    summary = f"Incomplete review ({incomplete}); see the partial output." if incomplete else (meta_text or "See the review for details.")
    if cfg.get("summary_style") == "checklist":
        counts = tally(body)
        console = f"❌ {counts['failCount']} · ⚠️ {counts['warningCount']} · ✅ {counts['passCount']}\n\n{summary}"
    else:
        counts = {k: v for k, v in (meta or {}).items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
        console = summary

    front = f"# {check_name(cfg, bool(outcome.link))} — {outcome.doc_title}\n"
    if outcome.link:
        front += f"\n{link_line(outcome.link)}\n"
    if incomplete:
        front += f"\n⚠️ This review may be incomplete ({incomplete}).\n"
    outcome.body, outcome.meta, outcome.counts = body, meta, counts
    outcome.console, outcome.incomplete = console, incomplete
    outcome.markdown = f"{front}\n{body}\n"
    return outcome


def failed(outcome: Outcome, error: str, not_loaded: bool = False) -> Outcome:
    """Record a failure, distinguishing missing inputs from a failed request."""
    error = hide_token(error)
    outcome.error = error
    outcome.not_loaded = not_loaded
    what = "couldn't load its input, so it didn't run" if not_loaded else "failed"
    outcome.console = f"⚠️ {outcome.cfg['label']} {what}: {error}"
    where = f"Link: {hide_token(outcome.link)}\n" if outcome.link else ""
    title = "didn't run" if not_loaded else "failed"
    outcome.markdown = f"# {outcome.cfg['label']} {title}\n\n{where}\n```\n{error}\n```\n"
    return outcome
