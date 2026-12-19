"""Validate reviews and assemble an OmniReport using the standard library.

    python omnireport.py init [PARENT]
    python omnireport.py check FOLDER
    python omnireport.py bundle FOLDER --title TITLE [--pub PUB.md]
    python omnireport.py report FOLDER --title TITLE

Read FOLDER/consolidator.md and FOLDER/reviews/*.md. Review files start with front matter.

    ---
    check: protocol
    document: the protocol's, record's, or repository's title (linked checks only)
    link: https://... (linked checks only)
    source: inputs/protocol-1.md (optional: the document's text, for the inconsistency check)
    commit: 0123abc (code check only, if known)
    incomplete: why (only if the review was cut short)
    error: why (only if the check couldn't run)
    ---
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

# Copied from the OmniCheck app by `omnicheck build-skills`.

REVIEWERS = [{'tag': 'science', 'label': 'Rigor', 'id_prefix': 'SCI', 'input': 'pub'},
             {'tag': 'reproducibility', 'label': 'Materials and methods', 'id_prefix': 'REP', 'input': 'pub'},
             {'tag': 'protocol', 'label': 'Protocols', 'item_label': 'Protocol', 'id_prefix': 'PRO', 'input': 'protocol'},
             {'tag': 'code', 'label': 'Code', 'id_prefix': 'COD', 'input': 'code'},
             {'tag': 'zenodo', 'label': 'Data', 'id_prefix': 'ZEN', 'input': 'zenodo'},
             {'tag': 'style', 'label': 'Style', 'id_prefix': 'STY', 'input': 'pub'}]


CONSOLIDATOR_LABEL = 'Inconsistency check'


PUB_IN_CHAT = 'The pub is in this conversation, attached or pasted by the user. Read it there.'


META = re.compile('===REVIEW_META===\\s*(?:```(?:json)?)?\\s*(\\{[\\s\\S]*?\\})\\s*(?:```)?\\s*$')


LIST_MARKER = re.compile('^([-*+]|\\d+[.)])\\s+')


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


def hide_token(url: str) -> str:
    url = re.sub(r"https?://(?:www\.)?protocols\.io/private/[^\s<>\"')]+", "Private protocol", url, flags=re.I)
    url = re.sub(r"(https?://)[^/?#@\s<>\"']+@", r"\1", url, flags=re.I)  # a user:token@ in a pasted link
    return re.sub(r"([?&](?:access_token|api_key|token)=)[^&#\s]+", r"\1…", url, flags=re.I)


RENAME = {'critical issues': '❌ Must fix',
          'warnings': '⚠️ Should fix',
          'polish/nice to have': 'Polish',
          'polish': 'Polish',
          'suggestions': 'Suggestions'}


MUST_FIX = '❌ Must fix'


SHOULD_FIX = '⚠️ Should fix'


NOTHING_FOUND = re.compile('^\\**(none|no issues)( found| identified)?\\.?\\**$', re.IGNORECASE)


def _clean_heading(heading: str) -> str:
    """Normalize a heading for matching."""
    return re.sub(r"^[\W\d_]+|[\W_]+$", "", heading)


def _heading_name(heading: str) -> str:
    """Rename known headings and strip Markdown and numbering from the rest."""
    shown = re.sub(r"^[\s*]*(?:\d+[.)]\s*)?[\s*]*|[\s*:]*$", "", heading) or heading
    return RENAME.get(_clean_heading(heading).casefold(), shown)


def split_triage_notes(text: str) -> tuple[str, str]:
    """Separate the review from its optional triage notes."""
    match = re.search(r"\s*<triage_notes>\s*(.*?)\s*</triage_notes>\s*", text, re.DOTALL)
    if match:
        return (text[: match.start()] + text[match.end():]).strip(), match.group(1).strip()
    return text, ""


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


BLOCK_TAG = {'protocol': 'protocol', 'zenodo': 'dataset', 'code': 'repository'}


def _attr(s) -> str:
    return str(s or "").replace('"', "'")


def build_bundle(pub_title: str, pub_text: str | None, reviews: list[Outcome], not_run: list[str]) -> str:
    """Combine the paper, unique source documents, reviews, and failure notes.
    The pipeline adds figures separately."""
    doc_blocks, review_blocks, unavailable = [], [], []
    counters: dict[str, int] = {}
    seen_docs = set()
    for rv in reviews:
        prefix = rv.cfg.get("id_prefix") or rv.cfg["tag"].upper()[:3]
        source_id = prefix
        if rv.link:
            counters[prefix] = counters.get(prefix, 0) + 1
            source_id = f"{prefix}{counters[prefix]}"
        # A source is still useful for comparison if its own review failed.
        identity = rv.identity or rv.link
        if rv.link and rv.source_text and identity not in seen_docs:
            seen_docs.add(identity)
            tag = BLOCK_TAG.get(rv.input_type, "document")
            doc_blocks.append(
                f'<{tag} source="{source_id}" title="{_attr(rv.doc_title)}" url="{_attr(hide_token(rv.link))}">\n'
                f"{rv.source_text}\n</{tag}>"
            )
        if not rv.ok:
            unavailable.append(f"- {rv.name}: not run ({rv.error})" if getattr(rv, "not_loaded", False)
                               else f"- {rv.name}: didn't finish ({rv.error or 'no output'})")
            continue
        status = f' status="partial" reason="{_attr(rv.incomplete)}"' if rv.incomplete else ' status="complete"'
        if rv.incomplete:
            unavailable.append(f"- {rv.name}: partial ({rv.incomplete})")
        review_blocks.append(f'<review source="{source_id}" reviewer="{_attr(rv.name)}"{status}>\n{rv.body}\n</review>')
    unavailable += [f"- {item}" for item in not_run]
    return "\n\n".join([
        f'<pub title="{_attr(pub_title)}">\n{pub_text}\n</pub>' if pub_text is not None
        else "<pub>None supplied. Only the linked documents were reviewed.</pub>",
        *doc_blocks,
        "<reviews>\n" + "\n\n".join(review_blocks) + "\n</reviews>",
        "<reviews_not_available>\n" + ("\n".join(unavailable) if unavailable else "None") + "\n</reviews_not_available>",
    ])


def _h2_sections(md: str) -> list[tuple[str | None, str]]:
    out = [[None, []]]
    for line in md.split("\n"):
        h = re.match(r"^##\s+(.*?)\s*$", line)
        if h:
            out.append([h.group(1), []])
        else:
            out[-1][1].append(line)
    return [(heading, "\n".join(lines).strip()) for heading, lines in out]


def build_document(title: str, reviews: list[Outcome], consolidator_text: str | None,
                   consolidator_meta: dict | None, consolidator_note: str | None, cross_checked: bool = True) -> tuple[str, str]:
    """Return Markdown and a console summary. Keep finished reviews if consolidation
    fails. A single review without cross-checking stands alone."""
    warnings = []
    if not cross_checked:
        inconsistencies = None
        if consolidator_note:
            warnings.append(f"The inconsistency check didn't run: {consolidator_note}.")
    elif consolidator_text:
        sections = _h2_sections(consolidator_text.strip())
        inconsistencies = next((b for h, b in sections if h and re.match(r"[\W\d_]*inconsistenc", h, re.I)), None)
        if not inconsistencies:
            warnings.append("The inconsistency check is incomplete: the model's response didn't have the expected section.")
            # preserve findings under unexpected headings
            if inconsistencies is None:
                inconsistencies = consolidator_text.strip()
            inconsistencies = inconsistencies or "Not assessed: the model didn't return this section."
        if consolidator_note:
            warnings.append(consolidator_note)
    else:
        inconsistencies = f"Not checked: {consolidator_note}."

    cross = ""
    if cross_checked:
        if warnings:
            status = "not fully assessed"
        elif not consolidator_text:
            status = "not assessed"
        else:
            counts = tally(inconsistencies.replace("🚩", "⚠️"))
            status = str(counts["failCount"] + counts["warningCount"])
        cross = f" · Inconsistencies: {status}"

    out_sections, index, failed_names, partial_names = [], [], [], []
    fail_total = warn_total = edit_total = 0
    single = not cross_checked and len(reviews) == 1
    names = numbered([check_name(rv.cfg, bool(rv.link)) for rv in reviews])
    for rv, name in zip(reviews, names, strict=True):
        head = [f"# {name}", ""]
        if single:
            head.extend([title, ""])
            head.extend(f"⚠️ {w}\n" for w in warnings)
        if rv.link:
            head += [link_line(rv.link), ""]
        if not rv.ok:
            failed_names.append(name)
            if getattr(rv, "not_loaded", False):
                index.append(f"**{name}:** couldn't load, not run")
                out_sections.append("\n".join([*head, f"This check didn't run: {rv.error}"]))
            else:
                index.append(f"**{name}:** didn't finish")
                out_sections.append("\n".join([*head, f"This review didn't finish: {rv.error or 'no output'}"]))
            continue
        summary = (getattr(rv, "meta", None) or {}).get("summary")
        if rv.cfg.get("tag") == "style" and rv.counts.keys() & {"errorCount", "editCount"}:
            # Each meaning-changing error has its own bullet under a single status marker.
            errors = rv.counts.get("errorCount")
            edits = rv.counts.get("editCount")
            fail_total += errors or 0
            edit_total += edits or 0
            line = f"{'❌' if errors else '✅'} {errors} meaning-changing" if errors is not None else "Errors not assessed"
            line += f" · {edits} edits" if edits is not None else " · Edits not assessed"
        else:
            # Code review counts come from open items within each section.
            counts = rv.counts if rv.input_type == "code" else tally(rv.body)
            fail_total += counts.get("failCount", 0)
            warn_total += counts.get("warningCount", 0)
            line = f"❌ {counts.get('failCount', 0)} · ⚠️ {counts.get('warningCount', 0)}"
        if isinstance(summary, str) and summary.strip():  # generic summaries include their own counts
            line = summary.strip() if rv.cfg.get("summary_style") == "generic" else f"{line}. {summary.strip()}"
        if rv.incomplete:
            partial_names.append(name)
            line += " (incomplete)"
            head += [f"This review may be incomplete ({rv.incomplete}).", ""]
        index.append(f"**{name}:** {line}")
        body = re.sub(r"^##\s+(executive summary|summary)[^\n]*\n+", "", rv.body.strip(), flags=re.I)
        out_sections.append("\n".join([*head, body]))

    if partial_names and not single:
        warnings.append(f"Incomplete checks: {', '.join(partial_names)}.")
    markdown = "\n".join([*out_sections, ""]) if single else "\n".join([
        "# OmniReport", "", title, "", *[f"⚠️ {warning}\n" for warning in warnings],
        *(["## Inconsistencies", "", inconsistencies, ""] if cross_checked else []),
        "## Summary of individual check results", "", "\n\n".join(index), "",  # bullets would render as checkboxes
        "---", "",
        "\n\n".join(out_sections), "",
    ])
    style = f" · {edit_total} style edit{'s' if edit_total != 1 else ''}" if edit_total else ""
    console = [f"❌ {fail_total} · ⚠️ {warn_total}{style}{cross}"]
    console.extend(f"⚠️ {warning}" for warning in warnings)
    if failed_names:
        console.append(f"Didn't finish or didn't run: {', '.join(failed_names)}")
    summary = (consolidator_meta or {}).get("summary")
    if isinstance(summary, str) and summary:
        console.extend(["", summary.strip()])
    elif cross_checked and not consolidator_text:
        console.extend(["", inconsistencies])
    return markdown, "\n".join(console).strip()


NOTHING_TO_COMBINE = 'it needs two or more materials to compare, such as the paper and a protocol'


def worth_combining(reviews: int, documents: int) -> bool:
    """Cross-check distinct materials. Multiple reviews of one paper count as one material."""
    return reviews >= 1 and documents >= 2


LINK_NAMES = {"protocol": "protocols.io", "zenodo": "Zenodo", "code": "GitHub repository or local repository"}

CHECKS = Path(__file__).resolve().parent.parent / "checks"


@dataclass
class Repo:
    sha: str | None


@dataclass
class Outcome:
    """Fields required by the shared report functions."""

    cfg: dict
    input_type: str
    doc_title: str
    link: str | None = None
    source_text: str | None = None
    body: str = ""
    counts: dict = field(default_factory=dict)
    error: str | None = None
    incomplete: str | None = None
    identity: tuple | None = None

    @property
    def ok(self) -> bool:
        return not self.error and bool(self.body)

    @property
    def name(self) -> str:
        label = check_name(self.cfg, bool(self.link))
        return f"{label}: {self.doc_title}" if self.link else label


def read(path: Path) -> tuple[dict, str]:
    """Separate front matter from review text."""
    text = path.read_text(encoding="utf-8") + "\n"  # allow a closing delimiter at EOF on failed reviews
    fields = {}
    if text.startswith("---\n") and (end := text.find("\n---\n", 3)) != -1:
        for line in text[4:end].split("\n"):
            key, sep, value = line.partition(":")
            if sep:
                fields[key.strip().lower()] = value.strip()
        text = text[end + 5:]
    return fields, text.strip()


def style_counts(body: str) -> dict[str, int]:
    """Chat reviews omit the app's metadata. Count individual corrections, not group labels."""
    sections = {"meaning-changing errors": "errorCount", "style and copy edits": "editCount"}
    counts = {}
    current = None
    for line in body.splitlines():
        if heading := re.match(r"^#{2,3}\s+(.+)", line):
            name = re.sub(r"^[\W\d_]+|[\W_]+$", "", heading[1]).casefold().replace("&", "and")
            if name in sections:
                current = sections[name]
                counts[current] = 0
            elif line.startswith("## "):
                current = None
        elif current and (marker := LIST_MARKER.match(line.strip())):
            item = line.strip()[marker.end():].strip("*_ .").casefold()
            if item and item != "none":
                counts[current] += 1
    return counts


def parse(rv: Outcome, text: str, fields: dict) -> str | None:
    """Populate the review and return a reason if validation fails."""
    if rv.cfg["tag"] == "code":
        clean, _ = split_triage_notes(text)
        try:
            section = to_section(clean, Repo(fields.get("commit")))
        except ValueError as exc:
            return str(exc)
        rv.body, rv.counts = section["markdown"], section["counts"]
        return None
    body, _ = split_meta(text)
    missing = missing_sections(body, (CHECKS / f"{rv.cfg['tag']}.md").read_text(encoding="utf-8"))
    if not re.search(r"^#{2,3}[ \t]+\S", body, re.MULTILINE) or (missing and not rv.incomplete):
        return f"the model omitted required sections: {', '.join(missing)}" if missing else "the model did not return a structured review"
    rv.body = body
    rv.counts = style_counts(body) if rv.cfg["tag"] == "style" else tally(body)
    return None


def load(folder: Path, title: str) -> tuple[list[Outcome], list[str]]:
    """Load reviews in report order and collect validation errors."""
    cfgs = {r["tag"]: r for r in REVIEWERS}
    reviews, problems = [], []
    for path in sorted((folder / "reviews").glob("*.md")):
        fields, text = read(path)
        cfg = cfgs.get(fields.get("check", "").lower())
        if not cfg:
            problems.append(f"{path.name}: set `check:` in its front matter to one of {', '.join(cfgs)}")
            continue
        linked = cfg["input"] != "pub"
        rv = Outcome(
            cfg, cfg["input"], fields.get("document") or (path.stem if linked else title),
            link=(fields.get("link") or path.stem) if linked else None,
            error=fields.get("error") or None, incomplete=fields.get("incomplete") or None,
        )
        if fields.get("source"):
            source = (folder / fields["source"]).resolve()
            if source.is_relative_to(folder.resolve()) and source.is_file():
                rv.source_text = source.read_text(encoding="utf-8")
            else:
                problems.append(f"{path.name}: no file at source: {fields['source']}")
        if not rv.error:
            rv.error = parse(rv, text, fields)
        if rv.error:
            problems.append(f"{path.name}: failed ({rv.error})")
        elif rv.incomplete:
            problems.append(f"{path.name}: incomplete ({rv.incomplete})")
        reviews.append(rv)
    order = [r["tag"] for r in REVIEWERS]
    reviews.sort(key=lambda r: order.index(r.cfg["tag"]))  # preserve filename order within a check
    return reviews, problems


def not_run(reviews: list[Outcome], has_pub: bool) -> list[str]:
    present = {r.cfg["tag"] for r in reviews}
    out = []
    for r in REVIEWERS:
        if r["tag"] in present:
            continue
        if r["input"] != "pub":
            out.append(f"{r['tag']}: not run (no {LINK_NAMES[r['input']]} link)")
        elif not has_pub:
            out.append(f"{r['tag']}: not run (no paper)")
    return out


def cmd_init(args) -> int:
    """Allocate a new workspace even if other reports exist under the same parent."""
    args.parent.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="omnireport-", dir=args.parent.resolve()))
    (folder / "inputs").mkdir()
    (folder / "reviews").mkdir()
    print(folder)
    return 0


def cmd_check(args) -> int:
    reviews, problems = load(args.folder, "")
    for problem in problems:
        print(problem)
    if not problems:
        print(f"All {len(reviews)} reviews are complete." if reviews else f"No reviews in {args.folder / 'reviews'}.")
    return 1 if problems or not reviews else 0


def cmd_bundle(args) -> int:
    reviews, problems = load(args.folder, args.title)
    for problem in problems:
        print(f"Note: {problem}", file=sys.stderr)
    has_pub = bool(args.pub) or any(r.input_type == "pub" for r in reviews)
    pub_text = args.pub.read_text(encoding="utf-8") if args.pub else PUB_IN_CHAT if has_pub else None
    print(build_bundle(args.title, pub_text, reviews, not_run(reviews, has_pub)))
    return 0


def cmd_report(args) -> int:
    reviews, _ = load(args.folder, args.title)
    documents = int(any(r.input_type == "pub" for r in reviews)) + sum(1 for r in reviews if r.link)
    if not reviews:
        print(f"No reviews in {args.folder / 'reviews'}.")
        return 1
    cross_checked = worth_combining(sum(r.ok for r in reviews), documents)
    text = meta = note = None
    path = args.folder / "consolidator.md"
    if not cross_checked:
        print(f"No {CONSOLIDATOR_LABEL.lower()}: {NOTHING_TO_COMBINE}. Gathering the reviews into one report.")
    elif not path.is_file():
        note = f"the {CONSOLIDATOR_LABEL.lower()} didn't run"
    else:
        fields, raw = read(path)
        if fields.get("error"):
            note = f"the {CONSOLIDATOR_LABEL.lower()} failed ({fields['error']})"
        else:
            text, meta = split_meta(raw)
            if not text:
                note = f"the {CONSOLIDATOR_LABEL.lower()} failed (nothing in its response)"
            elif fields.get("incomplete"):
                note = f"The {CONSOLIDATOR_LABEL.lower()} was cut short ({fields['incomplete']}); some findings may be missing."
    markdown, console = build_document(args.title, reviews, text, meta, note, cross_checked)
    out = args.folder / "omnireport.md"
    out.write_text(markdown, encoding="utf-8")
    print(f"Wrote {out}\n\n{console}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Check OmniCheck review files and put the OmniReport together.")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="create a fresh review folder and print its path")
    init.add_argument("parent", nargs="?", type=Path, default=Path.cwd(), help="where to create the folder")
    init.set_defaults(func=cmd_init)
    check = sub.add_parser("check", help="flag failed, incomplete, or malformed reviews")
    check.set_defaults(func=cmd_check)
    bundle = sub.add_parser("bundle", help="print the input for the inconsistency check")
    bundle.add_argument("--title", required=True)
    bundle.add_argument("--pub", type=Path, help="the pub's text, if you have it as a file")
    bundle.set_defaults(func=cmd_bundle)
    report = sub.add_parser("report", help="write FOLDER/omnireport.md")
    report.add_argument("--title", required=True)
    report.set_defaults(func=cmd_report)
    for p in (check, bundle, report):
        p.add_argument("folder", type=Path)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
