"""Local web interface and desktop launcher."""

from .app import App
from .desktop import launch, make_shortcut, stop_running
from .rendering import render_markdown
from .server import make_handler

__all__ = ["App", "launch", "make_handler", "make_shortcut", "render_markdown", "stop_running"]
