# Gym attendance tracker

Logs the live head count from the ProjectBetter member portal (East Brunswick Village) every 15 minutes and shows when the gym is usually quiet.

- `collect.py`: calls `GET /membership/live-active-members` using your "remember me" cookie and appends a row to `data/attendance.csv`
- `.github/workflows/collect.yml`: takes one reading per run (~15 s) and commits it. It's triggered every 15 min from a Windows scheduled task (`tools/setup-windows-trigger.ps1`), with an hourly GitHub cron as a backup for when the PC is off. If the cookie stops working, it opens an issue.
- `index.html`: mobile dashboard (GitHub Pages) showing the current count, today vs a typical day, the quietest times and an hour × weekday heatmap

## Setup

1. **Get the cookie.** Open an Incognito window and log in to member.projectbetter.com.au. Open DevTools → Application → Cookies → `https://member.projectbetter.com.au` and copy the value of `project_better_session`. Close the window **without logging out**. (The portal doesn't set a "remember me" cookie, so the collector reuses this session. Polling every 15 minutes keeps it alive.)
2. **Add the secret.** Go to Settings → Secrets and variables → Actions → New repository secret. Name it `PB_COOKIE` and set the value to `project_better_session=<value>`. Run the workflow straight away, because the session expires if it goes unused.
3. **Turn on Pages.** Go to Settings → Pages → Deploy from a branch → `main` / root.
4. **Test it.** Go to Actions → *Collect gym attendance* → Run workflow. A row should appear in `data/attendance.csv`.
5. On your phone, open `https://brettesler-ext.github.io/gym-attendance/` and use Share → **Add to Home Screen**.

If an issue titled "PB_COOKIE expired" appears, repeat steps 1–2 and close the issue. The session also ends if the collector stops for longer than the site's session lifetime (e.g. a long GitHub outage), or if the site logs everyone out.

The data is published publicly in this repo: only timestamps and head counts, nothing personal. The cookie is stored only as an encrypted Actions secret.

## Quiet-gym alerts (optional)

Push notifications via [ntfy](https://ntfy.sh) when the count drops below a threshold.

1. Install the **ntfy** app (iOS / Android) and subscribe to a private topic name, e.g. `gym-ebv-<random>`.
2. Repo **secret** `NTFY_TOPIC` = that topic name.
3. Repo **variable** `ALERT_BELOW` = the head count to alert below (e.g. `8`).
4. Optional **variable** `ALERT_HOURS` = local hours to alert in (default `6-21`).

It alerts once per dip and re-arms when the count climbs back to `ALERT_BELOW + 2`. Remove `ALERT_BELOW` to switch alerts off.

## Windows 15-minute trigger

1. Create a [fine-grained token](https://github.com/settings/personal-access-tokens/new): repository access **Only select repositories → gym-attendance**, permission **Actions: Read and write**, expiry up to 1 year.
2. In PowerShell: `powershell -ExecutionPolicy Bypass -File .\tools\setup-windows-trigger.ps1` and paste the token when asked. The token is stored DPAPI-encrypted in `%LOCALAPPDATA%\GymAttendance`.
3. Log: `%LOCALAPPDATA%\GymAttendance\trigger.log`. To remove it: run the script again with `-Uninstall`.

## Refreshing the login (when PB_COOKIE expires)

The portal login uses invisible reCAPTCHA, so it can't be fully automated. Instead `tools/refresh_cookie.py` opens the login page in an ordinary browser window on your PC (no automation, so reCAPTCHA behaves normally). You log in (a saved password fills itself in), and the script saves the session to `PB_COOKIE`, starts a test run and closes the "PB_COOKIE expired" issue.

1. Give the GitHub token **Secrets: Read and write** (plus Issues: Read and write if you want issues closed automatically).
2. Put `setup-cookie-refresh.ps1` and `refresh_cookie.py` in the same folder and run `powershell -ExecutionPolicy Bypass -File .\setup-cookie-refresh.ps1`. This needs Python 3.
3. Use the **Refresh gym login** desktop shortcut whenever you like. The "Gym login refresh check" task also opens the window automatically when the session has expired, at most once every 2 hours if you ignore it.

The script uses its own browser profile in `%LOCALAPPDATA%\GymAttendance\browser-profile`, so your normal browser is untouched. Log: `refresh.log` in the same folder.
