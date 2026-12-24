"""Find, download and start updates of the installed app.

Only a plain web request to the project's public release list goes out: no account, no name, nothing from the notes. An
update never starts by itself; the user clicks. The installer comes from this project's GitHub releases over HTTPS and
has to match the published SHA-256 before it runs. A source checkout only learns that there is a newer version.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from . import __version__, paths, settings

REPO = "MaSsTerKidd0/MultiAgentMissionControl"
FEED = f"https://api.github.com/repos/{REPO}/releases?per_page=20"
PAGE = f"https://github.com/{REPO}/releases"
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"
REDIRECTS = ("github.com", ".githubusercontent.com")  # GitHub hands files out from its own file servers
SCHEME = "https"
MAX_BYTES = 300 * 1024 * 1024
DAY = 24 * 3600
RETRY = (60, 300, 900, 3600)  # seconds until the next try after a failed one
FOLDER = paths.STATE / "updates"
RESTART = FOLDER / "restart.json"


def numbers(text):
    """(0, 0, 10) for "v0.0.10". None for anything that isn't a plain version."""
    match = re.fullmatch(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})", str(text or "").strip())
    return tuple(int(n) for n in match.groups()) if match else None


class Problem(Exception):
    """Something the user can read."""


class _GitHubOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, url):
        _check_address(url)
        return super().redirect_request(request, fp, code, msg, headers, url)


def _check_address(url):
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != SCHEME or not any(host == h.lstrip(".") or (h.startswith(".") and host.endswith(h)) for h in REDIRECTS + (urlparse(FEED).hostname,)):
        raise Problem("The download led to an unknown address, so it was stopped.")


def _open(url, timeout=20):
    _check_address(url)
    request = urllib.request.Request(url, headers={"User-Agent": "MissionControl", "Accept": "application/octet-stream, application/json"})
    return urllib.request.build_opener(_GitHubOnly).open(request, timeout=timeout)


def newest(releases, current=__version__):
    """The newest release above `current` that has an installer and checksums, or None. Pre-releases count."""
    best = None
    for release in releases if isinstance(releases, list) else []:
        version = numbers(release.get("tag_name"))
        if not version or release.get("draft") or version <= numbers(current) or (best and version <= best[0]):
            continue
        name = ".".join(map(str, version))
        files = {a.get("name"): a for a in release.get("assets") or []}
        setup, sums = files.get(f"MissionControl-Setup-{name}.exe"), files.get("SHA256SUMS.txt")
        if not setup or not sums:
            continue
        if not all(str(a.get("browser_download_url")).startswith(DOWNLOADS) for a in (setup, sums)):
            continue
        best = (version, {"version": name, "notes": str(release.get("body") or "")[:30_000], "page": f"{PAGE}/tag/{release['tag_name']}",
                          "file": setup["name"], "url": setup["browser_download_url"], "size": int(setup.get("size") or 0),
                          "digest": str(setup.get("digest") or ""), "sums": sums["browser_download_url"]})
    return best[1] if best else None


class Updater:
    def __init__(self, publish, is_busy, quit_app):
        self.publish, self.is_busy, self.quit_app = publish, is_busy, quit_app
        self.lock = threading.Lock()
        self.step, self.done, self.error, self.found, self.checked = "idle", 0, "", None, 0.0
        self.result = ""  # what happened to the update that just restarted the app
        self.restart_args = []

    # ---- state for the screen ----
    def status(self):
        found = self.found and {k: self.found[k] for k in ("version", "notes", "page", "size")}
        return {"current": __version__, "installed": paths.FROZEN, "auto": settings.load().get("autoUpdateCheck", True),
                "found": found, "step": self.step, "done": self.done, "error": self.error, "checked": self.checked, "result": self.result}

    def tell(self, **changes):
        with self.lock:
            for key, value in changes.items():
                setattr(self, key, value)
        self.publish({"type": "update", "update": self.status()})

    # ---- looking ----
    def check(self, quiet=False):
        if self.step in ("downloading", "installing"):
            return
        if not quiet:
            self.tell(step="checking", error="")
        try:
            with _open(FEED) as response:
                found = newest(json.loads(response.read(5_000_000)))
            self.tell(step="idle", error="", found=found, checked=time.time())
            return True
        except Exception as exc:
            print(time.strftime("%Y-%m-%d %H:%M:%S"), f"Update check failed: {type(exc).__name__}: {exc}", flush=True)
            limited = isinstance(exc, urllib.error.HTTPError) and exc.code in (403, 429)
            text = ("GitHub got too many requests from this network. Try again in an hour." if limited
                    else "Could not reach GitHub. Check your internet connection and try again.")
            self.tell(step="idle", error="" if quiet else text)
            return False

    def watch(self):
        """Look at the start and once a day, unless the user switched that off."""
        def loop():
            time.sleep(5)
            failed = 0
            while True:
                if settings.load().get("autoUpdateCheck", True) and time.time() - self.checked > DAY:
                    failed = 0 if self.check(quiet=True) else failed + 1  # the network is often not ready after a start
                time.sleep(RETRY[min(failed, len(RETRY)) - 1] if failed else 3600)
        threading.Thread(target=loop, daemon=True).start()

    # ---- updating ----
    def install(self):
        if not paths.FROZEN:
            raise ValueError("This is a source copy. Get the new version from the release page.")
        with self.lock:
            if self.step in ("downloading", "installing"):
                return
            if not self.found:
                raise ValueError("There is no newer version.")
            if self.is_busy():
                raise ValueError("A mission is running. Update when it is finished.")
            self.step, self.done, self.error = "downloading", 0, ""
        threading.Thread(target=self._work, args=(dict(self.found),), daemon=True).start()

    def _work(self, release):
        try:
            setup = self.download(release)
            if self.is_busy():  # a mission started during the download
                raise Problem("A mission is running. Update when it is finished.")
            self.tell(step="installing")
            self.start(setup, release)
        except Problem as exc:
            self.tell(step="idle", error=str(exc))
        except Exception as exc:
            self.tell(step="idle", error=f"The update did not work, and nothing was changed. ({type(exc).__name__}: {exc})")

    def download(self, release):
        """Returns the path of the checked installer. A file that doesn't match is deleted."""
        with _open(release["sums"]) as response:
            text = response.read(20_000).decode("utf-8", "replace")
        wanted = next((m.group(1).lower() for m in re.finditer(r"^([0-9a-fA-F]{64})\s+\*?(\S+)\s*$", text, re.M) if m.group(2) == release["file"]), None)
        if not wanted:
            raise Problem("This release has no checksum for its installer, so it was not downloaded.")
        if release["digest"] and release["digest"].lower() != f"sha256:{wanted}":
            raise Problem("The checksums of this release don't agree, so it was not downloaded.")
        FOLDER.mkdir(parents=True, exist_ok=True)
        for old in FOLDER.glob("MissionControl-Setup-*"):
            old.unlink(missing_ok=True)
        part, setup = FOLDER / (release["file"] + ".part"), FOLDER / release["file"]
        digest, size, shown = hashlib.sha256(), 0, 0.0
        try:
            with _open(release["url"], timeout=60) as response, part.open("wb") as out:
                expected = int(response.headers.get("Content-Length") or 0)
                while chunk := response.read(256 * 1024):
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise Problem("The download is far too big, so it was stopped.")
                    digest.update(chunk)
                    out.write(chunk)
                    if time.time() - shown > 0.3:
                        shown = time.time()
                        self.tell(done=size)
            if size < expected:
                raise ConnectionError("cut off")
        except Problem:
            part.unlink(missing_ok=True)
            raise
        except Exception as exc:
            part.unlink(missing_ok=True)
            raise Problem("The download broke off. Nothing was changed. Try again.") from exc
        if digest.hexdigest() != wanted:
            part.unlink(missing_ok=True)
            raise Problem("The downloaded file doesn't match its checksum, so it was deleted. Nothing was changed.")
        part.replace(setup)
        self.tell(done=size)
        return setup

    def start(self, setup, release):
        """Hand over to the installer: it waits until this app is closed, replaces it and opens it again."""
        exe = Path(sys.executable)
        RESTART.write_text(json.dumps({"from": __version__, "to": release["version"], "args": self.restart_args}), encoding="utf-8")
        # tells the packaged app that the installer opens to start fresh, not as a part of this one
        env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
        subprocess.Popen([str(setup), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER", "/UPDATE=1", f"/DIR={exe.parent}",
                          f"/RUNAPP={exe}", f"/LOG={FOLDER / 'last-update.log'}"], cwd=str(FOLDER), env=env, close_fds=True)
        threading.Timer(1.5, self.quit_app).start()  # leaves time to tell the window


def take_restart():
    """After an update: (arguments the app had before, sentence for the user). Empty when there was none."""
    try:
        data = json.loads(RESTART.read_text(encoding="utf-8"))
        RESTART.unlink()
    except (OSError, ValueError):
        return [], ""
    for old in FOLDER.glob("MissionControl-Setup-*"):
        try:
            old.unlink()
        except OSError:
            pass  # the installer may still be closing; the next update clears it
    ok = numbers(data.get("to")) == numbers(__version__)
    return [str(a) for a in data.get("args") or []], (
        f"Updated to {__version__}." if ok else f"The update to {data.get('to')} did not install. You still have {__version__}.")
