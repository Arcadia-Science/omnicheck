"""Command-line entry points for the local app and chat skill builder."""

import argparse
import os
import sys
from pathlib import Path

from dotenv import dotenv_values, find_dotenv, load_dotenv

from .config import Keys, home


def cmd_app(args) -> int:
    from .gui import launch

    launch(port=args.port, config_path=args.config, out_dir=args.out, open_browser=not args.no_browser)
    return 0


def cmd_stop(_args) -> int:
    from .gui import stop_running

    print("OmniCheck has quit." if stop_running() else "OmniCheck isn't running.")
    return 0


def cmd_shortcut(_args) -> int:
    from .gui import make_shortcut

    print(f"Added {make_shortcut()}. Double-click it to start OmniCheck.")
    return 0


def cmd_build_skills(args) -> int:
    from .skills import build

    skills = build(args.out, builtin=not args.with_my_edits)
    print(f"Built {len(skills)} skills, each with a .zip to upload, in {args.out / 'skills'}, "
          f"and prompts to paste in {args.out / 'paste'}.")
    return 0


def _add_app(p: argparse.ArgumentParser) -> None:
    p.add_argument("--port", type=int, default=7860)
    p.add_argument("--config", help="YAML file merged over the defaults")
    p.add_argument("--out", default=str(home() / "output"), help="where drafts, transcripts, and reviews are saved (default: %(default)s)")
    p.add_argument("--no-browser", action="store_true", help="don't open a browser tab")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    load_dotenv(home() / ".env", override=True)
    local = find_dotenv(usecwd=True)
    for name, value in (dotenv_values(local) if local else {}).items():
        if name in Keys.ENV_NAMES.values() and value:
            os.environ.setdefault(name, value)
    parser = argparse.ArgumentParser(prog="omnicheck", description="Experimental tools for drafting and reviewing scientific "
                                     "papers with LLMs. Uses paid APIs; output needs human judgment. With no command, opens the app.")
    _add_app(parser)
    parser.set_defaults(func=cmd_app)
    sub = parser.add_subparsers(dest="command")

    app = sub.add_parser("app", help="open the app in your browser (the default)")
    _add_app(app)
    app.set_defaults(func=cmd_app)

    sub.add_parser("stop", help="quit the app if it's running").set_defaults(func=cmd_stop)
    sub.add_parser("shortcut", help="put an OmniCheck shortcut on your desktop (Mac and Windows)").set_defaults(func=cmd_shortcut)

    sk = sub.add_parser("build-skills", help="build the chat versions: skills and prompts to paste for every check and tool")
    sk.add_argument("--out", type=Path, default=Path("chat"), help="output folder (default: %(default)s)")
    sk.add_argument("--with-my-edits", action="store_true", help="use the prompts as edited in the app (custom-prompts/)")
    sk.set_defaults(func=cmd_build_skills)

    args = parser.parse_args(argv)
    previous_mask = None
    try:
        if os.name == "posix" and args.func is cmd_app:
            previous_mask = os.umask(0o077)
            if not os.environ.get("OMNICHECK_HOME") and home().is_dir() and not home().is_symlink():
                mode = home().stat().st_mode
                if mode & 0o077:
                    home().chmod(mode & 0o700)
        return args.func(args)
    except (ValueError, RuntimeError, FileNotFoundError, FileExistsError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        if previous_mask is not None:
            os.umask(previous_mask)


if __name__ == "__main__":
    sys.exit(main())
