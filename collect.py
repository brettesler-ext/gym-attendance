#!/usr/bin/env python3
"""Record the live attendance count from the ProjectBetter member portal.

Reads the PB_COOKIE environment variable (a logged-in session cookie, e.g.
"project_better_session=eyJpdiI6...") and appends
one row per club to data/attendance.csv.

Exit codes: 0 = recorded, 2 = cookie missing/expired (log in again and update
the secret), 1 = any other failure.
"""
import csv
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

URL = "https://member.projectbetter.com.au/membership/live-active-members"
CSV_PATH = Path(__file__).parent / "data" / "attendance.csv"
FIELDS = ["timestamp_utc", "location_id", "location_name", "active_count"]
STATE_PATH = Path(__file__).parent / "data" / "alert_state.json"
TZ = ZoneInfo("Australia/Melbourne")


def maybe_alert(club: str, count: int) -> None:
    """Push a notification via ntfy when the count drops below ALERT_BELOW.

    Settings (repo secret/variables):
      NTFY_TOPIC   secret   your private ntfy topic name
      ALERT_BELOW  variable alert when count is below this (e.g. 8)
      ALERT_HOURS  variable local hours to alert in, e.g. "6-21" (default 6-21)
    Alerts once per dip; re-arms when the count climbs back to ALERT_BELOW + 2.
    """
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    try:
        threshold = int(os.environ.get("ALERT_BELOW", "").strip())
    except ValueError:
        return
    if not topic:
        return
    try:
        start, end = (int(x) for x in (os.environ.get("ALERT_HOURS") or "6-21").split("-"))
    except ValueError:
        start, end = 6, 21

    state = {}
    if STATE_PATH.exists():
        try:
            state = json.loads(STATE_PATH.read_text())
        except Exception:
            state = {}
    below = state.get("below", False)
    now = datetime.now(TZ)

    if count < threshold and not below:
        if start <= now.hour < end:
            msg = f"Only {count} people at {club} right now ({now:%-I:%M%p}). Good time to go!"
            req = urllib.request.Request(
                f"https://ntfy.sh/{topic}", data=msg.encode("utf-8"), method="POST",
                headers={"Title": "Gym is quiet", "Tags": "muscle",
                         "Click": "https://brettesler-ext.github.io/gym-attendance/"})
            try:
                urllib.request.urlopen(req, timeout=15).read()
                print(f"Alert sent: {msg}")
            except Exception as e:
                print(f"Alert failed: {e}", file=sys.stderr)
                return
        below = True  # outside hours too, so we don't fire the moment the window opens
    elif count >= threshold + 2:
        below = False

    if below != state.get("below"):
        STATE_PATH.write_text(json.dumps({"below": below}) + "\n")


def main() -> int:
    cookie = os.environ.get("PB_COOKIE", "").strip().strip('"').strip("'").replace("\n", "").replace("\r", "")
    if not cookie:
        print("PB_COOKIE is not set", file=sys.stderr)
        return 2
    if cookie.lower().startswith("cookie:"):
        cookie = cookie[7:].strip()
    # Accept just the value, without the "project_better_session=" prefix
    if not cookie.startswith(("project_better_session=", "remember_web_")) and ";" not in cookie:
        cookie = "project_better_session=" + cookie
    names = [c.split("=", 1)[0].strip() for c in cookie.split(";")]
    vals = [len(c.split("=", 1)[1]) if "=" in c else 0 for c in cookie.split(";")]
    print(f"Sending cookies: {', '.join(f'{n} ({l} chars)' for n, l in zip(names, vals))}")

    req = urllib.request.Request(
        URL,
        headers={
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "Cookie": cookie,
            "User-Agent": "gym-attendance-tracker (personal use; 1 request / 15 min)",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code in (401, 419):
            print(f"HTTP {e.code}: cookie expired or invalid. Log in again and "
                  "update the PB_COOKIE secret.", file=sys.stderr)
            return 2
        print(f"HTTP {e.code} from portal", file=sys.stderr)
        return 1
    except Exception as e:  # network errors, timeouts
        print(f"Request failed: {e}", file=sys.stderr)
        return 1

    try:
        clubs = json.loads(body)
        assert isinstance(clubs, list)
    except Exception:
        # A login page instead of JSON also means the cookie no longer works.
        print("Response was not the expected JSON list (session probably expired)",
              file=sys.stderr)
        return 2

    ts = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    new_file = not CSV_PATH.exists() or CSV_PATH.stat().st_size == 0
    with CSV_PATH.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            w.writeheader()
        for c in clubs:
            w.writerow({
                "timestamp_utc": ts,
                "location_id": c.get("location_id"),
                "location_name": c.get("location_name"),
                "active_count": c.get("active_count"),
            })
            print(f"{ts}  {c.get('location_name')}: {c.get('active_count')}")
    if clubs:
        maybe_alert(clubs[0].get("location_name", "the gym"), int(clubs[0].get("active_count") or 0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
