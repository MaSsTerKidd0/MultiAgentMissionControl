"""Build the Mission Control app folder and its Windows installer.

    python packaging/build.py             app folder, installer and checksums in dist/
    python packaging/build.py --app-only  skip the installer

Only files that Git tracks are used, copied to a clean folder first, so nothing private from a working folder (.env,
settings, missions, your own Memory.md) can end up in a release. The result is scanned again before it is packed.
Needs: pip install pyinstaller pillow, and Inno Setup 6 for the installer.
"""
import argparse
import getpass
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK, DIST = ROOT / "build", ROOT / "dist"
APP = "Mission Control"
# tracked file or folder -> where a new user gets it, inside the starter notes
STARTER = {"packaging/starter": ".", "Templates": "Templates", "Skills": "Skills", ".claude/skills": ".claude/skills",
           ".agents/skills": ".agents/skills", "Task Board.base": "Task Board.base", "AGENTS.md": "AGENTS.md",
           "CLAUDE.md": "CLAUDE.md", "GUIDE.md": "Guide.md"}
SECRETS = re.compile(rb"sk-(?:ant-|proj-)[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9]{32,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}"
                     rb"|AIza[0-9A-Za-z_-]{35}|GOCSPX-[\w-]{20,}|xox[abprs]-[\w-]{10,}|AKIA[0-9A-Z]{16}"
                     rb"|-----BEGIN [A-Z ]*PRIVATE KEY-----\s+[A-Za-z0-9+/=]{40}")
PRIVATE_NAMES = re.compile(r"(^|/)(\.env|\.mcp\.json|settings(\.local)?\.json|repos\.json|server\.log|credentials[^/]*\.json)$"
                           r"|(^|/)(Missions|Projects|Images|Tasks|\.mission-control|\.git)/", re.I)


def version():
    return re.search(r'__version__ = "([^"]+)"', (ROOT / "mission_control" / "__init__.py").read_text("utf-8")).group(1)


def tracked():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True).stdout
    return [name for name in out.decode("utf-8").split("\0") if name]


def stage(files):
    """Copy the tracked files. Stops when app files are not tracked yet: they would silently be missing."""
    missing = [p.relative_to(ROOT).as_posix() for p in (ROOT / "mission_control").rglob("*")
               if p.is_file() and "__pycache__" not in p.parts and p.relative_to(ROOT).as_posix() not in files]
    if missing:
        raise SystemExit("Git doesn't track these app files yet. Add them first:\n  " + "\n  ".join(missing))
    source, starter = WORK / "source", WORK / "starter"
    for name in files:
        if name.startswith(("mission_control/", "docs/releases/")) or name in ("mission_photos.py", "Mission Control.pyw", ".env.example", "GUIDE.md", "LICENSE"):
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        for prefix, place in STARTER.items():
            if name == prefix or name.startswith(prefix + "/"):
                target = starter / place / name[len(prefix):].lstrip("/") if name != prefix else starter / place
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
    return source, starter


def build_app(source, starter, number):
    parts = ", ".join((number.split(".") + ["0"] * 4)[:4])
    text = lambda key, value: f"StringStruct('{key}', '{value}')"
    info = WORK / "version.txt"
    info.write_text(f"VSVersionInfo(ffi=FixedFileInfo(filevers=({parts}), prodvers=({parts})), kids=[StringFileInfo([StringTable("
                    f"'040904B0', [{text('ProductName', APP)}, {text('FileDescription', APP)}, {text('FileVersion', number)}, "
                    f"{text('ProductVersion', number)}, {text('OriginalFilename', APP + '.exe')}])]), "
                    "VarFileInfo([VarStruct('Translation', [1033, 1200])])])", encoding="utf-8")
    if not (source / "docs" / "releases" / f"v{number}.md").is_file():
        raise SystemExit(f"Write the release notes first: docs/releases/v{number}.md")
    data = [(source / "mission_control" / "web", "mission_control/web"), (starter, "starter"), (source / ".env.example", "."),
            (source / "GUIDE.md", "."), (source / "LICENSE", "."), (source / "docs" / "releases", "docs/releases")]
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onedir", "--log-level", "WARN",
               "--name", APP, "--contents-directory", f"app-{number}", "--icon", str(source / "mission_control/web/icon.ico"), "--version-file", str(info),
               "--paths", str(source), "--distpath", str(DIST), "--workpath", str(WORK / "pyinstaller"), "--specpath", str(WORK)]
    for path, place in data:
        command += ["--add-data", f"{path}{os.pathsep}{place}"]
    for module in ("tkinter", "numpy", "pytest", "setuptools", "pip"):
        command += ["--exclude-module", module]
    subprocess.run([*command, str(source / "Mission Control.pyw")], check=True, cwd=WORK)
    return DIST / APP


def check(folder):
    """Stop the build when something private is in the result."""
    user = getpass.getuser()
    home = [form for text in {str(Path.home()), Path.home().as_posix(), str(ROOT)} for form in
            (text.encode("utf-8"), text.replace("\\", "\\\\").encode("utf-8"), text.encode("utf-16-le"))]
    problems, count = [], 0
    for path in (p for p in folder.rglob("*") if p.is_file()):
        count += 1
        name, data = path.relative_to(folder).as_posix(), path.read_bytes()
        if PRIVATE_NAMES.search(name):
            problems.append(f"private file: {name}")
        if SECRETS.search(data):
            problems.append(f"looks like a key: {name}")
        if any(text in data for text in home):
            problems.append(f"path of this PC ({user}): {name}")
    if problems:
        raise SystemExit("Not releasing this build:\n  " + "\n  ".join(problems))
    print(f"Checked {count} files: no keys, private files or paths of this PC.")


def compiler():
    places = [os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""),
              os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")]
    found = [Path(p) / "Inno Setup 6" / "ISCC.exe" for p in places if p]
    return shutil.which("ISCC.exe") or next((str(p) for p in found if p.is_file()), None)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--app-only", action="store_true")
    args = parser.parse_args()
    number = version()
    for folder in (WORK, DIST):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir()
    source, starter = stage(tracked())
    app = build_app(source, starter, number)
    check(app)
    if args.app_only:
        return print("App folder:", app)
    iscc = compiler()
    if not iscc:
        raise SystemExit("Inno Setup 6 is missing. Install it with: winget install JRSoftware.InnoSetup")
    subprocess.run([iscc, "/Qp", f"/DAppVersion={number}", f"/DAppFolder={app}", f"/DOutFolder={DIST}",
                    str(ROOT / "packaging" / "installer.iss")], check=True)
    setup = DIST / f"MissionControl-Setup-{number}.exe"
    digest = hashlib.sha256(setup.read_bytes()).hexdigest()
    (DIST / "SHA256SUMS.txt").write_text(f"{digest}  {setup.name}\n", encoding="ascii", newline="\n")
    print(f"{setup.name}: {setup.stat().st_size / 1e6:.1f} MB\nSHA-256 {digest}")


if __name__ == "__main__":
    main()
