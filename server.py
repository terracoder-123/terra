"""Terra - one live feed for every system on this laptop.

    python server.py            -> http://127.0.0.1:7777

Serves this folder plus /api/terra, which merges:
  MIDAS      http://127.0.0.1:8080/api/status   (memecoins, crypto trend book, stock book)
  GOLDBRAIN  http://127.0.0.1:5000/api/public   (its unlocked glance - Gold keeps
             equity and P/L behind its own login, and Terra respects that)
             + deploy/health.json               (supervisor, terminal, backups)
  AI SKILLS LAB  git log + a HEAD check on both live sites

Binds 127.0.0.1 only. GitHub Pages serves the same index.html with demo.json.

ACCESS CODE: /api/terra answers only to a session cookie issued by
/api/unlock. The code is stored as a salted PBKDF2 hash in terra.secret.json
(git-ignored); you choose it on first start, or again with --set-code.
Five wrong tries lock entry for 60 seconds.
"""
from __future__ import annotations

import getpass
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import time
from http.cookies import SimpleCookie
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = 7777
MIDAS = "http://127.0.0.1:8080"
GOLD = "http://127.0.0.1:5000"
MIDAS_DIR = Path(r"C:\Meme Coin trader")
GOLD_DIR = Path(r"C:\Forex Trading XAU USD\Forex Trading XAU USD")
LAB_DIR = Path(r"C:\ai-skills-lab")
LAB_SITES = {"Firebase": "https://ai-skills-lab-ar26.web.app",
             "GitHub Pages": "https://terracoder-123.github.io/ai-skills-lab/"}
# Midas keys the page never shows - dropped so the feed stays small
MIDAS_DROP = ("log", "shadow", "incoming", "rejected", "paperbook", "quietbook",
              "scalpbook", "majors", "prereg", "signals", "pipeline")
_site_cache: dict = {"ts": 0, "v": {}}
SECRET = Path(os.environ.get("TERRA_SECRET", HERE / "terra.secret.json"))
SESSION_S = 12 * 3600
SESSIONS: dict[str, float] = {}          # token -> expiry
FAILS = {"n": 0, "until": 0.0}
# only these are ever served from disk - never server.py or terra.secret.json
PUBLIC = {"/": "index.html", "/index.html": "index.html", "/demo.json": "demo.json",
          "/assets/terra-hunter-01.webp": "assets/terra-hunter-01.webp"}


def _hash(code: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", code.encode(), salt, 200_000).hex()


def set_code() -> None:
    while True:
        a = getpass.getpass("Choose a Terra access code (4+ characters): ")
        if len(a) < 4:
            print("Too short, use at least 4 characters.")
        elif getpass.getpass("Type it again: ") != a:
            print("Those don't match. Try again.")
        else:
            break
    salt = secrets.token_bytes(16)
    SECRET.write_text(json.dumps({"salt": salt.hex(), "hash": _hash(a, salt)}), encoding="utf-8")
    print("Access code saved.")


def code_ok(code: str) -> bool:
    s = json.loads(SECRET.read_text(encoding="utf-8"))
    return hmac.compare_digest(_hash(code, bytes.fromhex(s["salt"])), s["hash"])


def unlock(code: str) -> tuple[int, dict, str | None]:
    """(status, body, new_token). Lockout is global: one person, one machine."""
    now = time.time()
    if now < FAILS["until"]:
        return 429, {"error": "locked", "wait_s": int(FAILS["until"] - now) + 1}, None
    if code_ok(code):
        FAILS.update(n=0, until=0.0)
        tok = secrets.token_urlsafe(32)
        SESSIONS[tok] = now + SESSION_S
        return 200, {"ok": True}, tok
    FAILS["n"] += 1
    if FAILS["n"] >= 5:
        FAILS.update(n=0, until=now + 60)
        return 429, {"error": "locked", "wait_s": 60}, None
    return 401, {"error": "wrong", "left": 5 - FAILS["n"]}, None


def get_json(url: str, timeout: float = 4):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.load(r)
    except Exception as e:  # noqa: BLE001 - a down system is data, not an error
        return {"_error": str(e)}


def site_up(url: str) -> dict:
    t = time.time()
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "terra-status"})
        with urllib.request.urlopen(req, timeout=6) as r:
            return {"url": url, "code": r.status, "ms": int((time.time() - t) * 1000)}
    except Exception as e:  # noqa: BLE001
        return {"url": url, "code": None, "error": str(e)[:80]}


def lab() -> dict:
    out = {"repo": "terracoder-123/ai-skills-lab"}
    try:
        h, ts, msg = subprocess.run(
            ["git", "-C", str(LAB_DIR), "log", "-1", "--format=%h|%cI|%s"],
            capture_output=True, text=True, timeout=5).stdout.strip().split("|", 2)
        out["commit"] = {"hash": h, "ts": ts, "msg": msg}
    except Exception as e:  # noqa: BLE001
        out["commit"] = {"error": str(e)}
    if time.time() - _site_cache["ts"] > 300:      # ponytail: 5-min cache, sites rarely move
        with ThreadPoolExecutor(2) as ex:
            _site_cache["v"] = dict(zip(LAB_SITES, ex.map(site_up, LAB_SITES.values())))
        _site_cache["ts"] = time.time()
    out["sites"] = _site_cache["v"]
    return out


def terra() -> dict:
    with ThreadPoolExecutor(3) as ex:
        m, g, l = ex.submit(get_json, f"{MIDAS}/api/status"), ex.submit(get_json, f"{GOLD}/api/public"), ex.submit(lab)
        midas, gold, skills = m.result(), g.result(), l.result()
    for k in MIDAS_DROP:
        midas.pop(k, None)
    try:  # /api/status has the trend accounts but not their trades - read them from disk
        tb = json.loads((MIDAS_DIR / "data" / "trend_book.json").read_text(encoding="utf-8"))
        midas.setdefault("trend", {})["trades"] = tb.get("trades", [])[-20:]
    except Exception:  # noqa: BLE001 - the feed just shows fewer rows
        pass
    try:
        gold["health"] = json.loads((GOLD_DIR / "deploy" / "health.json").read_text(encoding="utf-8-sig"))
    except Exception as e:  # noqa: BLE001
        gold["health"] = {"_error": str(e)}
    return {"ts": time.time(), "live": True, "midas": midas, "gold": gold, "lab": skills}


class Handler(SimpleHTTPRequestHandler):
    def _json(self, code: int, body: dict, cookie: str | None = None) -> None:
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        if cookie is not None:
            self.send_header("Set-Cookie", f"terra={cookie}; HttpOnly; SameSite=Strict; Path=/"
                             + ("; Max-Age=0" if cookie == "" else f"; Max-Age={SESSION_S}"))
        self.end_headers()
        self.wfile.write(raw)

    def _token(self) -> str | None:
        c = SimpleCookie(self.headers.get("Cookie", "")).get("terra")
        return c.value if c else None

    def _authed(self) -> bool:
        t = self._token()
        if t and SESSIONS.get(t, 0) > time.time():
            return True
        SESSIONS.pop(t, None)
        return False

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/terra":
            if not self._authed():
                self._json(401, {"error": "locked"})
            else:
                self._json(200, terra())
        elif path in PUBLIC:
            self.path = "/" + PUBLIC[path]
            super().do_GET()
        else:
            self.send_error(404)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/unlock":
            try:
                n = min(int(self.headers.get("Content-Length") or 0), 4096)
                code = str(json.loads(self.rfile.read(n) or b"{}").get("code", ""))
            except (ValueError, AttributeError):
                code = ""
            status, body, tok = unlock(code)
            self._json(status, body, tok)
        elif path == "/api/lock":
            SESSIONS.pop(self._token(), None)
            self._json(200, {"ok": True}, "")
        else:
            self.send_error(404)

    def log_message(self, *a):  # quiet
        pass


if __name__ == "__main__":
    if "--set-code" in sys.argv or not SECRET.exists():
        set_code()
    print(f"Terra on http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), partial(Handler, directory=str(HERE))).serve_forever()
