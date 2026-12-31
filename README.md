# Altare AFK on Render

A Docker web service for Render. Every day at 00:00 UTC it opens
https://console.altare.gg/billing/rewards/afk in headless Chromium and keeps
it open for 9 hours (until 09:00 UTC). Outside that window the browser is
closed. Nothing is shown on any screen: it runs inside Render.

## Files

| file | what it does |
| --- | --- |
| `app.py` | FastAPI web service: status page, scheduler, start/stop |
| `afk.py` | Playwright: opens the page headless, fakes visibility, keeps it open |
| `Dockerfile` | python:3.12-slim + Playwright Chromium |
| `requirements.txt` | fastapi, uvicorn, playwright |
| `render.yaml` | Render blueprint (free plan, Docker, env vars) |

## Deploy

1. Push this folder to a GitHub repository.
2. Render dashboard -> New -> Blueprint -> pick the repository. `render.yaml`
   creates the service `altare-afk` (Docker, free plan).
   (Or New -> Web Service -> Runtime: Docker -> set the env vars by hand.)
3. Fill the secret env vars in the Render dashboard (they are `sync: false`
   in the blueprint, so Render asks for them):

| variable | meaning |
| --- | --- |
| `ALTARE_COOKIE` | the Cookie header of your logged-in browser: `name=value; name2=value2` |
| `ALTARE_EMAIL`, `ALTARE_PASSWORD` | used only when no cookie is set: fills the login form (best effort) |
| `CONTROL_KEY` | key for `/start` and `/stop` (blueprint generates one) |

`AFK_URL`, `START_UTC_HOUR` (0) and `RUN_HOURS` (9) already have defaults.

Getting the cookie: log in to Altare in your own browser, open DevTools ->
Network, click any request to console.altare.gg, copy the whole `Cookie`
request header, paste it as `ALTARE_COOKIE`.

## Keep it awake

A Render free web service sleeps after 15 minutes without an HTTP request,
and sleeping kills the browser. Add a free pinger (cron-job.org or
UptimeRobot) that requests `https://<your-service>.onrender.com/` every
10 minutes, only in the window: cron `*/10 0-8 * * *`.

9 hours a day is about 270 instance hours a month, inside Render's 750 free
hours. 24/7 would use almost all of them.

## Check it

- `https://<your-service>.onrender.com/` -> JSON: `in_window`, `running`,
  `started_at`, last log lines.
- `https://<your-service>.onrender.com/logs` -> the full log as text.
- `/start` and `/stop` (with `?key=CONTROL_KEY`) start and stop by hand.

## Limits

- Free instance: 512 MB RAM, one Chromium page fits.
- The page runs from Render's IP, not your home IP.
- If the login expires, the page will show the login form; update
  `ALTARE_COOKIE` and redeploy.
