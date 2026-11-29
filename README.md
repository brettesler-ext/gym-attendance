# Gym attendance tracker

Logs the live head count from the ProjectBetter member portal (East Brunswick Village) every 15 minutes and shows when the gym is usually quiet.

- `collect.py`: calls `GET /membership/live-active-members` using your "remember me" cookie and appends a row to `data/attendance.csv`
- `.github/workflows/collect.yml`: runs the collector every 15 min and commits the data. If the cookie stops working, it opens an issue.
- `index.html`: mobile dashboard (GitHub Pages) showing the current count, today vs a typical day, the quietest times and an hour × weekday heatmap

## Setup

1. **Get the cookie.** In Chrome, log out of member.projectbetter.com.au and log back in with **Remember me** ticked. Open DevTools → Application → Cookies → `https://member.projectbetter.com.au` and find the cookie whose name starts with `remember_web_`.
2. **Add the secret.** Go to Settings → Secrets and variables → Actions → New repository secret. Name it `PB_COOKIE` and set the value to `remember_web_<the hash part of the name>=<value>`, i.e. the cookie's name, then `=`, then its value.
3. **Turn on Pages.** Go to Settings → Pages → Deploy from a branch → `main` / root.
4. **Test it.** Go to Actions → *Collect gym attendance* → Run workflow. A row should appear in `data/attendance.csv`.
5. On your phone, open `https://brettesler-ext.github.io/gym-attendance/` and use Share → **Add to Home Screen**.

If an issue titled "PB_COOKIE expired" appears, repeat steps 1–2 and close the issue. Logging out of that browser session or changing your password invalidates the cookie.

The data is published publicly in this repo: only timestamps and head counts, nothing personal. The cookie is stored only as an encrypted Actions secret.
