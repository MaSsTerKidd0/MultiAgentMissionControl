"""MCP connector inventory (read from each agent's own config) plus a shared workspace registry.

Secret values in env/headers are never sent to the UI; only their key names are.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

from . import paths
from .core import NO_WINDOW, kill_tree

HOME = Path.home()
PRESETS = [
    {"name": "filesystem", "label": "Filesystem", "about": "Read and write files in this vault",
     "type": "stdio", "command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "{vault}"]},
    {"name": "context7", "label": "Context7", "about": "Up-to-date library docs",
     "type": "stdio", "command": "npx", "args": ["-y", "@upstash/context7-mcp"]},
    {"name": "playwright", "label": "Playwright", "about": "Drive a real browser",
     "type": "stdio", "command": "npx", "args": ["-y", "@playwright/mcp@latest"]},
    {"name": "memory", "label": "Knowledge graph", "about": "Persistent entity memory",
     "type": "stdio", "command": "npx", "args": ["-y", "@modelcontextprotocol/server-memory"]},
    {"name": "sequential-thinking", "label": "Sequential thinking", "about": "Structured step-by-step reasoning",
     "type": "stdio", "command": "npx", "args": ["-y", "@modelcontextprotocol/server-sequential-thinking"]},
    {"name": "github", "label": "GitHub", "about": "Repos, issues and PRs (remote, needs sign-in)",
     "type": "http", "url": "https://api.githubcopilot.com/mcp/"},
]


def _json(path):
    try:
        text = path.read_text(encoding="utf-8-sig").strip()
        return json.loads(text) if text else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _entry(source, scope, name, spec, origin, editable=False):
    transport = spec.get("type") or ("http" if spec.get("url") else "stdio")
    if transport == "streamable-http":
        transport = "http"
    return {
        "id": f"{source}:{scope}:{name}", "name": name, "source": source, "scope": scope, "origin": origin,
        "transport": transport, "command": spec.get("command", ""), "args": [str(a) for a in spec.get("args", [])],
        "url": spec.get("url", "") or spec.get("serverUrl", ""), "envKeys": sorted((spec.get("env") or {}).keys()),
        "headerKeys": sorted((spec.get("headers") or {}).keys()),
        "enabled": spec.get("enabled", True) is not False and not spec.get("disabled", False),
        "editable": editable,
    }


def _specs(vault):
    """Yield (entry, full_spec) for every connector we can find."""
    workspace = vault / ".mcp.json"
    for name, spec in _json(workspace).get("mcpServers", {}).items():
        yield _entry("workspace", "project", name, spec, ".mcp.json in this vault", editable=True), spec

    claude = _json(HOME / ".claude.json")
    for name, spec in claude.get("mcpServers", {}).items():
        yield _entry("claude", "user", name, spec, "~/.claude.json (user)"), spec
    vault_key = vault.resolve().as_posix()
    for project, data in claude.get("projects", {}).items():
        if Path(project).resolve().as_posix().lower() == vault_key.lower():
            for name, spec in (data.get("mcpServers") or {}).items():
                yield _entry("claude", "local", name, spec, "~/.claude.json (this vault)"), spec

    try:
        codex = tomllib.loads((HOME / ".codex" / "config.toml").read_text(encoding="utf-8-sig"))
    except (OSError, tomllib.TOMLDecodeError):
        codex = {}
    for name, spec in codex.get("mcp_servers", {}).items():
        yield _entry("codex", "user", name, spec, "~/.codex/config.toml"), spec

    for path in (HOME / ".gemini" / "config" / "mcp_config.json", HOME / ".gemini" / "antigravity" / "mcp_config.json"):
        for name, spec in _json(path).get("mcpServers", {}).items():
            yield _entry("antigravity", "user", name, spec, "~/" + path.relative_to(HOME).as_posix()), spec

    for name, spec in _json(HOME / ".copilot" / "mcp-config.json").get("mcpServers", {}).items():
        yield _entry("copilot", "user", name, spec, "~/.copilot/mcp-config.json"), spec


def inventory(vault):
    return {"connectors": [entry for entry, _ in _specs(vault)],
            "presets": [{**p, "args": [a.replace("{vault}", str(vault)) for a in p.get("args", [])]} for p in PRESETS]}


def safe_server_name(name):
    """Names every CLI accepts as an MCP server key (Claude builds tool names as mcp__<name>__<tool>)."""
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "server"


def resolve(vault, ids):
    """Turn selected connector ids into normalized server specs, one per (sanitized) name."""
    wanted, servers = list(dict.fromkeys(ids or [])), {}
    found = {entry["id"]: (entry, spec) for entry, spec in _specs(vault)}
    for connector_id in wanted:
        if connector_id not in found:
            raise ValueError(f"Connector {connector_id} is no longer configured. Refresh the Connectors page.")
        entry, spec = found[connector_id]
        name = safe_server_name(entry["name"])
        if name in servers:
            continue
        if entry["transport"] == "stdio":
            servers[name] = {
                "name": name, "label": entry["name"], "transport": "stdio", "command": spec.get("command", ""),
                "args": [str(a) for a in spec.get("args", [])],
                "env": {str(k): str(v) for k, v in (spec.get("env") or {}).items()}, "cwd": spec.get("cwd") or "",
            }
        else:
            headers = {str(k): str(v) for k, v in (spec.get("headers") or spec.get("http_headers") or {}).items()}
            token_var = spec.get("bearer_token_env_var")
            if token_var and os.environ.get(token_var):
                headers.setdefault("Authorization", f"Bearer {os.environ[token_var]}")
            servers[name] = {"name": name, "label": entry["name"], "transport": "http",
                             "url": spec.get("url") or spec.get("serverUrl", ""), "headers": headers}
    return list(servers.values())


def for_claude(servers):
    config = {}
    for s in servers:
        if s["transport"] == "stdio":
            config[s["name"]] = {"type": "stdio", "command": s["command"], "args": s["args"], "env": s["env"]}
        else:
            config[s["name"]] = {"type": "http", "url": s["url"], "headers": s["headers"]}
    return {"mcpServers": config}


def for_copilot(servers):
    """Copilot CLI's --additional-mcp-config format: like Claude's, with 'local' servers exposing every tool."""
    config = {}
    for s in servers:
        if s["transport"] == "stdio":
            config[s["name"]] = {"type": "local", "command": shutil.which(s["command"]) or s["command"],
                                 "args": s["args"], "env": s["env"], "tools": s.get("tools") or ["*"]}
        else:
            config[s["name"]] = {"type": "http", "url": s["url"], "headers": s["headers"], "tools": s.get("tools") or ["*"]}
    return {"mcpServers": config}


def for_codex(servers):
    """TOML inline table for `-c mcp_servers=...`. An empty table switches off Codex's own servers."""
    def toml(value):
        if isinstance(value, dict):
            return "{" + ",".join(f"{json.dumps(k, ensure_ascii=False)}={toml(v)}" for k, v in value.items()) + "}"
        if isinstance(value, list):
            return "[" + ",".join(toml(v) for v in value) + "]"
        return json.dumps(value, ensure_ascii=False)

    table = {}
    for s in servers:
        if s["transport"] == "stdio":
            entry = {"command": s["command"], "args": s["args"]}
            if s["env"]:
                entry["env"] = s["env"]
            if s["cwd"]:
                entry["cwd"] = s["cwd"]
        else:
            entry = {"url": s["url"]}
            if s["headers"]:
                entry["http_headers"] = s["headers"]
        if s.get("tools"):
            entry["enabled_tools"] = s["tools"]
        elif s.get("editor"):  # Codex refuses editing tools without a question, and nobody can answer one in a mission
            entry["default_tools_approval_mode"] = "approve"
        table[s["name"]] = entry
    return toml(table)


def for_acp(servers):
    out = []
    for s in servers:
        if s["transport"] == "stdio":
            out.append({"name": s["name"], "command": shutil.which(s["command"]) or s["command"], "args": s["args"],
                        "env": [{"name": k, "value": v} for k, v in s["env"].items()]})
        else:
            out.append({"type": "http", "name": s["name"], "url": s["url"],
                        "headers": [{"name": k, "value": v} for k, v in s["headers"].items()]})
    return out


def add_workspace(vault, name, spec):
    name = name.strip()
    if not name or any(c in name for c in "/\\:\"'"):
        raise ValueError("Give the connector a simple name.")
    clean = {}
    if spec.get("type") == "http" or spec.get("url"):
        if not str(spec.get("url", "")).startswith(("http://", "https://")):
            raise ValueError("Remote connectors need an http(s) URL.")
        clean = {"type": "http", "url": spec["url"]}
        if spec.get("headers"):
            clean["headers"] = {str(k): str(v) for k, v in spec["headers"].items()}
    else:
        if not spec.get("command"):
            raise ValueError("Local connectors need a command, such as npx.")
        clean = {"type": "stdio", "command": spec["command"], "args": [str(a) for a in spec.get("args", [])]}
        if spec.get("env"):
            clean["env"] = {str(k): str(v) for k, v in spec["env"].items()}
    path = vault / ".mcp.json"
    data = _json(path)
    data.setdefault("mcpServers", {})[name] = clean
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def remove_workspace(vault, name):
    path = vault / ".mcp.json"
    data = _json(path)
    if data.get("mcpServers", {}).pop(name, None) is None:
        raise ValueError(f"No workspace connector named {name}.")
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ---------- look or edit ----------

TOOLS_FILE = paths.STATE / "connector-tools.json"
TOOLS_DAYS = 7
_tools_lock = threading.Lock()


def _looks(tools):
    """Tools the server itself marks as read-only. Anything unmarked counts as editing."""
    return [t["name"] for t in tools if t.get("name") and (t.get("annotations") or {}).get("readOnlyHint") is True]


def _fingerprint(spec):
    return hashlib.sha1(json.dumps({k: spec.get(k) for k in ("command", "args", "url", "serverUrl")}, sort_keys=True).encode()).hexdigest()


def look_tools(vault, connector_id):
    """The names of a connector's look-only tools. Asks the server at most once a week. Raises when it can't be asked."""
    spec = next((s for e, s in _specs(vault) if e["id"] == connector_id), None)
    if spec is None:
        raise ValueError("the connector isn't configured any more")
    known = _json(TOOLS_FILE).get(connector_id) or {}
    if known.get("spec") == _fingerprint(spec) and time.time() - known.get("at", 0) < TOOLS_DAYS * 86400:
        return known["look"]
    result = test(vault, connector_id)
    if not result.get("ok"):
        raise ValueError(result.get("error") or "it didn't answer")
    return result["look"]


def _remember_tools(connector_id, spec, result):
    with _tools_lock:
        data = _json(TOOLS_FILE)
        data[connector_id] = {"spec": _fingerprint(spec), "at": time.time(), "look": result["look"]}
        TOOLS_FILE.parent.mkdir(parents=True, exist_ok=True)
        TOOLS_FILE.write_text(json.dumps(data, indent=1), encoding="utf-8")


def for_agent(servers, agent_id, levels=None):
    """What one agent gets. A server with "agents" ({agent: "edit" or "look"}) is cut down to its look-only tools where the
    agent may only look, and left out where it has no access. levels: a job's own, possibly lower, levels by label."""
    result = []
    for server in servers:
        if "agents" not in server:
            result.append(server)
            continue
        level = (levels if levels is not None else {server["label"]: server["agents"].get(agent_id)}).get(server["label"])
        if level == "edit" and server["agents"].get(agent_id) == "edit":
            result.append({**server, "editor": True})
        elif level and agent_id in server["agents"] and server.get("look_tools"):
            result.append({**server, "tools": server["look_tools"]})
    return result


def learn_look_tools(vault, servers):
    """Fill in each server's look-only tools. When a server doesn't mark any, only its editor keeps access. Returns notes."""
    notes = []
    for server in servers:
        shared = "look" in (server.get("agents") or {}).values()  # otherwise only needed to list what was changed
        try:
            server["look_tools"] = look_tools(vault, server["id"])
            problem = "" if server["look_tools"] else "doesn't mark any tool as look-only"
        except Exception as exc:
            problem = f"couldn't be asked ({str(exc)[:160]})"
        if problem and shared:
            server["agents"] = {a: level for a, level in server["agents"].items() if level == "edit"}
            notes.append(f"{server['label']} {problem}, so only its editor may use it.")
    return notes


# ---------- health check ----------

INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                   "clientInfo": {"name": "mission-control", "version": "1.0"}}}


def test(vault, connector_id, timeout=25):
    for entry, spec in _specs(vault):
        if entry["id"] == connector_id:
            started = time.monotonic()
            try:
                if entry["transport"] == "stdio":
                    result = _test_stdio(spec, vault, timeout)
                else:
                    result = _test_http(spec, timeout)
            except Exception as exc:
                result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            result["ms"] = int((time.monotonic() - started) * 1000)
            if result.get("ok") and result.get("tools"):
                _remember_tools(connector_id, spec, result)
            return result
    return {"ok": False, "error": "Connector not found. Refresh the list."}


def _test_stdio(spec, vault, timeout):
    command = spec.get("command", "")
    resolved = shutil.which(command) or command
    env = {**os.environ, **{k: str(v) for k, v in (spec.get("env") or {}).items()}}
    cwd = spec.get("cwd") or str(vault)
    process = subprocess.Popen([resolved, *[str(a) for a in spec.get("args", [])]], cwd=cwd, env=env,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               creationflags=NO_WINDOW)
    lines, errors = [], []

    def pump(stream, sink):
        for raw in iter(stream.readline, b""):
            sink.append(raw.decode("utf-8", "replace"))

    threading.Thread(target=pump, args=(process.stdout, lines), daemon=True).start()
    threading.Thread(target=pump, args=(process.stderr, errors), daemon=True).start()

    def send(message):
        process.stdin.write((json.dumps(message) + "\n").encode())
        process.stdin.flush()

    def wait_for(message_id, deadline):
        seen = 0
        while time.monotonic() < deadline:
            while seen < len(lines):
                line = lines[seen]
                seen += 1
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if message.get("id") == message_id:
                    return message
            if process.poll() is not None and seen >= len(lines):
                raise RuntimeError(("".join(errors).strip()[-400:]) or f"Process exited with code {process.returncode}")
            time.sleep(0.05)
        raise TimeoutError(f"No reply within {timeout}s. First runs of npx packages can take a while; try again.")

    try:
        deadline = time.monotonic() + timeout
        send(INIT)
        init = wait_for(1, deadline)
        if "error" in init:
            return {"ok": False, "error": init["error"].get("message", "initialize failed")}
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tools = wait_for(2, deadline).get("result", {}).get("tools", [])
        info = init.get("result", {}).get("serverInfo", {})
        return {"ok": True, "server": f"{info.get('name', '')} {info.get('version', '')}".strip(),
                "tools": [t.get("name") for t in tools], "look": _looks(tools)}
    finally:
        kill_tree(process)


def _post(url, payload, headers, timeout):
    request = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST", headers={
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream", **headers})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8", "replace")
        session = response.headers.get("Mcp-Session-Id")
    if body.lstrip().startswith("{"):
        return json.loads(body), session
    for line in body.splitlines():  # server-sent events
        if line.startswith("data:"):
            try:
                return json.loads(line[5:].strip()), session
            except json.JSONDecodeError:
                continue
    return {}, session


def _test_http(spec, timeout):
    url = spec.get("url") or spec.get("serverUrl")
    headers = {str(k): str(v) for k, v in (spec.get("headers") or {}).items()}
    try:
        init, session = _post(url, INIT, headers, timeout)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            return {"ok": False, "auth": True, "error": "Reachable — needs sign-in (OAuth) in each agent's app."}
        return {"ok": False, "error": f"HTTP {exc.code}"}
    if session:
        headers["Mcp-Session-Id"] = session
    info = init.get("result", {}).get("serverInfo", {})
    try:
        _post(url, {"jsonrpc": "2.0", "method": "notifications/initialized"}, headers, timeout)
    except (urllib.error.HTTPError, json.JSONDecodeError):
        pass
    try:
        listing, _ = _post(url, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}, headers, timeout)
        tools = listing.get("result", {}).get("tools", [])
    except (urllib.error.HTTPError, json.JSONDecodeError):
        tools = []
    return {"ok": True, "server": f"{info.get('name', '')} {info.get('version', '')}".strip(),
            "tools": [t.get("name") for t in tools], "look": _looks(tools)}
