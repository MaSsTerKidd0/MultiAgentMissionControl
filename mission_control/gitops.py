"""Git operations for the Git screen and for build missions (one worktree + branch per agent)."""
import json
import os
import re
import shutil
import subprocess
import webbrowser
from pathlib import Path
from urllib.parse import quote

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
GIT = shutil.which("git.exe") or shutil.which("git") or "git"
MAX_DIFF = 400_000


class GitError(ValueError):
    pass


def git(repo, *args, check=True, timeout=60, input=None):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C.UTF-8"}
    try:
        out = subprocess.run([GIT, "-C", str(repo), "-c", "core.quotepath=false", *args], capture_output=True,
                             timeout=timeout, creationflags=NO_WINDOW, env=env, input=input)
    except subprocess.TimeoutExpired:
        raise GitError(f"git {args[0]} timed out after {timeout}s")
    stdout = out.stdout.decode("utf-8", "replace")
    if check and out.returncode:
        message = (out.stderr.decode("utf-8", "replace").strip() or stdout.strip() or f"git {args[0]} failed")
        raise GitError(message[-1200:])
    return stdout


# ---------------- repo registry ----------------

def _registry(vault):
    return vault / ".mission-control" / "repos.json"


def list_repos(vault):
    try:
        repos = json.loads(_registry(vault).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        repos = []
    return [r for r in repos if Path(r["path"]).is_dir()]


def add_repo(vault, path):
    path = Path(path.strip().strip('"')).expanduser()
    if not path.is_dir():
        raise GitError(f"Folder not found: {path}")
    top = Path(git(path, "rev-parse", "--show-toplevel").strip())
    repos = [r for r in list_repos(vault) if Path(r["path"]).resolve() != top.resolve()]
    repos.insert(0, {"path": str(top), "name": top.name})
    _registry(vault).parent.mkdir(exist_ok=True)
    _registry(vault).write_text(json.dumps(repos, indent=2, ensure_ascii=False), encoding="utf-8")
    return repos


def remove_repo(vault, path):
    repos = [r for r in list_repos(vault) if r["path"] != path]
    _registry(vault).write_text(json.dumps(repos, indent=2, ensure_ascii=False), encoding="utf-8")
    return repos


def discover(limit=40):
    """Find Git repos in the usual places (Desktop, Documents, source, code, projects), a few levels deep."""
    home = Path.home()
    roots = [home / n for n in ("Desktop", "Documents", "source", "code", "projects", "dev", "repos")]
    found, skip = [], {"node_modules", ".venv", "venv", "AppData", "Library", "target", "dist", "build"}
    def walk(folder, depth):
        if len(found) >= limit or depth > 4:
            return
        try:
            entries = list(os.scandir(folder))
        except OSError:
            return
        if any(e.name == ".git" for e in entries):
            found.append(str(folder))
            return
        for entry in entries:
            if entry.is_dir(follow_symlinks=False) and not entry.name.startswith(".") and entry.name not in skip:
                walk(entry.path, depth + 1)
    for root in roots:
        if root.is_dir():
            walk(root, 0)
    return found


def checked(vault, repo):
    """Only operate on repos the user registered (or worktrees of them)."""
    target = Path(repo).resolve()
    for r in list_repos(vault):
        if Path(r["path"]).resolve() == target:
            return target
    for wt in mission_worktree_root(vault).glob("*/*"):
        if wt.resolve() == target:
            return target
    raise GitError("Add this repository on the Git screen first.")


# ---------------- status ----------------

def github_slug(url):
    m = re.search(r"github\.com[:/](.+?)/(.+?)(?:\.git)?/?$", url or "")
    return f"{m.group(1)}/{m.group(2)}" if m else None


def status(repo):
    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD", check=False).strip() or "(no commits)"
    upstream = git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", check=False).strip()
    ahead = behind = 0
    if upstream and "fatal" not in upstream:
        counts = git(repo, "rev-list", "--left-right", "--count", "@{u}...HEAD", check=False).split()
        if len(counts) == 2:
            behind, ahead = int(counts[0]), int(counts[1])
    else:
        upstream = ""
    files = []
    raw = git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    parts = raw.split("\0")
    i = 0
    while i < len(parts):
        entry = parts[i]
        i += 1
        if len(entry) < 4:
            continue
        x, y, path = entry[0], entry[1], entry[3:]
        orig = None
        if x in "RC":
            orig = parts[i]
            i += 1
        files.append({"path": path, "orig": orig, "index": x, "work": y,
                      "staged": x not in " ?", "unstaged": y != " " or x == "?", "untracked": x == "?"})
    remotes = {}
    for line in git(repo, "remote", "-v", check=False).splitlines():
        bits = line.split()
        if len(bits) >= 2:
            remotes[bits[0]] = bits[1]
    origin = remotes.get("origin") or next(iter(remotes.values()), "")
    return {"path": str(repo), "name": Path(repo).name, "branch": branch, "upstream": upstream, "ahead": ahead,
            "behind": behind, "files": files, "remotes": remotes, "github": github_slug(origin),
            "clean": not files}


def log(repo, limit=60, ref="HEAD"):
    sep, end = "\x1f", "\x1e"
    out = git(repo, "log", f"-n{limit}", ref, f"--pretty=format:%H{sep}%h{sep}%an{sep}%ar{sep}%s{sep}%D{end}", check=False)
    commits = []
    for chunk in out.split(end):
        bits = chunk.strip("\n").split(sep)
        if len(bits) == 6:
            commits.append(dict(zip(("sha", "short", "author", "when", "subject", "refs"), bits)))
    return commits


def branches(repo):
    sep = "\x1f"
    out = git(repo, "for-each-ref", "refs/heads", "--sort=-committerdate",
              f"--format=%(refname:short){sep}%(objectname:short){sep}%(committerdate:relative){sep}%(upstream:short){sep}%(HEAD)")
    result = []
    for line in out.splitlines():
        bits = line.split(sep)
        if len(bits) == 5:
            result.append({"name": bits[0], "sha": bits[1], "when": bits[2], "upstream": bits[3], "current": bits[4] == "*"})
    return result


def summary(repo):
    """Where a project's repo stands: branch, sync, uncommitted files, agent branches not merged yet."""
    st = status(repo)
    pending = []
    sep = "\x1f"
    out = git(repo, "for-each-ref", "refs/heads/mc", "--sort=-committerdate", "--no-merged", "HEAD",
              f"--format=%(refname:short){sep}%(committerdate:relative){sep}%(contents:subject)", check=False)
    for line in out.splitlines():
        bits = line.split(sep)
        if len(bits) == 3:
            pending.append({"name": bits[0], "when": bits[1], "subject": bits[2]})
    last = git(repo, "log", "-1", "--format=%h\x1f%s\x1f%cr", check=False).strip().split("\x1f")
    return {"branch": st["branch"], "upstream": st["upstream"], "ahead": st["ahead"], "behind": st["behind"],
            "changes": len(st["files"]), "github": st.get("github"), "pending": pending,
            "last": {"sha": last[0], "subject": last[1], "when": last[2]} if len(last) == 3 else None}


def worktrees(repo):
    result, current = [], {}
    for line in git(repo, "worktree", "list", "--porcelain").splitlines() + [""]:
        if not line:
            if current:
                result.append(current)
            current = {}
        elif line.startswith("worktree "):
            current["path"] = str(Path(line[9:]))
        elif line.startswith("branch "):
            current["branch"] = line[7:].replace("refs/heads/", "")
        elif line.startswith("HEAD "):
            current["sha"] = line[5:12]
    return result


# ---------------- diffs ----------------

def _clip(text):
    return text if len(text) <= MAX_DIFF else text[:MAX_DIFF] + "\n… diff truncated …\n"


def file_diff(repo, path, staged=False, untracked=False):
    if untracked:
        out = git(repo, "diff", "--no-index", "--", os.devnull, path, check=False)
    else:
        out = git(repo, "diff", *(["--cached"] if staged else []), "--", path)
    return _clip(out)


def commit_diff(repo, sha):
    if not re.fullmatch(r"[0-9a-fA-F]{4,40}", sha):
        raise GitError("Bad commit id")
    return _clip(git(repo, "show", "--stat", "--patch", "--format=commit %H%nAuthor: %an <%ae>%nDate:   %ad%n%n    %s%n%n%b", sha))


def range_diff(repo, base, branch):
    return _clip(git(repo, "diff", f"{base}...{branch}"))


def diffstat(repo, base, branch):
    out = git(repo, "diff", "--shortstat", f"{base}...{branch}", check=False)
    nums = {k: int(v) for v, k in re.findall(r"(\d+) (file|insertion|deletion)", out)}
    return {"files": nums.get("file", 0), "insertions": nums.get("insertion", 0), "deletions": nums.get("deletion", 0)}


# ---------------- actions ----------------

def _safe_paths(paths):
    paths = [p for p in paths if p and not p.startswith("-")]
    if not paths:
        raise GitError("No files selected.")
    return paths


def stage(repo, paths):
    git(repo, "add", "--", *_safe_paths(paths))


def unstage(repo, paths):
    git(repo, "restore", "--staged", "--", *_safe_paths(paths))


def discard(repo, paths, untracked=False):
    paths = _safe_paths(paths)
    if untracked:
        git(repo, "clean", "-f", "--", *paths)
    else:
        git(repo, "restore", "--", *paths)


def commit(repo, message, stage_all=False):
    if not message.strip():
        raise GitError("Write a commit message.")
    if stage_all:
        git(repo, "add", "-A")
    return git(repo, "commit", "-F", "-", input=message.encode("utf-8")).strip()


def checkout(repo, name, create=False):
    if not re.fullmatch(r"[\w./-]+", name) or name.startswith("-"):
        raise GitError("Use letters, numbers, dots, dashes and slashes in branch names.")
    return git(repo, "switch", *(["-c"] if create else []), name).strip()


def fetch(repo):
    return git(repo, "fetch", "--all", "--prune", timeout=180)


def pull(repo):
    return git(repo, "pull", "--ff-only", timeout=180)


def push(repo, branch=None):
    branch = branch or git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    has_upstream = git(repo, "rev-parse", "--abbrev-ref", f"{branch}@{{u}}", check=False).strip()
    if has_upstream and "fatal" not in has_upstream:
        return git(repo, "push", "origin", branch, timeout=180)
    return git(repo, "push", "-u", "origin", branch, timeout=180)


def open_in_editor(path):
    code = shutil.which("code.cmd") or shutil.which("code")
    if code:
        subprocess.Popen([code, str(path)], creationflags=NO_WINDOW)
    else:
        os.startfile(path)


# ---------------- GitHub ----------------

def gh_available():
    return bool(shutil.which("gh.exe") or shutil.which("gh"))


def open_pull_request(repo, branch, base, title, body):
    """Use the GitHub CLI when installed; otherwise open GitHub's compare page so the user finishes it there."""
    slug = status(repo)["github"]
    if not slug:
        raise GitError("This repository has no GitHub remote named origin.")
    push(repo, branch)
    if gh_available():
        out = subprocess.run([shutil.which("gh.exe") or "gh", "pr", "create", "--head", branch, "--base", base,
                              "--title", title, "--body-file", "-"], cwd=repo, input=body.encode("utf-8"),
                             capture_output=True, timeout=120, creationflags=NO_WINDOW)
        if out.returncode == 0:
            url = out.stdout.decode().strip().splitlines()[-1]
            webbrowser.open(url)
            return {"url": url, "via": "gh"}
    url = f"https://github.com/{slug}/compare/{quote(base)}...{quote(branch)}?expand=1&title={quote(title[:200])}"
    webbrowser.open(url)
    return {"url": url, "via": "browser"}


def open_issue(repo, title):
    slug = status(repo)["github"]
    if not slug:
        raise GitError("This repository has no GitHub remote named origin.")
    url = f"https://github.com/{slug}/issues/new?title={quote(title[:200])}"
    webbrowser.open(url)
    return {"url": url}


# ---------------- build-mission worktrees ----------------

def mission_worktree_root(vault):
    return vault / ".mission-control" / "worktrees"


def create_agent_worktree(vault, repo, run_id, agent_id):
    """New worktree on branch mc/<run>-<agent>, started from the repo's current HEAD commit."""
    base_sha = git(repo, "rev-parse", "HEAD").strip()
    base_branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    branch = f"mc/{run_id}-{agent_id}"
    path = mission_worktree_root(vault) / Path(repo).name / f"{run_id}-{agent_id}"
    path.parent.mkdir(parents=True, exist_ok=True)
    git(repo, "worktree", "add", "-b", branch, str(path), base_sha, timeout=180)
    return {"repo": str(repo), "path": str(path), "branch": branch, "base": base_sha, "baseBranch": base_branch}


def commit_agent_work(info, message):
    """Commit whatever the agent changed in its worktree. Returns the diffstat against the base commit."""
    path = info["path"]
    git(path, "add", "-A")
    if git(path, "status", "--porcelain").strip():
        git(path, "-c", "user.name=Mission Control", "-c", "user.email=mission-control@localhost",
            "commit", "-q", "-F", "-", input=message.encode("utf-8"), check=False)
    stats = diffstat(info["repo"], info["base"], info["branch"])
    stats["commits"] = int(git(info["repo"], "rev-list", "--count", f"{info['base']}..{info['branch']}", check=False).strip() or 0)
    return stats


def merge_branch(repo, branch, message):
    if git(repo, "status", "--porcelain", "--untracked-files=no").strip():
        raise GitError("Commit or stash your changes in the repository before merging.")
    return git(repo, "merge", "--no-ff", "-m", message, branch).strip()


def remove_agent_worktree(repo, path, branch):
    git(repo, "worktree", "remove", "--force", path, check=False)
    git(repo, "worktree", "prune", check=False)
    if branch.startswith("mc/"):
        git(repo, "branch", "-D", branch, check=False)
    if Path(path).exists():
        shutil.rmtree(path, ignore_errors=True)
