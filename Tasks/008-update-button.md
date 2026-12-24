---
status: review
owner: claude
reviewer: user
---

# Update button

## Goal

The installed app tells about a newer version and installs it when the user clicks, following the user's plan of 2026-12-24.

## Scope

`mission_control/update.py`, `app.py`, `server.py`, `settings.py`, `web/update.js`, `web/index.html`, `web/profile.js`, `packaging/installer.iss`, `packaging/build.py`.

## Handoff

- Check: at the start and once a day, quiet when it fails, with new tries after 1, 5 and 15 minutes. Versions are compared as numbers. Pre-releases count, drafts don't.
- Download: only from this repository's releases, HTTPS, redirects only to GitHub. The SHA-256 has to match `SHA256SUMS.txt` and GitHub's own digest.
- Install: the app starts the installer with `/UPDATE=1` and closes. The installer waits for that, installs and opens the app with the same arguments. The open window connects again by itself.
- Each version has its own `app-<version>` folder and the exe is replaced last, so a broken update leaves the old version working. It opens again and says so.
- `RedirectionGuard=no` in the installer: programs that setup starts inherit that guard and then can't follow folder links, which broke agents and skills after an update.
- **What's new** (`whatsnew.py`): opens once after an update, from the New and Fixed parts of `docs/releases/`, which ship with the app. It covers skipped versions, stays away on a first install, and can be opened again in Profile. The build stops when the notes for its version are missing.
- `build.py` now stops when an app file isn't tracked by Git yet.
- Verified: bad cases (wrong checksum, cut-off download, other addresses, too many requests, no internet, a mission running). Full updates between two installed test versions, one failing update, 0.0.1 to a newer version by hand, and a real download from GitHub.
- Not verified: a second PC, and other virus scanners.

## Review
