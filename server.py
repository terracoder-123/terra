"""Terra - one live feed for every system on this laptop.

    python server.py            -> http://127.0.0.1:7777

Serves this folder plus /api/terra, which merges:
  MIDAS      http://127.0.0.1:8080/api/status   (memecoins, crypto trend book, stock book)
  GOLDBRAIN  http://127.0.0.1:5000/api/public   (its unlocked glance - Gold keeps
             equity and P/L behind its own login, and Terra respects that)
             + deploy/health.json               (supervisor, terminal, backups)
  PAPER TESTS  results.json of every "... paper trader" folder beside GOLDBRAIN
               (their alerts.json goes to the user's iPhone as notifications, see push.py)
  TRADE DESK   desk.json of the paper trader that copies a signal group: signals, messages
               and prices, at /api/desk. The sealed copy for the phone has them too, without the buttons.
  AI SKILLS LAB  git log + a HEAD check on both live sites

Binds 127.0.0.1 only. GitHub Pages serves the same index.html with demo.json.

ACCESS CODE: /api/terra answers only to a session cookie issued by
/api/unlock. The code is stored as a salted PBKDF2 hash in terra.secret.json
(git-ignored); you choose it on first start, or again with --set-code.
Five wrong tries lock entry for 60 seconds.

ENCRYPTED SNAPSHOTS (optional, for the GitHub Pages copy): with a publish
passphrase set (--set-publish-code), every 5 minutes the full /api/terra
payload, with the trade desk's, is sealed with AES-256-GCM (key = PBKDF2-SHA256 of the
passphrase, 600k rounds) and force-pushed as snapshot.json to the repo's `data` branch.
Only the ciphertext leaves this machine; the page decrypts it in the browser.
"""
from __future__ import annotations

import base64
import getpass
import threading
import hashlib
import hmac
import json
import math
import os
import secrets
import subprocess
import sys
import tempfile
import time
from http.cookies import SimpleCookie
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import push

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
PUBLISH_KEY = Path(os.environ.get("TERRA_PUBLISH_KEY", HERE / "terra.publish.json"))
REMOTE = "https://github.com/terracoder-123/terra.git"
PUB_BRANCH = os.environ.get("TERRA_PUB_BRANCH", "data")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)   # else every git call pops up a window while Terra runs in the background
PUBLISH_EVERY_S = 300
NOTIFY_EVERY_S = 30
ITER = 600_000
SESSION_S = 12 * 3600
SESSIONS: dict[str, float] = {}          # token -> expiry
FAILS = {"n": 0, "until": 0.0}
# the trade desk's buttons, and how many numbers each sends along (the signal's number, a stop, a target)
DESK = {"close": 1, "half": 1, "even": 1, "move": 3, "all": 0, "check": 0, "off": 0, "on": 0, "metatrader": 0}
DESK_WAIT_S = 240
# only these are ever served from disk - never server.py or terra.secret.json
PUBLIC = {"/": "index.html", "/index.html": "index.html", "/demo.json": "demo.json",
          "/assets/terra-hunter-01.webp": "assets/terra-hunter-01.webp",
          "/manifest.webmanifest": "manifest.webmanifest", "/assets/icon.png": "assets/icon.png"}


def _hash(code: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", code.encode(), salt, 200_000).hex()


def set_code() -> None:
    while True:
        a = getpass.getpass("STEP 1 of 2 - LAPTOP access code, for http://127.0.0.1:7777 (4+ characters): ")
        if len(a) < 4:
            print("Too short, use at least 4 characters.")
        elif getpass.getpass("Type it again: ") != a:
            print("Those don't match. Try again.")
        else:
            break
    salt = secrets.token_bytes(16)
    SECRET.write_text(json.dumps({"salt": salt.hex(), "hash": _hash(a, salt)}), encoding="utf-8")
    print("Access code saved.")


def set_publish_code() -> None:
    print("\nSTEP 2 of 2 - GITHUB passphrase. You type THIS one on terracoder-123.github.io/terra.")
    print("It unlocks your REAL numbers on the public GitHub site (the laptop code does not).")
    print("Anyone can download the encrypted file and guess offline: 9+ characters, and not a")
    print("word or a name (mix letters and digits). It is never stored, only a key derived from it.")
    while True:
        a = getpass.getpass("Choose a GitHub passphrase (9+ characters): ")
        if len(a) < 9:
            print("Too short, use at least 9 characters.")
        elif getpass.getpass("Type it again: ") != a:
            print("Those don't match. Try again.")
        else:
            break
    salt = secrets.token_bytes(16)
    key = hashlib.pbkdf2_hmac("sha256", a.encode(), salt, ITER)
    PUBLISH_KEY.write_text(json.dumps({"salt": salt.hex(), "iter": ITER, "key": key.hex()}), encoding="utf-8")
    print("Publish passphrase saved. Snapshots go up every 5 minutes while Terra runs.")


def seal(payload: dict, cfg: dict) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    b64 = lambda b: base64.b64encode(b).decode()
    iv = secrets.token_bytes(12)
    ct = AESGCM(bytes.fromhex(cfg["key"])).encrypt(iv, json.dumps(payload).encode(), None)
    # ts stays readable so the lock screen can say how old the snapshot is
    return json.dumps({"v": 1, "ts": payload.get("ts"), "iter": cfg["iter"],
                       "salt": b64(bytes.fromhex(cfg["salt"])), "iv": b64(iv), "ct": b64(ct)}).encode()


def publish_once() -> None:
    """One orphan commit holding snapshot.json, force-pushed: the branch never accumulates history,
    and the repo it is made in is gone afterwards, so old snapshots are kept nowhere."""
    snapshot = seal(terra() | {"desk": desk()}, json.loads(PUBLISH_KEY.read_text(encoding="utf-8")))
    with tempfile.TemporaryDirectory(prefix="terra-", ignore_cleanup_errors=True) as repo:
        def git(*args: str, data: bytes | None = None) -> str:
            return subprocess.run(["git", "--git-dir", repo, *args], input=data, capture_output=True,
                                  check=True, timeout=90, creationflags=NO_WINDOW).stdout.decode().strip()
        git("init", "--bare", "-q")
        blob = git("hash-object", "-w", "--stdin", data=snapshot)
        tree = git("mktree", data=f"100644 blob {blob}\tsnapshot.json\n".encode())
        commit = git("-c", "user.name=terra", "-c", "user.email=terra@localhost",
                     "commit-tree", tree, "-m", "encrypted snapshot")
        git("push", "-f", "-q", REMOTE, f"{commit}:refs/heads/{PUB_BRANCH}")


def publisher() -> None:
    while True:
        try:
            publish_once()
            print(time.strftime("%H:%M:%S"), "encrypted snapshot published")
        except Exception as e:  # noqa: BLE001 - offline or auth trouble: try again next round
            print(time.strftime("%H:%M:%S"), "publish failed:", getattr(e, "stderr", b"") or e)
        time.sleep(PUBLISH_EVERY_S)


def notifier() -> None:
    while True:
        try:
            push.tell(news(), f.parent.name if (f := desk_file()) else "")
        except Exception as e:  # noqa: BLE001 - offline, or the push service is busy: try again next round
            print(time.strftime("%H:%M:%S"), "notification not sent yet:", e)
        time.sleep(NOTIFY_EVERY_S)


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
            capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW).stdout.strip().split("|", 2)
        out["commit"] = {"hash": h, "ts": ts, "msg": msg}
    except Exception as e:  # noqa: BLE001
        out["commit"] = {"error": str(e)}
    if time.time() - _site_cache["ts"] > 300:      # ponytail: 5-min cache, sites rarely move
        with ThreadPoolExecutor(2) as ex:
            _site_cache["v"] = dict(zip(LAB_SITES, ex.map(site_up, LAB_SITES.values())))
        _site_cache["ts"] = time.time()
    out["sites"] = _site_cache["v"]
    return out


def paper() -> list:
    """The forward tests. Each paper trader writes its own results.json; a new one shows up by itself."""
    out = []
    for f in sorted(GOLD_DIR.parent.glob("* paper trader/results.json")):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError) as e:
            out.append({"name": f.parent.name, "desk": (f.parent / "desk.json").exists(), "_error": str(e)})
    return out


def news() -> dict:
    """What the paper traders want the phone to know: {"folder/trade": [title, text]}. It goes out sealed, never into the published copy."""
    out = {}
    for f in sorted(GOLD_DIR.parent.glob("* paper trader/alerts.json")):
        try:
            out |= {f"{f.parent.name}/{k}": v for k, v in json.loads(f.read_text(encoding="utf-8")).items()}
        except (OSError, ValueError) as e:
            print(time.strftime("%H:%M:%S"), "cannot read", f, e)
    return out


def no_nan(data: dict) -> dict:
    """A source can send NaN (a missing price); a browser refuses the whole feed over it, so it goes out as null."""
    return json.loads(json.dumps(data), parse_constant=lambda _: None)


def desk_file() -> Path | None:
    return next(GOLD_DIR.parent.glob("* paper trader/desk.json"), None)


def desk() -> dict:
    """The signals, messages and prices of the copy trader."""
    f = desk_file()
    if not f:
        return {"_error": "No signals yet. They come with the next look at the group, within 5 minutes."}
    try:
        return no_nan(json.loads(f.read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:
        return {"_error": f"The signals can't be read right now: {e}"}


def press(do: str, numbers: list) -> tuple[int, dict]:
    """A button of the trade desk: the copy trader itself does it, and says in one line what it did."""
    here = desk_file()
    if not here:
        return 404, {"ok": False, "message": "There is no copy trader on this PC."}
    p = subprocess.Popen([sys.executable, "-X", "utf8", "-B", "paper.py", do, *map(str, numbers)], cwd=here.parent, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", creationflags=NO_WINDOW)
    try:
        said = p.communicate(timeout=DESK_WAIT_S)[0].split("\n")
    except subprocess.TimeoutExpired:          # left to finish: stopped halfway it could leave a trade half closed
        said = []
    said = [line for line in said if line.strip()]
    return (200, {"ok": p.returncode == 0, "message": said[-1].strip()}) if said else (502, {"ok": False, "message": "No answer. Look at the trade before you try again."})


def asked(raw: bytes) -> tuple[str, list] | None:
    """What a button sent, as (button, numbers), or None if no button sends such a thing."""
    try:
        body = json.loads(raw)
        do, numbers = body["do"], body.get("n") or []
        good = len(numbers) == DESK[do] and all(type(n) in (int, float) and math.isfinite(n) for n in numbers) and type((numbers or [0])[0]) is int
        return (do, numbers) if good else None
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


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
    out = {"ts": time.time(), "live": True, "midas": midas, "gold": gold, "paper": paper(), "lab": skills, "push": push.public()}
    return no_nan(out)


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("X-Frame-Options", "DENY")     # no other page may show Terra inside itself and steal a click on a button
        super().end_headers()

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

    def _own_page(self) -> bool:
        """The request comes from a button on Terra's page, not from another website that is open in the same browser."""
        host = self.headers.get("Host")
        return (host in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")
                and self.headers.get("Origin") == f"http://{host}" and self.headers.get("Content-Type") == "application/json")

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/api/terra", "/api/desk"):
            if not self._authed():
                self._json(401, {"error": "locked"})
            else:
                self._json(200, terra() if path == "/api/terra" else desk())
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
        elif path == "/api/desk":
            n = self.headers.get("Content-Length") or ""
            what = asked(self.rfile.read(min(int(n), 400))) if n.isdecimal() and len(n) < 6 else None
            self._json(*((401, {"error": "locked"}) if not self._authed() else (403, {"error": "only from Terra's own page"}) if not self._own_page()
                         else press(*what) if what else (400, {"error": "no button sends this"})))
        else:
            self.send_error(404)

    def log_message(self, *a):  # quiet
        pass


if __name__ == "__main__":
    if sys.stdout is None:  # pythonw (background): no console, so print to a log file
        sys.stdout = sys.stderr = open(HERE / "terra.log", "a", encoding="utf-8", buffering=1)
    if "--set-code" in sys.argv or not SECRET.exists():
        set_code()
    if "--set-publish-code" in sys.argv or (not PUBLISH_KEY.exists() and "--no-publish" not in sys.argv):
        set_publish_code()
    if "--setup" in sys.argv:  # codes only; start_terra.bat starts the server in the background
        sys.exit()
    if PUBLISH_KEY.exists() and "--no-publish" not in sys.argv:
        threading.Thread(target=publisher, daemon=True, name="publisher").start()
        threading.Thread(target=notifier, daemon=True, name="notifier").start()
    print(f"Terra on http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), partial(Handler, directory=str(HERE))).serve_forever()
