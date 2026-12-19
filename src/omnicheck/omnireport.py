"""Build the input for the inconsistency check and assemble the final report."""

import re

from .review import Outcome, check_name, link_line, numbered, tally
from .sources import hide_token

BLOCK_TAG = {"protocol": "protocol", "zenodo": "dataset", "code": "repository"}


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
