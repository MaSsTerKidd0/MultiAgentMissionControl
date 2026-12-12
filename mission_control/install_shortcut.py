"""Create the app icon and a Desktop + Start-menu shortcut for Mission Control.

Run once:  python mission_control\\install_shortcut.py
"""
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / "mission_control" / "web" / "icon.ico"


def draw_icon(size=256):
    scale = 4
    big = size * scale
    gradient = Image.new("RGBA", (big, big))
    top, bottom = (157, 140, 255), (91, 140, 255)
    px = gradient.load()
    for y in range(big):
        for x in range(big):
            t = (x + y) / (2 * big)
            px[x, y] = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)) + (255,)
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, big - 1, big - 1), radius=int(big * 0.23), fill=255)
    icon = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    icon.paste(gradient, mask=mask)
    d = ImageDraw.Draw(icon)
    u = big / 64
    white = (255, 255, 255, 255)
    for (x1, y1, x2, y2) in [(32, 25, 32, 14), (26, 36, 16.5, 41.5), (38, 36, 47.5, 41.5)]:
        d.line((x1 * u, y1 * u, x2 * u, y2 * u), fill=white, width=int(4 * u))
    for (cx, cy, r) in [(32, 32, 7), (32, 12, 5), (14.5, 42.5, 5), (49.5, 42.5, 5)]:
        d.ellipse(((cx - r) * u, (cy - r) * u, (cx + r) * u, (cy + r) * u), fill=white)
    return icon.resize((size, size), Image.Resampling.LANCZOS)


def make_shortcut(link, target, arguments, workdir, icon):
    script = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:MC_LINK);"
        "$s.TargetPath=$env:MC_TARGET;$s.Arguments=$env:MC_ARGS;$s.WorkingDirectory=$env:MC_DIR;"
        "$s.IconLocation=$env:MC_ICON;$s.Description='Run Codex, Claude Code and Antigravity together';$s.Save()"
    )
    env = {**os.environ, "MC_LINK": str(link), "MC_TARGET": str(target), "MC_ARGS": arguments,
           "MC_DIR": str(workdir), "MC_ICON": f"{icon},0"}
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], env=env, check=True)


def folder(name):
    out = subprocess.run(["powershell", "-NoProfile", "-Command", f"[Environment]::GetFolderPath('{name}')"],
                         capture_output=True, text=True, encoding="utf-8", check=True)
    return Path(out.stdout.strip())


def main():
    draw_icon().save(ICON, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.is_file():
        pythonw = Path(sys.executable)
    launcher = ROOT / "Mission Control.pyw"
    targets = [folder("Desktop") / "Mission Control.lnk",
               folder("Programs") / "Mission Control.lnk"]
    for link in targets:
        make_shortcut(link, pythonw, f'"{launcher}"', ROOT, ICON)
        print("Created", link)


if __name__ == "__main__":
    main()
