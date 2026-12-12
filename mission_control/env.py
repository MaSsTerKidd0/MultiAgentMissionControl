"""Load optional secrets from a local `.env` file (never committed; see `.env.example` and `.gitignore`).

Mission Control itself needs no keys: every agent uses its own CLI sign-in. A `.env` is only for keys you
choose to give the CLIs instead (they read these environment variables themselves).
"""
import os
from pathlib import Path

_loaded = []


def load_env(path):
    """Read KEY=VALUE lines into os.environ without overriding variables that are already set."""
    path = Path(path)
    if not path.is_file():
        return []
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.removeprefix("export ").split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if key.isidentifier() and value and key not in os.environ:
            os.environ[key] = value
            _loaded.append(key)
    return list(_loaded)


def loaded_names():
    """Names (never values) of the variables that came from `.env`, so agents' shells can mask them."""
    return list(_loaded)
