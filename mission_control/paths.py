"""Where things live, for a source checkout and for the installed app.

Source checkout: notes, settings and .env sit in the project folder, as they always did.
Installed app: the program folder is replaced by every update, so nothing of the user's goes there. Notes go to
Documents\\Mission Control. Settings and an optional .env with keys go to %LOCALAPPDATA%\\MissionControl, which OneDrive
doesn't sync.
"""
import ctypes
import os
import shutil
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
CODE = Path(__file__).resolve().parents[1]
PORT = 47832 if FROZEN else 47831  # an installed copy and a source checkout can run side by side


def _documents():
    buffer = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer) == 0 and buffer.value:  # follows a moved folder
        return Path(buffer.value)
    return Path.home() / "Documents"


LOCAL = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "MissionControl"
if FROZEN:
    VAULT, STATE, ENV_FILE = _documents() / "Mission Control", LOCAL, LOCAL / ".env"
else:
    VAULT, STATE, ENV_FILE = CODE, CODE / ".mission-control", CODE / ".env"


def prepare(vault):
    """First start of the installed app: add the starter notes that are missing. Never overwrites a file."""
    vault.mkdir(parents=True, exist_ok=True)
    if not FROZEN:
        return
    STATE.mkdir(parents=True, exist_ok=True)
    starter = CODE / "starter"
    for source in starter.rglob("*"):
        target = vault / source.relative_to(starter)
        if source.is_file() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    example = STATE / ".env.example"
    if not example.exists() and (CODE / ".env.example").is_file():
        shutil.copyfile(CODE / ".env.example", example)


def clean_child_environment():
    """The packaged app adds its own folder to the DLL search path; the CLIs it starts must not inherit that."""
    if FROZEN:
        ctypes.windll.kernel32.SetDllDirectoryW(None)


def hold_running_mark():
    """A named mutex the installer looks for, so it never replaces files of a running copy. Returns the handle."""
    return ctypes.windll.kernel32.CreateMutexW(None, False, "MissionControlAppRunning") if FROZEN else None
