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

# omnicheck: copied from the app
from omnicheck.codecheck.assemble import excluded_location, has_secret, hide_url_passwords, visible_paths
from omnicheck.codecheck.assemble import assemble, format_size, lfs_pointer_size, load_config, resolve_repo_name
from omnicheck.codecheck.check import associated_pub, build_user_message
from omnicheck.codecheck.repo import MAX_TREE, _manifest_file, manifest
# omnicheck: end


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
