"""Build standalone chat skills and pasteable prompts from the app's prompts and review code."""

import ast
import builtins
import hashlib
import importlib
import inspect
import json
import re
import shutil
import sys
import zipfile
from importlib.metadata import distribution
from pathlib import Path
from pprint import pformat

import yaml

from . import __version__
from .codecheck import assemble as assemble_module
from .config import PACKAGE_DIR, load_with_includes, slug
from .review import PLACEHOLDER

SCRIPTS_DIR = PACKAGE_DIR / "skill_scripts"
_DEFAULTS = yaml.safe_load((PACKAGE_DIR / "defaults.yml").read_text(encoding="utf-8"))
REVIEWERS = [{k: r[k] for k in ("tag", "label", "item_label", "id_prefix", "input") if k in r} for r in _DEFAULTS["reviewers"]]
CONSOLIDATOR_LABEL = _DEFAULTS["consolidator"]["label"]
OMNIREPORT_SKILL = "omnicheck-omnireport"
CONSOLIDATE_FILE = "consolidate.txt"
PUB_IN_CHAT = "The pub is in this conversation, attached or pasted by the user. Read it there."
MARKER = ".omnicheck-build"  # only marked output directories may be replaced

# The app parses REVIEW_META. Omit it from chat replies.
META_INSTRUCTION = re.compile(r"[ \t]*<Instruction>(?:(?!</?Instruction>).)*?===REVIEW_META===.*?</Instruction>\n?", re.S)
META_REMINDER = re.compile(r" and the ===REVIEW_META=== block(?: that follows them)?")

DESCRIPTIONS = {r["tag"]: r.get("description", "") for r in _DEFAULTS["reviewers"]}
# Use public labels for filenames and internal tags for lookup.
CHAT_NAME = {r["tag"]: slug(r["label"]) for r in _DEFAULTS["reviewers"]}
CHECK_FILES = {"code": ["code-review.md", "code-triage.md"]}  # other checks use <tag>.md

PUB_FORMATS = ("If the user gives a link you can't open, such as a Google Doc (which needs a login), ask them to download it "
               "(in Google Docs, File → Download → PDF, or Word) and attach that. If the pub is LaTeX split across several "
               "files, as in Overleaf, one .tex file can leave out sections and figures, so ask for the PDF it builds.")
DATA_SOURCES = ("a Zenodo record, another repository's page (such as GEO, Dryad, figshare, or SRA), or the data files themselves "
                "if it isn't deposited yet")

GET_INPUT = {
    "pub": "Get the pub: an attached file (PDF, Word, Markdown, or LaTeX) or pasted text. A PDF works best, because it keeps "
           f"the figures. {PUB_FORMATS} If there isn't one, ask for it.",
    "protocol": "Get the protocol: a protocols.io link, a PDF exported from protocols.io, or the protocol's text. If you have a "
                "link and can open web pages, read the protocol there. If you can't, ask for the PDF or the text. A protocol "
                "that isn't published yet is usually private or a draft: if the link opens a login page, a nearly empty "
                "page, or a note that the protocol is private, you haven't read it, so ask for a PDF exported from "
                "protocols.io or for the protocol's text pasted in.",
    "zenodo": f"Get the data: {DATA_SOURCES}. For a Zenodo record (its link or DOI), if you can "
              "open web pages, read https://zenodo.org/api/records/RECORD_ID (RECORD_ID is the number at the end of the "
              "record's link) for its metadata, description, and full file list, and read its README if it has one. If you "
              "can't open that address (some chats open only links the user gave), read the record's own page. If you can't "
              "open that either, or the record is an unpublished draft (which needs a login to view), ask the user to paste "
              "the record's page, including the file list. For another repository, read or ask for its page and file list, "
              "and review it the same way. For attached files, review them as the deposit they'll become: list each file's "
              "name, type, and size if you can see them, read any README, and open the files you can (CSV and TSV files "
              "directly, or with code if you can run it). Fields only a repository holds, like the license, are \"not "
              "found\": say once that they'll need filling in when the data is deposited.",
}
READING_TEMPLATES = {
    "pub": "The app converts the pub to Markdown and sends its figures as images. You have the file or pasted text instead. "
           "Review it the same way. {formatting}",
    "protocol": "The app exports the protocol with a script that writes components, like amounts, temperatures, and reagents, "
                "in {{curly braces}}. What you have may show them differently. Judge their values the same way. {formatting}",
    "zenodo": "The app renders the record from Zenodo's API with a script. What you read from the API, or what the user pasted, "
              "is the same information. Review it the same way. A pasted page may leave out a field that the API would "
              "mark as not set, so call a field you can't find \"not found\" rather than missing. If the user attached the "
              "files instead, the instructions' rule that you can't see inside any file except a README doesn't apply: use "
              "what you can open, and don't guess at what you can't.",
    "code": "The instructions describe an input the app builds from the repository. scripts/repo_payload.py builds the same "
            "one. If you read the repository yourself instead, treat what you read as that input. The instructions say "
            "you have a web search tool. If you don't, skip the checks that need one, and don't say you verified anything "
            "you couldn't look up.",
}
FORMATTING = ("If the text has lost its formatting (italics, superscripts and subscripts, or minus signs that look like "
              "hyphens), as pasted text and some file conversions do, don't flag formatting you can't see.")
READING = {k: v.format(formatting=FORMATTING) for k, v in READING_TEMPLATES.items()}
COLLECT_INPUTS = ("If any required inputs are missing, ask for them in one message. Apply the output format only once "
                  "you have what you need.")
FOLLOW_UP = ("After the review, if the user asks about a finding or sends a revised version, answer that "
             "directly, and run the whole review again only if they ask for it.")
INPUT_FOR = {
    "pub": "The pub, with its figures",
    "protocol": "The protocol, from its protocols.io link, a PDF export, or its text",
    "zenodo": "The record, from https://zenodo.org/api/records/RECORD_ID: metadata, description, full file list, and README "
              "if it has one (if you can't open that address, the record's page). For another repository: its page and file "
              "list. For data not deposited yet: each file's name, type, and size, any README, and what you can open of the "
              "files; fields only a repository holds are \"not found\"",
    "code": "Two passes over a clean export or clone. The helper also reads untracked files, so leave keys and private data "
            "out of the folder. See \"The code check\"",
}
ABOUT = {
    "pub": "a scientific pub or paper draft",
    "protocol": "a protocols.io protocol",
    "zenodo": "a dataset on Zenodo or another repository, or its files",
    "code": "the code repository behind a scientific pub or paper",
}
# Include common search terms in skill descriptions.
ASKED_AS = {
    "science": "Includes statistics.",
    "reproducibility": "Methods reproducibility.",
    "protocol": "Bench protocol completeness.",
    "zenodo": "Data sharing and metadata.",
    "style": "Copyediting.",
}
ONE_PER = {"protocol": "protocol", "zenodo": "dataset", "code": "code repository"}


def chat_prompt(name: str, builtin: bool = True, values: dict[str, str] | None = None) -> str:
    """Resolve includes and remove app metadata. Without values, leave only {{additionalDetails}} unresolved."""
    text = load_with_includes(name, builtin)
    text = META_REMINDER.sub("", META_INSTRUCTION.sub("", text.lstrip("\ufeff").replace("\r\n", "\n")))
    for key, value in (values or {}).items():
        text = text.replace(key, value)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if "REVIEW_META" in text:
        raise ValueError(f"{name}: couldn't remove its ===REVIEW_META=== instructions. Update META_INSTRUCTION in skills.py.")
    unknown = set(PLACEHOLDER.findall(text)) - (set() if values is not None else {"{{additionalDetails}}"})
    if unknown:
        raise ValueError(f"{name}: placeholders the chat versions can't fill: {', '.join(sorted(unknown))}")
    return text


def _prompts(builtin: bool) -> dict[str, str]:
    """Map check and consolidator filenames to prompt text."""
    out = {}
    for r in _DEFAULTS["reviewers"]:
        if r["input"] == "code":
            out["code-review.md"] = chat_prompt("system.md", builtin)
            out["code-triage.md"] = chat_prompt("triage.md", builtin)
        else:
            out[f"{r['tag']}.md"] = chat_prompt(r["prompt"], builtin=builtin)
    out["consolidator.md"] = chat_prompt(_DEFAULTS["consolidator"]["prompt"], builtin=builtin)
    return out


def _stamp(texts: list[str], source: str) -> str:
    digest = hashlib.sha256("\n".join(texts).encode()).hexdigest()[:14]
    return f"<!-- Generated from {source} by `omnicheck build-skills` ({__version__}, prompts {digest}). -->"


def _legend(text: str, inputs: list[str]) -> str:
    lines = []
    if "{{additionalDetails}}" in text:
        lines.append("- {{additionalDetails}} is the user's notes for the reviewer, inside <AuthorContext> tags. If there "
                     "are none, skip it.")
    lines += [f"- {READING[i]}" for i in inputs]
    return "\n".join(lines)


MAX_DESCRIPTION = 200  # shortest supported description limit


def _front(name: str, description: str) -> str:
    if len(description) > MAX_DESCRIPTION:
        raise ValueError(f"{name}: its description is {len(description)} characters, over claude.ai's {MAX_DESCRIPTION}")
    # Quote YAML values so embedded colons cannot start a mapping.
    front = f"name: {name}\ndescription: {json.dumps(description, ensure_ascii=False)}"
    if yaml.safe_load(front) != {"name": name, "description": description}:
        raise ValueError(f"{name}: its front matter doesn't read back as written")
    return f"---\n{front}\n---"


def _description(r: dict) -> str:
    asked = f" {ASKED_AS[r['tag']]}" if r["tag"] in ASKED_AS else ""
    return f"OmniCheck's {r['label']} check of {ABOUT[r['input']]}: {DESCRIPTIONS[r['tag']]}{asked} All checks: {OMNIREPORT_SKILL}."


def _ask(text: str) -> list[str]:
    steps = []
    if "{{additionalDetails}}" in text:
        steps.append("The user may add notes for the reviewer, like questions or something to focus on. Don't ask for notes "
                     "on their own: if you need to ask for something else, say notes are welcome too.")
    return steps


CODE_STEPS = """{h} Build the input

If you can run Python, build the input the app sends:

    python {scripts}/repo_payload.py REPO_FOLDER [--pub-text PAPER.md] [--notes "NOTES"] > {payload}

It needs Python 3.10 or later and PyYAML (`pip install pyyaml`). nbformat (`pip install nbformat`) reads notebooks more reliably, but it isn't required. Some chat sandboxes can't install packages or clone links, because they have no internet access. If a package is missing and won't install, read the repository yourself as described below. If you can't clone a link, ask for a ZIP (on GitHub, Code → Download ZIP). Pass `--pub-text` only if you have the paper as a text file. Otherwise, the paper in this conversation is the `<associated_pub>`: its text, captions, and tables, but not its figures.

If you can't run Python, ask for a clean export without credentials or private data before reading its file tree, README and setup docs, dependency and environment files, and every script and notebook in the analysis. Cite files by path and line number.

{h} Run two passes

1. Review: follow {review} as your system prompt. The input is the user message.
2. Triage: follow {triage} as your system prompt. Its input is the same input, then your first review inside `<original_review>` tags. If you can start a subagent, run this pass in one, so the review gets a fresh read."""


def _check_skill(r: dict, prompts: dict[str, str]) -> dict[str, str]:
    """Build the files for one check."""
    tag, files = r["tag"], {}
    names = CHECK_FILES.get(tag, [f"{tag}.md"])
    texts = [prompts[n] for n in names]
    head = [_front(f"omnicheck-{CHAT_NAME[tag]}", _description(r)), "", _stamp(texts, ", ".join(names)), "", f"# {r['label']}", ""]
    if tag == "code":
        files["references/review.md"], files["references/triage.md"] = texts
        steps = ["Get the code: a ZIP of the repository (on GitHub, Code → Download ZIP), a folder on this computer, or a GitHub "
                 "link you can clone. For a folder with work in progress, ask for a clean export or clone instead: the helper "
                 "reads the working directory, including untracked files, so keys or private data in it would be read.",
                 "The user may say whether there's a paper that goes with it, and add notes for the reviewer. Both are optional."]
        body = [
            "Paths starting with references/ or scripts/ are in this skill's folder.", "",
            "## Before you start", "", *[f"{i}. {s}" for i, s in enumerate(steps, 1)], "",
            COLLECT_INPUTS, "",
            CODE_STEPS.format(h="##", scripts="scripts", payload="payload.md", review="references/review.md",
                              triage="references/triage.md"), "",
            "Show the user the triaged review. Leave out the `<triage_notes>` block, but share it if they ask what triage changed.",
            "", FOLLOW_UP,
            "", "## Reading the instructions", "",
            "The instructions come from the OmniCheck app, which fills in some details itself:", "",
            _legend("\n".join(texts), ["code"]),
        ]
        return {"SKILL.md": "\n".join(head + body) + "\n", **files}
    text = texts[0]
    steps = [GET_INPUT[r["input"]], *_ask(text)]
    body = [
        "## Before you start", "", *[f"{i}. {s}" for i, s in enumerate(steps, 1)], "",
        COLLECT_INPUTS, "",
        "## Reading the instructions", "",
        "The instructions below come from the OmniCheck app, which fills in some details itself:", "",
        _legend(text, [r["input"]]), "",
        "When you have the inputs, follow the instructions as your system prompt and return only the review. " + FOLLOW_UP, "",
        "## Instructions", "", text,
    ]
    return {"SKILL.md": "\n".join(head + body) + "\n"}


# Chat instructions collect the inputs supplied by forms in the app.
FROM_CHAT = "from the user's messages"
FROM_CHAT_OPTIONAL = "from the user's messages, or \"Not provided\" if they didn't give it"


def _swap(text: str, pairs: list[tuple[str, str]]) -> tuple[str, bool]:
    """Replace app-specific text and report whether every expected phrase was present."""
    found = all(old in text for old, _ in pairs)
    if found:
        for old, new in pairs:
            text = text.replace(old, new)
    return text, found


def _paste(title: str, steps: list[str], text: str) -> str:
    steps = [COLLECT_INPUTS, *steps]
    head = [f"OmniCheck's {title} (OmniCheck {__version__}). The instructions below come from the OmniCheck app. In this chat:",
            "", *[f"- {s}" for s in steps]]
    return "\n".join(head) + "\n\n" + text + "\n"


def _straightshooter_score() -> str:
    """Translate the scoring rules and output format from tools.py into chat instructions."""
    from .tools import DIMENSIONS, DRIFT_HEADING, SCALE, SCORES, SEVERITY

    weights = {}
    for rating, weight in SEVERITY.items():
        weights.setdefault(weight, []).append(f'"{rating}"')
    counts = "; ".join(f"{' and '.join(r)} count{'s' if len(r) == 1 else ''} {w}" for w, r in weights.items())
    groups: list[list[int]] = []
    for total, score in enumerate(SCORES):
        if groups and SCORES[groups[-1][0]] == score:
            groups[-1].append(total)
        else:
            groups.append([total])
    totals = []
    for g in groups:
        span = str(g[0]) if len(g) == 1 else f"{g[0]} to {g[-1]}"
        extra = f' (or {SCORES[0] - 1} if any dimension is rated below "met")' if g[0] == 0 else ""
        totals.append(f"{span} scores {SCORES[g[0]]}{extra}")
    names = ", ".join(DIMENSIONS.values())
    return (f"Rate each dimension as described here, then add up the ratings ({counts}). A total of {'; '.join(totals)}. "
            f"Don't write JSON or show your working. Reply with only: the score as **Score: N/5**; then, in italics, \"{SCALE}\"; "
            "then, if some dimensions are met and some aren't, a line like \"**Met:** Audience.\"; then a "
            f"\"## {DRIFT_HEADING}\" heading with one bullet per dimension not rated \"met\", like \"- **Audience (minor):** "
            f"drift point\". Name the dimensions {names}. If every dimension is met, write \"None. The pub meets all three "
            "goals.\" under the heading.")


def _straightshooter_text(builtin: bool) -> tuple[str, list[str]]:
    """Replace JSON output instructions, using a preamble if the prompt was customized."""
    straight = {f"{{{{{k}}}}}": FROM_CHAT for k in ("targetAudience", "nonAudience", "keyTakeaways", "desiredOutcome")}
    text = chat_prompt(_DEFAULTS["tools"]["straightshooter"]["prompt"], builtin, {**straight, "{{pubContent}}": PUB_IN_CHAT})
    text, n = re.subn(r"## Output format\n.*?(?=## Dimension criteria)",
                      lambda m: f"## Output format\n\n{_straightshooter_score()}\n\n", text, flags=re.S)
    if n:
        return text, []
    return text, ["The instructions ask for JSON because the app works out the score from it. In this chat, don't. "
                  + _straightshooter_score()]


# Collect Hierarcher answers in the same conversation.
HIERARCHER_SWAPS = [
    ("You won't see these responses directly — a new iteration of the chat will begin that includes the answers in the prompt.",
     "The user will answer in this chat. Then give your full output, even if they skip the questions."),
    ("If these inputs are missing or still show placeholders in double curly braces (that is, nobody filled them in), don't "
     "infer them from the manuscript: ask for each one except additional notes, the same way you'd ask clarifying questions. "
     "An input that says \"Not provided\" was left blank on purpose, so work without it.",
     "An input that's \"Not provided\" was left out on purpose, so don't ask for it again. The steps for this chat say what to "
     "do without it."),
]


# Separate posts with blank lines for copying.
SOCIAL_SWAPS = [("For new posts in the thread, use a newline symbol.", "Separate posts with a blank line.")]


def _tools(builtin: bool) -> list[dict]:
    """Build the shared prompts, steps, and metadata for non-review tools."""
    from .draft import GUIDE_DOCUMENT_NOTE, OUTLINE_SENTINEL

    tools, pub = _DEFAULTS["tools"], GET_INPUT["pub"]
    hierarcher = {f"{{{{{k}}}}}": FROM_CHAT_OPTIONAL for k in ("motivation", "keyTakeaways", "targetAudience", "nonAudience", "additionalNotes")}
    hierarcher_text, swapped = _swap(chat_prompt(tools["hierarcher"]["prompt"], builtin, hierarcher), HIERARCHER_SWAPS)
    straight_text, straight_steps = _straightshooter_text(builtin)
    social_text, social_swapped = _swap(chat_prompt(tools["social_thread"]["prompt"], builtin, {}), SOCIAL_SWAPS)
    social_steps = [] if social_swapped else ["Separate posts with a blank line, not a newline symbol."]
    drafting = _DEFAULTS["drafting"]
    task = chat_prompt(drafting["structure_prompt"], builtin,
                       {"{transcript}": "The transcript is in this conversation: attached or pasted by the user, or "
                                        "transcribed by you from their recording."})

    def tool(key: str, file: str, steps: list[str], text: str, label: str = "", description: str = "") -> dict:
        label, description = label or tools[key]["label"], description or tools[key]["description"]
        return {"file": file, "label": label, "steps": steps, "text": text,
                "description": f"OmniCheck's {label}: {description[0].lower()}{description[1:]}"}

    return [
        tool("", "presentation2pub", [
            "Get the talk: its transcript (an attached file or pasted text), or a recording if you can take audio and "
            "transcribe it. If there's neither, or you can't transcribe audio, ask for a transcript, and mention that Zoom, "
            "Google Meet, and Microsoft Teams can make one automatically from a recorded talk.",
            "A transcript file from those apps (.vtt, .srt, .docx, or .txt) may have timestamps and speaker labels. Ignore "
            "the timestamps, and use the labels only to tell the speaker from the audience. If the chat won't take a .vtt or "
            ".srt file, the user can rename it to end in .txt, or paste the text.",
            "For a recording, first transcribe all of it, word for word, and show the transcript. If it's too long for one "
            "reply, stop at a natural break and ask the user to say \"continue\". End the transcript by asking the user to "
            "fix any misheard names or terms and to reply when it's ready, and draft from it in your reply after that.",
            "The user may also attach the slides and an outline or scoping doc. Slides work best as a PDF. If they give "
            "PowerPoint slides whose images you can't see, ask for a PDF (in PowerPoint, File → Save As or Export → PDF). "
            "If they give a Google Slides link you can't open, ask them to download it (File → Download → PDF).",
            "If the user gives an outline, scoping doc, journal's format requirements, or similar: " + GUIDE_DOCUMENT_NOTE
            .removeprefix("The scientist also supplied a planning document — an outline, scoping doc, a journal's format "
                          "requirements, or similar. "),
            f"Where the output format asks for a line containing only {OUTLINE_SENTINEL}, write a \"## Outline\" heading "
            "instead.",
            "When the user asks for changes, return the complete revised draft and a refreshed outline, as the output format "
            "describes, with no preamble. If they ask a question, answer it without rewriting the draft.",
        ], chat_prompt(drafting["prompt"], builtin, {}) + "\n\n" + task, label="Presentation2Pub",
            description="Turns a talk's transcript or recording, and its slides if there are any, into a first draft of a "
                        "scientific pub in the speaker's voice."),
        tool("straightshooter", "straightshooter", [
            pub,
            "Get the author's goals: who the pub is for, its key takeaways, and what readers should do or think after "
            "reading. The score needs all three, so ask once for any that are missing. Who it isn't for is optional: if "
            "they don't say, it's \"Not provided\". If the user can't or won't give a goal, don't ask again. Use what the "
            "pub itself states or most plausibly aims for, and say which goals you assumed in one italic line after the "
            "score's italic line.",
            *straight_steps,
            "After scoring the pub, if the user asks about a drift point, answer it directly. If they send a revised "
            "version, score it again in the same format.",
        ], straight_text),
        tool("hierarcher", "hierarcher", [
            pub,
            "The user may give their motivation, key takeaways, target audience, readers they aren't writing for, content "
            "they plan to add, and anything else you should know. All are optional.",
            "Once you've read the pub, you may ask one round of questions, in one message, in the instructions' format for "
            "questions. In it, ask for the target audience and key takeaways if the user hasn't given them, even if the "
            "story is clear, and say they're optional and that \"go ahead\" is a fine answer. Add any clarifying questions the instructions call for: their "
            "limit of three doesn't count these two. If you need nothing, skip the round.",
            "If these instructions arrive before the pub, ask for the pub, and say in the same message that the target "
            "audience and key takeaways are optional but help. When the pub arrives, don't ask for those again, but you "
            "may still ask the clarifying questions the instructions call for.",
            "After your questions, give your full output in your next reply, whatever the user says. Use what they "
            "answered. Anything they skipped, or everything if they say to go ahead, is \"Not provided\". Don't ask again.",
            "If the target audience is \"Not provided\", base Tailoring to your audience on the readers the pub seems "
            "written for, and say in one sentence that this is your assumption. If the key takeaways are \"Not provided\", "
            "work from the central findings you identify, and say so in one sentence in the same section.",
            *([] if swapped else ["If the instructions say a new iteration of the chat will begin with the answers, that's "
                                  "the app. Here, the user answers in this chat. Where they say not to infer missing inputs "
                                  "or to ask for them, the steps above replace that."]),
            "If you can't see the pub's figures (pasted text, or a file whose images you can't read), say so in one line at "
            "the end of your reply. In Figure recommendations, still give each figure a status, but mark it \"(caption "
            "only)\" and judge only what its caption says it shows.",
            "After your full output, if the user asks about a recommendation, answer it directly, without the four "
            "sections. Give the full output again only if they ask for it, for example with a revised draft.",
        ], hierarcher_text),
        tool("peerfinder", "peerfinder", [
            pub, "The user may say what expertise would help them get the feedback they want.",
            "This needs web search. If you can't search the web, tell the user instead of suggesting anyone.",
            "After your list, if the user asks about someone or wants different expertise, answer directly. Give a new "
            "list only if they ask for one.",
        ], chat_prompt(tools["peerfinder"]["prompt"], builtin, {"{{additionalDetails}}": "", "{{pubContent}}": PUB_IN_CHAT})),
        tool("social_thread", "socialwriter", [
            pub, "The user may give the pub's URL. If they didn't, don't ask: write [PUB URL] where the link goes, for them "
                 "to replace.",
            *social_steps,
            "Keep each post, including its [1/n], to 280 characters, the limit on X. Bluesky allows 300, so the thread "
            "fits there too.",
            "If you can't see the pub's figures (pasted text, or a file whose images you can't read), suggest figures from "
            "their captions, and end the thread with one bold bracketed note saying you chose them from captions only.",
            "After the thread, if the user asks to change some posts (like \"shorten post 4\"), reply with just the "
            "revised posts. Rewrite the whole thread only if they ask, or if the change affects every post, like the "
            "post count. If they ask a question, answer it.",
        ], social_text),
    ]


CODE_PASTE_STEPS = [
    "Get the code as a ZIP of the repository (on GitHub, Code → Download ZIP). A link works only if you can open every "
    "file through it, and web search usually can't, so ask for the ZIP instead. If you can't open a ZIP or read every "
    "script and notebook in it, say so and stop: don't review code you haven't read. Tell the user that the OmniCheck "
    "skill or app can run this check instead.",
    "The user may say whether there's a pub that goes with it, and add notes for the reviewer. Both are optional.",
    "The instructions describe an input the app builds from the repository: its file tree, the text of its files, and the "
    "pub's text as <associated_pub>. Read the repository yourself instead: its file tree, README and setup docs, dependency "
    "and environment files, and every script and notebook in the analysis. Treat what you read as that input, and cite "
    "files by path and line number.",
    "The instructions say you have a web search tool. If you don't, skip the checks that need one, and don't say you "
    "verified anything you couldn't look up.",
    "The instructions have two parts. Follow Part 1 to review the code, then follow Part 2 to triage it: Part 2's input "
    "is Part 1's input plus your review as <original_review>. If you can think privately before you reply, do Part 1 "
    "there and reply with only the triaged review. Otherwise, write Part 1's review under a \"# Draft review\" heading, "
    "then the triaged review under \"# Final review\", and tell the user the final one is the one to use. Leave out the "
    "<triage_notes> block. If the user asks what triage changed, share the notes.",
    FOLLOW_UP,
]

SUMMARY_COUNTS = ("For Code, count the items under Critical issues as ❌ and under Warnings as ⚠️. For Style, write "
                  "\"❌ N meaning-changing · M edits\", counting the bullets under Meaning-changing errors and under Style "
                  "and copy edits.")
CONSOLIDATOR_SWAPS = [
    ("Write exactly one section, with this exact H2 heading: `## Inconsistencies`. Write nothing else. The full reviews are "
     "added below your output automatically, so don't summarize them, give a verdict on the manuscript, or add other headings.",
     "Write the section with this exact H2 heading first: `## Inconsistencies`. Then write only the summary section described "
     "at the top. Don't give a verdict on the manuscript or add other headings."),
    ("Don't use headings other than the one above.", "Don't use headings other than those two."),
    ("Output only the Inconsistencies section.",
     "Once you have the reviews and materials, output only the Inconsistencies section and the summary section."),
]

CONSOLIDATOR_ROLE_SWAPS = [
    ("What you find goes at the top of the packet, and the reviewers' complete reviews are pasted, word for word, below it.",
     "Follow the inconsistencies with a count of findings from each review."),
    ("don't summarize, repeat, or second-guess the reviews.", "don't repeat or second-guess individual findings."),
    ("Your output is one list,", "Your Inconsistencies section is one list,"),
]


# Use the original code review headings in chat.
CONSOLIDATOR_CODE_SWAPS = [
    ("lists its open findings under \"Must fix,\" \"Should fix,\" \"Polish,\" and \"Suggestions\"; a \"Fixed:\" line lists "
     "findings the author has already addressed.",
     "lists its findings under \"Critical issues,\" \"Warnings,\" \"Polish/nice to have,\" and \"Suggestions.\""),
]


def _omnireport_paste_steps(swapped: bool, code_swapped: bool) -> list[str]:
    summary = "**" + REVIEWERS[0]["label"] + ":** ❌ 2 · ⚠️ 3"
    checks = ", ".join(f"{r['label']} ({CHAT_NAME[r['tag']]}.txt)" for r in REVIEWERS)
    return [
        "Get the reviews: the replies from the other OmniCheck checks, each usually run in its own chat, which the user "
        "pastes or attaches here. If the checks ran earlier in this chat instead, their replies are the reviews. If you "
        "can't tell which check a review came from, ask.",
        "If the user has no reviews yet, don't review anything. Explain that this prompt combines reviews: first they run "
        f"each check they want, each from its own OmniCheck prompt in its own new chat ({checks}), then they come back "
        "here and paste the replies. Mention that the OmniCheck skill or app runs every check for them.",
        "Get the materials that were checked: the pub, the text of each protocol, each dataset's record or files, and, for "
        "code, the same ZIP of the repository the Code check read. Read what's already in this conversation, open links if "
        "you can, and ask for anything you can't get.",
        *([] if code_swapped else ["In this chat, the Code check's reply uses the sections Critical issues, Warnings, "
                                   "Polish/nice to have, and Suggestions, whatever the instructions call them."]),
        "The instructions describe tagged sections the app builds. In this chat, the pub, the linked documents, and the "
        "reviews are in this conversation instead. Treat them the same way.",
        "The app adds the full reviews below your section. In this chat, the user already has them, so after the "
        "Inconsistencies section add a \"## Summary of individual check results\" section, with one line per review, "
        f"like \"{summary}\", counting its ❌ and ⚠️ entries. {SUMMARY_COUNTS}"
        + ("" if swapped else " This summary is the one addition to the instructions' single section."),
    ]


def _paste_files(builtin: bool) -> dict[str, str]:
    files = {}
    for r in _DEFAULTS["reviewers"]:
        if r["input"] == "code":
            text = ("# Part 1: Review\n\n" + chat_prompt("system.md", builtin, {"{{additionalDetails}}": ""})
                    + "\n\n# Part 2: Triage\n\n" + chat_prompt("triage.md", builtin, {"{{additionalDetails}}": ""}))
            files[f"{CHAT_NAME[r['tag']]}.txt"] = _paste(f"{r['label']} check", CODE_PASTE_STEPS, text)
            continue
        text = chat_prompt(r["prompt"], builtin, {"{{additionalDetails}}": ""})
        steps = [GET_INPUT[r["input"]], "The user may add notes for the reviewer, like questions or something to focus on.",
                 READING[r["input"]], "Once you have the inputs, return only the review. " + FOLLOW_UP]
        files[f"{CHAT_NAME[r['tag']]}.txt"] = _paste(f"{r['label']} check", steps, text)
    consolidator, swapped = _swap(chat_prompt(_DEFAULTS["consolidator"]["prompt"], builtin, {"{{additionalDetails}}": ""}),
                                  CONSOLIDATOR_SWAPS)
    consolidator, _ = _swap(consolidator, CONSOLIDATOR_ROLE_SWAPS)
    consolidator, code_swapped = _swap(consolidator, CONSOLIDATOR_CODE_SWAPS)
    files[CONSOLIDATE_FILE] = _paste(f"OmniReport {CONSOLIDATOR_LABEL.lower()}", _omnireport_paste_steps(swapped, code_swapped),
                                     consolidator)
    for t in _tools(builtin):
        files[f"{t['file']}.txt"] = _paste(t["label"], t["steps"], t["text"])
    return files


def _tool_skill(t: dict) -> dict[str, str]:
    head = [_front(f"omnicheck-{t['file']}", t["description"]), "", _stamp([t["text"]], f"the {t['label']} prompt"), "",
            f"# {t['label']}", ""]
    body = [
        "## Before you start", "", *[f"{i}. {s}" for i, s in enumerate(t["steps"], 1)], "",
        COLLECT_INPUTS, "",
        "## Instructions", "",
        "The instructions below come from the OmniCheck app. Follow them as your system prompt, with the steps above "
        "in place of the app's form.", "",
        t["text"],
    ]
    return {"SKILL.md": "\n".join(head + body) + "\n"}


def _omnireport_skill(prompts: dict[str, str]) -> dict[str, str]:
    linked = [r for r in REVIEWERS if r["input"] != "pub"]
    table = ["| Check | Instructions | Input |", "| --- | --- | --- |"]
    for r in REVIEWERS:
        names = " then ".join(f"checks/{n}" for n in CHECK_FILES.get(r["tag"], [f"{r['tag']}.md"]))
        table.append(f"| {r['label']} | {names} | {INPUT_FOR[r['input']]} |")
    ids = "; ".join(f"{r['id_prefix']}" + (f"1, {r['id_prefix']}2, and so on" if r["input"] != "pub" else "")
                    + f" for the {r['label']} check" for r in REVIEWERS)
    text = f"""{_front(OMNIREPORT_SKILL, "Full OmniCheck review of a pub draft and its protocols, data, and code: runs every check, then "
                       "flags where they disagree. For one kind of feedback, use that check's skill instead.")}

{_stamp(list(prompts.values()), "the OmniCheck prompts")}

# OmniReport

Run each check on its own, then compare the pub, figures, and linked materials side by side. Paths starting with checks/ or scripts/ are in this skill's folder.

## 1. Ask for the inputs

{COLLECT_INPUTS}

- The pub: an attached file (PDF, Word, Markdown, or LaTeX) or pasted text. It's optional if they only want their protocols, data, or code checked. {PUB_FORMATS}
- What to check alongside it: protocols (protocols.io links, PDFs exported from protocols.io, or their text), datasets, and code repositories (a GitHub link, a folder, or a .zip). A dataset can be {DATA_SOURCES}. If the pub links to any, list them and ask which to include. "Inputs for each check" below says how to read each one.
- Notes for the reviewers, like questions or something to focus on. Notes are optional.

## 2. Plan the checks

- {", ".join(r["label"] for r in REVIEWERS if r["input"] == "pub")}: one each, if there's a pub.
- {". ".join(f"{r['label']}: one per {ONE_PER[r['input']]}" for r in linked)}.
- The inconsistency check: if there are two or more materials (the pub, protocols, Zenodo records, and repositories).

Tell the user the plan in a short list, and that a full review is long, so it may take several replies. Then start.

## 3. Run each check

For each new review, run this command once from the skill folder. Replace `WORKSPACE` with a writable location outside the skill and any repository being reviewed.

    python scripts/omnireport.py init "WORKSPACE"

Replace `RUN` throughout these instructions with the fresh folder path it prints. It contains empty `reviews/` and `inputs/` folders. Keep that path for retries and continuations of this review only. If you can save files but can't run Python, create a new, uniquely named folder with those two empty subfolders yourself. If you can't save files, use only the materials and reviews from this run in the chat.

Each check follows its instructions file as its system prompt. "Inputs for each check" below says what each one reads.

Keep the checks independent. In the app, each check is a separate request, and no reviewer sees another's review.

- If you can start subagents (for example, with Claude Code's Agent tool), run each check in its own subagent, up to three at a time. Give each one its instructions file, its input, the notes, the "Reading the instructions" section below, and the file to write.
- Otherwise, run the checks one at a time here. Base each review only on its input and its instructions, as if you hadn't written the others.

Write each review to its own file in RUN/reviews/, named after the check: reproducibility.md, or protocol-1.md and protocol-2.md for checks that run once per document. Don't show the reviews in the chat as you go. Say one line as each one finishes. If you can't save files, show each review in the chat as it finishes instead, under the check's name, and finish with "Without Python" below. Start each file with front matter, then write the review exactly as its instructions ask:

    ---
    check: protocol
    document: the protocol's, record's, or repository's title (linked checks only)
    link: https://www.protocols.io/view/... (linked checks only)
    source: inputs/protocol-1.md
    commit: 0123abc (code check only, if you know it)
    ---

`check` is one of: {", ".join(r["tag"] for r in REVIEWERS)}. For each linked document, save the text you read to RUN/inputs/ and point to it with `source:`, relative to RUN, so the inconsistency check can compare it with the pub. For a repository, save the output of `python scripts/repo_payload.py REPO_FOLDER --manifest`, or else the clean export’s file tree and the text of its README, .gitattributes, and dependency and environment files. If a check was cut short, add `incomplete: why`. If it couldn't run (say, a link wouldn't open), add `error: why` and leave the review empty.

If you run out of room in a reply, stop after a finished check and ask the user to say "continue".

## 4. Check the reviews

    python scripts/omnireport.py check "RUN"

Compare the review files with the plan. Retry any missing, failed, incomplete, or malformed review once if you can. Replace its file in the same folder and check again. Keep any remaining failures and partial reviews in the report and tell the user which checks didn't finish.

## 5. Write the OmniReport

If the plan had no inconsistency check, skip to item 3 below. It still gathers the reviews into one report.

1. Build the input for the inconsistency check:

       python scripts/omnireport.py bundle "RUN" --title "PUB TITLE" > "RUN/consolidator-input.md"

   Add `--pub PUB.md` if you have the pub's text as a file. Without it, the input points to the pub in this conversation.
2. Follow checks/consolidator.md as your system prompt, with RUN/consolidator-input.md as the input. This step compares the pub's figures too, so look at them in the pub as you go. Write its output to RUN/consolidator.md.
3. Put the report together:

       python scripts/omnireport.py report "RUN" --title "PUB TITLE"

4. Share RUN/omnireport.md as a file if you can, or show it in full. Then give the short summary the script printed.

## Without Python

If you can't run scripts, skip step 4 and do step 5 by hand. If you also couldn't save files, the reviews are already in the chat: run the inconsistency check, then reply with only its Inconsistencies section and the summary below, not the reviews again.

The inconsistency check's input is these blocks, in order: `<pub title="...">` with the pub's text, or a note that it's in this conversation; each linked document's text in a `<protocol>`, `<dataset>`, or `<repository>` block with `source`, `title`, and `url` attributes; `<reviews>`, holding each finished review in a `<review source="..." reviewer="..." status="complete">` block (`status="partial"` if it was cut short); and `<reviews_not_available>`, listing checks that didn't finish or weren't run, or "None". The source IDs are {ids}.

Lay out the report like this, with one section per review, in the order of the table below:

    # OmniReport

    PUB TITLE

    ## Inconsistencies

    (The inconsistency check's Inconsistencies section, without its heading)

    ## Summary of individual check results

    (One line per review, each its own paragraph: **Rigor:** ❌ 2 · ⚠️ 3, counting its ❌ and ⚠️ entries. {SUMMARY_COUNTS})

    ---

    # Rigor

    (The review, without its "## Summary" heading line)

    # Protocol

    <https://www.protocols.io/view/...>

    (The review, without its "## Summary" heading line. If a check reviewed several documents, number its sections: "# Protocol #1", "# Protocol #2")

## Reading the instructions

The instructions come from the OmniCheck app, which fills in some details itself:

{_legend("{{additionalDetails}}", ["pub", "protocol", "zenodo", "code"])}

## Inputs for each check

{"\n".join(table)}

{"\n".join(f"- {GET_INPUT[k]}" for k in ("protocol", "zenodo"))}

## The code check

{CODE_STEPS.format(h="###", scripts="scripts", payload='"RUN/inputs/code-1-payload.md"', review="checks/code-review.md",
                   triage="checks/code-triage.md")}

Save the triaged review as the code check's review file. Leave out its `<triage_notes>` block.
"""
    files = {"SKILL.md": text}
    files.update({f"checks/{name}": body + "\n" for name, body in prompts.items()})
    return files


def _source(name: str, obj) -> str:
    if inspect.isfunction(obj) or inspect.isclass(obj):
        return inspect.getsource(obj).rstrip()
    if isinstance(obj, re.Pattern):  # repr() cuts long patterns short
        flags = re.RegexFlag(obj.flags & ~re.UNICODE)
        flag_arg = f", {flags!r}" if flags else ""  # omit re.NOFLAG for Python < 3.11
        return f"{name} = re.compile({obj.pattern!r}{flag_arg})"
    prefix = f"{name} = "
    value = pformat(obj, width=110, sort_dicts=False)
    return prefix + value.replace("\n", "\n" + " " * len(prefix))


def vendor(template: Path) -> tuple[str, list[Path]]:
    """Replace marked imports with source so the script runs without OmniCheck.
    Return the script and any standalone modules or data files it needs."""
    start, end = "# omnicheck: copied from the app\n", "# omnicheck: end\n"
    head, rest = template.read_text(encoding="utf-8").split(start)
    block, tail = rest.split(end)
    whole = {assemble_module.__name__: (assemble_module.__name__.rsplit(".", 1)[1],
                                        [Path(assemble_module.__file__), assemble_module.FILTERS])}
    parts, extra = [], []
    for line in block.strip().split("\n"):
        m = re.fullmatch(r"from (omnicheck[\w.]*) import (.+)", line.strip())
        if not m:
            raise ValueError(f"{template.name}: expected `from omnicheck… import …`, got {line!r}")
        module, names = m.group(1), [n.strip() for n in m.group(2).split(",")]
        if module in whole:
            local, files = whole[module]
            parts.append(f"from {local} import {', '.join(names)}")
            extra += files
            continue
        mod = importlib.import_module(module)
        parts.extend(_source(name, getattr(mod, name)) for name in names)
    copied = "# Copied from the OmniCheck app by `omnicheck build-skills`.\n\n" + "\n\n\n".join(parts)
    text = head + copied + "\n\n\n" + tail.lstrip("\n")
    _check_names_defined(text, template.name)
    return text, extra


def _check_names_defined(script: str, name: str) -> None:
    """Catch missing imports and helpers in generated scripts."""
    tree = ast.parse(script)
    defined = {*dir(builtins), "__file__"}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            defined.add(node.name)
        elif isinstance(node, ast.arg):
            defined.add(node.arg)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            defined.update((x.asname or x.name).split(".")[0] for x in node.names)
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            defined.add(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            defined.add(node.name)
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    if used - defined:
        raise ValueError(f"{name}: the copied code uses {', '.join(sorted(used - defined))}, which the script doesn't define. "
                         "Add it to the template's `from omnicheck… import …` lines.")


def _scripts(*names: str) -> dict[str, str | bytes]:
    files: dict[str, str | bytes] = {}
    for name in names:
        text, extra = vendor(SCRIPTS_DIR / name)
        files[f"scripts/{name}"] = text
        for path in extra:
            files[f"scripts/{path.name}"] = path.read_bytes()
    return files


def _check_readme_claims(paste: dict[str, str], builtin: bool) -> None:
    """Verify README claims about web search and style tags.
    Fail for built-in prompts and warn for user edits."""
    problems = []
    searching = sorted(n.removesuffix(".txt") for n, text in paste.items() if re.search(r"web search|search the web", text, re.I))
    if searching != sorted(SEARCHERS):
        problems.append(f"These chat prompts mention web search: {', '.join(searching)}. "
                        + ("Update SEARCHERS in skills.py to match." if builtin else
                           f"paste/README.md lists {', '.join(sorted(SEARCHERS))}, so check its list against your edits."))
    for name, tag in STYLE_TAGS.items():
        if f"<{tag}>" not in paste[name] or f"</{tag}>" not in paste[name]:
            problems.append(f"{name} has no <{tag}> block for the README to point to. "
                            + ("Update STYLE_TAGS in skills.py." if builtin else
                               "That's fine if you replaced the style guide; paste/README.md still mentions the block."))
    if problems and builtin:
        raise ValueError(" ".join(problems))
    for problem in problems:
        print(f"Note: {problem}", file=sys.stderr)


def build_files(builtin: bool = True) -> dict[str, str | bytes]:
    """Map output paths to file contents. Set builtin=False to include user edits."""
    prompts = _prompts(builtin)
    files: dict[str, str | bytes] = {}
    for r in REVIEWERS:
        skill = _check_skill(r, prompts)
        if r["tag"] == "code":
            skill.update(_scripts("repo_payload.py"))
        files.update({f"skills/omnicheck-{CHAT_NAME[r['tag']]}/{k}": v for k, v in skill.items()})
    skill = _omnireport_skill(prompts)
    skill.update(_scripts("omnireport.py", "repo_payload.py"))
    files.update({f"skills/{OMNIREPORT_SKILL}/{k}": v for k, v in skill.items()})
    for t in _tools(builtin):
        files.update({f"skills/omnicheck-{t['file']}/{k}": v for k, v in _tool_skill(t).items()})
    paste = _paste_files(builtin)
    _check_readme_claims(paste, builtin)
    files.update({f"paste/{name}": text for name, text in paste.items()})
    files["paste/README.md"], files["skills/README.md"] = _paste_readme(), _skills_readme()
    return files


def _table(rows: list[tuple[str, str, str]], first: str = "File", last: str = "What it does") -> str:
    return f"| {first} | Name | {last} |\n| --- | --- | --- |\n" + "\n".join(f"| `{a}` | {b} | {c} |" for a, b, c in rows)


def _tool_rows() -> list[tuple[str, str]]:
    tools = _DEFAULTS["tools"]
    rows = [("presentation2pub", "Presentation2Pub", "Turns your talk's transcript into a first draft of a pub. If your chat "
                                                "accepts audio files, as Gemini does, a recording works too. Claude doesn't accept them.")]
    rows += [(stem, tools[t]["label"], tools[t]["description"]) for stem, t in
             (("straightshooter", "straightshooter"), ("hierarcher", "hierarcher"), ("peerfinder", "peerfinder"),
              ("socialwriter", "social_thread"))]
    return [(f, n, d + " Needs a chat with web search." if f == "peerfinder" else d) for f, n, d in rows]


# Keep search and link guidance consistent with the generated prompts.
SEARCHERS = ["rigor", "materials-and-methods", "protocols", "style", "code", "peerfinder"]
LINK_OPENERS = "Data, Protocols, Code, and OmniReport"
STYLE_TAGS = {"style.txt": "StyleGuide", "presentation2pub.txt": "house_style"}


def _names(stems: list[str]) -> str:
    """Format a list of chat filenames as public check names."""
    labels = {**{CHAT_NAME[r["tag"]]: r["label"] for r in REVIEWERS}, **{f: n for f, n, _ in _tool_rows()}}
    names = [labels[s] for s in stems]
    return ", ".join(names[:-1]) + ", and " + names[-1]


def _before_you_start(house_style: str) -> str:
    return f"""- **Only share what you and your coauthors are OK sharing** with the chat's provider.
- **Some tools search the web or open links when the chat can, and searches can include exact details from your pub, including unpublished results.** {_names(SEARCHERS)} may search the web, and {LINK_OPENERS} open the links you give them. To keep details out of searches, turn web search off in the chat.
- **Style and Presentation2Pub follow Arcadia Science's house style.** {house_style}
- **Attach your pub as a PDF if you can.** Many chats can't see figures inside a Word file. Most chats can't open a Google Doc's link either, so download it first (in Google Docs, **File → Download → PDF**). For LaTeX, attach the PDF it builds: a single .tex file can leave out sections and figures. The checks, Hierarcher, and SocialWriter say so if they can't see your figures."""


OMNIREPORT_ROW = "Runs every check, then combines them into one report that flags where your pub, protocols, data, and code disagree."


def _paste_readme() -> str:
    checks = [(f"{CHAT_NAME[r['tag']]}.txt", r["label"], DESCRIPTIONS[r["tag"]]) for r in REVIEWERS]
    checks.append((CONSOLIDATE_FILE, "Consolidate reviews", "Run it last, in a new chat with the checks' reviews. It "
                                                    "finds where your pub, protocols, data, and code disagree, and counts each check's issues."))
    used = [(f"{f}.txt", n, d) for f, n, d in _tool_rows()]
    house_style = ("To use your own, replace the style guide in the prompt before you paste it: the text between "
                   + " and ".join(f"`<{t}>` and `</{t}>` in {'Style' if f == 'style.txt' else 'Presentation2Pub'}"
                                  for f, t in STYLE_TAGS.items())
                   + ". Or use the app and edit the style guide under **Prompts**.")
    return f"""# Prompts to paste

Use an OmniCheck tool in any LLM chat, like Claude, ChatGPT, or Gemini. You don't need the app or an API key. A pub is a scientific paper or paper draft.

1. Open a file below and copy all of it.
2. Paste it into a new chat.
3. Attach or paste what the tool reads, in the same message or the next one:
   - **Most tools:** your pub.
   - **Protocols:** the protocols.io link, or a PDF exported from protocols.io if the protocol is private or a draft.
   - **Data:** the dataset's link (Zenodo, GEO, Dryad, figshare, or SRA), or the data files if they aren't deposited yet.
   - **Code:** a ZIP of the repository.
   - **Presentation2Pub:** your talk's transcript.

   If the prompt needs anything else, it asks.

## Before you start

{_before_you_start(house_style)}

## Checks

{_table(checks, last="What it checks")}

**Code** needs to read every script, so attach a ZIP of the repository (on GitHub, **Code → Download ZIP**) in a chat that can open ZIP files, such as one with code execution or file analysis turned on. A link usually isn't enough, because web search misses files. For code, the [skill](../skills/) or the app works better.

**For a full OmniReport in a chat,** run each check you want in its own new chat. Then open one more chat, paste `{CONSOLIDATE_FILE}`, attach your pub and the other materials you checked, and paste in the reviews. Separate chats keep the checks from influencing each other and keep each chat short enough for a free plan. The [skill](../skills/) and the app run every check for you.

## Tools

{_table(used)}

Results vary with the chat app and model. For set models, cost limits, and saved results, use the [app](../../README.md).
"""


def _skills_readme() -> str:
    rows = [(OMNIREPORT_SKILL, "OmniReport", OMNIREPORT_ROW)]
    rows += [(f"omnicheck-{CHAT_NAME[r['tag']]}", r["label"], DESCRIPTIONS[r["tag"]]) for r in REVIEWERS]
    tools = [(f"omnicheck-{f}", n, d) for f, n, d in _tool_rows()]
    return f"""# Skills

Add OmniCheck's checks and tools to Claude, ChatGPT, or Gemini, wherever your plan offers skills. A pub is a scientific paper or paper draft.

## Add a skill

- **Claude:** turn on code execution in **Settings → Capabilities**, then upload the skill's ZIP file under **Skills** on the same page. On a Team or Enterprise plan, an admin can add skills for everyone.
- **ChatGPT:** on plans that offer skills (Business, Enterprise, and Edu, if your workspace allows them), go to **Skills → Create → Upload from your computer** and choose the ZIP file.
- **Gemini:** in the Gemini web app, upload the ZIP file under **Skills** in settings. The mobile app can't upload skills.
- **Claude Code:** copy the skill's folder into `~/.claude/skills`.

Then ask for a check or tool by name, like "Run the Rigor check on my pub" or "Run StraightShooter on my pub." For every check at once, say "Run the full OmniReport on my pub."

## Before you start

{_before_you_start("To use your own, edit the style guide under **Prompts** in the app, then build your own skills with `omnicheck build-skills --with-my-edits --out my-chat`.")}

## Full review

{_table(rows[:1], first="Skill", last="What it does")}

The OmniReport skill works best in a chat that can run code and save files, such as Claude with code execution or Claude Code. Without them, it shows each review as it goes. In a chat, the checks share one conversation, so they aren't fully independent the way they are in the app. Claude Code can run each one separately.

## Checks

{_table(rows[1:], first="Skill", last="What it checks")}

## Tools

{_table(tools, first="Skill")}

Can't use skills? Use the [prompts to paste](../paste/).
"""


def _zip(folder: Path, license_text: str) -> None:
    """Archive the skill under its own directory with reproducible timestamps."""
    with zipfile.ZipFile(folder.with_suffix(".zip"), "w", zipfile.ZIP_DEFLATED) as z:
        def add(name: str, content: str | bytes) -> None:
            info = zipfile.ZipInfo(f"{folder.name}/{name}", date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(info, content)

        add("LICENSE", license_text)
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                add(path.relative_to(folder).as_posix(), path.read_bytes())


def build(out: Path, builtin: bool = True) -> list[Path]:
    """Write prompts, skill folders, and ZIPs. Only replace empty or marked directories."""
    files = build_files(builtin)
    # Source checkouts and installed wheels store the project's license in different places.
    root = PACKAGE_DIR.parents[1]
    license_text = ((root / "LICENSE").read_text(encoding="utf-8") if (root / "pyproject.toml").is_file()
                    else distribution("omnicheck").read_text("licenses/LICENSE"))
    if not license_text:
        raise ValueError("Couldn't find OmniCheck's license to include in the skill ZIPs.")
    if out.exists() and any(out.iterdir()) and not (out / MARKER).is_file():
        raise ValueError(f"{out} isn't empty and wasn't made by build-skills. Choose another folder.")
    if out.exists():
        shutil.rmtree(out)
    for rel, content in files.items():
        path = out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    skills = sorted(p for p in (out / "skills").iterdir() if p.is_dir())
    for folder in skills:
        _zip(folder, license_text)
    (out / MARKER).write_text("Made by `omnicheck build-skills`. A rebuild replaces this folder.\n", encoding="utf-8")
    return skills
