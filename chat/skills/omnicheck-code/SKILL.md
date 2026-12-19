---
name: omnicheck-code
description: "OmniCheck's Code check of the code repository behind a scientific pub or paper: Could someone set up the code and run it to reproduce the analysis? All checks: omnicheck-omnireport."
---

<!-- Generated from code-review.md, code-triage.md by `omnicheck build-skills` (0.2.0, prompts 994536150dc2fa). -->

# Code

Paths starting with references/ or scripts/ are in this skill's folder.

## Before you start

1. Get the code: a ZIP of the repository (on GitHub, Code → Download ZIP), a folder on this computer, or a GitHub link you can clone. For a folder with work in progress, ask for a clean export or clone instead: the helper reads the working directory, including untracked files, so keys or private data in it would be read.
2. The user may say whether there's a paper that goes with it, and add notes for the reviewer. Both are optional.

If any required inputs are missing, ask for them in one message. Apply the output format only once you have what you need.

## Build the input

If you can run Python, build the input the app sends:

    python scripts/repo_payload.py REPO_FOLDER [--pub-text PAPER.md] [--notes "NOTES"] > payload.md

It needs Python 3.10 or later and PyYAML (`pip install pyyaml`). nbformat (`pip install nbformat`) reads notebooks more reliably, but it isn't required. Some chat sandboxes can't install packages or clone links, because they have no internet access. If a package is missing and won't install, read the repository yourself as described below. If you can't clone a link, ask for a ZIP (on GitHub, Code → Download ZIP). Pass `--pub-text` only if you have the paper as a text file. Otherwise, the paper in this conversation is the `<associated_pub>`: its text, captions, and tables, but not its figures.

If you can't run Python, ask for a clean export without credentials or private data before reading its file tree, README and setup docs, dependency and environment files, and every script and notebook in the analysis. Cite files by path and line number.

## Run two passes

1. Review: follow references/review.md as your system prompt. The input is the user message.
2. Triage: follow references/triage.md as your system prompt. Its input is the same input, then your first review inside `<original_review>` tags. If you can start a subagent, run this pass in one, so the review gets a fresh read.

Show the user the triaged review. Leave out the `<triage_notes>` block, but share it if they ask what triage changed.

After the review, if the user asks about a finding or sends a revised version, answer that directly, and run the whole review again only if they ask for it.

## Reading the instructions

The instructions come from the OmniCheck app, which fills in some details itself:

- The instructions describe an input the app builds from the repository. scripts/repo_payload.py builds the same one. If you read the repository yourself instead, treat what you read as that input. The instructions say you have a web search tool. If you don't, skip the checks that need one, and don't say you verified anything you couldn't look up.
