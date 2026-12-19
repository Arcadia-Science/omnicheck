"""Build code review input from a local folder. Requires PyYAML. nbformat is optional.

    python repo_payload.py REPO_FOLDER [--pub-text PAPER.md] [--notes NOTES]
    python repo_payload.py REPO_FOLDER --manifest

--manifest prints a repository summary for the inconsistency check.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

# Copied from the OmniCheck app by `omnicheck build-skills`.

from assemble import excluded_location, has_secret, hide_url_passwords, visible_paths


from assemble import assemble, format_size, lfs_pointer_size, load_config, resolve_repo_name


def associated_pub(text: str) -> str:
    return ("\n\n<associated_pub>\n"
            "Paper text, including captions and tables; figure images are not included.\n\n"
            f"{text}\n</associated_pub>")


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


MAX_TREE = 1500


def _manifest_file(rel: str, size: int, filters: dict) -> bool:
    path = Path(rel)
    if size > 60_000 or len(path.parts) > 3 or excluded_location(path, filters):
        return False
    if path.suffix.lower() in filters["data_header_extensions"]:
        return False
    if path.name.lower().startswith("readme") and len(path.parts) > 1:
        return False
    return re.match(
        r"^(readme(\.(md|markdown|txt|rst))?|\.gitattributes|requirements[^/]*\.txt|environment[^/]*\.ya?ml|conda[^/]*\.ya?ml"
        r"|pyproject\.toml|setup\.py|setup\.cfg|pipfile|description|package\.json|dockerfile[^/]*"
        r"|docker-compose[^/]*\.ya?ml|compose\.ya?ml|snakefile|nextflow\.config|makefile|citation\.cff|renv\.lock)$",
        path.name, re.IGNORECASE,
    ) is not None


def manifest(repo: Repo) -> str:
    """Summarize the tree, README, Git attributes, and dependencies for cross-checking."""
    filters = load_config()
    blobs = []
    for p in visible_paths(repo.path, {*filters["exclude_dirs"], "site-packages"}):
        rel = p.relative_to(repo.path).as_posix()
        if not p.is_symlink() and p.is_file():
            lfs = lfs_pointer_size(p)
            blobs.append((rel, p.stat().st_size if lfs is None else lfs, lfs is not None))

    picked = sorted(
        (rel for rel, size, lfs in blobs if not lfs and _manifest_file(rel, size, filters)),
        key=lambda rel: (rel.count("/"), rel),
    )[:20]
    blocks = []
    for rel in picked:
        text = (repo.path / rel).read_text(encoding="utf-8", errors="replace")
        if has_secret(text):
            blocks.append(f"### {rel}\n\n[Withheld: it looks like it contains a credential.]")
            continue
        text = hide_url_passwords(text)
        if len(text) > 20000:
            text = text[:20000] + "\n[Truncated]"
        blocks.append(f"### {rel}\n\n{text.strip()}")

    shown = blobs[:MAX_TREE]
    return "\n".join([
        f"# Repository: {repo.name}",
        "",
        f"Branch: {repo.branch}" + (f" (latest commit {repo.sha[:7]})" if repo.sha else ""),
        *([f"Only the {repo.subfolder}/ folder was reviewed; paths are relative to it."] if repo.subfolder else []),
        "",
        f"## File tree ({len(blobs)} files{f'; first {MAX_TREE} shown' if len(blobs) > MAX_TREE else ''})",
        "",
        *[f"- {rel} ({format_size(n)}{', Git LFS' if lfs else ''})" for rel, n, lfs in shown],
        "",
        "## Key files",
        "",
        "\n\n".join(blocks) if blocks else "None found (no README, .gitattributes, or dependency files at the top levels).",
    ])


@dataclass
class Repo:
    path: Path
    name: str
    branch: str
    sha: str | None = None
    subfolder: str = ""


def git(folder: Path, *args: str) -> str:
    try:
        out = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}", "-C", str(folder), *args],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the OmniCheck code check's input from a repository folder.")
    parser.add_argument("repo", type=Path, help="the repository folder")
    parser.add_argument("--pub-text", type=Path, help="the paper's text, if there is one")
    parser.add_argument("--notes", default="", help="the author's notes for the reviewer")
    parser.add_argument("--manifest", action="store_true", help="print the repository summary for the inconsistency check instead")
    args = parser.parse_args()

    folder = args.repo.resolve()
    if not folder.is_dir():
        raise SystemExit(f"Not a folder: {folder}")
    # The payload includes uncommitted files. HEAD is only a reference point.
    branch = git(folder, "rev-parse", "--abbrev-ref", "HEAD")
    where = "working directory"
    if branch:
        where = f"{branch}, working directory"
        if sha := git(folder, "rev-parse", "--short", "HEAD"):
            where += f" (last commit {sha})"
    repo = Repo(folder, resolve_repo_name(folder) or folder.name, where)
    if args.manifest:
        print(manifest(repo))
        return
    config = load_config()
    context = assemble(folder, config)
    if args.pub_text:
        context += associated_pub(args.pub_text.read_text(encoding="utf-8"))
    print(build_user_message(context, repo.name, repo.branch, args.notes))


if __name__ == "__main__":
    main()
