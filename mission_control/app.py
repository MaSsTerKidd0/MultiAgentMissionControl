"""Desktop entry point: start the local server and open Mission Control in its own app window."""
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from . import __version__, paths, update
from .env import load_env
from .server import CODE_VERSION, make_server

PORT = paths.PORT
IDLE_EXIT_SECONDS = 25


def already_running(port):
    """The running Mission Control server's hello ({app, version, pid, busy}), or None."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/hello", timeout=1.5) as response:
            info = json.loads(response.read())
            return info if info.get("app") == "mission-control" else None
    except (OSError, ValueError):
        return None


def _listening_pid(port):
    """PID listening on 127.0.0.1:<port> (for servers too old to report their own)."""
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    for line in out.splitlines():
        bits = line.split()
        if len(bits) >= 5 and bits[1] == f"127.0.0.1:{port}" and bits[3] == "LISTENING":
            return int(bits[4])
    return None


def replace_stale_server(info, port):
    """Stop a server that runs older code than what's on disk, so the new code starts. Returns True if stopped.
    A server busy with a mission or image is left alone (the window opens on it as before)."""
    if info.get("version") == CODE_VERSION or info.get("busy"):
        return False
    pid = info.get("pid") or _listening_pid(port)
    if not pid or pid == os.getpid():
        return False
    try:
        name = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True,
                              text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.lower()
        if "python" not in name and "mission control" not in name:  # only ever stop our own server
            return False
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return False
    for _ in range(25):  # wait for the port to free up
        time.sleep(0.2)
        if not already_running(port):
            return True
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
                             "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"], cwd=str(profile),
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _leave(server):
    """Close for an update: the installer waits until this process is gone."""
    server.shutdown()
    sys.stdout.flush()
    os._exit(0)


def main():
    parser = argparse.ArgumentParser(description="Mission Control for Codex, Claude Code and Antigravity")
    parser.add_argument("--vault", default=str(paths.VAULT), help="folder for notes, missions and images")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--server-only", action="store_true", help="serve without opening a window or auto-exit")
    parser.add_argument("--version", action="version", version=f"Mission Control {__version__}")
    parser.add_argument("--after-update", action="store_true", help=argparse.SUPPRESS)  # the installer starts us with this
    args = parser.parse_args()
    updated = ""
    if args.after_update:
        before, updated = update.take_restart()
        args = parser.parse_args([*before, "--after-update"])
    mark = paths.hold_running_mark()  # noqa: F841 - held until the process ends
    paths.clean_child_environment()
    paths.prepare(Path(args.vault))
    load_env(paths.ENV_FILE)  # optional; values are never logged
    url = f"http://127.0.0.1:{args.port}/"

    running = already_running(args.port)
    if running and not replace_stale_server(running, args.port):
        if not args.server_only:
            open_window(url)
        return

    log_dir = Path(args.vault) / ".mission-control"
    log_dir.mkdir(exist_ok=True)
    if sys.stderr is None or not sys.stderr.isatty():
        log = open(log_dir / "server.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log

    server, app = make_server(args.vault, args.port)
    app.updater.result = updated
    app.updater.restart_args = ["--vault", args.vault, "--port", str(args.port), *(["--server-only"] if args.server_only else [])]
    app.updater.watch()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "Mission Control listening on", url, flush=True)
    if args.server_only:
        try:
            app.quit.wait()
        except KeyboardInterrupt:
            return
        return _leave(server)

    window = None
    if args.after_update:  # the window from before the update is usually still open and connects again by itself
        app.quit.wait(12)
    if not app.last_seen:
        window = open_window(url)
    app.last_seen = time.time() + 30  # grace period while the window loads
    while True:
        if app.quit.wait(2):
            return _leave(server)
        window_closed = window is None or window.poll() is not None
        idle = time.time() - app.last_seen > IDLE_EXIT_SECONDS
        if idle and (window_closed or window is None) and not app.busy:
            break
    server.shutdown()


if __name__ == "__main__":
    main()
