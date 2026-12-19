"""Desktop shortcuts, sleep prevention, and the local server lifecycle."""

import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from contextlib import contextmanager
from pathlib import Path

from ..config import PACKAGE_DIR, home

WEB = PACKAGE_DIR / "web"


def _say(text: str) -> None:
    """Allow shutdown to finish if the terminal has closed."""
    try:
        print(text, flush=True)
    except (OSError, ValueError):
        pass


@contextmanager
def stay_awake():
    """Windows requires the same thread to request and release sleep prevention."""
    if sys.platform == "win32":
        import ctypes

        continuous, system_required = 0x80000000, 0x00000001
        set_state = ctypes.windll.kernel32.SetThreadExecutionState
        set_state(continuous | system_required)
        try:
            yield
        finally:
            set_state(continuous)
        return

    if sys.platform != "darwin":
        yield
        return

    try:
        awake = subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        yield
        return

    try:
        yield
    finally:
        awake.terminate()
        try:
            awake.wait(timeout=5)
        except subprocess.TimeoutExpired:
            awake.kill()


def shortcut_path() -> Path | None:
    if sys.platform == "darwin":
        return Path.home() / "Desktop" / "OmniCheck.command"
    if sys.platform == "win32":
        import ctypes

        desktop = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, desktop)  # respect redirected Desktop folders
        return Path(desktop.value) / "OmniCheck.bat"
    return None


def _bat_path(exe: str) -> str:
    """Use %USERPROFILE% to avoid encoding the home path in the console code page.
    Escape literal percent signs to prevent cmd variable expansion."""
    path, home = Path(exe), Path.home()
    if path.is_relative_to(home):
        return "%USERPROFILE%\\" + str(path.relative_to(home)).replace("%", "%%")
    return exe.replace("%", "%%")


def make_shortcut() -> Path:
    """Create a desktop launcher for this installation."""
    path = shortcut_path()
    if path is None:
        raise ValueError("Shortcuts can only be made on Mac and Windows. Run omnicheck to start the app.")
    exe = shutil.which("omnicheck") or sys.argv[0]
    if path.suffix == ".command":
        text = f"#!/bin/sh\nexec {shlex.quote(exe)}\n"
    else:
        text = f'@echo off\r\n"{_bat_path(exe)}"\r\nif errorlevel 1 pause\r\n'
    try:
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
    except OSError as e:
        raise ValueError(f"Couldn't add the shortcut ({e.strerror}). You can still start the app by running omnicheck.") from e
    if path.suffix == ".command":
        _dress_mac_shortcut(path)
    return path


# Pass paths as arguments to avoid shell quoting.
_DRESS_JXA = """function run(a) {
  ObjC.import('AppKit');
  $.NSURL.fileURLWithPath(a[0]).setResourceValueForKeyError(true, $.NSURLHasHiddenExtensionKey, null);
  var icon = $.NSImage.alloc.initWithContentsOfFile(a[1]);
  if (!icon.isNil()) $.NSWorkspace.sharedWorkspace.setIconForFileOptions(icon, a[0], 0);
}"""


def _dress_mac_shortcut(path: Path) -> None:
    """Set the Finder icon and hide the extension if macOS permits."""
    try:
        subprocess.run(["osascript", "-l", "JavaScript", "-e", _DRESS_JXA, str(path), str(WEB / "desktop_icon.png")],
                       capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


def running_file() -> Path:
    """Return the path to the running instance's connection details."""
    return home() / "running.json"


def _read_running() -> dict | None:
    try:
        return json.loads(running_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # bypass proxies for loopback requests


def _running_app(port: int | None = None) -> dict | None:
    """Verify that the saved address still belongs to this instance."""
    try:
        info = _read_running()
        if port is not None and info["port"] != port:
            return None
        req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/api/state", headers={"X-Token": info["token"]})
        with _LOCAL.open(req, timeout=3):
            return info
    except Exception:  # missing or stale instance record
        return None


def stop_running() -> bool:
    """Request shutdown and return whether an instance was running."""
    info = _running_app()
    if not info:
        return False
    req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/api/quit", data=b"{}", method="POST",
                                 headers={"X-Token": info["token"], "Content-Type": "application/json"})
    _LOCAL.open(req, timeout=5).close()
    return True


def launch(port: int = 7860, config_path: str | None = None, out_dir: str | Path | None = None,
           open_browser: bool = True) -> None:
    from .app import App
    from .papers import remove_stale_uploads
    from .server import Server, make_handler

    out_root = Path(out_dir or home() / "output").expanduser().resolve()
    home().mkdir(mode=0o700, parents=True, exist_ok=True)
    out_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    app = App(config_path, out_root)
    try:
        server = Server(("127.0.0.1", port), make_handler(app, port))
    except OSError:
        app.close()
        running = _running_app(port)
        if running:
            print(f"OmniCheck is already running. Opening it in your browser:\n\n  {running['url']}", flush=True)
            if open_browser:
                webbrowser.open(running["url"])
            return
        raise SystemExit(f"Port {port} is in use by another program. Start OmniCheck with: omnicheck --port {port + 1}") from None
    remove_stale_uploads()
    url = f"http://127.0.0.1:{port}/?t={app.token}"
    running_file().touch(mode=0o600)
    running_file().chmod(0o600)
    running_file().write_text(json.dumps({"port": port, "token": app.token, "url": url}), encoding="utf-8")
    saved = home() if out_root.is_relative_to(home().resolve()) else f"{out_root} (settings in {home()})"
    print(f"OmniCheck is running at:\n\n  {url}\n\n"
          "This window is OmniCheck. Leave it open while you use the app (you can minimize it).\n"
          "Closing this window quits the app. So does the Quit button in the app, or Ctrl-C here.\n"
          "To get back to the app later, run omnicheck again, or use the desktop shortcut if you added one.\n\n"
          f"Your work is saved in {saved}.", flush=True)
    if open_browser:
        threading.Timer(0.5, webbrowser.open, args=[url]).start()
    threading.Thread(target=app.check_update, daemon=True).start()
    # Clean up uploads and clones even when the terminal closes.
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: sys.exit(0))
    try:
        server.serve_forever()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        if hasattr(signal, "SIGHUP"):
            signal.signal(signal.SIGHUP, signal.SIG_IGN)  # ignore repeated hangups during cleanup
        app.request_quit()
        if app.tasks.busy.locked():
            _say("\nWaiting for requests already sent to finish and save. Leave this window open.")
        app.close()
        server.server_close()
        if (_read_running() or {}).get("token") == app.token:  # preserve the record of any other instance
            running_file().unlink(missing_ok=True)
        _say("\nOmniCheck has quit. You can close this window.")
