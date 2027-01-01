"""Altare AFK runner for Render, v2: API only, no browser.

Every day in the UTC window (default 00:00-09:00) it keeps the AFK earning
session alive by calling the console's own API:
  POST .../rewards/afk/start      once, then
  POST .../rewards/afk/heartbeat  every 30 s
and it stops by itself when the daily bolt cap is reached.

  GET /        status as JSON
  GET /logs    the last 40 log lines as text
  GET /start   start now   (?key=CONTROL_KEY if one is set)
  GET /stop    stop now
"""
import collections
import os
import threading
import time
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from altare import Altare

TOKEN = os.environ.get("ALTARE_TOKEN", "")
TENANT = os.environ.get("ALTARE_TENANT", "")
START_UTC_HOUR = int(os.environ.get("START_UTC_HOUR", "0"))
RUN_HOURS = float(os.environ.get("RUN_HOURS", "24"))  # 24 = no window: run until the daily cap
HEARTBEAT_SECONDS = int(os.environ.get("HEARTBEAT_SECONDS", "30"))
CONTROL_KEY = os.environ.get("CONTROL_KEY", "")

logs = collections.deque(maxlen=200)


def log(msg):
    line = f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC  {msg}"
    print(line, flush=True)
    logs.append(line)


def in_window(now):
    if RUN_HOURS >= 24:
        return True
    hour = now.hour + now.minute / 60 + now.second / 3600
    end = (START_UTC_HOUR + RUN_HOURS) % 24
    if START_UTC_HOUR < end:
        return START_UTC_HOUR <= hour < end
    return hour >= START_UTC_HOUR or hour < end


class Runner:
    def __init__(self):
        self.client = Altare(TOKEN, TENANT)
        self.state = "starting"
        self.beats = 0
        self.earned = None      # bolts earned today, from /rewards
        self.cap = None         # daily cap in bolts
        self.last_code = None
        self.last_beat_at = None
        self.cap_reached = False
        self.force = False      # manual /start outside the window
        self.day = ""
        self.last_refresh = 0.0
        self.lock = threading.Lock()
        self.thread = None

    def status(self):
        now = datetime.now(timezone.utc)
        end = (START_UTC_HOUR + RUN_HOURS) % 24
        return {
            "utc_now": now.isoformat(timespec="seconds"),
            "in_window": in_window(now),
            "window_utc": f"{START_UTC_HOUR:02d}:00-{end:02.0f}:00",
            "state": self.state,
            "beats": self.beats,
            "last_code": self.last_code,
            "last_beat_at": self.last_beat_at,
            "earned_today_bolts": self.earned,
            "daily_cap_bolts": self.cap,
            "tenant": self.client.tenant or None,
            "token_set": bool(self.client.token),
            "logs": list(logs)[-5:],
        }

    def refresh_rewards(self):
        self.last_refresh = time.time()
        code, data = self.client.rewards()
        if code == 200:
            afk = (data.get("afk") or {}) if isinstance(data, dict) else {}
            earned = afk.get("earnedTodayCents")
            cap = afk.get("dailyCapCents")
            if isinstance(earned, (int, float)):
                self.earned = round(earned / 100, 2)
            if isinstance(cap, (int, float)):
                self.cap = round(cap / 100, 2)
            if self.cap and self.earned is not None and self.earned >= self.cap:
                self.cap_reached = True
        return code, data

    def loop(self):
        log("runner thread up")
        if not self.client.token:
            self.state = "no ALTARE_TOKEN set"
            log(self.state)
            return

        code, data = self.client.tenants()
        if code == 200 and not self.client.tenant:
            items = data.get("items") or []
            if items:
                self.client.tenant = str(items[0].get("id") or "")
                log(f"tenant {self.client.tenant} found")
            else:
                self.state = "no tenant on this token"
                log(self.state)
                return
        elif code in (401, 403):
            self.state = "token rejected (401/403)"
            log("token rejected by /api/tenants - paste a fresh manhattan_token")
            return
        elif code != 200:
            log(f"tenant lookup failed: HTTP {code} {str(data)[:200]}")

        self.refresh_rewards()
        log(f"rewards: earned today {self.earned} / cap {self.cap}")

        while True:
            try:
                self.tick()
            except Exception as e:  # never let the worker die
                log(f"loop error: {e!r}")
            time.sleep(HEARTBEAT_SECONDS)

    def tick(self):
        now = datetime.now(timezone.utc)

        # a new UTC day resets the daily cap
        today = now.strftime("%Y-%m-%d")
        if today != self.day:
            self.day = today
            self.cap_reached = False
            self.refresh_rewards()
            log(f"new UTC day {today}: earned today {self.earned} / cap {self.cap}")

        active = in_window(now) or self.force

        if not active:
            if self.state not in ("idle (outside window)", "no ALTARE_TOKEN set",
                                  "token rejected (401/403)"):
                self.state = "idle (outside window)"
                log("window closed - not sending heartbeats")
            return

        if self.cap_reached:
            # keep looking at /rewards every 10 minutes in case the cap resets
            if time.time() - self.last_refresh >= 600:
                self.refresh_rewards()
                if not self.cap_reached:
                    log(f"cap reset: {self.earned} / {self.cap} - earning again")
            if self.cap_reached:
                if self.state != "daily cap reached":
                    self.state = "daily cap reached"
                    self.client.afk_stop()
                    log(f"daily cap reached ({self.earned} / {self.cap} bolts) - stopped")
                return

        code, _ = self.client.afk_heartbeat()
        self.last_code = code
        self.last_beat_at = datetime.now(timezone.utc).strftime("%H:%M:%S")

        if code == 200:
            self.beats += 1
            if self.state != "earning":
                self.state = "earning"
                log(f"earning (heartbeat OK, beat {self.beats})")
        elif code == 409:
            self.state = "earning"
        elif code in (400, 404):
            c2, _ = self.client.afk_start()
            self.state = "earning" if c2 in (200, 409) else "start failed"
            log(f"session expired (HTTP {code}) -> afk/start {c2}")
        elif code in (401, 403):
            if self.state != "token rejected (401/403)":
                log(f"token rejected (HTTP {code}) - paste a fresh manhattan_token")
            self.state = "token rejected (401/403)"
            return
        elif code == 429 or code >= 500 or code == 0:
            self.state = "retrying"
            log(f"heartbeat HTTP {code} - backing off")
            time.sleep(min(120, HEARTBEAT_SECONDS * 2))
            return
        else:
            self.state = f"unexpected HTTP {code}"
            log(f"heartbeat HTTP {code}")

        if self.beats and self.beats % 10 == 0:
            self.refresh_rewards()
            log(f"progress: {self.earned} / {self.cap} bolts today")


runner = Runner()
threading.Thread(target=runner.loop, daemon=True).start()

app = FastAPI()


@app.get("/")
def root():
    return JSONResponse(runner.status())


@app.get("/logs")
def get_logs():
    return PlainTextResponse("\n".join(list(logs)[-40:]) or "(no logs yet)")


def _check(request: Request):
    if CONTROL_KEY and request.query_params.get("key") != CONTROL_KEY:
        raise HTTPException(status_code=403, detail="wrong key")


@app.get("/start")
def start_now(request: Request):
    _check(request)
    runner.force = True
    runner.cap_reached = False
    log("manual start")
    return JSONResponse(runner.status())


@app.get("/stop")
def stop_now(request: Request):
    _check(request)
    runner.force = False
    runner.client.afk_stop()
    runner.state = "stopped by hand"
    log("manual stop")
    return JSONResponse(runner.status())


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
