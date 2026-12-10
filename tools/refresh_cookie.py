"""Refresh the PB_COOKIE GitHub secret by logging in to the ProjectBetter portal
in a real browser window on this PC.

You log in yourself (so the portal's invisible reCAPTCHA works as normal); this
script then reads the session cookie from that window, encrypts it, writes it to
the repo's PB_COOKIE secret, starts a test run and closes the "PB_COOKIE expired"
issue.

  pythonw refresh_cookie.py           refresh now (desktop shortcut)
  pythonw refresh_cookie.py --check   only if the repo has an open "PB_COOKIE expired"
                                      issue (run every 15 min by a scheduled task)

Installed by setup-cookie-refresh.ps1. Uses the GitHub token stored (DPAPI-encrypted)
by setup-windows-trigger.ps1; it needs Actions + Secrets (and optionally Issues)
read/write on brettesler-ext/gym-attendance.
"""
import argparse
import base64
import ctypes
import json
import os
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

REPO = "brettesler-ext/gym-attendance"
PORTAL = "https://member.projectbetter.com.au/"
LIVE_API = PORTAL + "membership/live-active-members"
COOKIE_NAME = "project_better_session"
ISSUE_TITLE = "PB_COOKIE expired"

DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "GymAttendance"
LOG = DIR / "refresh.log"
SNOOZE = DIR / "refresh_snooze.txt"
PROFILE = DIR / "browser-profile"     # dedicated profile: your normal browser is untouched
LOGIN_TIMEOUT = 5 * 60                # seconds to wait for you to log in
SNOOZE_HOURS = 2                      # after an ignored/closed window, don't pop up again for this long
NO_WINDOW = 0x08000000                # CREATE_NO_WINDOW


def log(msg: str) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}\n")
    lines = LOG.read_text(encoding="utf-8").splitlines()
    if len(lines) > 500:
        LOG.write_text("\n".join(lines[-200:]) + "\n", encoding="utf-8")


def popup(text: str, error: bool = False) -> None:
    # MB_OK | MB_ICONINFORMATION/ERROR | MB_TOPMOST | MB_SETFOREGROUND
    flags = (0x10 if error else 0x40) | 0x40000 | 0x10000
    try:
        ctypes.windll.user32.MessageBoxW(0, text, "Gym attendance", flags)
    except Exception:
        print(text)


def github_token() -> str:
    token_file = DIR / "token.txt"
    if not token_file.exists():
        raise RuntimeError("No stored GitHub token. Run setup-windows-trigger.ps1 first.")
    ps = ("[System.Net.NetworkCredential]::new('', (Get-Content -LiteralPath '{}' | "
          "ConvertTo-SecureString)).Password").format(str(token_file).replace("'", "''"))
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                         capture_output=True, text=True, creationflags=NO_WINDOW)
    token = out.stdout.strip()
    if out.returncode != 0 or not token:
        raise RuntimeError("Couldn't decrypt the stored GitHub token: " + out.stderr.strip())
    return token


def gh(method: str, path: str, token: str, body=None):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "gym-attendance-refresh"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, None


def expiry_issues(token: str) -> list:
    status, data = gh("GET", "/issues?state=open&per_page=50", token)
    if status != 200 or not isinstance(data, list):
        raise RuntimeError(f"Couldn't read repo issues (HTTP {status})")
    return [i for i in data if i.get("title", "").startswith(ISSUE_TITLE) and "pull_request" not in i]


def snoozed() -> bool:
    try:
        return float(SNOOZE.read_text()) > time.time()
    except Exception:
        return False


def capture_cookie() -> str | None:
    """Open the portal in a visible browser and wait until the session works."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        kw = dict(user_data_dir=str(PROFILE), headless=False, no_viewport=True,
                  args=["--window-size=560,820"])
        ctx = None
        for channel in ("chrome", "msedge", None):   # installed Chrome, else Edge, else bundled
            try:
                ctx = p.chromium.launch_persistent_context(channel=channel, **kw) if channel \
                    else p.chromium.launch_persistent_context(**kw)
                break
            except Exception as e:
                log(f"Browser '{channel or 'bundled'}' unavailable: {e.__class__.__name__}")
        if ctx is None:
            raise RuntimeError("No browser could be started (Chrome, Edge or Playwright Chromium).")

        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(PORTAL)
        page.bring_to_front()
        deadline = time.time() + LOGIN_TIMEOUT
        try:
            while time.time() < deadline:
                if not ctx.pages:          # you closed the window
                    return None
                cookie = next((c for c in ctx.cookies(PORTAL) if c["name"] == COOKIE_NAME), None)
                if cookie:
                    # A guest session has this cookie too, so prove it's logged in.
                    r = ctx.request.get(LIVE_API, fail_on_status_code=False, headers={
                        "Accept": "application/json", "X-Requested-With": "XMLHttpRequest"})
                    if r.status == 200:
                        try:
                            if isinstance(r.json(), list):
                                # re-read: the value is re-issued on every response
                                cookie = next(c for c in ctx.cookies(PORTAL) if c["name"] == COOKIE_NAME)
                                return cookie["value"]
                        except Exception:
                            pass
                time.sleep(2)
            return None
        finally:
            try:
                ctx.close()   # closes the window WITHOUT logging out, so the session stays valid
            except Exception:
                pass


def set_secret(token: str, cookie_value: str) -> None:
    from nacl import encoding, public

    status, key = gh("GET", "/actions/secrets/public-key", token)
    if status != 200:
        raise RuntimeError(f"Couldn't read the repo's secret key (HTTP {status}). "
                           "Does the GitHub token have 'Secrets: Read and write'?")
    box = public.SealedBox(public.PublicKey(key["key"].encode(), encoding.Base64Encoder()))
    encrypted = base64.b64encode(box.encrypt(f"{COOKIE_NAME}={cookie_value}".encode())).decode()
    status, _ = gh("PUT", "/actions/secrets/PB_COOKIE", token,
                   {"encrypted_value": encrypted, "key_id": key["key_id"]})
    if status not in (201, 204):
        raise RuntimeError(f"Couldn't update PB_COOKIE (HTTP {status}).")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true",
                    help="only refresh if the repo has an open 'PB_COOKIE expired' issue")
    args = ap.parse_args()
    DIR.mkdir(parents=True, exist_ok=True)
    token = github_token()

    try:
        issues = expiry_issues(token)
    except Exception as e:
        if args.check:
            log(f"Check skipped: {e}")
            return 0
        issues = []

    if args.check:
        if not issues or snoozed():
            return 0
        log("Session expired - opening login window")

    cookie = capture_cookie()
    if not cookie:
        SNOOZE.write_text(str(time.time() + SNOOZE_HOURS * 3600))
        log(f"Login not completed - snoozed {SNOOZE_HOURS}h")
        if not args.check:
            popup("Login wasn't completed, so nothing was changed.")
        return 1

    set_secret(token, cookie)
    log("PB_COOKIE updated")
    status, _ = gh("POST", "/actions/workflows/collect.yml/dispatches", token, {"ref": "main"})
    log(f"Test run {'started' if status == 204 else f'not started (HTTP {status})'}")
    for issue in issues:
        st, _ = gh("PATCH", f"/issues/{issue['number']}", token,
                   {"state": "closed", "state_reason": "completed"})
        log(f"Issue #{issue['number']} {'closed' if st == 200 else f'not closed (HTTP {st})'}")
    SNOOZE.unlink(missing_ok=True)
    popup("Gym tracker reconnected.\n\nThe new login has been saved to GitHub and a test reading "
          "has been started.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log("ERROR: " + "".join(traceback.format_exception_only(type(e), e)).strip())
        log(traceback.format_exc())
        popup(f"Gym login refresh failed:\n\n{e}\n\nDetails: {LOG}", error=True)
        sys.exit(1)
