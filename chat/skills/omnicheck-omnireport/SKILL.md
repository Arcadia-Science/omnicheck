---
name: omnicheck-omnireport
description: "Full OmniCheck review of a pub draft and its protocols, data, and code: runs every check, then flags where they disagree. For one kind of feedback, use that check's skill instead."
---

<!-- Generated from the OmniCheck prompts by `omnicheck build-skills` (0.2.0, prompts 5b35d1177e2570). -->

# OmniReport

Run each check on its own, then compare the pub, figures, and linked materials side by side. Paths starting with checks/ or scripts/ are in this skill's folder.

## 1. Ask for the inputs

If any required inputs are missing, ask for them in one message. Apply the output format only once you have what you need.

- The pub: an attached file (PDF, Word, Markdown, or LaTeX) or pasted text. It's optional if they only want their protocols, data, or code checked. If the user gives a link you can't open, such as a Google Doc (which needs a login), ask them to download it (in Google Docs, File → Download → PDF, or Word) and attach that. If the pub is LaTeX split across several files, as in Overleaf, one .tex file can leave out sections and figures, so ask for the PDF it builds.
- What to check alongside it: protocols (protocols.io links, PDFs exported from protocols.io, or their text), datasets, and code repositories (a GitHub link, a folder, or a .zip). A dataset can be a Zenodo record, another repository's page (such as GEO, Dryad, figshare, or SRA), or the data files themselves if it isn't deposited yet. If the pub links to any, list them and ask which to include. "Inputs for each check" below says how to read each one.
- Notes for the reviewers, like questions or something to focus on. Notes are optional.

## 2. Plan the checks

- Rigor, Materials and methods, Style: one each, if there's a pub.
- Protocols: one per protocol. Code: one per code repository. Data: one per dataset.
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

`check` is one of: science, reproducibility, protocol, code, zenodo, style. For each linked document, save the text you read to RUN/inputs/ and point to it with `source:`, relative to RUN, so the inconsistency check can compare it with the pub. For a repository, save the output of `python scripts/repo_payload.py REPO_FOLDER --manifest`, or else the clean export’s file tree and the text of its README, .gitattributes, and dependency and environment files. If a check was cut short, add `incomplete: why`. If it couldn't run (say, a link wouldn't open), add `error: why` and leave the review empty.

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

The inconsistency check's input is these blocks, in order: `<pub title="...">` with the pub's text, or a note that it's in this conversation; each linked document's text in a `<protocol>`, `<dataset>`, or `<repository>` block with `source`, `title`, and `url` attributes; `<reviews>`, holding each finished review in a `<review source="..." reviewer="..." status="complete">` block (`status="partial"` if it was cut short); and `<reviews_not_available>`, listing checks that didn't finish or weren't run, or "None". The source IDs are SCI for the Rigor check; REP for the Materials and methods check; PRO1, PRO2, and so on for the Protocols check; COD1, COD2, and so on for the Code check; ZEN1, ZEN2, and so on for the Data check; STY for the Style check.

Lay out the report like this, with one section per review, in the order of the table below:

    # OmniReport

    PUB TITLE

    ## Inconsistencies

    (The inconsistency check's Inconsistencies section, without its heading)

    ## Summary of individual check results

    (One line per review, each its own paragraph: **Rigor:** ❌ 2 · ⚠️ 3, counting its ❌ and ⚠️ entries. For Code, count the items under Critical issues as ❌ and under Warnings as ⚠️. For Style, write "❌ N meaning-changing · M edits", counting the bullets under Meaning-changing errors and under Style and copy edits.)

    ---

    # Rigor

    (The review, without its "## Summary" heading line)

    # Protocol

    <https://www.protocols.io/view/...>

    (The review, without its "## Summary" heading line. If a check reviewed several documents, number its sections: "# Protocol #1", "# Protocol #2")

## Reading the instructions

The instructions come from the OmniCheck app, which fills in some details itself:

- {{additionalDetails}} is the user's notes for the reviewer, inside <AuthorContext> tags. If there are none, skip it.
- The app converts the pub to Markdown and sends its figures as images. You have the file or pasted text instead. Review it the same way. If the text has lost its formatting (italics, superscripts and subscripts, or minus signs that look like hyphens), as pasted text and some file conversions do, don't flag formatting you can't see.
- The app exports the protocol with a script that writes components, like amounts, temperatures, and reagents, in {curly braces}. What you have may show them differently. Judge their values the same way. If the text has lost its formatting (italics, superscripts and subscripts, or minus signs that look like hyphens), as pasted text and some file conversions do, don't flag formatting you can't see.
- The app renders the record from Zenodo's API with a script. What you read from the API, or what the user pasted, is the same information. Review it the same way. A pasted page may leave out a field that the API would mark as not set, so call a field you can't find "not found" rather than missing. If the user attached the files instead, the instructions' rule that you can't see inside any file except a README doesn't apply: use what you can open, and don't guess at what you can't.
- The instructions describe an input the app builds from the repository. scripts/repo_payload.py builds the same one. If you read the repository yourself instead, treat what you read as that input. The instructions say you have a web search tool. If you don't, skip the checks that need one, and don't say you verified anything you couldn't look up.

## Inputs for each check

| Check | Instructions | Input |
| --- | --- | --- |
| Rigor | checks/science.md | The pub, with its figures |
| Materials and methods | checks/reproducibility.md | The pub, with its figures |
| Protocols | checks/protocol.md | The protocol, from its protocols.io link, a PDF export, or its text |
| Code | checks/code-review.md then checks/code-triage.md | Two passes over a clean export or clone. The helper also reads untracked files, so leave keys and private data out of the folder. See "The code check" |
| Data | checks/zenodo.md | The record, from https://zenodo.org/api/records/RECORD_ID: metadata, description, full file list, and README if it has one (if you can't open that address, the record's page). For another repository: its page and file list. For data not deposited yet: each file's name, type, and size, any README, and what you can open of the files; fields only a repository holds are "not found" |
| Style | checks/style.md | The pub, with its figures |

- Get the protocol: a protocols.io link, a PDF exported from protocols.io, or the protocol's text. If you have a link and can open web pages, read the protocol there. If you can't, ask for the PDF or the text. A protocol that isn't published yet is usually private or a draft: if the link opens a login page, a nearly empty page, or a note that the protocol is private, you haven't read it, so ask for a PDF exported from protocols.io or for the protocol's text pasted in.
- Get the data: a Zenodo record, another repository's page (such as GEO, Dryad, figshare, or SRA), or the data files themselves if it isn't deposited yet. For a Zenodo record (its link or DOI), if you can open web pages, read https://zenodo.org/api/records/RECORD_ID (RECORD_ID is the number at the end of the record's link) for its metadata, description, and full file list, and read its README if it has one. If you can't open that address (some chats open only links the user gave), read the record's own page. If you can't open that either, or the record is an unpublished draft (which needs a login to view), ask the user to paste the record's page, including the file list. For another repository, read or ask for its page and file list, and review it the same way. For attached files, review them as the deposit they'll become: list each file's name, type, and size if you can see them, read any README, and open the files you can (CSV and TSV files directly, or with code if you can run it). Fields only a repository holds, like the license, are "not found": say once that they'll need filling in when the data is deposited.

## The code check

### Build the input

If you can run Python, build the input the app sends:

    python scripts/repo_payload.py REPO_FOLDER [--pub-text PAPER.md] [--notes "NOTES"] > "RUN/inputs/code-1-payload.md"

It needs Python 3.10 or later and PyYAML (`pip install pyyaml`). nbformat (`pip install nbformat`) reads notebooks more reliably, but it isn't required. Some chat sandboxes can't install packages or clone links, because they have no internet access. If a package is missing and won't install, read the repository yourself as described below. If you can't clone a link, ask for a ZIP (on GitHub, Code → Download ZIP). Pass `--pub-text` only if you have the paper as a text file. Otherwise, the paper in this conversation is the `<associated_pub>`: its text, captions, and tables, but not its figures.

If you can't run Python, ask for a clean export without credentials or private data before reading its file tree, README and setup docs, dependency and environment files, and every script and notebook in the analysis. Cite files by path and line number.

### Run two passes

1. Review: follow checks/code-review.md as your system prompt. The input is the user message.
2. Triage: follow checks/code-triage.md as your system prompt. Its input is the same input, then your first review inside `<original_review>` tags. If you can start a subagent, run this pass in one, so the review gets a fresh read.

Save the triaged review as the code check's review file. Leave out its `<triage_notes>` block.
