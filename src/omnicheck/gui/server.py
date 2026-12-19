"""HTTP routes for the local browser interface."""

import io
import json
import re
import secrets
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from .. import draft as drafting
from .. import tools
from ..config import read_record
from ..sources import CHECK_INPUTS, classify_links, hide_token, link_label, unknown_message
from ..word import html_to_docx
from .app import App
from .desktop import WEB, make_shortcut
from .papers import safe_name
from .rendering import omnireport_view, render_markdown, review_view

STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/desktop_icon.png": ("desktop_icon.png", "image/png"),
    **{f"/{path.name}": (path.name, "text/javascript; charset=utf-8") for path in WEB.glob("*.js")},
}


def _size_text(n: int) -> str:
    return f"{n / 1024**3:g} GB" if n >= 1024**3 else f"{n / 1024**2:g} MB"


def make_handler(app: App, port: int):
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    allowed_origins = {f"http://{host}" for host in allowed_hosts}
    static = {path: ((WEB / name).read_bytes(), ctype) for path, (name, ctype) in STATIC_FILES.items()}

    def events(q: dict) -> dict:
        return app.tasks.events(q["task"][0], int(q.get("after", ["0"])[0]))

    # Fixed GET routes. do_GET handles paths with variable segments.
    get_routes = {
        "/api/state": lambda q: app.state(),
        "/api/input-preview": lambda q: app.reviews.preview_input(q["plan"][0], q["index"][0]),
        "/api/runs": lambda q: {"runs": app.reviews.runs(), "folder": str(app.reviews.folder)},
        "/api/drafts": lambda q: {"drafts": drafting.saved_drafts(app.drafts_dir), "folder": str(app.drafts_dir)},
        "/api/papers": lambda q: {"papers": app.papers.list_saved(), "folder": str(app.papers.folder)},
        "/api/transcripts": lambda q: {"transcripts": app.transcripts(), "folder": str(app.transcripts_dir)},
        "/api/transcript": lambda q: app.transcript(q["name"][0]),
        "/api/transcribe": lambda q: dict(app.job),  # a copy: the transcription thread updates it
        "/api/update": lambda q: app.update,
        "/api/prompts": lambda q: app.settings.prompts(),
        "/api/prompt": lambda q: app.settings.prompt(q["name"][0]),
        "/api/events": events,
    }

    def links(d: dict) -> dict:
        kind = d.get("kind") if d.get("kind") in CHECK_INPUTS else None
        found, unknown = classify_links([str(d.get("text") or "")], kind)
        return {"links": [{"kind": x.kind, "target": x.target, "label": link_label(x.target)} for x in found], "unknown": unknown,
                "messages": [unknown_message(item, kind) for item in unknown]}

    def done(action) -> dict:
        action()
        return {"ok": True}

    def delete_paper(d: dict) -> dict:
        app.papers.delete_paper(d.get("name") or "")
        return {"papers": app.papers.list_saved()}

    # JSON routes. do_POST handles uploads, Word exports, and shutdown.
    post_routes = {
        "/api/links": links,
        "/api/render": lambda d: {"html": render_markdown(d.get("text") or "", d.get("tasks", True))},
        "/api/task": lambda d: {"line": app.reviews.toggle_task(d["run"], d["path"], int(d["line"]), bool(d["done"]), d["expect"])},
        "/api/save": lambda d: done(lambda: app.reviews.save_file(d["run"], d["path"], d.get("text") or "", d["expect"])),
        "/api/omnireport/estimate": lambda d: app.reviews.retry_estimate(d["run"]),
        "/api/omnireport/retry": lambda d: {"task": app.reviews.retry(d["run"], d["plan"], d.get("keys")).id},
        "/api/prompt": lambda d: app.settings.save_prompt(d["name"], d.get("text") or ""),
        "/api/prompt/restore": lambda d: done(lambda: app.settings.restore_prompt(d["name"])),
        "/api/keys": lambda d: app.settings.save_keys(d.get("keys") or {}),
        "/api/keys/forget": lambda d: app.settings.forget_keys(),
        "/api/prices": lambda d: app.settings.save_prices(d.get("rows") or []),
        "/api/prices/restore": lambda d: app.settings.restore_prices(),
        "/api/papers/figure/delete": lambda d: {"figures": app.papers.delete_figure(d.get("paper") or "", d.get("name") or "")},
        "/api/papers/delete": delete_paper,
        "/api/estimate": lambda d: {"task": app.reviews.estimate(d).id},
        "/api/run": lambda d: {"task": app.reviews.run(d.get("plan_id", ""), d.get("keys") or {}).id},
        "/api/draft/estimate": app.draft_estimate,
        "/api/draft/generate": lambda d: {"task": app.draft_generate(d).id},
        "/api/draft/edit": lambda d: {"task": app.draft_edit(d).id},
        "/api/tool/estimate": lambda d: app.tool_job(d)[1],
        "/api/tool/run": lambda d: {"task": app.tool_run(d).id},
        "/api/transcribe": lambda d: app.transcribe_start(d.get("upload", ""), d.get("model", ""), d.get("terms") or ""),
        "/api/transcribe/stop": lambda d: done(app.job_cancel.set),
        "/api/shortcut": lambda d: {"path": str(make_shortcut())},
        "/api/stop": lambda d: done(lambda: app.tasks.stop(d.get("task", ""))),
    }

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def log_message(self, *args):
            pass

        def _send(self, status: int, body: bytes, ctype: str, headers: dict | None = None):
            try:
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Content-Security-Policy", "default-src 'self'; "
                                 "script-src 'self' https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js; "
                                 "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net; "
                                 "font-src 'self' https://fonts.gstatic.com https://cdn.jsdelivr.net; "
                                 "img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; "
                                 "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)
            except ConnectionError:  # client disconnected during the response
                self.close_connection = True

        def _json(self, data, status: int = 200):
            self._send(status, json.dumps(data).encode(), "application/json")

        def _error(self, status: int, message: str):
            self._json({"error": message}, status)

        def _unexpected(self, exc: Exception):
            """Send an error response for an unexpected exception."""
            self._error(500, hide_token(f"Something went wrong: {type(exc).__name__}: {exc}"))

        def _guard(self, query: dict) -> bool:
            if self.headers.get("Host") not in allowed_hosts:
                self._error(403, "Forbidden")
                return False
            if self.headers.get("Origin") is not None and self.headers["Origin"] not in allowed_origins:
                self._error(403, "Cross-origin access is not allowed")
                return False
            token = self.headers.get("X-Token") or (query.get("t") or [""])[0]
            if not secrets.compare_digest(token.encode(), app.token.encode()):
                self._error(403, "Open the app by running omnicheck again, or from the link in its terminal window.")
                return False
            return True

        def _length(self, maximum: int, too_large: str = "That request is too large.") -> int:
            lengths = self.headers.get_all("Content-Length", [])
            if (self.headers.get("Transfer-Encoding") is not None or len(lengths) > 1
                    or (lengths and not re.fullmatch(r"[0-9]+", lengths[0]))):
                self.close_connection = True  # discard the connection with its unread body
                raise ValueError("Invalid request body length")
            length = int(lengths[0]) if lengths else 0
            if length > maximum:
                self.close_connection = True
                raise ValueError(too_large)
            return length

        def _body(self) -> bytes:
            length = self._length(10_000_000)  # JSON only, excluding uploads
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError("The request body didn't finish")
            return body

        def _upload(self, path: Path, maximum: int) -> None:
            """Stream large uploads directly to disk."""
            length = self._length(maximum, f"That file is too large. The limit is {_size_text(maximum)}.")
            with path.open("wb") as f:
                while length > 0:
                    chunk = self.rfile.read(min(length, 1024**2))
                    if not chunk:
                        break
                    f.write(chunk)
                    length -= len(chunk)
            if length > 0:
                raise ValueError("The upload didn't finish. Add the file again.")

        def do_GET(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            if url.path in static:
                if self.headers.get("Host") not in allowed_hosts:
                    return self._error(403, "Forbidden")
                return self._send(200, *static[url.path])
            if not self._guard(query):
                return
            try:
                if url.path in get_routes:
                    return self._json(get_routes[url.path](query))
                m = re.fullmatch(r"/api/drafts/([^/]+)(/version)?", url.path)
                if m and m.group(2):
                    return self._json(drafting.version(app.draft_dir(m.group(1)), int(query["n"][0])))
                if m:
                    return self._json(app.draft_open(m.group(1)))
                m = re.fullmatch(r"/api/tools/([a-z_]+)/runs(?:/([^/]+))?", url.path)
                if m and m.group(2):
                    return self._json(tools.saved_run(app.out_root, *m.groups()))
                if m:
                    return self._json({"runs": tools.saved_runs(app.out_root, m.group(1)), "folder": str(app.out_root / m.group(1))})
                m = re.fullmatch(r"/api/runs/([^/]+)/(files|render|file|zip)", url.path)
                if m:
                    return self._run_files(*m.groups(), query)
                return self._error(404, "Not found")
            except ValueError as exc:
                return self._error(400, hide_token(str(exc)))
            except (KeyError, FileNotFoundError, IndexError):
                return self._error(404, "Not found")
            except Exception as exc:
                return self._unexpected(exc)

        def _run_files(self, name: str, what: str, query: dict):
            if what == "files":
                return self._json(app.reviews.run_files(name))
            if what == "render":
                path = app.reviews.run_file(name, query["path"][0])
                text = path.read_text(encoding="utf-8")
                omni = re.fullmatch(r"omnireport(-failed(-\d+)?)?\.md", query["path"][0])
                shown = (omnireport_view(text, read_record(app.reviews.run_dir(name) / "run.json").get("title")) if omni
                         else review_view(text) if path.parent.name == "reviews" else text)
                return self._json({"html": render_markdown(shown), "text": text})
            if what == "file":
                path = app.reviews.run_file(name, query["path"][0])
                return self._send(200, path.read_bytes(), "text/markdown; charset=utf-8",
                                  {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(path.name)}"})
            root = app.reviews.run_dir(name)
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for p in sorted(root.rglob("*")):
                    if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root.resolve()):
                        zf.write(p, f"{root.name}/{p.relative_to(root)}")
            return self._send(200, buf.getvalue(), "application/zip",
                              {"Content-Disposition": f'attachment; filename="{root.name}.zip"'})

        def do_POST(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            if not self._guard(query):
                return
            try:
                name = (query.get("name") or [""])[0]
                if url.path == "/api/upload":
                    kind = "recording" if query.get("kind") == ["recording"] else "document"
                    return self._json(app.uploads.save(name, kind, self._upload))
                if url.path == "/api/assets/upload":
                    return self._json(app.uploads.save(name, "asset", self._upload))
                if url.path == "/api/papers":
                    return self._json(app.papers.save(name or "paper", self._upload))
                if url.path == "/api/papers/figure":
                    paper = (query.get("paper") or [""])[0]
                    return self._json(app.papers.save_figure(paper, name, self._upload))
                if self.headers.get_content_type() != "application/json":
                    self.close_connection = True
                    raise ValueError("API requests must use application/json")
                data = json.loads(self._body() or b"{}")
                if url.path in post_routes:
                    return self._json(post_routes[url.path](data))
                if url.path == "/api/export/docx":
                    name = safe_name(data.get("name") or "document.docx")
                    body = html_to_docx(render_markdown(data.get("text") or "", tasks=False), Path(name).stem)
                    return self._send(200, body, "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                                      {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})
                if url.path == "/api/quit":
                    app.request_quit()
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                    return self._json({"ok": True})
                return self._error(404, "Not found")
            except (ValueError, RuntimeError) as exc:
                self.close_connection = True  # the upload body may still be unread
                return self._error(400, hide_token(str(exc)))
            except KeyError as exc:
                return self._error(400, f"Missing field: {exc}")
            except (FileNotFoundError, IndexError):
                return self._error(404, "Not found")
            except Exception as exc:
                return self._unexpected(exc)

    return Handler


class Server(ThreadingHTTPServer):
    allow_reuse_address = sys.platform != "win32"  # prevent two Windows instances from sharing a port
