"""python check_push.py: tests for the iPhone notifications. Nothing leaves this computer."""
import base64
import hashlib
import json
import os
import tempfile
import threading
import time
import urllib.error
from fnmatch import fnmatch
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
for name in ("SECRET", "PUBLISH_KEY", "PUSH", "TOLD"):
    os.environ["TERRA_" + name] = str(TMP / name.lower())

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
import push
import server

done = failed = 0


def check(name, got, want=True):
    global done, failed
    done += 1
    if got != want:
        failed += 1
        print(f"  [FAIL] {name}\n         got  {got}\n         want {want}")


def raises(kind, f, *a):
    try:
        f(*a)
    except kind as e:
        return str(e) or True
    return False


b64, raw = push.b64, push.unb64
private = lambda s: ec.derive_private_key(int.from_bytes(raw(s), "big"), ec.SECP256R1())
point = lambda key: key.public_key().public_bytes(push.Encoding.X962, push.PublicFormat.UncompressedPoint)

# ── sealing: the worked example in RFC 8291, section 5 ──────────────────
check("the sealed message is the one in the standard", b64(push.seal(
    b"When I grow up, I want to be a watermelon",
    raw("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"), raw("BTBZMqHH6r4Tts7J_aSIgg"),
    raw("DGv6ra1nlYgDCS1FRnbzlw"), private("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"))),
    "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")

# ── a pretend phone and a pretend push service ──────────────────────────
me, auth, came, answer = ec.generate_private_key(ec.SECP256R1()), os.urandom(16), [], [201]


class Apple(BaseHTTPRequestHandler):
    def do_POST(self):
        came.append(({k.lower(): v for k, v in self.headers.items()}, self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(answer[0])
        self.end_headers()

    def log_message(self, *a):
        pass


apple = HTTPServer(("127.0.0.1", 0), Apple)
threading.Thread(target=apple.serve_forever, daemon=True).start()
here = f"http://127.0.0.1:{apple.server_port}"
phone = {"endpoint": here + "/phone", "p256dh": b64(point(me)), "auth": b64(auth)}


def read(body):
    """What the phone does with it."""
    salt, sender, sealed = body[:16], body[21:21 + body[20]], body[21 + body[20]:]
    hk = lambda salt, key, info, n: HKDF(hashes.SHA256(), n, salt, info).derive(key)
    shared = me.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender))
    key = hk(auth, shared, b"WebPush: info\0" + point(me) + sender, 32)
    text = AESGCM(hk(salt, key, b"Content-Encoding: aes128gcm\0", 16)).decrypt(hk(salt, key, b"Content-Encoding: nonce\0", 12), sealed, None)
    return json.loads(text.rstrip(b"\2"))


push.send(phone, "Paper: sell opened", "Sold at 1,234.5. Stop −$92 ✓")
head, body = came.pop()
note = read(body)["notification"]
check("only the phone can read it, and it reads right", (read(body)["web_push"], note["title"], note["body"]), (8030, "Paper: sell opened", "Sold at 1,234.5. Stop −$92 ✓"))
check("a tap opens the tests", note["navigate"].endswith("/terra/#tests"))
push.send(phone, "a", "b", "desk")
check("...or the trade desk", read(came.pop()[1])["notification"]["navigate"].endswith("/terra/#desk"))
check("the headers the push service needs", (head["content-encoding"], int(head["ttl"]) > 0, head["urgency"] in ("normal", "high")), ("aes128gcm", True, True))

# ── the pass that shows the message comes from this laptop ──────────────
scheme, _, rest = head["authorization"].partition(" ")
token, key = (x.strip().partition("=")[2] for x in rest.split(","))
top, claims, sig = token.split(".")
claims = json.loads(raw(claims))
sig = raw(sig)
ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw(key)).verify(
    encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")), token.rpartition(".")[0].encode(), ec.ECDSA(hashes.SHA256()))
check("signed with the key the phone was given", (scheme, base64.b64encode(raw(key)).decode(), json.loads(raw(top))["alg"]), ("vapid", push.public()["key"], "ES256"))
check("made out to that push service, for less than a day", (claims["aud"], 3600 < claims["exp"] - time.time() < 86400), (here, True))
check("the contact is an address of the right kind and says nothing about the user", (claims["sub"].startswith(("https://", "mailto:")), "terracoder" in claims["sub"]), (True, False))
push.send(phone, "a", "b")
check("the pass is kept, not made anew for each message", came.pop()[0]["authorization"] == head["authorization"])

check("Apple's certificate authority is trusted, and certificates are checked", ("COMODO ECC Certification Authority" in str(push.TRUST.get_ca_certs()), push.TRUST.check_hostname, push.TRUST.verify_mode.name), (True, True, "CERT_REQUIRED"))

# ── what gets told, and when ────────────────────────────────────────────
save_phones = lambda *phones: push.save(push.FILE, dict(push.setup(), phones=list(phones)))
heard = lambda: [read(came.pop(0)[1])["notification"]["title"] for _ in range(len(came))]
save_phones(phone)
push.tell({"a/1": ["old", "x"]})
check("the first time, what is already there is old news", heard(), [])
push.tell({"a/1": ["old", "x"], "a/2": ["new", "y"]})
check("something new is told", heard(), ["new"])
push.tell({"a/1": ["old", "x"], "a/2": ["new", "y"]})
check("...once", heard(), [])
push.tell({"a/1": ["old", "x"], "a/2": ["changed", "y"]})
check("...and again when its words change", heard(), ["changed"])
push.tell({})
push.tell({"a/1": ["old", "x"], "a/2": ["changed", "y"]})
check("a list that was missing for a moment is not news", heard(), [])
answer[0] = 503
check("the push service is busy: it says so", bool(raises(urllib.error.HTTPError, push.tell, {"a/3": ["later", "z"]})))
came.clear()
answer[0] = 201
push.tell({"a/3": ["later", "z"]})
check("...and the message goes out the next time", heard(), ["later"])
save_phones(dict(phone, endpoint="http://127.0.0.1:9/off"))
check("no internet: it says so", bool(raises(OSError, push.tell, {"a/4": ["offline", "z"]})))
save_phones(phone)
push.tell({"a/4": ["offline", "z"]})
check("...and the message goes out the next time", heard(), ["offline"])
answer[0] = 400
push.tell({"a/5": ["refused", "z"]})
came.clear()
push.tell({"a/5": ["refused", "z"]})
check("a refused message is not sent for ever", (heard(), len(push.setup()["phones"])), ([], 1))
answer[0] = 410
push.tell({"a/6": ["gone", "z"]})
came.clear()
check("a phone that is gone is forgotten", push.setup()["phones"], [])
answer[0] = 201
push.tell({"a/7": ["nobody", "z"]})
save_phones(phone)
push.tell({"a/7": ["nobody", "z"]})
check("a new phone does not get the old messages", heard(), [])
push.tell({"One paper trader/1": ["one", "z"], "Two paper trader/1": ["two", "z"]}, "Two paper trader")
check("a tap leads to where the trade is shown", {n["title"]: n["navigate"].split("#")[1] for n in (read(b)["notification"] for _, b in came)}, {"one": "tests", "two": "desk"})
came.clear()

# ── connecting a phone ──────────────────────────────────────────────────
sent, push_send = [], push.send
push.send = lambda p, *words: sent.append((p, words))
code = lambda **kw: base64.b64encode(json.dumps(dict(phone, **kw)).encode()).decode()
save_phones()
good = code(endpoint="https://web.push.apple.com/Qabc")
push.add(good[:60] + "\n " + good[60:])
check("a code broken over two lines still works, and the phone gets a hello", (push.setup()["phones"], [p["endpoint"] for p, _ in sent]), ([dict(phone, endpoint="https://web.push.apple.com/Qabc")], ["https://web.push.apple.com/Qabc"]))
push.add(good)
check("the same phone counts once", len(push.setup()["phones"]), 1)
check("half a code is refused", "Copy it again" in str(raises(SystemExit, push.add, good[:80])))
for bad in ("http://web.push.apple.com/Q", "https://web.push.apple.com.evil.example/Q", "https://127.0.0.1/Q", "file:///c:/x"):
    check(f"an address that is not Apple's is refused: {bad}", "not an iPhone" in str(raises(SystemExit, push.add, code(endpoint=bad))))
check("...and nothing was added", len(push.setup()["phones"]), 1)
push.send = push_send
shown = push.public()
check("the page gets the public key and a fingerprint, not the phone's address", (base64.b64decode(shown["key"])[0], len(base64.b64decode(shown["key"])), shown["phones"]),
      (4, 65, [hashlib.sha256(b"https://web.push.apple.com/Qabc").hexdigest()[:16]]))
check("the private key stays here", push.setup()["key"] in json.dumps(shown), False)

# ── the server's side ───────────────────────────────────────────────────
server.GOLD_DIR = TMP / "bots" / "gold"
for folder, text in (("One paper trader", '{"7": ["t", "x"]}'), ("Two paper trader", '{"7": ["t2"'), ("Three paper trader", '{"8": ["t3", "y"]}')):
    (TMP / "bots" / folder).mkdir(parents=True)
    (TMP / "bots" / folder / "alerts.json").write_text(text, encoding="utf-8")
check("every paper trader is heard, a broken file is skipped", server.news(), {"One paper trader/7": ["t", "x"], "Three paper trader/8": ["t3", "y"]})
check("no copy trader: no trade desk", server.desk_file(), None)
(TMP / "bots" / "Three paper trader" / "desk.json").write_text("{}", encoding="utf-8")
check("the one with a desk.json has the trade desk", server.desk_file().parent.name, "Three paper trader")
server.get_json = lambda *a, **k: {}
server.lab = lambda: {}
feed = server.terra()
check("the page is told how to connect a phone", feed["push"], shown)
check("what the messages say is not in the published copy", "alerts" in json.dumps(feed) or '"t3"' in json.dumps(feed), False)
site = Path(server.__file__).parent
check("the files a phone needs are served", [f for f in ("/manifest.webmanifest", "/assets/icon.png") if not (site / server.PUBLIC.get(f, "-")).is_file()], [])
check("the secret files never are", [f for f in server.PUBLIC.values() if "push" in f or "told" in f], [])
ignored = (site / ".gitignore").read_text(encoding="utf-8").split()
check("...and git leaves them alone", [f.name for f in (push.HERE / "terra.push.json", push.HERE / "terra.told.json") if not any(fnmatch(f.name, x) for x in ignored)], [])

print(f"{done - failed}/{done} notification checks passed")
raise SystemExit(bool(failed))
