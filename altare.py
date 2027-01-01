"""Minimal Altare rewards API client (stdlib only, no browser).

Protocol (from the Altare console's own API):
  GET  /api/tenants                                  -> { items: [ {id, ...} ] }
  GET  /api/user/me                                  -> { user: {...} }
  GET  /api/tenants/{tenant}/rewards                 -> { afk: { earnedTodayCents, dailyCapCents, ... } }
  POST /api/tenants/{tenant}/rewards/afk/start       -> 200 or 409 (session already open)
  POST /api/tenants/{tenant}/rewards/afk/heartbeat   -> 200 while the session is alive
  POST /api/tenants/{tenant}/rewards/afk/stop
  POST /api/tenants/{tenant}/rewards/claim           -> daily reward

Auth is `Authorization: Bearer <token>`, where the token is the console's
`manhattan_token` (localStorage) or the `altare_session` cookie value.
A browser User-Agent is required, or Cloudflare answers 1010.
"""
import json
import urllib.error
import urllib.request

BASE = "https://console.altare.gg"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def normalize_token(raw):
    """Accept a bare token, 'Bearer x', a cookie header, or a pasted snippet."""
    text = (raw or "").strip().strip('"').strip("'")
    if text.lower().startswith("bearer "):
        text = text[7:].strip()
    if "=" in text and (";" in text or " " not in text):
        # looks like cookies: pull the two names the console uses
        pairs = {}
        for part in text.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                pairs[k.strip()] = v.strip()
        for name in ("manhattan_token", "altare_session"):
            if pairs.get(name):
                return pairs[name]
    return text


class Altare:
    def __init__(self, token, tenant=""):
        self.token = normalize_token(token)
        self.tenant = (tenant or "").strip()

    def _call(self, method, path, body=None, timeout=25):
        url = BASE + path
        data = None
        headers = {
            "Authorization": "Bearer " + self.token,
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        }
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                payload = r.read().decode("utf-8", "replace")
                return r.status, (json.loads(payload) if payload else {})
        except urllib.error.HTTPError as e:
            try:
                payload = e.read().decode("utf-8", "replace")
                return e.code, (json.loads(payload) if payload else {})
            except Exception:
                return e.code, {}
        except Exception as e:
            return 0, {"error": repr(e)}

    # ---- global ----
    def tenants(self):
        return self._call("GET", "/api/tenants")

    def me(self):
        return self._call("GET", "/api/user/me")

    # ---- per tenant ----
    def _rewards(self, path="", method="GET", body=None):
        return self._call(
            method, f"/api/tenants/{self.tenant}/rewards{path}", body
        )

    def rewards(self):
        return self._rewards()

    def afk_start(self):
        return self._rewards("/afk/start", "POST", {})

    def afk_heartbeat(self):
        return self._rewards("/afk/heartbeat", "POST")

    def afk_stop(self):
        return self._rewards("/afk/stop", "POST", {})

    def claim(self):
        return self._rewards("/claim", "POST", {})

    def resolve_tenant(self):
        """Fill self.tenant from GET /api/tenants when it was not given."""
        if self.tenant:
            return self.tenant
        code, data = self.tenants()
        if code != 200:
            return ""
        items = data.get("items") or []
        if items:
            self.tenant = str(items[0].get("id") or "")
        return self.tenant
