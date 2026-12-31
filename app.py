"""AFK runner for Render.

A small web service that keeps a headless Chromium open on the Altare AFK page
for a fixed UTC window every day (default 00:00-09:00 UTC).

  GET /        status as JSON
  GET /logs    the last 200 log lines as text
  GET /start   start the browser now (add ?key=CONTROL_KEY if one is set)
  GET /stop    stop the browser now
"""
import collections
import os
import threading
import time
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse

import afk

AFK_URL = os.environ.get("AFK_URL", "https://console.altare.gg/billing/rewards/afk")
START_UTC_HOUR = int(os.environ.get("START_UTC_HOUR", "0"))
RUN_HOURS = float(os.environ.get("RUN_HOURS", "9"))
CONTROL_KEY = os.environ.get("CONTROL_KEY", "")
CHECK_EVERY = 20  # seconds

logs = collections.deque(maxlen=200)


def log(msg):
    line = f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC  {msg}"
    print(line, flush=True)
    logs.append(line)


def in_window(now):
    """True while the daily run window is open."""
    if RUN_HOURS >= 24:
        return True
    hour = now.hour + now.minute / 60 + now.second / 3600
    end = (START_UTC_HOUR + RUN_HOURS) % 24
    if START_UTC_HOUR < end:
        return START_UTC_HOUR <= hour < end
    return hour >= START_UTC_HOUR or hour < end


class Runner:
    def __init__(self):
        self.lock = threading.Lock()
        self.thread = None
        self.stop_event = threading.Event()
        self.started_at = None
        self.running = False

    def start(self, reason):
        with self.lock:
            if self.running:
                return False
            self.stop_event = threading.Event()
            self.running = True
            self.started_at = datetime.now(timezone.utc)
            self.thread = threading.Thread(
                target=self._run, args=(self.stop_event,), daemon=True
            )
            self.thread.start()
            log(f"start ({reason})")
            return True

    def _run(self, stop_event):
        try:
            afk.run_session(AFK_URL, stop_event, log)
        except Exception as e:
            log(f"session error: {e!r}")
        finally:
            with self.lock:
                self.running = False
                self.started_at = None
            log("session ended")

    def stop(self, reason):
        with self.lock:
            if not self.running:
                return False
            self.stop_event.set()
            log(f"stop requested ({reason})")
            return True


runner = Runner()


def scheduler():
    while True:
        try:
            now = datetime.now(timezone.utc)
            if in_window(now) and not runner.running:
                runner.start("scheduled window")
            elif not in_window(now) and runner.running:
                runner.stop("window over")
        except Exception as e:
            log(f"scheduler error: {e!r}")
        time.sleep(CHECK_EVERY)


threading.Thread(target=scheduler, daemon=True).start()

app = FastAPI()


def status():
    now = datetime.now(timezone.utc)
    end = (START_UTC_HOUR + RUN_HOURS) % 24
    if os.environ.get("ALTARE_COOKIE"):
        login = "cookie"
    elif os.environ.get("ALTARE_EMAIL"):
        login = "email+password"
    else:
        login = "none"
    return {
        "utc_now": now.isoformat(timespec="seconds"),
        "in_window": in_window(now),
        "window_utc": f"{START_UTC_HOUR:02d}:00-{end:02.0f}:00",
        "running": runner.running,
        "started_at": runner.started_at.isoformat(timespec="seconds") if runner.started_at else None,
        "url": AFK_URL,
        "login": login,
        "logs": list(logs)[-10:],
    }


@app.get("/")
def root():
    return JSONResponse(status())


@app.get("/logs")
def get_logs():
    return PlainTextResponse("\n".join(logs) or "(no logs yet)")


def _check_key(request: Request):
    if CONTROL_KEY and request.query_params.get("key") != CONTROL_KEY:
        raise HTTPException(status_code=403, detail="wrong key")


@app.get("/start")
def start_now(request: Request):
    _check_key(request)
    started = runner.start("manual")
    return JSONResponse({"started": started, **status()})


@app.get("/stop")
def stop_now(request: Request):
    _check_key(request)
    stopped = runner.stop("manual")
    return JSONResponse({"stopped": stopped, **status()})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
