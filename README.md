# OmniCheck

AI tools to help you write, check, and share scientific papers. We call them pubs. This app is an experimental companion to the pub [*OmniCheck: A simple AI toolkit to support writing, checking, and sharing reproducible scientific papers*](https://doi.org/10.57844/arcadia-7umu-tftu).

| Tool             | What it does                                                                                                                                                                                                      |
|------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| OmniReport       | Reviews your paper and its protocols, data, and code for rigor and reproducibility issues, then combines the feedback into one report. Its checks: Rigor, Materials and methods, Protocols, Data, Code, and Style |
| Presentation2Pub | Turns a presentation transcript into a first draft of a pub                                                                                                                                                       |
| Hierarcher       | Suggests what belongs in the main text, what's supplemental, and what goes in a separate repository                                                                                                               |
| StraightShooter  | Scores how well your pub serves its audience, takeaways, and goal                                                                                                                                                 |
| PeerFinder       | Finds researchers who'd find your pub useful and might give you feedback                                                                                                                                          |
| SocialWriter     | Drafts a thread about your pub for X or Bluesky                                                                                                                                                                   |

## How to use it

- **Try a tool in any chat (free, no setup):** copy a prompt from [chat/paste](chat/paste/).
- **Add the checks and tools to Claude, ChatGPT, or Gemini:** upload a skill from [chat/skills](chat/skills/).
- **Run the app on your computer:** see below. You'll need a paid OpenAI and/or Anthropic API key.
- **See an example first:** read the [OmniReport of a fictitious paper](src/omnicheck/example/omnireport.md). The app also shows it under **Completed outputs**.

## Disclaimer

- **The output can be wrong.** The tools can miss real problems, flag ones that aren't there, pull outdated information, misread figures and tables, state things with more confidence than they deserve, and more. Check everything and use your judgment.
- **Your files may not reach the model intact.** Converting a paper can drop or garble parts of it, such as figures, tables, or equations. To see what a check will get, open **Preview source input** on the cost estimate.
- **You're responsible for what you submit and spending limits.** Check rules that may apply to you on using and disclosing AI tools. Also check OpenAI's and Anthropic's policies on inputs submitted to their APIs. All cost estimates are best-effort approximations, and you should apply appropriate spending limits in your provider's console.
- **It's a demo, not a supported product.** We may not respond to issues or fix bugs. You're welcome to fork it.
- **We tested it only on macOS.** Coding agents helped make it work on Windows and Linux, but we haven't tested it there. If the install fails, use the [chat versions](#how-to-use-it).

## Install the app

**Before you start:**

- **Check your computer.** The app runs on a Mac with Apple silicon (M1 or later) and macOS 14 or later, on 64-bit Windows with an Intel or AMD processor, and on 64-bit Linux (glibc 2.28 or later, such as Ubuntu 20.04 or later). On other computers, use the [chat versions](#how-to-use-it) instead.
- **[Install Git](https://git-scm.com/install/).**

Open Terminal (Mac), PowerShell (Windows), or your usual terminal (Linux), and paste the following command:

**Mac or Linux:**

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh && ~/.local/bin/uv tool install --exclude-newer 2026-12-10T00:00:00Z --from git+https://github.com/Arcadia-Science/omnicheck@v0.2.0 omnicheck && ~/.local/bin/omnicheck
```

**Windows:**

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"; & "$env:USERPROFILE\.local\bin\uv.exe" tool install --exclude-newer 2026-12-10T00:00:00Z --from git+https://github.com/Arcadia-Science/omnicheck@v0.2.0 omnicheck; & "$env:USERPROFILE\.local\bin\omnicheck.exe"
```

This installs [uv](https://docs.astral.sh/uv/), then installs OmniCheck v0.2.0 and opens the app in your browser. The first start takes a few minutes.

**To transcribe recordings too**, use the command below instead. Transcription runs on your computer, so it adds about 180 MB of software, plus a speech model of 1.6 GB or more that downloads the first time you transcribe. To add it later, open **Transcribe it first** in the app, which gives the command.

**Mac or Linux, with transcription:**

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh && ~/.local/bin/uv tool install --exclude-newer 2026-12-10T00:00:00Z 'omnicheck[transcribe] @ git+https://github.com/Arcadia-Science/omnicheck@v0.2.0' && ~/.local/bin/omnicheck
```

**Windows, with transcription:**

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"; & "$env:USERPROFILE\.local\bin\uv.exe" tool install --exclude-newer 2026-12-10T00:00:00Z 'omnicheck[transcribe] @ git+https://github.com/Arcadia-Science/omnicheck@v0.2.0'; & "$env:USERPROFILE\.local\bin\omnicheck.exe"
```

- **Already have uv?** Update it first (`uv self update`, or `brew upgrade uv` if you installed it with Homebrew), then run the command from `uv tool install` onward.

## Use the app

- **Keep the terminal open.** It runs the app. You can minimize it.
- **Open it again:** run `omnicheck`, or add a desktop shortcut under **Settings**.
- **Quit:** click **Quit OmniCheck** in the sidebar. Closing the browser tab doesn't quit it.

### Add an API key

1. Get a key from [OpenAI](https://platform.openai.com) or [Anthropic](https://console.anthropic.com).
2. **Set a monthly spending limit with your provider.** All app cost estimates are best-effort approximations.
3. Add the key(s) under **Settings → API keys**.

To check protocols, you also need a free [protocols.io token](https://www.protocols.io/developers). Private GitHub repositories need a [GitHub token](https://github.com/settings/personal-access-tokens/new) (fine-grained, with read-only Contents access), and unpublished Zenodo drafts, including a DOI you've reserved but not published, need a [Zenodo token](https://zenodo.org/account/settings/applications/) with the `deposit:write` scope.

### Run a tool

Each tool works the same way: add your paper (or transcript), fill in the form, check the cost estimate on the right, then run it. Results are saved under **Completed outputs**.

**OmniReport's materials:**

- **Protocols:** a protocols.io link, or a PDF, Word, Markdown, or text file. A protocols.io link needs the token above.
- **Data:** Add a Zenodo link or DOI to review the record, file list, and up to three small READMEs. To review file contents, upload the files individually or as a ZIP for one combined review. The app reads READMEs and samples up to 10 supported text files, such as CSV, TSV, FASTA, BED, and GFF. For GEO, SRA, and other archives, upload a README or sample files. You can include the accession in the note for context. A note alone won't start the Data check.
- **Code:** a GitHub link (a repository, or a branch, tag, commit, or release in it), a folder on your computer, or a ZIP. In a folder that uses Git, only committed files are reviewed.

**Upload your paper as** Word (.docx; from Google Docs, use **File → Download → Microsoft Word**), a ZIP of your LaTeX or Overleaf source, Markdown (including Quarto and R Markdown), or PDF. Save older Word (.doc), Pages, and OpenDocument files as .docx first. For Quarto or R Markdown, render to Word or PDF so the figures come with it. Figures can be PNG, JPEG, TIFF, GIF, WebP, BMP, or PDF. SVG and EPS figures aren't supported, and neither are figures pasted into Word from Prism, Excel, or PowerPoint as drawings: paste those as pictures (PNG).

## Costs

You pay your provider directly. Before anything runs, the app shows a cost estimate. Choose **Lower cost**, **Medium cost**, or **Higher cost** models on each form.

- Each form has a stop threshold ($20 by default for OmniReport).
- The threshold is an approximation and isn't a billing cap. Actual charges can be higher, so check your provider's billing page.
- **Stop** and **Quit** don't cancel requests already sent. Those finish and are billed.
- Prices are under **Settings → Model prices**, last checked December 10, 2026.

## What leaves your computer

- Running a tool sends your materials to the provider you chose.
- Only send what you and your coauthors are OK sharing. For someone else's manuscript or data that identify people, check the journal's or your institution's rules first.
- The code check tries to leave out keys, passwords, and data files, but it can't catch everything. In a Git repository, it reads only committed files.
- Transcription runs on your computer. Nothing is uploaded.
- The page loads fonts from Google Fonts and math rendering from jsDelivr. The app checks GitHub for updates when it starts (turn this off with `OMNICHECK_NO_UPDATE_CHECK=1`).

## Where your files are

Everything is in an `omnicheck` folder in your home folder: results in `output/`, your edited prompts, edited prices, and saved keys. Saved keys aren't encrypted, so don't save them on a shared computer. To use a different folder, set `OMNICHECK_HOME`.

## Update

To update to v0.2.0, quit the app and run the command below. If you installed uv another way, such as with Homebrew, start it with plain `uv` instead. If you installed transcription, replace `--from git+https://github.com/Arcadia-Science/omnicheck@v0.2.0 omnicheck` with `'omnicheck[transcribe] @ git+https://github.com/Arcadia-Science/omnicheck@v0.2.0'`, or the update removes it.

**Mac or Linux:**

```sh
~/.local/bin/uv tool install --force --exclude-newer 2026-12-10T00:00:00Z --from git+https://github.com/Arcadia-Science/omnicheck@v0.2.0 omnicheck
```

**Windows:**

```powershell
& "$env:USERPROFILE\.local\bin\uv.exe" tool install --force --exclude-newer 2026-12-10T00:00:00Z --from git+https://github.com/Arcadia-Science/omnicheck@v0.2.0 omnicheck
```

## Uninstall

1. Quit the app, then run `uv tool uninstall omnicheck`, then `uv cache clean`.
2. Delete the desktop shortcut if you added one.
3. If you transcribed anything, delete the speech models: the `models--mobiuslabsgmbh--faster-whisper-large-v3-turbo` and `models--Systran--faster-whisper-large-v3` folders in `~/.cache/huggingface/hub`.

This leaves your work in place. **To delete it too (optional):** the `omnicheck` folder in your home folder (or the folder `OMNICHECK_HOME` points to) holds your papers, drafts, results, edited prompts, and saved API keys. It may be your only copy of a draft or review, so copy out anything you want to keep first. Then delete the folder.

## Change the prompts

The prompts are written for biology pubs and Arcadia's house style. To change one, open **Prompts** in the app, edit it, and save. **Restore default** undoes your edits. To make chat versions with your edits, run `omnicheck build-skills --with-my-edits --out my-chat`.

## Feedback

Tell us what helped and what it got wrong in your field: [open an issue](https://github.com/Arcadia-Science/omnicheck/issues/new) or comment on [the pub](https://doi.org/10.57844/arcadia-7umu-tftu).

MIT license. See [LICENSE](LICENSE). PDF support uses [pypdfium2](https://github.com/pypdfium2-team/pypdfium2#licensing) (Apache-2.0 or BSD-3-Clause).

## Reproduce the example

The [example OmniReport](src/omnicheck/example/omnireport.md) came from one run with these inputs:

- **Paper:** `mock/fctr_fictitious_paper.docx` (uploaded as `FCTR fictitious paper.docx`, the name `run.json` records)
- **Protocol:** `mock/glycerol_assay_protocols_io.json`
- **Code:** `fctr-analysis.zip`, a ZIP of `mock/README.md`, `mock/fctr_analysis.py`, and `mock/requirements.txt`. Since the run, we've edited the comments and docstrings in these files but not the code. The exact text the models saw is in [src/omnicheck/example/inputs](src/omnicheck/example/inputs/).

Every check (Rigor, Materials and methods, Protocols, Code, and Style) and the final report used `gpt-6.2-sol`, the **Medium cost** model for an OpenAI key, with the default limits. The Data check didn't run because no dataset was added. The run cost about $1.07.

**Your report won't match ours.** Model output varies from run to run, and providers retire models over time. To compare, [run.json](src/omnicheck/example/run.json) records the model, a hash of each prompt, and the token use and cost of every step.