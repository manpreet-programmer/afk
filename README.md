# Altare AFK runner (API version, no browser)

Keeps an Altare AFK earning session alive from a Render free web service.
No browser and no Chromium: it calls the same API the console's AFK page calls.

## How Altare AFK actually works

The AFK page is only a UI over the console API:

| call | meaning |
| --- | --- |
| `POST /api/tenants/{tenant}/rewards/afk/start` | opens an AFK session |
| `POST /api/tenants/{tenant}/rewards/afk/heartbeat` | must arrive about every 30 s while the session is alive |
| `POST /api/tenants/{tenant}/rewards/afk/stop` | closes the session |
| `GET /api/tenants/{tenant}/rewards` | shows `afk.earnedTodayCents` and `afk.dailyCapCents` |
| `GET /api/tenants` | lists the teams the token can use |
| `GET /api/user/me` | the signed-in user |

Earning is 0.04 bolts a minute, capped at 30 bolts a day, and it only counts
while a heartbeat keeps the session alive. Auth is `Authorization: Bearer
<token>`, and a browser User-Agent is required (Cloudflare answers 1010
without one). Answer codes: 409 = session already open (fine), 400/404 =
session expired (start again), 401/403 = token no longer valid.

## The token

The token is the console's own session token. In your browser, signed in to
console.altare.gg:

- DevTools -> Application -> Local Storage -> https://console.altare.gg ->
  the value of `manhattan_token`

(or Application -> Cookies -> `altare_session`; either works — paste either
one into `ALTARE_TOKEN`). It is a password for your account: keep it only in
Render's environment variables.

## Deploy (same Render service)

1. Replace the files in the repo with the ones in this zip and push.
   The Dockerfile no longer installs Chromium, so the build is small.
2. Render -> the service -> Environment: set
   - `ALTARE_TOKEN` = the token above (required)
   - `ALTARE_TENANT` = optional; leave empty and the app finds the team with
     `GET /api/tenants`
   - `START_UTC_HOUR` = 0, `RUN_HOURS` = 9 (defaults)
3. Redeploy.

## Keep it awake

Same as before: cron-job.org pinging `https://<service>.onrender.com/` every
5 minutes, UTC hours 0-8 (`*/5 0-8 * * *`). A sleeping Render service never
wakes by itself.

## Check it

- `/` -> JSON: `state`, `beats`, `earned_today_bolts`, `daily_cap_bolts`,
  `last_code`, last log lines.
- `/logs` -> the last 40 log lines as text.
- `/start` and `/stop` with `?key=CONTROL_KEY` start and stop by hand.

Expected log in the window:

    00:00:05 UTC  tenant ... found
    00:00:06 UTC  rewards: earned today 0.0 / cap 30.0
    00:00:06 UTC  earning (heartbeat OK, beat 1)
    00:05:06 UTC  progress: 0.2 / 30.0 bolts today
    ...
    daily cap reached (30.0 / 30.0 bolts) - stopped

If it says `token rejected (401/403)`, the session token expired: copy a new
`manhattan_token` and update `ALTARE_TOKEN` in Render.
