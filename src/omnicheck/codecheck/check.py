"""Review repository reproducibility and triage the findings."""

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..config import load_with_includes
from ..llm import CHARS_PER_TOKEN, Usage, call_model, caches_input, output_and_searches
from .assemble import assemble_with_notes, load_config, source_coverage
from .repo import Repo


def build_user_message(context: str, repo_name: str, branch: str, additional_details: str = "") -> str:
    return "\n".join([
        "Please review this repository for reproducibility.",
        "",
        f"**Repository:** {repo_name}",
        f"**Branch:** {branch}",
        "",
        context,
        *(["", "<author_notes>", additional_details, "</author_notes>"] if additional_details.strip() else []),
    ])


def associated_pub(text: str) -> str:
    return ("\n\n<associated_pub>\n"
            "Paper text, including captions and tables; figure images are not included.\n\n"
            f"{text}\n</associated_pub>")


def build_triage_message(context: str, original_review: str, repo_name: str, additional_details: str = "") -> str:
    return "\n".join([
        f"Please triage this reproducibility review for **{repo_name}**.",
        "",
        "Here is the repository context:",
        "",
        context,
        *(["", "<author_notes>", additional_details, "</author_notes>"] if additional_details.strip() else []),
        "",
        "<original_review>",
        original_review,
        "</original_review>",
    ])


def split_triage_notes(text: str) -> tuple[str, str]:
    """Separate the review from its optional triage notes."""
    match = re.search(r"\s*<triage_notes>\s*(.*?)\s*</triage_notes>\s*", text, re.DOTALL)
    if match:
        return (text[: match.start()] + text[match.end():]).strip(), match.group(1).strip()
    return text, ""


def format_review(text: str, repo: Repo, model: str, usage: Usage, truncated: bool, notes: list[str] = ()) -> str:
    """Add source details, coverage notes, and token usage to the review."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if repo.source == "upload":
        where = "> **Source:** uploaded code"
    elif repo.source == "folder":
        where = "> **Source:** a folder on this computer"
    else:
        where = f"> **Branch:** `{repo.branch}`"
    parts = [f"> **Repository:** `{repo.name}`", where]
    if repo.sha:
        parts.append(f"> **Commit:** `{repo.sha[:10]}`")
    parts.append(f"> **Reviewed:** {now}")
    parts += [f">\n> ⚠️ {note}" for note in notes]
    parts += ["", text]
    if truncated:
        parts += ["", "---", "⚠️ This review may be incomplete."]
    total_in = usage.input_tokens + usage.cache_write_tokens + usage.cache_read_tokens
    footer = f"*Automated reproducibility review • model: `{model}` • tokens: {total_in:,} in / {usage.output_tokens:,} out"
    if usage.cache_write_tokens or usage.cache_read_tokens:
        footer += f" • cache: {usage.cache_write_tokens:,} written, {usage.cache_read_tokens:,} read"
    parts += ["", "---", footer + "*"]
    return "\n".join(parts) + "\n"


@dataclass
class CodeCheck:
    repo: Repo
    markdown: str = ""
    draft: str = ""  # first pass with any triage notes
    triage_skipped: str | None = None  # reason for retaining the first pass
    coverage: list[str] = field(default_factory=list)  # omissions shown in the review header
    section: dict = field(default_factory=dict)
    error: str | None = None
    incomplete: str | None = None
    usage: Usage = field(default_factory=Usage)
    models: list[str] = field(default_factory=list)


def assemble_context(repo: Repo) -> tuple[str, list[str]]:
    """Return the review input and coverage notes for the author."""
    config = load_config()
    coverage = source_coverage(repo.path, config)
    source = getattr(repo, "source", "")
    if not repo.sha and source != "upload":
        coverage.insert(0, "This folder isn't a Git repository, so every matching file in it is read as it is now. "
                           "Move private files out of it before starting.")
    if repo.subfolder:
        coverage.insert(0, f"Only the {repo.subfolder}/ folder of this repository was reviewed; files outside it weren't sent.")
    payload, withheld = assemble_with_notes(repo.path, config, coverage=coverage)
    if withheld:
        shown = ", ".join(withheld[:10]) + (f", and {len(withheld) - 10} more" if len(withheld) > 10 else "")
        coverage.append(f"Withheld because they look like they contain a credential: {shown}.")
    if source == "local":  # the commit notice is for the author only
        coverage.insert(0, f"Only files committed to Git are reviewed (the latest commit, {repo.sha[:7]}, on {repo.branch}). "
                           "Uncommitted changes aren't included: commit them first if you want them reviewed.")
    return payload, coverage


SYSTEM_PROMPT_CHARS = 20_000  # system.md, rounded up


def estimate(budget, step: dict, context: str, additional_details: str = "", typical: bool = False) -> tuple[int, float]:
    """Estimate requests and cost. Triage reads both the repository and the first review."""
    input_chars = len(context) + len(additional_details)
    output, searches = output_and_searches(step, typical)
    cached = caches_input(step)
    review = budget.estimate(step["model"], input_chars + SYSTEM_PROMPT_CHARS, 0, output, searches, cached=cached)
    if not step.get("triage", True):
        return 1, review
    triage_chars = input_chars + len(load_with_includes("triage.md")) + output * CHARS_PER_TOKEN
    triage = budget.estimate(step["model"], triage_chars, 0, output, searches, cached=cached)
    return 2, review + triage


def run_code_check(repo: Repo, context: str, step: dict, *, keys, budget, limits,
                   additional_details: str = "", coverage: list[str] = (), log=print) -> CodeCheck:
    """Run the review and keep the first pass if triage fails."""
    out = CodeCheck(repo, coverage=list(coverage))
    label = f"Code check ({repo.name})"
    first = call_model(
        step, load_with_includes("system.md"),
        [{"type": "text", "text": build_user_message(context, repo.name, repo.branch, additional_details)}],
        keys=keys, budget=budget, limits=limits, label=f"{label}, review pass", log=log,
    )
    out.usage.add(first.usage)
    out.models.append(first.model)
    if first.error:
        out.error = first.error
        return out
    out.draft = relabel(first.text)  # preserve paid output even if parsing fails
    try:
        final_section = to_section(first.text, repo)
    except ValueError as exc:
        out.error = str(exc)
        return out
    final_text, final = first.text, first

    if not step.get("triage", True):
        out.draft = ""
    else:
        log(f"  {label}: review pass done; starting the triage pass")
        triage = call_model(
            step, load_with_includes("triage.md"),
            [{"type": "text", "text": build_triage_message(context, first.text, repo.name, additional_details)}],
            keys=keys, budget=budget, limits=limits, label=f"{label}, triage pass", log=log,
        )
        out.usage.add(triage.usage)
        out.models.append(triage.model)
        # Incomplete triage can omit findings from the first pass.
        if triage.error:
            out.triage_skipped = f"the triage pass failed ({triage.error})"
        elif triage.incomplete_reason:
            out.triage_skipped = f"the triage pass was incomplete ({triage.incomplete_reason})"
        else:
            clean, notes = split_triage_notes(triage.text)
            try:
                section = to_section(clean, repo)
            except ValueError as exc:
                out.triage_skipped = f"the triage pass was malformed ({exc})"
            else:
                final, final_text, final_section = triage, clean, section
                if notes:
                    out.draft += f"\n\n---\n\n**Triage notes:**\n\n{notes}\n"
        if out.triage_skipped:
            out.draft = ""
            log(f"  {label}: {out.triage_skipped}; keeping the first-pass review")

    # Triage cannot recover findings missing from a truncated review.
    out.incomplete = first.incomplete_reason or final.incomplete_reason
    notes = [*out.coverage]
    if out.triage_skipped:
        notes.append(f"Triage didn't finish: {out.triage_skipped}. This is the first-pass review, before triage.")
    out.markdown = format_review(relabel(final_text), repo, final.model, out.usage, bool(out.incomplete), notes)
    out.section = final_section
    return out


# Map code review sections to OmniReport statuses.

RENAME = {"critical issues": "❌ Must fix", "warnings": "⚠️ Should fix", "polish/nice to have": "Polish",
          "polish": "Polish", "suggestions": "Suggestions"}
MUST_FIX, SHOULD_FIX = RENAME["critical issues"], RENAME["warnings"]
NOTHING_FOUND = re.compile(r"^\**(none|no issues)( found| identified)?\.?\**$", re.I)


def _clean_heading(heading: str) -> str:
    """Normalize a heading for matching."""
    return re.sub(r"^[\W\d_]+|[\W_]+$", "", heading)


def _heading_name(heading: str) -> str:
    """Rename known headings and strip Markdown and numbering from the rest."""
    shown = re.sub(r"^[\s*]*(?:\d+[.)]\s*)?[\s*]*|[\s*:]*$", "", heading) or heading
    return RENAME.get(_clean_heading(heading).casefold(), shown)


def relabel(review: str) -> str:
    """Apply OmniReport section names to the review."""
    def heading(m: re.Match) -> str:
        return f"{m.group(1)} {_heading_name(m.group(2))}"
    return re.sub(r"^(#{2,3})\s+(.*?)\s*$", heading, review, flags=re.M)


def to_section(review: str, repo: Repo) -> dict:
    """Return the report section, issue counts, and console summary."""
    lines = re.sub(r"<!--[\s\S]*?-->", "", review).replace("\r", "").split("\n")
    sections, cur = [], {"heading": None, "lines": []}
    for line in lines:
        # Count #### subsections with their parent section.
        h = re.match(r"^#{2,3}\s+(.*?)\s*$", line)
        if h:
            sections.append(cur)
            cur = {"heading": h.group(1), "lines": []}
        else:
            cur["lines"].append(line)
    sections.append(cur)

    present = {_clean_heading(s["heading"]).casefold() for s in sections if s["heading"] and "\n".join(s["lines"]).strip()}
    missing = {"summary", "critical issues", "warnings"} - present
    if missing:
        raise ValueError(f"The code reviewer omitted required sections: {', '.join(sorted(missing))}")

    out, summary = [], ""
    open_counts = {}
    for s in sections:
        if not s["heading"]:
            continue
        text = "\n".join(s["lines"]).strip()
        if _clean_heading(s["heading"]).casefold() == "summary":
            summary = text
            continue
        name = _heading_name(s["heading"])
        items = []
        for line in s["lines"]:
            it = re.match(r"^\s*[-*]\s+(?:\[( |x|X)\]\s+)?(.*)$", line)
            if it and NOTHING_FOUND.match(it.group(2).strip()):
                continue  # "- None found." isn't an issue
            if it and not re.match(r"^\s{2,}", line):
                items.append({"fixed": (it.group(1) or "").lower() == "x", "box": it.group(1) is not None,
                              "text": it.group(2).strip()})
            elif items and line.strip():
                items[-1]["text"] += " " + line.strip()
        open_items = [i for i in items if not i["fixed"]]
        fixed = [i for i in items if i["fixed"]]
        open_counts[name] = len(open_items)
        has_boxes = any(i["box"] for i in items)
        out += [f"## {name}" + (f": {len(open_items)} open, {len(fixed)} fixed" if has_boxes else ""), ""]
        if open_items:
            out += [f"- {i['text']}" for i in open_items] + [""]
        if fixed:
            labels = []
            for i in fixed:
                m = re.match(r"^\*\*(.+?)\*\*", i["text"])
                labels.append(re.sub(r"[.:]$", "", m.group(1) if m else i["text"][:80]))
            out += [f"Fixed: {'; '.join(labels)}.", ""]
        if not items and text:
            out += [text, ""]

    first_sentence = re.match(r"^.*?[.!?](\s|$)", re.sub(r"\s+", " ", summary))
    first_sentence = (first_sentence.group(0) if first_sentence else summary).strip()[:400]
    head = [f"Commit {repo.sha[:7]}", ""] if repo.sha else []
    body = "\n".join([*head, *([summary, ""] if summary else []), "\n".join(out).strip()]).strip()
    fail, warn = open_counts.get(MUST_FIX, 0), open_counts.get(SHOULD_FIX, 0)
    return {
        "markdown": body,
        "counts": {"failCount": fail, "warningCount": warn, "passCount": 0},
        "console": f"❌ {fail} · ⚠️ {warn} open\n\n{first_sentence}",
        "summary": first_sentence,
    }
