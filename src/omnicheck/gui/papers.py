"""Saved manuscripts, figures, and temporary uploads."""

import os
import shutil
import tempfile
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from ..config import unique_path
from ..paper import PAPER_SUFFIXES, Document, format_advice, load_paper, name_key
from ..sources import CHECK_INPUTS, classify_links, link_label

# The browser and server enforce the same upload limits.
UPLOAD_LIMITS = {
    "recording": 4 * 1024**3,
    "document": 16 * 1024**2,  # slides and outlines for drafting
    "file": 64 * 1024**2,
    "zip": 500 * 1024**2,
}
STALE_UPLOADS_S = 24 * 3600  # age threshold for abandoned upload folders
MAX_UPLOADS = 8  # pending non-review uploads
MAX_ASSET_UPLOADS = 40  # separate quota for linked review files


def safe_name(name: str) -> str:
    """Normalize an upload name and guard against reserved Windows filenames."""
    safe = name_key(Path(name).name)  # must match figure lookups in paper._Resolver
    suffix = Path(safe).suffix
    if len(suffix) > 10:
        suffix = ""
    safe = (safe.removesuffix(suffix)[:120 - len(suffix)] + suffix).strip().rstrip(". ")
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
    return "_" + safe if safe.split(".", 1)[0].upper() in reserved else safe


def child_path(folder: Path, name: str) -> Path | None:
    """Resolve a direct child of folder, rejecting paths that escape it."""
    path = (folder / name).resolve() if name else None
    return path if path and path.parent == folder.resolve() else None


def _upload_limit(name: str) -> int:
    return UPLOAD_LIMITS["zip" if name.lower().endswith(".zip") else "file"]


def remove_stale_uploads() -> None:
    """Remove abandoned upload directories."""
    cutoff = datetime.now().timestamp() - STALE_UPLOADS_S
    for folder in Path(tempfile.gettempdir()).glob("omnicheck-uploads-*"):
        try:
            if folder.is_dir() and not folder.is_symlink() and folder.stat().st_mtime < cutoff:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass


class Uploads:
    def __init__(self):
        self.folder = Path(tempfile.mkdtemp(prefix="omnicheck-uploads-"))
        self.files: dict[str, Path] = {}
        self.assets: dict[str, Path] = {}

    def close(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)

    def save(self, name: str, kind: str, upload: Callable[[Path, int], None]) -> dict:
        if kind == "asset":
            folder, registry, keep = self.folder / "assets", self.assets, MAX_ASSET_UPLOADS
            limit = _upload_limit(name)
        else:
            folder, registry, keep = self.folder, self.files, MAX_UPLOADS
            limit = UPLOAD_LIMITS[kind]
        name = safe_name(name) or "upload"
        file_id = uuid.uuid4().hex
        path = folder / file_id / name
        path.parent.mkdir(parents=True)
        try:
            upload(path, limit)
        except Exception:
            shutil.rmtree(path.parent, ignore_errors=True)
            raise
        registry[file_id] = path
        for old in list(registry)[:-keep]:
            gone = registry.pop(old, None)
            if gone:
                shutil.rmtree(gone.parent, ignore_errors=True)
        os.utime(self.folder)  # refresh the directory timestamp while in use
        return {"id": file_id, "name": name, "size": path.stat().st_size}

    def resolve_assets(self, assets: dict) -> tuple[list[tuple[str, str]], list[tuple[str, Path]]]:
        links, files = [], []
        for kind, entries in assets.items():
            if kind not in CHECK_INPUTS:
                raise ValueError(f"Unknown linked-asset type {kind!r}.")
            for entry in entries:
                if entry.get("upload"):
                    path = self.assets.get(str(entry["upload"]))
                    if not path or not path.is_file():
                        raise ValueError(f"The upload {entry.get('name') or ''} expired. Remove it and add the file again.")
                    files.append((kind, path))
                    continue
                text = str(entry.get("text") or "").strip()
                found, _ = classify_links([text], kind)
                if len(found) != 1 or found[0].kind != kind:
                    raise ValueError(f"Not {CHECK_INPUTS[kind]}: {link_label(text)}")
                links.append((kind, text))
        return links, files


class Papers:
    def __init__(self, folder: Path):
        self.folder = folder
        self._cache: tuple[tuple, Document] | None = None

    def load(self, path: Path, limits: dict) -> Document:
        figures = self.figure_paths(path.name)
        key = (path, path.stat().st_mtime, tuple((f.name, f.stat().st_mtime) for f in figures))
        cached = self._cache
        if cached and cached[0] == key:
            return cached[1]
        document = load_paper(path, figures, limits, alone=True)
        self._cache = (key, document)
        return document

    def save(self, name: str, upload: Callable[[Path, int], None]) -> dict:
        if Path(name).suffix.lower() not in PAPER_SUFFIXES | {".pdf", ".zip"}:
            raise ValueError(format_advice(name, "a Word (.docx), Markdown, LaTeX, PDF, or ZIP file"))
        path = self.paper_target(name)
        try:
            upload(path, _upload_limit(path.name))
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return {"id": path.name, "name": path.name, "size": path.stat().st_size, "figures": []}

    def save_figure(self, paper: str, name: str, upload: Callable[[Path, int], None]) -> dict:
        path = self.figure_target(paper, name)
        tmp = path.with_name(f".{path.name}.part")  # keep the existing file on upload failure
        try:
            upload(tmp, UPLOAD_LIMITS["file"])
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
        self._cache = None
        return {"figures": self.figure_list(path.parent.name)}

    def list_saved(self) -> list[dict]:
        files = [p for p in self.folder.iterdir() if p.is_file() and not p.name.startswith(".")] if self.folder.is_dir() else []
        return [{"id": p.name, "name": p.name, "size": p.stat().st_size,
                 "date": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                 "figures": self.figure_list(p.name)}
                for p in sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)]

    def figures_dir(self, paper: str) -> Path:
        return self.folder / ".figures" / self.path(paper).name

    def figure_paths(self, paper: str) -> list[Path]:
        folder = self.figures_dir(paper)
        return sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".")) if folder.is_dir() else []

    def figure_list(self, paper: str) -> list[dict]:
        return [{"name": p.name, "size": p.stat().st_size} for p in self.figure_paths(paper)]

    def figure_target(self, paper: str, name: str) -> Path:
        """Replace figures by name so references in the paper stay valid."""
        name = safe_name(name)
        if not name or name.startswith("."):
            raise ValueError("That figure needs a file name.")
        folder = self.figures_dir(paper)
        folder.mkdir(parents=True, exist_ok=True)
        return folder / name

    def delete_figure(self, paper: str, name: str) -> list[dict]:
        path = child_path(self.figures_dir(paper), name)
        if not path or not path.is_file():
            raise ValueError("That figure is no longer saved with this paper.")
        path.unlink()
        self._cache = None
        return self.figure_list(paper)

    def paper_target(self, name: str) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        return unique_path(self.folder / (safe_name(name) or "paper"), "{stem} ({n}){suffix}")

    def delete_paper(self, name: str) -> None:
        shutil.rmtree(self.figures_dir(name), ignore_errors=True)
        self.path(name).unlink()
        self._cache = None

    def path(self, name: str) -> Path:
        path = child_path(self.folder, name)
        if not path or not path.is_file():
            raise ValueError("Add your paper first." if not name else "That paper is no longer in the papers folder. Choose another.")
        return path
