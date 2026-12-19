"""Prepare repositories for review and summarize them for the inconsistency check."""

import base64
import os
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from .assemble import (excluded_location, format_size, has_secret, hide_url_passwords, lfs_pointer_size, load_config,
                       resolve_repo_name, visible_paths)

# Groups 3 and 4 capture the GitHub route and the full ref, which may contain slashes.
GITHUB_URL = re.compile(r"github\.com/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+?)(?:\.git)?"
                        r"(?:/(tree|commit|releases/tag)/([^?#\s]+?))?/?(?:[?#].*)?$", re.I)
CLONE_TIMEOUT_S = 600
COMMIT = re.compile(r"[0-9a-f]{40}", re.I)  # GitHub's links name a commit by its full hash
ARCHIVES = {".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar"}  # archive formats the app can't unpack
ZIP_ADVICE = ("Re-create it as a ZIP: on a Mac, right-click the folder and choose Compress; on Windows, right-click it "
              "and choose Send to → Compressed (zipped) folder.")


@dataclass
class Repo:
    path: Path
    name: str  # owner/repo when known, else the directory name
    branch: str
    sha: str | None
    temp_dir: Path | None = None
    subfolder: str = ""  # set when only part of a git repository is reviewed
    source: str = ""  # github, local Git repository, plain folder, or upload

    @property
    def identity(self) -> tuple[str, ...]:
        if self.sha:
            return ("git", self.name.lower(), self.sha, self.subfolder)
        return ("directory", str(self.path.resolve()))

    def cleanup(self) -> None:
        if self.temp_dir:
            _remove(self.temp_dir)


def _remove(path: Path) -> None:
    """Remove a clone, retrying read-only pack files on Windows."""
    def retry(func, p, _exc):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except Exception:  # rmtree can pass functions like os.open that take more arguments
            pass
    shutil.rmtree(path, onerror=retry)


def _git(args: list[str], cwd: Path | None = None, env: dict | None = None, timeout: int = 60) -> str:
    try:
        proc = subprocess.run(
            # Disable hooks and file monitors configured by the repository.
            ["git", "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}",
             "-c", "transfer.bundleURI=false", "-c", "protocol.ext.allow=never", *args],
            cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError:
        raise RuntimeError("the code check needs Git, which isn't installed (https://git-scm.com/downloads)") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"git {args[0]} took longer than {max(1, timeout // 60)} minutes") from None
    if proc.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {proc.stderr.strip()[:500]}")
    return proc.stdout.strip()


def github_problem(detail: str, repo: str, token: str | None) -> str:
    """Explain a GitHub failure without exposing raw Git output."""
    d = detail.lower()
    if "isn't installed" in d:
        return detail[:1].upper() + detail[1:] + "."
    if "took longer" in d:
        return (f"Downloading {repo} from GitHub took more than {CLONE_TIMEOUT_S // 60} minutes, so it was stopped. "
                "Upload a ZIP of only the code you want reviewed.")
    if re.search(r"could not read username|authentication failed|repository not found|terminal prompts disabled"
                 r"|requested url returned error: 40[134]", d):
        return (f"Couldn't open the GitHub repository {repo}. Check the link. If the repository is private, "
                + ("check that the GitHub token under Settings → API keys can read it." if token
                   else "add a GitHub token under Settings → API keys."))
    if re.search(r"could not resolve host|failed to connect|unable to access|connection (?:timed out|refused|reset)"
                 r"|network is unreachable|ssl", d):
        return "Couldn't reach GitHub. Check your internet connection, then try again."
    if re.search(r"remote branch .* not found|couldn't find remote ref|not our ref|unadvertised object|did not match any", d):
        return (f"{repo} has no branch, tag, or commit matching the link. Check the link, or link to the repository itself. "
                "To review one folder of it, upload a ZIP of that folder.")
    lines = [line.strip() for line in re.sub(r"^git \w+ failed: ", "", detail).splitlines() if line.strip()]
    last = re.sub(r"^(?:fatal|error|warning):\s*", "", lines[-1], flags=re.I) if lines else ""
    return f"Couldn't download {repo} from GitHub" + (f" ({last[:200]})." if last else ".")


def _github_target(what: str, rest: str, repo: str) -> tuple[str | None, str | None]:
    """Return (ref, commit), preserving slashes in branch and tag names."""
    rest = unquote(rest).strip("/")
    if what == "commit" or (what == "tree" and COMMIT.fullmatch(rest)):
        if not COMMIT.fullmatch(rest):
            raise ValueError(f"{rest} isn't a commit in {repo}. Open the commit on GitHub and copy its link.")
        return None, rest
    return rest, None


def _clone_github(url: str, dest: Path, ref: str | None, commit: str | None, env: dict) -> None:
    """Fetch the requested revision or default branch without history."""
    base = ["--quiet", "--no-recurse-submodules"]
    if commit:
        _git(["init", "--quiet", str(dest)], env=env)
        _git(["fetch", *base, "--depth", "1", "--no-tags", url, commit], cwd=dest, env=env, timeout=CLONE_TIMEOUT_S)
        _git(["checkout", "--quiet", "FETCH_HEAD"], cwd=dest, env=env, timeout=CLONE_TIMEOUT_S)
    else:
        _git(["clone", *base, "--depth", "1", *(["--branch", ref] if ref else []), url, str(dest)],
             env=env, timeout=CLONE_TIMEOUT_S)


def prepare_repo(target: str, token: str | None = None, log=print) -> Repo:
    """Clone the selected GitHub revision or local HEAD. Read plain folders in place.
    Pass the GitHub token through an environment-based HTTP header to keep it
    out of command arguments and the clone configuration."""
    env = {**os.environ, "GIT_LFS_SKIP_SMUDGE": "1", "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"}
    m = GITHUB_URL.search(target) if target.startswith("http") else None
    if m:
        owner, name, what, rest = m.group(1), m.group(2), (m.group(3) or "").lower(), m.group(4) or ""
        repo, url = f"{owner}/{name}", f"https://github.com/{owner}/{name}.git"
        if token:
            auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
            env.update({
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
                "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {auth}",
            })
        temp = Path(tempfile.mkdtemp(prefix="omnicheck-repo-"))
        dest = temp / name
        try:
            ref, commit = _github_target(what, rest, repo) if what else (None, None)
            log(f"  Downloading {repo}" + (f" ({ref or 'commit ' + commit[:7]})" if ref or commit else ""))
            _clone_github(url, dest, ref, commit, env)
            sha = _git(["rev-parse", "HEAD"], cwd=dest)
            branch = ref or (f"commit {sha[:7]}" if commit else _git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=dest))
        except BaseException as exc:
            _remove(temp)
            if isinstance(exc, RuntimeError):
                raise RuntimeError(github_problem(str(exc), repo, token)) from None
            raise
        return Repo(dest, repo, branch, sha, temp, source="github")

    path = Path(target).expanduser().resolve()
    if not path.is_dir():
        raise ValueError(f"There's no folder at {target} on this computer, and it isn't a GitHub repository link.")
    try:
        top = Path(_git(["rev-parse", "--show-toplevel"], cwd=path)).resolve()
    except RuntimeError as exc:
        if "not a git repository" not in str(exc).lower() or any(
                (parent / ".git").exists() for parent in (path, *path.parents)):
            raise ValueError(f"Git couldn't read the repository at {path}, so the app can't tell which files are committed. "
                             "Upload a ZIP of the code instead.") from exc
        log(f"  {path} is a plain folder. Reviewing files in the working directory.")
        return Repo(path, path.name, "(working directory)", None, source="folder")

    try:
        _git(["rev-parse", "--verify", "-q", "HEAD"], cwd=path)
    except RuntimeError:
        raise ValueError(f"The Git repository at {path} has no commits yet. Commit the files you want reviewed, "
                         "or upload a ZIP of them instead.") from None
    # Avoid git status because it can run repository-defined clean filters.
    log(f"  {path.name}: reviewing committed files only; uncommitted changes aren't included")
    # Partial clones can fetch missing objects through repository-configured commands.
    try:
        promisors = _git(["config", "--get-regexp", r"^(extensions\.partialclone|remote\..*\.promisor)$"], cwd=path)
    except RuntimeError:
        promisors = ""
    if any(line.split(" ", 1)[-1].strip().lower() not in ("false", "no", "off", "0") for line in promisors.splitlines()):
        raise ValueError(f"{path.name} is a partial clone, which the app can't copy safely. Upload a ZIP of its files instead.")
    branch = _git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=path)
    temp = Path(tempfile.mkdtemp(prefix="omnicheck-repo-"))
    sub = _git(["rev-parse", "--show-prefix"], cwd=path).strip("/")  # use the casing Git records
    try:
        _git(["clone", "--quiet", "--no-local", "--depth", "1", "--single-branch", "--no-recurse-submodules", str(top),
              str(temp / top.name)], env=env, timeout=CLONE_TIMEOUT_S)
        sha = _git(["rev-parse", "HEAD"], cwd=temp / top.name)
        dest = temp / top.name / sub
        if not dest.is_dir():
            raise ValueError(f"Nothing in {path} is committed to Git. Commit the files you want reviewed, "
                             "or upload a ZIP of them instead.")
    except BaseException:
        _remove(temp)
        raise
    if sub:
        log(f"  Reviewing {sub}/ in the repository at {top}")
    return Repo(dest, resolve_repo_name(top) or top.name, branch, sha, temp, sub, "local")


def unpack_upload(path: Path, log=print) -> Repo:
    """Stage a ZIP or single uploaded file in a temporary directory."""
    from ..paper import _safe_extract

    if path.suffix.lower() in ARCHIVES:
        raise ValueError(f"{path.name}: the app can unpack ZIP files only. {ZIP_ADVICE}")
    temp = Path(tempfile.mkdtemp(prefix="omnicheck-repo-")).resolve()
    try:
        if path.suffix.lower() == ".zip":
            try:
                files = _safe_extract(path, temp)
            except zipfile.BadZipFile:
                raise ValueError(f"Couldn't read {path.name}. Is it a valid ZIP file?") from None
            if not files:
                raise ValueError(f"{path.name} has no files.")
            tops = {f.relative_to(temp).parts[0] for f in files}
            only = temp / next(iter(tops))
            root = only if len(tops) == 1 and only.is_dir() else temp
        else:
            shutil.copy(path, temp / path.name)
            root = temp
    except BaseException:
        _remove(temp)
        raise
    log(f"  {path.name}: reviewing the uploaded files that match the code filters.")
    return Repo(root, root.name if root != temp else path.stem, "uploaded", None, temp, source="upload")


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
