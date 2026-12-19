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

# omnicheck: copied from the app
from omnicheck.skills import REVIEWERS, CONSOLIDATOR_LABEL, PUB_IN_CHAT
from omnicheck.review import META, LIST_MARKER, split_meta, tally, missing_sections, check_name, link_line, numbered
from omnicheck.sources import hide_token
from omnicheck.codecheck.check import RENAME, MUST_FIX, SHOULD_FIX, NOTHING_FOUND, _clean_heading, _heading_name, split_triage_notes, to_section
from omnicheck.omnireport import BLOCK_TAG, _attr, build_bundle, _h2_sections, build_document
from omnicheck.pipeline import NOTHING_TO_COMBINE, worth_combining
# omnicheck: end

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
