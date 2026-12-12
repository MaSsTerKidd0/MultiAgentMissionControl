"""Desktop entry point: start the local server and open Mission Control in its own app window."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from .env import load_env
from .server import make_server

PORT = 47831
IDLE_EXIT_SECONDS = 25


def already_running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/hello", timeout=1.5) as response:
            return json.loads(response.read()).get("app") == "mission-control"
    except OSError:
        return False
    except ValueError:
        return False


def find_edge():
    candidates = [shutil.which("msedge.exe"),
                  os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                  os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
                  os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe")]
    return next((c for c in candidates if c and Path(c).is_file()), None)


def open_window(url):
    """Open a chromeless app window (own taskbar entry). Falls back to the default browser."""
    edge = find_edge()
    if not edge:
        webbrowser.open(url)
        return None
    profile = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "MissionControl" / "window"
    profile.mkdir(parents=True, exist_ok=True)
    return subprocess.Popen([edge, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1440,920",
                             "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"],
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def main():
    parser = argparse.ArgumentParser(description="Mission Control for Codex, Claude Code and Antigravity")
    parser.add_argument("--vault", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--server-only", action="store_true", help="serve without opening a window or auto-exit")
    args = parser.parse_args()
    load_env(Path(__file__).resolve().parents[1] / ".env")  # optional; values are never logged
    url = f"http://127.0.0.1:{args.port}/"

    if already_running(args.port):
        if not args.server_only:
            open_window(url)
        return

    log_dir = Path(args.vault) / ".mission-control"
    log_dir.mkdir(exist_ok=True)
    if sys.stderr is None or not sys.stderr.isatty():
        log = open(log_dir / "server.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log

    server, app = make_server(args.vault, args.port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "Mission Control listening on", url, flush=True)
    if args.server_only:
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return

    window = open_window(url)
    app.last_seen = time.time() + 30  # grace period while the window loads
    while True:
        time.sleep(2)
        window_closed = window is None or window.poll() is not None
        idle = time.time() - app.last_seen > IDLE_EXIT_SECONDS
        if idle and (window_closed or window is None) and not app.busy:
            break
    server.shutdown()


if __name__ == "__main__":
    main()
