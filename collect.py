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

URL = "https://member.projectbetter.com.au/membership/live-active-members"
CSV_PATH = Path(__file__).parent / "data" / "attendance.csv"
FIELDS = ["timestamp_utc", "location_id", "location_name", "active_count"]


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
    return 0


if __name__ == "__main__":
    sys.exit(main())
