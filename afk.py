"""Opens the AFK page in headless Chromium and keeps it open until stopped."""
import os
import time
from urllib.parse import urlparse

# Runs before any of the site's scripts: the page always reads itself as
# visible and focused, and holds a Web Lock so Chrome never freezes it.
INIT_SCRIPT = r"""
(() => {
  const def = (obj, prop, getter) => {
    try { Object.defineProperty(obj, prop, { get: getter, configurable: true }); } catch (e) {}
  };
  def(document, 'hidden', () => false);
  def(document, 'visibilityState', () => 'visible');
  def(document, 'webkitHidden', () => false);
  def(document, 'webkitVisibilityState', () => 'visible');
  try { document.hasFocus = () => true; } catch (e) {}
  const swallow = (e) => e.stopImmediatePropagation();
  for (const type of ['visibilitychange', 'webkitvisibilitychange', 'freeze', 'resume']) {
    document.addEventListener(type, swallow, true);
    window.addEventListener(type, swallow, true);
  }
  try {
    if (navigator.locks) navigator.locks.request('keep-tab-awake', () => new Promise(() => {}));
  } catch (e) {}
})();
"""

LAUNCH_ARGS = [
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--disable-gpu",
    "--disable-background-timer-throttling",
    "--disable-backgrounding-occluded-windows",
    "--disable-renderer-backgrounding",
    "--disable-features=IntensiveWakeUpThrottling",
    "--window-size=1280,800",
]


def parse_cookie(header, url):
    """'a=b; c=d' -> Playwright cookies for the URL's host."""
    host = urlparse(url).hostname or "localhost"
    cookies = []
    for part in header.split(";"):
        if "=" not in part:
            continue
        name, value = part.split("=", 1)
        cookies.append({
            "name": name.strip(),
            "value": value.strip(),
            "domain": host,
            "path": "/",
        })
    return cookies


def try_login(page, log):
    """Best-effort email + password sign-in when a login form shows up."""
    email = os.environ.get("ALTARE_EMAIL", "")
    password = os.environ.get("ALTARE_PASSWORD", "")
    if not (email and password):
        log("login form found but ALTARE_EMAIL / ALTARE_PASSWORD are not set")
        return
    try:
        for sel in ('input[type="email"]', 'input[name="email"]',
                    'input[name="username"]', 'input[type="text"]'):
            box = page.locator(sel).first
            if box.count() and box.is_visible():
                box.fill(email)
                log(f"filled email into {sel}")
                break
        for _ in range(2):
            pw = page.locator('input[type="password"]').first
            if pw.count() and pw.is_visible():
                pw.fill(password)
                log("filled password")
                break
            nxt = page.locator(
                'button[type="submit"], button:has-text("Next"), button:has-text("Continue")'
            ).first
            if nxt.count() and nxt.is_visible():
                nxt.click()
                page.wait_for_timeout(2000)
        submit = page.locator('button[type="submit"]').first
        if submit.count():
            submit.click(timeout=5000)
        page.wait_for_timeout(3000)
        log(f"after login: {page.url}")
    except Exception as e:
        log(f"login failed: {e!r}")


def run_session(url, stop_event, log):
    """Open the page and keep it open until stop_event is set."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        launch = {"headless": True, "args": LAUNCH_ARGS}
        exe = os.environ.get("CHROME_PATH")
        if exe:
            launch["executable_path"] = exe
        browser = p.chromium.launch(**launch)
        try:
            ctx = browser.new_context(
                viewport={"width": 1280, "height": 800},
                locale="en-US",
            )
            ctx.add_init_script(INIT_SCRIPT)

            cookie = os.environ.get("ALTARE_COOKIE", "").strip()
            if cookie:
                ctx.add_cookies(parse_cookie(cookie, url))
                log("cookie set")

            page = ctx.new_page()
            page.on("crash", lambda _: log("page crashed"))

            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            log(f"opened {page.url}")

            if page.locator('input[type="password"]').count():
                log("login form detected")
                try_login(page, log)

            last_log = 0.0
            while not stop_event.wait(10):
                try:
                    state = page.evaluate("document.visibilityState")
                except Exception as e:
                    log(f"page check failed: {e!r}")
                    try:
                        page.goto(url, wait_until="domcontentloaded", timeout=60000)
                        log(f"reopened {page.url}")
                    except Exception as e2:
                        log(f"reopen failed: {e2!r}")
                    continue
                if time.time() - last_log >= 300:
                    last_log = time.time()
                    log(f"alive: {page.url} visibility={state}")
        finally:
            try:
                browser.close()
            except Exception:
                pass
