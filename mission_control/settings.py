"""Profile, custom models and account connections for Mission Control.

Settings live in settings.json in the app's private folder (see paths.py). Sign-in status comes from each CLI's own
status command or config; Mission Control never reads or stores tokens. "Sign in" opens a terminal window that runs the
CLI's own login, which the user completes themself.
"""
import json
import re
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import __version__, core, paths

FILE = paths.STATE / "settings.json"
MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@\-\[\]]{0,79}$")
# Reasoning levels offered for a custom model, for the agents whose CLI takes one separately from the model.
CUSTOM_EFFORTS = {"codex": ["minimal", "low", "medium", "high", "xhigh"], "copilot": core.COPILOT_EFFORTS}
LOGIN = {"codex": ["login"], "claude": ["auth", "login"], "antigravity": ["login"], "copilot": ["login"]}
_lock = threading.Lock()


# ---------------- settings file ----------------

def load():
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data.setdefault("profile", {})
    data.setdefault("models", {})
    return data


def _save(data):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE)


def public():
    data = load()
    return {"profile": data["profile"], "models": data["models"], "version": __version__, "file": str(FILE),
            "envFile": str(paths.ENV_FILE)}


def update_profile(fields):
    with _lock:
        data = load()
        name = str(fields.get("name", data["profile"].get("name", ""))).strip()[:60]
        data["profile"]["name"] = name
        _save(data)
    return public()


def switch_skills(ids, on):
    """Remember which skills missions may use."""
    with _lock:
        data = load()
        data.setdefault("skills", {}).update({str(i).lower()[:120]: bool(on) for i in list(ids)[:2000]})
        _save(data)


def set_auto_update_check(on):
    with _lock:
        data = load()
        data["autoUpdateCheck"] = bool(on)
        _save(data)


def set_seen_version(version):
    with _lock:
        data = load()
        data["seenVersion"] = version
        _save(data)


def save_skill_paths(paths):
    with _lock:
        data = load()
        data.update(skillPaths=paths, skillScan=time.time())
        _save(data)


def add_model(agent_id, model_id, label=""):
    if agent_id not in core.AGENTS:
        raise ValueError("Unknown agent.")
    model_id = (model_id or "").strip()
    if not MODEL_ID.match(model_id):
        raise ValueError("A model id is letters, digits and . _ - : / @ [ ] — up to 80 characters, no spaces.")
    label = re.sub(r"\s+", " ", (label or "").strip())[:60] or model_id
    with _lock:
        data = load()
        models = data["models"].setdefault(agent_id, [])
        if any(m["id"] == model_id for m in models):
            raise ValueError(f"{model_id} is already in the list.")
        models.append({"id": model_id, "label": label})
        _save(data)
    return public()


def remove_model(agent_id, model_id):
    with _lock:
        data = load()
        data["models"][agent_id] = [m for m in data["models"].get(agent_id, []) if m["id"] != model_id]
        if not data["models"][agent_id]:
            del data["models"][agent_id]
        _save(data)
    return public()


def merge_models(agent_id, models):
    """The CLI's own models plus the ones the user added (marked custom); a custom id the CLI already lists is skipped."""
    known = {m["id"] for m in models}
    extra = [{"id": m["id"], "label": m["label"], "custom": True,
              **({"efforts": CUSTOM_EFFORTS[agent_id]} if agent_id in CUSTOM_EFFORTS else {})}
             for m in load()["models"].get(agent_id, []) if m["id"] not in known]
    return list(models) + extra


# ---------------- account connections ----------------

def _codex(exe):
    text = core._quick([exe, "login", "status"], 20).strip()
    if re.search(r"logged in", text, re.I) and not re.search(r"not logged in", text, re.I):
        how = re.search(r"using (.+)", text, re.I)
        return {"signedIn": True, "detail": f"Signed in with {how.group(1).strip()}" if how else "Signed in"}
    return {"signedIn": False, "detail": text.splitlines()[0][:120] if text else "Not signed in"}


def _claude(exe):
    text = core._quick([exe, "auth", "status", "--json"], 20)
    try:
        info = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except ValueError:
        return {"signedIn": None, "detail": "Could not read the sign-in status"}
    if not info.get("loggedIn"):
        return {"signedIn": False, "detail": "Not signed in"}
    method = {"claude.ai": "Claude account"}.get(info.get("authMethod"), info.get("authMethod") or "")
    plan = (info.get("subscriptionType") or "").capitalize()
    return {"signedIn": True, "account": info.get("email") or "", "plan": plan,
            "detail": " · ".join(x for x in (method, f"{plan} plan" if plan else "") if x)}


def _antigravity(exe):
    text = core._quick([exe, "usage"], 30)
    if "Limit Remaining" in text:
        return {"signedIn": True, "detail": "Signed in · plan limits readable"}
    if re.search(r"sign ?in|log ?in|auth", text, re.I):
        return {"signedIn": False, "detail": "Not signed in"}
    return {"signedIn": None, "detail": "Could not read the sign-in status"}


def _copilot(exe):
    path = Path.home() / ".copilot" / "config.json"
    try:
        text = re.sub(r"^\s*//.*$", "", path.read_text(encoding="utf-8"), flags=re.M)
        user = (json.loads(text).get("lastLoggedInUser") or {})
    except (OSError, ValueError):
        user = {}
    if user.get("login"):
        host = (user.get("host") or "").replace("https://", "")
        return {"signedIn": True, "account": "@" + user["login"],
                "detail": "GitHub account" + (f" on {host}" if host and host != "github.com" else "")}
    return {"signedIn": False, "detail": "Not signed in"}


READERS = {"codex": _codex, "claude": _claude, "antigravity": _antigravity, "copilot": _copilot}


def _git():
    git = shutil.which("git")
    if not git:
        return {"installed": False}

    def cfg(key, scope="--global"):
        return core._quick([git, "config", *([scope] if scope else []), "--get", key], 10).strip()

    helper = cfg("credential.helper", None)  # Git for Windows sets it in the system config
    return {"installed": True, "version": core._quick([git, "--version"], 10).strip().replace("git version ", ""),
            "name": cfg("user.name"), "email": cfg("user.email"),
            "credentials": "Git Credential Manager" if "manager" in helper else helper,
            "gh": bool(shutil.which("gh"))}


_cache = {"at": 0, "data": None}


def connections(vault, agents, refresh=False):
    """Sign-in state of every agent CLI, Git and the MCP connectors. Cached for a minute; the CLIs are slow to ask."""
    if _cache["data"] and not refresh and time.time() - _cache["at"] < 60:
        data = dict(_cache["data"])
    else:
        def one(agent):
            base = {"id": agent["id"], "name": agent["name"], "color": agent["color"], "installed": agent["found"],
                    "version": agent["version"], "path": agent["path"],
                    "login": " ".join([agent["command"]] + LOGIN[agent["id"]])}
            if not agent["found"]:
                return {**base, "signedIn": False, "detail": "Not installed"}
            try:
                return {**base, **READERS[agent["id"]](agent["path"])}
            except Exception as exc:  # one CLI's hiccup should not hide the others
                return {**base, "signedIn": None, "detail": f"Could not check: {exc}"}

        with ThreadPoolExecutor(max_workers=5) as pool:
            git_future = pool.submit(_git)
            accounts = list(pool.map(one, agents))
        data = {"accounts": accounts, "git": git_future.result(), "checked": time.time()}
        _cache.update(at=time.time(), data=data)
    try:
        from . import connectors
        servers = connectors.inventory(vault).get("connectors", [])
        data["connectors"] = {"count": len(servers), "enabled": sum(1 for s in servers if s["enabled"]),
                              "sources": sorted({s["source"] for s in servers})}
    except Exception:
        data["connectors"] = {"count": 0, "enabled": 0, "sources": []}
    return data


def open_sign_in(agent_id, agents):
    """Open a terminal window running the CLI's own sign-in. The user finishes it in their browser."""
    agent = next((a for a in agents if a["id"] == agent_id), None)
    if not agent or not agent["found"]:
        raise ValueError("That agent's CLI isn't installed.")
    exe = agent["path"].replace("'", "''")
    args = " ".join(LOGIN[agent_id])
    script = (f"Write-Host 'Signing in to {agent['name']}. Follow the steps below, then close this window.'; "
              f"& '{exe}' {args}")
    subprocess.Popen(["powershell.exe", "-NoLogo", "-NoExit", "-Command", script],
                     creationflags=subprocess.CREATE_NEW_CONSOLE)
    _cache["data"] = None  # check again next time the page asks
