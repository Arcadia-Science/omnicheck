"""Build the code review input from a file tree, selected files, and omission notes."""

import json
import os
import re
import stat
import subprocess
import warnings
from fnmatch import fnmatchcase
from html import escape
from pathlib import Path, PurePath

import yaml

FILTERS = Path(__file__).parent / "filters.yml"
LFS_POINTER_PREFIX = b"version https://git-lfs.github.com/spec/v1"
MAX_DIR_ENTRIES = 200  # collapse directories above this descendant count
MAX_LINKED_DOCS = 25
MARKDOWN_LINK = re.compile(r"\[[^\]]*\]\(\s*<?([^)\s>]+)")
MAX_NOTE_FILES = 50  # files listed per <note> entry

# Filename and content checks are independent and can miss secrets.

SENSITIVE_DIRS = {".aws", ".azure", ".ssh", ".gnupg", ".kube", ".gcloud", "secrets", ".secrets"}
SENSITIVE_DIR_PAIRS = [[".config", "gcloud"], [".docker", "config.json"]]
_CONFIG_SUFFIXES = ("json", "yml", "yaml", "toml", "ini", "cfg", "conf", "txt", "env")
SENSITIVE_NAMES = (
    # Credential and token files
    "credentials", "application_default_credentials.json", "service-account*.json", "service_account*.json",
    "*-service-account.json", "client_secret*.json", "token.json", "tokens.json", "token.pickle", "kaggle.json", "auth.json",
    *(f"*credential*.{s}" for s in _CONFIG_SUFFIXES), *(f"*secret*.{s}" for s in _CONFIG_SUFFIXES),
    # Tool configuration that holds passwords or tokens
    ".netrc", ".npmrc", ".pypirc", ".git-credentials", ".renviron", ".htpasswd", ".pgpass", ".my.cnf", ".s3cfg", ".boto",
    "rclone.conf", "*.tfvars", "*.tfstate", "*.tfstate.backup",
    # Private keys and keystores
    "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*", "*.pem", "*.key", "*.p8", "*.p12", "*.pfx", "*.ppk", "*.keystore", "*.jks",
    "*.kdbx",
)
# Withhold the entire file if a credential pattern matches.
SECRET_TEXT = re.compile("|".join([
    r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----",
    r"\"private_key\"\s*:\s*\"",  # Google service-account JSON
    r"\bAKIA[0-9A-Z]{16}\b",  # AWS access key ID
    r"\bAIza[0-9A-Za-z_-]{35}\b",  # Google API key
    r"\bgh[pousr]_[A-Za-z0-9]{36,}",  # GitHub tokens
    r"\bgithub_pat_[A-Za-z0-9_]{22,}",
    r"\bsk-(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{20,}",  # OpenAI and Anthropic keys
    r"\bxox[abprs]-[A-Za-z0-9-]{10,}",  # Slack tokens
    r"\bhf_[A-Za-z0-9]{30,}",  # Hugging Face tokens
    r"hooks\.slack\.com/services/[A-Za-z0-9/]{20,}",  # Slack webhooks
    r"\bglpat-[A-Za-z0-9_-]{20,}",  # GitLab tokens
    r"\bnpm_[A-Za-z0-9]{36}\b",  # npm tokens
    r"\b[rs]k_live_[A-Za-z0-9]{20,}",  # Stripe live keys
]))
# Redact passwords embedded in URLs.
URL_PASSWORD = re.compile(r"(\b[a-z][a-z0-9+.-]*://[^\s/:@]+):[^\s/@]+@", re.I)


def sensitive_path(path: PurePath) -> bool:
    parts = [part.lower() for part in path.parts]
    name = parts[-1]
    if any(part in SENSITIVE_DIRS for part in parts):
        return True
    if any(parts[i:i + 2] == pair for pair in SENSITIVE_DIR_PAIRS for i in range(len(parts) - 1)):
        return True
    if name.startswith(".env") and name not in {".env.example", ".env.template"}:
        return True
    return any(fnmatchcase(name, pattern) for pattern in SENSITIVE_NAMES)


def has_secret(text: str) -> bool:
    return bool(SECRET_TEXT.search(text))


def hide_url_passwords(text: str) -> str:
    return URL_PASSWORD.sub(r"\1:[removed]@", text)


def excluded_location(rel: PurePath, config: dict) -> bool:
    """Match whole directory names case-insensitively. Excluded directories always win.
    For excluded path prefixes, keep source files in nested modules and in
    top-level directories listed in keep_source_in."""
    folders = [part.lower() for part in rel.parts[:-1]]
    if set(folders) & {name.lower() for name in config.get("exclude_dirs", [])}:
        return True
    is_source = rel.suffix.lower() in SOURCE_SUFFIXES
    keep = {prefix.lower().strip("/") for prefix in config.get("keep_source_in", [])}
    for prefix in config.get("exclude_path_prefixes", []):
        want = [part.lower() for part in PurePath(prefix).parts]
        for i in range(len(folders) - len(want) + 1):
            if folders[i:i + len(want)] == want and (not is_source or (i == 0 and "/".join(want) not in keep)):
                return True
    return False

# Read setup files and READMEs first when space is limited. Globs are allowed.
PRIORITY_FILENAMES = {
    "environment.yml", "environment.yaml", "requirements*.txt", ".gitmodules", "pyproject.toml", "setup.py", "setup.cfg", "conda-lock.yml",
    "Pipfile", "Pipfile.lock", "DESCRIPTION", "renv.lock", ".Rprofile", "env.yml", "env.yaml",
    "Makefile", "Snakefile", "Nextflow", "nextflow.config", "Dockerfile", "_quarto.yml",
    "README.md", "README.rst", "README.txt", "README",
}
REPRODUCTION_DOCS = {"REPRODUCING.md", "REPRODUCE.md", "REPRODUCIBILITY.md", "SETUP.md", "INSTALL.md", "INSTALLATION.md",
                     "GETTING_STARTED.md", "USAGE.md", "RUNNING.md", "WORKFLOW.md"}
PRIORITY_DIRS = {"envs", "environments"}
# Read source files before other nonpriority files.
SOURCE_SUFFIXES = {".py", ".pyx", ".ipynb", ".r", ".rmd", ".qmd", ".jl", ".m", ".do", ".ijm", ".groovy", ".nf", ".smk", ".wdl", ".cwl",
                   ".sh", ".bash", ".zsh",
                   ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".rs", ".java", ".go"}
# Report unsupported languages in the coverage notes.
OTHER_SOURCE_SUFFIXES = {".swift", ".kt", ".scala", ".cs", ".php", ".rb", ".pl", ".f", ".f90", ".f95", ".for", ".lua", ".hs",
                         ".ex", ".exs", ".clj", ".dart", ".sas", ".cu", ".pas", ".vb", ".zig", ".nim"}


def load_config(path: str | Path | None = None) -> dict:
    return yaml.safe_load(Path(path or FILTERS).read_text(encoding="utf-8"))


def _matches_filters(path: Path, repo_root: Path, config: dict) -> bool:
    """Apply path and filename rules before checking size."""
    rel = path.relative_to(repo_root)
    if sensitive_path(rel) or excluded_location(rel, config):
        return False
    if path.name in set(config.get("exclude_filenames", [])):
        return False
    if any(path.name.endswith(suffix) for suffix in config.get("exclude_suffixes", [])):
        return False
    return (any(fnmatchcase(path.name, name) for name in config.get("include_filenames", []))
            or path.suffix.lower() in {ext.lower() for ext in config.get("include_extensions", [])})


def _number_lines(text: str) -> str:
    lines = text.splitlines()
    width = len(str(len(lines)))
    return "\n".join(f"{i:{width}d} | {line}" for i, line in enumerate(lines, 1))


def format_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"


def lfs_pointer_size(path: Path) -> int | None:
    """Return the file size from a Git LFS pointer, or None for a regular file."""
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 1024:  # never open a pipe or device
            return None
        head = path.read_bytes()[:256]
    except OSError:
        return None
    if not head.startswith(LFS_POINTER_PREFIX):
        return None
    for line in head.decode("ascii", errors="replace").splitlines():
        if line.startswith("size "):
            return int(line[5:].strip()) if line[5:].strip().isdigit() else None
    return None


def _notebook_cells(path: Path) -> list[dict]:
    """Read cells with nbformat, falling back to JSON in standalone skills."""
    try:
        import nbformat
        from nbformat.warnings import MissingIDFieldWarning
    except ImportError:
        data = json.loads(path.read_text(encoding="utf-8"))
        # Notebook v3 nests cells in worksheets and stores code under "input".
        return data.get("cells") or [c for w in data.get("worksheets") or [] for c in w.get("cells") or []]
    with warnings.catch_warnings():  # nbformat warns for each missing cell ID
        warnings.simplefilter("ignore", MissingIDFieldWarning)
        return nbformat.read(str(path), as_version=4).cells


def strip_notebook(path: Path) -> str:
    """Number code and Markdown cells for citations. Omit outputs and metadata."""
    try:
        cells = _notebook_cells(path)
    except Exception as e:
        return f"[Error reading notebook: {e}]"
    parts = []
    for i, cell in enumerate(cells, start=1):
        if not isinstance(cell, dict):
            continue
        source = cell.get("source", cell.get("input"))
        if isinstance(source, list):
            source = "".join(source)
        if cell.get("cell_type") in ("code", "markdown") and isinstance(source, str) and source.strip():
            parts.append(f"# Cell {i} [{cell.get('cell_type')}]:\n{_number_lines(source.strip())}")
    return "\n\n".join(parts) if parts else "[Empty notebook]"


def _read_file(path: Path, cache: dict[Path, str]) -> str:
    if path in cache:
        return cache[path]
    if path.suffix.lower() == ".ipynb":
        return strip_notebook(path)
    try:
        return _number_lines(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, UnicodeDecodeError) as e:
        return f"[Error reading file: {e}]"


def _file_or_link(path: Path) -> bool:
    """Skip pipes, sockets, and devices that could block a read."""
    try:
        mode = path.lstat().st_mode
    except OSError:
        return False
    return stat.S_ISREG(mode) or stat.S_ISLNK(mode)


MAX_WALK_ENTRIES = 100_000  # bound accidental scans of a home directory or drive


def visible_paths(root: Path, excluded_dirs) -> list[Path]:
    """List permitted paths once per walk, without entering excluded directories."""
    entries = []
    excluded = {name.lower() for name in excluded_dirs}
    scanned = 0
    for folder, dirs, files in os.walk(root):
        scanned += len(dirs) + len(files)
        if scanned > MAX_WALK_ENTRIES:
            raise ValueError(f"{root.name or root} has over {MAX_WALK_ENTRIES:,} files and folders. "
                             "Choose the project's own folder, or upload a ZIP of the files to check.")
        base = Path(folder)
        dirs[:] = [d for d in dirs if not sensitive_path((base / d).relative_to(root))]
        entries.extend(base / d for d in dirs)
        dirs[:] = [d for d in dirs if d.lower() not in excluded]
        entries.extend(base / f for f in files if not sensitive_path((base / f).relative_to(root)) and _file_or_link(base / f))
    return sorted(entries)


def _walk(repo_root: Path, config: dict, paths: list[Path] | None) -> list[Path]:
    return visible_paths(repo_root, config.get("exclude_dirs", [])) if paths is None else paths


def build_file_tree(repo_root: Path, collapse: set[str], paths: list[Path] | None = None) -> str:
    """List paths and sizes, collapsing excluded or oversized directories.
    Pass visible_paths() as paths to reuse a directory walk."""
    entries = visible_paths(repo_root, collapse) if paths is None else paths
    collapse = {name.lower() for name in collapse}
    descendants: dict[Path, int] = {}  # symlinks aren't followed, so they aren't counted
    for path in entries:
        if not path.is_symlink():
            for parent in path.relative_to(repo_root).parents:
                if parent != Path("."):
                    descendants[repo_root / parent] = descendants.get(repo_root / parent, 0) + 1

    collapsed: set[Path] = set()
    lines = []
    for path in entries:
        if any(parent in collapsed for parent in path.parents):
            continue
        indent = "  " * (len(path.relative_to(repo_root).parts) - 1)
        if path.is_symlink():
            lines.append(f"{indent}{path.name} -> [symlink, not followed]")
        elif path.is_dir():
            count = descendants.get(path, 0)
            if path.name.lower() in collapse:
                lines.append(f"{indent}{path.name}/  [excluded]")
            elif count > MAX_DIR_ENTRIES:
                collapsed.add(path)
                lines.append(f"{indent}{path.name}/  [{count} items, not expanded]")
            else:
                lines.append(f"{indent}{path.name}/")
        else:
            lfs_size = lfs_pointer_size(path)
            if lfs_size is not None:
                size = f"{format_size(lfs_size)}, LFS, not fetched"
            else:
                try:
                    size = format_size(path.stat().st_size)
                except OSError:
                    size = "? B"
            lines.append(f"{indent}{path.name} ({size})")
    return "\n".join(lines) if lines else "[Empty repository]"


def resolve_repo_name(repo_path: str | Path) -> str | None:
    """Extract owner/repo from the origin URL, if available."""
    try:
        proc = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}",
                               "-C", str(repo_path), "config", "--get", "remote.origin.url"],
                              capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    url = proc.stdout.strip().split("?", 1)[0].split("#", 1)[0] if proc.returncode == 0 else ""
    if "://" in url:  # drop any user:token@
        scheme, _, rest = url.partition("://")
        url = f"{scheme}://{rest.rpartition('@')[2]}"
    if not url:
        return None
    if ":" in url and "://" not in url:  # git@github.com:owner/repo.git
        url = url.rpartition(":")[2]
    else:
        url = url.partition("://")[2].partition("/")[2]
    parts = url.removesuffix(".git").strip("/").split("/")
    return "/".join(parts[-2:]) if len(parts) >= 2 else None


def readme_linked_docs(repo_root: Path, config: dict) -> set[str]:
    """Find local documents linked from the README."""
    linked: set[str] = set()
    for readme_name in ("README.md", "README.rst", "README.txt", "README"):
        readme = repo_root / readme_name
        if readme.is_symlink() or not readme.is_file() or readme.stat().st_size > 512_000:
            continue
        try:
            text = readme.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for target in MARKDOWN_LINK.findall(text):
            target = target.split("#", 1)[0].strip()
            if not target or "://" in target or target.startswith("mailto:"):
                continue
            candidate = (repo_root / target).resolve()
            if not candidate.is_relative_to(repo_root) or not candidate.is_file() or not _matches_filters(candidate, repo_root, config):
                continue
            linked.add(candidate.relative_to(repo_root).as_posix())
            if len(linked) >= MAX_LINKED_DOCS:
                return linked
    return linked


def _read_data_header(path: Path, max_chars: int) -> str | None:
    """The first non-empty line of a CSV or TSV file (its column headers)."""
    try:
        with path.open(encoding="utf-8-sig", errors="replace") as f:
            for raw in f:
                line = raw.strip()
                if line:
                    return line[:max_chars] + ("..." if len(line) > max_chars else "")
        return None
    except OSError:
        return None


def collect_data_headers(repo_root: Path, config: dict, paths: list[Path] | None = None) -> str:
    """Collect headers from excluded tables in visible directories when enabled."""
    if not config.get("include_data_headers", False):
        return ""
    extensions = {ext.lower() for ext in config.get("data_header_extensions", [".csv", ".tsv"])}
    max_files = config.get("max_data_headers", 30)
    max_chars = config.get("max_data_header_chars", 400)
    headers: list[tuple[str, str]] = []
    for path in _walk(repo_root, config, paths):
        if len(headers) >= max_files:
            break
        rel = path.relative_to(repo_root)
        if (not path.is_file() or path.is_symlink() or path.suffix.lower() not in extensions
                or _matches_filters(path, repo_root, config) or lfs_pointer_size(path) is not None):
            continue  # skip included files and LFS pointers
        header = _read_data_header(path, max_chars)
        if header and not has_secret(header):
            header = hide_url_passwords(header)
            headers.append((rel.as_posix(), header))
    if not headers:
        return ""
    return "\n".join([
        "<data_headers>",
        "First-row column headers from data files not included in the main context.",
        "If script code references column names that appear here, assume the data file matches the code.",
        "",
        *[f"{rel}: {header}" for rel, header in headers],
        "</data_headers>",
    ])


def source_coverage(repo_root: str | Path, config: dict, paths: list[Path] | None = None) -> list[str]:
    """Report source files the filters exclude and repositories with no matching source."""
    repo_root = Path(repo_root).resolve()
    unsent, readable = [], False
    for path in _walk(repo_root, config, paths):
        if path.is_symlink() or not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix not in SOURCE_SUFFIXES | OTHER_SOURCE_SUFFIXES:
            continue
        if _matches_filters(path, repo_root, config) and suffix in SOURCE_SUFFIXES:
            readable = True
        else:
            unsent.append(path.relative_to(repo_root).as_posix())
    notes = []
    if unsent:
        shown = ", ".join(unsent[:10]) + (f", and {len(unsent) - 10} more" if len(unsent) > 10 else "")
        notes.append(f"{len(unsent)} source file{'s' if len(unsent) != 1 else ''} in a language or location this check "
                     f"doesn't read, so their code wasn't reviewed: {shown}.")
    if not readable:
        notes.append("No implementation code was included, so the check could review only documentation and configuration.")
    return notes


def _listed(items: list[str]) -> list[str]:
    more = [f"  - and {len(items) - MAX_NOTE_FILES} more"] if len(items) > MAX_NOTE_FILES else []
    return [f"  - {item}" for item in items[:MAX_NOTE_FILES]] + more


WITHHELD_NOTE = ("These files were withheld because they look like they contain a credential, such as a private key or an "
                 "access token. Their contents weren't sent:")


def assemble(repo_path: str | Path, config: dict, coverage: list[str] | None = None) -> str:
    return assemble_with_notes(repo_path, config, coverage)[0]


def assemble_with_notes(repo_path: str | Path, config: dict, coverage: list[str] | None = None) -> tuple[str, list[str]]:
    """Return the review payload and paths withheld for suspected credentials.
    The character budget applies to file blocks. Setup files come first, then source code."""
    repo_root = Path(repo_path).resolve()
    max_chars = config.get("max_total_chars", 400_000)
    max_size = config.get("max_file_size_kb", 500) * 1024
    paths = visible_paths(repo_root, config.get("exclude_dirs", []))
    tree = build_file_tree(repo_root, set(config.get("exclude_dirs", [])), paths)
    parts = [f"<file_tree>\n{tree}\n</file_tree>"]  # never counted against the budget
    data_headers = collect_data_headers(repo_root, config, paths)
    if data_headers:
        parts.append(data_headers)

    linked_docs = readme_linked_docs(repo_root, config)
    priority, regular, oversized, lfs_files = [], [], [], []
    notebooks: dict[Path, str] = {}  # stripped notebooks, measured without their outputs
    for path in paths:
        if path.is_symlink() or not path.is_file() or not _matches_filters(path, repo_root, config):
            continue
        rel = path.relative_to(repo_root)
        lfs_size = lfs_pointer_size(path)
        if lfs_size is not None:
            lfs_files.append((rel.as_posix(), lfs_size))
            continue
        if path.suffix.lower() == ".ipynb" and path.stat().st_size <= 16 * 1024**2:
            notebooks[path] = strip_notebook(path)
            size = len(notebooks[path].encode("utf-8"))
        else:
            try:
                size = path.stat().st_size
            except OSError:
                continue
        if size > max_size:
            oversized.append((rel.as_posix(), size))
        elif (any(fnmatchcase(path.name, name) for name in PRIORITY_FILENAMES) or path.name in REPRODUCTION_DOCS or rel.as_posix() in linked_docs
              or set(rel.parts[:-1]) & PRIORITY_DIRS):
            priority.append(path)
        else:
            regular.append(path)
    regular.sort(key=lambda p: (0 if p.suffix.lower() in SOURCE_SUFFIXES else 1, str(p)))

    total_chars, truncated, withheld = 0, [], []
    for path in priority + regular:
        rel = path.relative_to(repo_root).as_posix()
        text = _read_file(path, notebooks)
        if has_secret(text):
            withheld.append(rel)
            continue
        block = f'<file path="{escape(rel, quote=True)}">\n{hide_url_passwords(text)}\n</file>'
        if total_chars + len(block) > max_chars:
            truncated.append(rel)
            continue
        parts.append(block)
        total_chars += len(block)

    notes = list(source_coverage(repo_root, config, paths) if coverage is None else coverage)
    if withheld:
        notes.append("\n".join([WITHHELD_NOTE, *_listed(withheld)]))
    if oversized:
        notes.append("\n".join([f"The following files matched inclusion rules but were excluded because they exceed the "
                                f"{config.get('max_file_size_kb', 500)} KB size limit:",
                                *_listed([f"{rel} ({format_size(size)})" for rel, size in oversized])]))
    if lfs_files:
        notes.append("\n".join(["The following files matched inclusion rules but are Git LFS pointers — the actual content was not "
                                "fetched and is not available for review. Sizes shown are the real file sizes from the LFS pointer:",
                                *_listed([f"{rel} ({format_size(size)})" for rel, size in lfs_files])]))
    if truncated:
        notes.append("\n".join(["The following files were identified but excluded due to context size limits. The review may be "
                                "incomplete — these files could contain relevant code or configuration:",
                                *_listed(truncated)]))
    if notes:
        parts.append("<note>\n" + "\n\n".join(notes) + "\n</note>")
    return "\n\n".join(parts), withheld
