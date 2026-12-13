"""Terra - one live feed for every system on this laptop.

    python server.py            -> http://127.0.0.1:7777

Serves this folder plus /api/terra, which merges:
  MIDAS      http://127.0.0.1:8080/api/status   (memecoins, crypto trend book, stock book)
  GOLDBRAIN  http://127.0.0.1:5000/api/public   (its unlocked glance - Gold keeps
             equity and P/L behind its own login, and Terra respects that)
             + deploy/health.json               (supervisor, terminal, backups)
  AI SKILLS LAB  git log + a HEAD check on both live sites

Binds 127.0.0.1 only. GitHub Pages serves the same index.html with demo.json.
"""
from __future__ import annotations

import json
import subprocess
import time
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
    def do_GET(self):
        if self.path.startswith("/api/terra"):
            body = json.dumps(terra()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        else:
            super().do_GET()

    def log_message(self, *a):  # quiet
        pass


if __name__ == "__main__":
    print(f"Terra on http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), partial(Handler, directory=str(HERE))).serve_forever()
