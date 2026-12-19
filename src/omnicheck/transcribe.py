"""Transcribe recordings locally with the optional faster-whisper dependency."""

import importlib.util
import os
import threading
from pathlib import Path

from .config import home

os.environ.setdefault("HF_HUB_VERBOSITY", "error")

MODELS = {"turbo": "Turbo · Fast and accurate (recommended)", "large-v3": "Large v3 · Slightly more accurate, about 3× slower"}


def available() -> bool:
    """Check for faster-whisper without importing it."""
    return importlib.util.find_spec("faster_whisper") is not None


def default_glossary() -> str:
    """Read optional terms.txt. An unreadable glossary should not block page load."""
    try:
        data = (home() / "terms.txt").read_bytes()
    except OSError:
        return ""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def glossary_prompt(text: str) -> str:
    """Deduplicate comma- or newline-separated terms in input order."""
    unique = dict.fromkeys(t.strip() for t in text.replace("\n", ",").split(",") if t.strip())
    return ", ".join(unique) + "." if unique else ""


def model_ready(model: str) -> bool:
    try:
        from faster_whisper.utils import download_model
        download_model(model, local_files_only=True)
        return True
    except Exception:  # missing or unreadable cache
        return False


def transcribe(audio: Path, model: str = "turbo", terms: str = "", on_progress=None, cancel: threading.Event | None = None) -> str:
    """Transcribe a recording and report fractional progress after each segment."""
    try:
        return _transcribe(audio, model, terms, on_progress, cancel, device="auto")
    except RuntimeError as e:
        # Automatic GPU detection can succeed even when CUDA libraries are missing.
        if not any(s in str(e).lower() for s in ("cuda", "cublas", "cudnn")):
            raise
        return _transcribe(audio, model, terms, on_progress, cancel, device="cpu")


def _transcribe(audio: Path, model: str, terms: str, on_progress, cancel: threading.Event | None, device: str) -> str:
    from faster_whisper import WhisperModel

    whisper = WhisperModel(model, device=device, compute_type="auto")  # downloads the model on first use
    if on_progress:
        on_progress(0.0)
    segments, info = whisper.transcribe(str(audio), initial_prompt=glossary_prompt(terms) or None, vad_filter=True)
    texts = []
    for segment in segments:
        if cancel and cancel.is_set():
            raise InterruptedError("Transcription stopped.")
        texts.append(segment.text.strip())
        if on_progress and info.duration:
            on_progress(min(segment.end / info.duration, 1.0))
    return " ".join(texts).strip()
