import base64
from dataclasses import dataclass
from io import BytesIO
import json
from pathlib import Path
import queue
import re
import subprocess
import tempfile
import threading
import time


@dataclass(frozen=True)
class Photo:
    path: Path
    data: bytes

    def encoded(self):
        return base64.b64encode(self.data).decode("ascii")


def load_photo(path):
    path = Path(path)
    return load_photo_bytes(path, path.read_bytes())


def load_photo_bytes(path, raw):
    """Normalize any supported image (bytes) into a JPEG Photo. Used for drag-and-drop uploads."""
    from PIL import Image, ImageOps

    path = Path(path)
    with Image.open(BytesIO(raw)) as source:
        image = ImageOps.exif_transpose(source)
        image.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
        pixels = image.convert("RGBA")
        canvas = Image.new("RGB", pixels.size, "white")
        canvas.paste(pixels, mask=pixels.getchannel("A"))
        data = BytesIO()
        canvas.save(data, "JPEG", quality=94, optimize=True)
    return Photo(path, data.getvalue())


def photo_thumbnail(photo):
    from PIL import Image, ImageTk

    with Image.open(BytesIO(photo.data)) as image:
        image.thumbnail((110, 57), Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(image)


def claude_image_prompt(text, photos):
    blocks = [{"type": "text", "text": text}]
    blocks.extend({
        "type": "image",
        "source": {"type": "base64", "media_type": "image/jpeg", "data": photo.encoded()},
    } for photo in photos)
    message = {"type": "user", "message": {"role": "user", "content": blocks}}
    return json.dumps(message, ensure_ascii=False) + "\n"


READ_ONLY_COMMANDS = {
    "get-childitem", "gci", "ls", "dir", "get-content", "gc", "cat", "type", "select-string", "sls", "rg",
    "findstr", "test-path", "get-item", "gi", "resolve-path", "pwd", "get-location", "measure-object", "measure",
    "sort-object", "select-object", "select", "group-object", "format-list", "fl", "format-table", "ft", "out-string",
    "tree", "head", "tail", "wc", "get-filehash", "split-path", "join-path", "convertfrom-json", "compare-object",
    "write-output", "echo",
}
READ_ONLY_GIT = {"status", "diff", "log", "show", "ls-files", "rev-parse", "blame", "grep", "branch"}
BLOCK_COMMANDS = {"where-object", "where", "?", "foreach-object", "%"}
# Options that make a reading tool run a program or write a file.
UNSAFE_OPTIONS = {"rg": ("--pre", "--hostname-bin"), "git": ("--ou", "--op", "--ex", "-O")}
# Inside { }: only the current item's properties, literals (masked as \x00) and comparisons. No calls, no commands.
BLOCK = re.compile(r"""(?:\s|\x00|\$_(?:\.\w+)*|\$(?:true|false|null)\b|!|\d+(?:\.\d+)?(?:kb|mb|gb)?\b
    |-(?:i|c)?(?:eq|ne|gt|ge|lt|le|like|notlike|match|notmatch|contains|notcontains|in|notin|and|or|not)\b)*""", re.X | re.I)


MAX_REFUSALS = 4  # how often one job may go on after a refused action
REFUSED_PROMPT = """Mission Control refused this action: {action}
It was not run and will not be allowed. Don't try it again in another form. {allowed}
Go on with the job without it, using your file and web tools, and finish with the report you were asked for."""
COMMANDS_ALLOWED = ("Reading is allowed: plain commands that list, read or search files, such as `Get-ChildItem path` or "
                    "`Select-String word file`. Commands that change something, own variables and calls in brackets are not.")


def is_read_only_command(command):
    """True for shell commands that only list, read or search (each part of a pipeline or sequence).

    An allow-list: whatever isn't understood here is refused. Text in quotes is set aside first, so a bracket or `|` in a
    search word is fine. Quotes with `$` or a backtick stay, since PowerShell runs code in them."""
    if not command or re.search(r"[\x00-\x08\x0a-\x1f\u2018-\u201f\u2028\u2029\x85]", command):
        return False  # line breaks, and curly quotes, which PowerShell reads as quotes too
    quoted = []

    def set_aside(match):
        quoted.append(match.group(0)[1:-1])
        return "\x00"

    masked = re.sub(r"'[^']*'|\"[^\"$`]*\"", set_aside, command)
    masked = re.sub(r"(?<=\s)2>\s*\$null(?=\s|$|[|;])", "", masked)
    blocks = re.findall(r"\{([^{}]*)\}", masked)
    if not all(BLOCK.fullmatch(block) for block in blocks):
        return False
    quotes_left = iter(quoted)
    plain = re.sub(r"\{[^{}]*\}", lambda m: "\x01" + "\x00" * m.group(0).count("\x00"), masked)
    parts = re.split(r"\|\||&&|[;|]", plain)
    if any(token in plain for token in "><`$(){}'\"@") or "&" in plain.replace("&&", ""):
        return False
    for part in parts:
        full = re.sub("\x00", lambda m: next(quotes_left), part)  # with the quoted text back in place
        words, options = part.split(), full.split()
        if not words:
            continue
        head = words[0].lower().removesuffix(".exe")
        if head in BLOCK_COMMANDS:  # `ForEach-Object Delete` would call a method, so only the { } form
            if not re.fullmatch(r"\S+\s*\x01\x00*\s*", part.strip()):
                return False
            continue
        if "\x01" in part or any(o.startswith(UNSAFE_OPTIONS.get(head, ())) for o in options if head in UNSAFE_OPTIONS):
            return False
        if head == "git":
            rest = [w for w in words[1:] if w != "--no-pager"]
            if not rest or rest[0].lower() not in READ_ONLY_GIT:
                return False
            if rest[0].lower() == "branch" and any(w not in ("--list", "-a", "-r", "-v", "-vv", "--show-current") for w in rest[1:]):
                return False
        elif head not in READ_ONLY_COMMANDS:
            return False
    return True


def run_antigravity_images(executable, cwd, prompt, photos, stop, timeout, on_text=None,
                           servers=(), model=None, on_activity=None, on_usage=None, mode=None,
                           allow_read_commands=False, tool_limits=None):
    """Run Antigravity over ACP. With `servers` (ACP mcpServers), only calls to those servers are approved.

    tool_limits: {server name: tool names} approves only those tools of that server.
    allow_read_commands: also approve shell commands that only list, read or search (build missions).
    Antigravity ends its turn when any request is denied, so the reply says which command was refused.
    """
    events = queue.Queue()
    allowed = {server["name"] for server in servers}
    refused, said_before = [], [0]  # refused actions; how much of the reply came before the last one
    note = on_activity or (lambda text: None)
    deadline = time.monotonic() + timeout
    reply = []

    def read_messages(stream):
        try:
            for line in stream:
                events.put(line)
        finally:
            events.put(None)

    with tempfile.TemporaryFile() as diagnostics, subprocess.Popen(
        [executable, "acp"], cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=diagnostics, text=True, encoding="utf-8", errors="replace",
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as process:
        threading.Thread(target=read_messages, args=(process.stdout,), daemon=True).start()

        def send(message):
            process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False) + "\n")
            process.stdin.flush()

        def call(number, method, params):
            send({"id": number, "method": method, "params": params})
            while not stop.is_set() and time.monotonic() < deadline:
                try:
                    line = events.get(timeout=0.25)
                except queue.Empty:
                    continue
                if line is None:
                    diagnostics.seek(0)
                    details = diagnostics.read().decode("utf-8", "replace").strip()[-700:]
                    raise ValueError(details or "Antigravity closed its photo session unexpectedly.")
                message = json.loads(line)
                if message.get("method") == "session/update":
                    update = message.get("params", {}).get("update", {})
                    content = update.get("content", {})
                    kind = update.get("sessionUpdate")
                    if kind == "agent_message_chunk" and content.get("type") == "text":
                        reply.append(content["text"])
                        if on_text:
                            on_text(content["text"])
                    elif kind == "tool_call":
                        note(f"Tool · {update.get('title') or update.get('name', 'tool')}")
                    elif kind == "tool_call_update" and update.get("status") in ("completed", "failed"):
                        note(f"Tool {update.get('status')} · {update.get('title') or update.get('name', '')}")
                elif "method" in message and "id" in message:
                    if message["method"] == "session/request_permission":
                        params = message.get("params", {})
                        tool = params.get("toolCall", {})
                        target = (tool.get("rawInput") or tool.get("args") or {}).get("ServerName")
                        allow = next((o for o in params.get("options", []) if o.get("kind") == "allow_once"), None)
                        command_line = str((tool.get("rawInput") or tool.get("args") or {}).get("CommandLine") or "")
                        tool_name = (tool.get("rawInput") or tool.get("args") or {}).get("ToolName")
                        limit = (tool_limits or {}).get(target)
                        if (tool.get("name") == "call_mcp_tool" and target in allowed and allow
                                and (limit is None or tool_name in limit)):
                            note(f"Approved connector call · {target}.{(tool.get('rawInput') or {}).get('ToolName', '')}")
                            send({"id": message["id"], "result": {"outcome": {"outcome": "selected",
                                                                             "optionId": allow["optionId"]}}})
                        elif (allow_read_commands and allow and tool.get("name") == "run_command"
                              and is_read_only_command(command_line)):
                            note(f"Approved read-only command · {command_line[:160]}")
                            send({"id": message["id"], "result": {"outcome": {"outcome": "selected",
                                                                             "optionId": allow["optionId"]}}})
                        else:
                            said_before[0] = len(reply)
                            refused.append(command_line or tool.get("title") or tool.get("name", "action"))
                            # Reject just this call so the agent continues; "cancelled" would end the whole turn.
                            reject = next((o for o in params.get("options", []) if o.get("kind") == "reject_once"),
                                          None) or next((o for o in params.get("options", [])
                                                         if str(o.get("kind", "")).startswith("reject")), None)
                            note(f"Refused · {tool.get('title') or tool.get('name', 'action')}")
                            outcome = ({"outcome": "selected", "optionId": reject["optionId"]} if reject
                                       else {"outcome": "cancelled"})
                            send({"id": message["id"], "result": {"outcome": outcome}})
                    else:
                        send({"id": message["id"], "error": {"code": -32601, "message": "Method not supported"}})
                elif message.get("id") == number:
                    if "error" in message:
                        raise ValueError(message["error"].get("message", "Antigravity rejected the request."))
                    return message["result"]
            if stop.is_set():
                raise InterruptedError
            raise TimeoutError

        try:
            initialized = call(1, "initialize", {"protocolVersion": 1, "clientCapabilities": {}})
            if photos and not initialized.get("agentCapabilities", {}).get("promptCapabilities", {}).get("image"):
                return "Failed", "This Antigravity CLI does not advertise image input."
            session = call(2, "session/new", {"cwd": str(cwd), "mcpServers": list(servers)})
            session_id = session["sessionId"]
            # "plan" stops before any tool call; "default" asks us first, and we approve only chosen connectors.
            call(3, "session/set_mode", {"sessionId": session_id, "modeId": mode or ("default" if servers else "plan")})
            if model:
                try:
                    call(5, "session/set_model", {"sessionId": session_id, "modelId": model})
                    note(f"Model · {model}")
                except ValueError as exc:
                    note(f"Could not switch model ({exc}); using the default")
            blocks = [{"type": "text", "text": prompt}]
            blocks.extend({"type": "image", "mimeType": "image/jpeg", "data": photo.encoded()} for photo in photos)
            result = call(4, "session/prompt", {"sessionId": session_id, "prompt": blocks})
            if on_usage and result.get("usage"):
                on_usage(result["usage"])
            # Antigravity ends its turn when an action is refused. The refusal stands; the job goes on without that action.
            for attempt in range(MAX_REFUSALS):
                if not refused or (result.get("stopReason") == "end_turn" and "".join(reply[said_before[0]:]).strip()):
                    break  # nothing refused, or it went on by itself
                note("Told Antigravity to go on without the refused action")
                last, refused[:] = refused[-1], []
                result = call(6 + attempt, "session/prompt", {"sessionId": session_id, "prompt": [
                    {"type": "text", "text": REFUSED_PROMPT.format(action=last[:300], allowed=(
                        COMMANDS_ALLOWED if allow_read_commands else "Commands are not allowed at all."))}]})
                if on_usage and result.get("usage"):
                    on_usage(result["usage"])
                if not refused and not "".join(reply).strip():
                    refused.append(last)  # for the message below
            answer = "".join(reply).strip()
            if result.get("stopReason") == "end_turn" and answer:
                return "Done", answer
            if refused and not answer:
                return "Failed", (f"Antigravity stopped after Mission Control refused this action: `{refused[-1][:300]}`. "
                                  "Only file reads, edits and read-only commands are allowed in build missions.")
            return "Failed", answer or f"Antigravity ended the photo session with {result.get('stopReason')}."
        except InterruptedError:
            return "Stopped", "The run was stopped from the launcher."
        except TimeoutError:
            return "Timed out", f"Antigravity exceeded {timeout // 60} minutes."
        except (BrokenPipeError, KeyError, ValueError) as exc:
            return "Failed", str(exc)
        finally:
            if process.poll() is None:
                process.kill()
