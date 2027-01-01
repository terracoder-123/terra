"""python check_desk.py: tests for the trade desk. Everything is made up and nothing leaves this computer."""
import base64
import http.client
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from functools import partial
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
for name in ("SECRET", "PUBLISH_KEY", "PUSH", "TOLD"):
    os.environ["TERRA_" + name] = str(TMP / name.lower())

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import server

done = failed = 0


def check(name, got, want=True):
    global done, failed
    done += 1
    if got != want:
        failed += 1
        print(f"  [FAIL] {name}\n         got  {got}\n         want {want}")


# ── a pretend copy trader: it notes what it was asked ───────────────────
server.GOLD_DIR = TMP / "gold" / "gold"
folder = TMP / "gold" / "Test paper trader"
(TMP / "gold" / "Another paper trader").mkdir(parents=True)
folder.mkdir()
secret = "Sell the gold at 3650"
(folder / "results.json").write_text('{"name": "Test", "desk": true, "n": 1}', encoding="utf-8")
(folder / "desk.json").write_text(json.dumps({"name": "Test", "price": float("nan"), "posts": [{"id": 1, "text": secret}]}), encoding="utf-8")
(folder / "paper.py").write_text("""import pathlib, sys, time
with open("asked.txt", "a") as f: f.write(" ".join(sys.argv[1:]) + "\\n")
what = sys.argv[1]
if what == "half": time.sleep(1.5); pathlib.Path("late.txt").write_text("done")
if what == "even": raise RuntimeError("secret detail")
print("noise"); print("It is done ✓" if what != "close" else "It did not work.")
raise SystemExit(what == "close")
""", encoding="utf-8")


def asked():
    f = folder / "asked.txt"
    said = f.read_text().splitlines() if f.exists() else []
    f.unlink(missing_ok=True)
    return said


web = server.ThreadingHTTPServer(("127.0.0.1", 0), partial(server.Handler, directory=str(server.HERE)))
threading.Thread(target=web.serve_forever, daemon=True).start()
here = f"127.0.0.1:{web.server_port}"
server.SESSIONS["me"] = time.time() + 600
server.SESSIONS["old"] = time.time() - 1


def ask(method, path, body=None, **headers):
    c = http.client.HTTPConnection(here, timeout=30)
    c.request(method, path, body, {k.replace("_", "-"): v for k, v in headers.items() if v is not None})
    r = c.getresponse()
    said = r.read().decode("utf-8")
    c.close()
    ask.headers = r.headers
    return r.status, json.loads(said) if r.headers["Content-Type"] == "application/json" else said


def press(body, **more):
    return ask("POST", "/api/desk", body if isinstance(body, str) else json.dumps(body), **dict(Content_Type="application/json", Origin=f"http://{here}", Cookie="terra=me") | more)


# ── looking ─────────────────────────────────────────────────────────────
check("without a login nothing is shown", [ask("GET", "/api/desk", Cookie=c)[0] for c in (None, "terra=wrong", "terra=old")], [401] * 3)
check("with a login: what the copy trader wrote, a missing number as null", ask("GET", "/api/desk", Cookie="terra=me"), (200, {"name": "Test", "price": None, "posts": [{"id": 1, "text": secret}]}))
check("the file itself is never served", [ask("GET", p, Cookie="terra=me")[0] for p in ("/desk.json", "/gold/Test%20paper%20trader/desk.json", "/../gold/Test%20paper%20trader/desk.json", "/server.py")], [404] * 4)
server.get_json, server.lab = lambda *a, **k: {}, lambda: {}
check("the feed for the page has its results, and nothing of the signals and messages", ('"desk": true' in json.dumps(server.terra()), secret in json.dumps(server.terra())), (True, False))

# ── the copy for the phone ──────────────────────────────────────────────
key = os.urandom(32)
server.PUBLISH_KEY.write_text(json.dumps({"salt": "00" * 16, "iter": 1, "key": key.hex()}), encoding="utf-8")
server.REMOTE = str(TMP / "github")
git = lambda *a: subprocess.run(["git", "--git-dir", server.REMOTE, *a], capture_output=True, check=True, encoding="utf-8").stdout
git("init", "--bare", "-q")


def phone():
    """What goes out, and what the phone reads in it."""
    server.publish_once()
    out = git("show", "data:snapshot.json")
    snap = json.loads(out)
    return out, json.loads(AESGCM(key).decrypt(base64.b64decode(snap["iv"]), base64.b64decode(snap["ct"]), None))


packing = lambda: set(Path(tempfile.gettempdir()).glob("terra-*"))
before = packing()
out, seen = phone()
check("the phone gets the signals and messages too, and everything it had before", (seen["desk"], set(seen) - {"desk"}), (server.desk(), set(server.terra())))
check("...sealed: outside the seal there is only its time and what opening it takes", (secret in out, set(json.loads(out))), (False, {"v", "ts", "iter", "salt", "iv", "ct"}))
phone()
check("the next one takes its place, and no old one stays on this computer", (git("rev-list", "--count", "data").strip(), packing() - before), ("1", set()))
ask("GET", "/")
check("no other page can show Terra inside itself and steal a click", ask.headers["X-Frame-Options"], "DENY")

# ── pressing ────────────────────────────────────────────────────────────
check("check now", (press({"do": "check", "n": []}), asked()), ((200, {"ok": True, "message": "It is done ✓"}), ["check"]))
check("no numbers can also be left out", (press({"do": "all"})[0], asked()), (200, ["all"]))
check("it did not work: said as it is", (press({"do": "close", "n": [8472]}), asked()), ((200, {"ok": False, "message": "It did not work."}), ["close 8472"]))
check("a stop and a target", (press({"do": "move", "n": [8472, 3655.5, 3610]})[0], asked()), (200, ["move 8472 3655.5 3610"]))
silent = (502, {"ok": False, "message": "No answer. Look at the trade before you try again."})
check("it broke: not taken for a yes, and no details", (press({"do": "even", "n": [8472]}), asked()), (silent, ["even 8472"]))
server.DESK_WAIT_S = .7
check("it takes too long: the same", press({"do": "half", "n": [8472]}), silent)
time.sleep(1.6)
check("...but it is left to finish, never stopped halfway", ((folder / "late.txt").exists(), asked()), (True, ["half 8472"]))
server.DESK_WAIT_S = 30

# ── who may press ───────────────────────────────────────────────────────
check("nobody without a login", [press({"do": "all"}, Cookie=c)[0] for c in (None, "terra=wrong", "terra=old")], [401] * 3)
port = web.server_port
check("no other site, whatever it calls itself", [press({"do": "all"}, **h)[0] for h in (
    dict(Origin="https://evil.example"), dict(Origin="null"), dict(Origin=None), dict(Origin=f"http://127.0.0.1:{port + 1}"), dict(Origin=f"https://{here}"),
    dict(Host="evil.example", Origin="http://evil.example"), dict(Host=f"evil.example:{port}", Origin=f"http://evil.example:{port}"), dict(Content_Type="text/plain"), dict(Content_Type=None))], [403] * 9)
check("localhost is this computer too", (press({"do": "check"}, Host=f"localhost:{port}", Origin=f"http://localhost:{port}")[0], asked()), (200, ["check"]))
check("only what a button can ask for", [press(b)[0] for b in (
    {"do": "close"}, {"do": "close", "n": []}, {"do": "close", "n": ["8472"]}, {"do": "close", "n": [True]}, {"do": "close", "n": [1.5]}, {"do": "close", "n": [1, 2]}, {"do": "close", "n": 1}, {"do": "close", "n": {"0": 1}},
    {"do": "move", "n": [1, "3650", 3610]}, {"do": "move", "n": [1, 3650]}, '{"do": "move", "n": [1, NaN, 3610]}', '{"do": "move", "n": [1, 1e999, 3610]}',
    {"do": "follow"}, {"do": "--offline"}, {"do": "check", "n": [1]}, {"do": None}, {"do": ["check"]}, {}, [], "x", "", '{"do": "check"' + " " * 400 + "}")], [400] * 22)
check("...and none of these started anything", asked(), [])
(folder / "desk.json").unlink()
check("no copy trader here: nothing to press, and the page is told", (press({"do": "check"})[0], "_error" in ask("GET", "/api/desk", Cookie="terra=me")[1], asked()), (404, True, []))
check("...and the phone still gets the rest", ("_error" in phone()[1]["desk"], phone()[1]["paper"]), (True, [{"name": "Test", "desk": True, "n": 1}]))

# ── the page ────────────────────────────────────────────────────────────
page = (server.HERE / "index.html").read_text(encoding="utf-8")
check("its buttons are the ones the server knows", set(re.findall(r'\bact\("(\w+)"', page)), set(server.DESK))
check("every link on the page leads to a part of it", [a for a in re.findall(r'href="#(\w+)"', page) if f'id="{a}"' not in page], [])
check("a tap on a phone message too", [p for p in ("desk", "tests") if f'<section class="bay{" desk-only" * (p == "desk")}" id="{p}">' not in page], [])
check("the phone's copy shows none of them", [b for b in re.findall(r'<div class="(acts[^"]*)"(?: id="deskActs")?>', page[page.index('id="desk"'):page.index('id="tests"')] + page[page.index("function renderDesk"):page.index("const say")]) if "local-only" not in b], [])
public = [server.HERE / f for f in ("index.html", "server.py", "push.py", "README.md", "demo.json", "check_desk.py", "check_push.py")]
check("the group's name is in none of the public files", [f.name for f in public if "xateb"[::-1] in f.read_text(encoding="utf-8").lower()], [])

web.shutdown()
print(f"{done - failed}/{done} trade desk checks passed")
raise SystemExit(bool(failed))
