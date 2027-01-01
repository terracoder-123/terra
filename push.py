"""Notifications for the Terra app on an iPhone (Web Push), sent straight from this laptop.

    python push.py <code>     connect a phone; Terra on the phone shows the code under Notifications

A message is sealed for the phone (RFC 8291), so Apple passes it on without being able to read it.
The laptop's key and the phones are in terra.push.json, what was already told in terra.told.json (both git-ignored).
"""
import base64
import hashlib
import json
import os
import secrets
import ssl
import sys
import time
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import certifi
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

HERE = Path(__file__).resolve().parent
FILE = Path(os.environ.get("TERRA_PUSH", HERE / "terra.push.json"))
TOLD = Path(os.environ.get("TERRA_TOLD", HERE / "terra.told.json"))
OPENS = "https://terracoder-123.github.io/terra/#"           # where a tap on a message leads, with the part of the page
CURVE = ec.SECP256R1()
TRUST = ssl.create_default_context(cafile=certifi.where())     # Windows only loads Apple's authority once a Windows program asks for it


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def save(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def setup() -> dict:
    """The laptop's key and the connected phones. The key is made on first use; a new one would cut every phone off."""
    if not FILE.exists():
        secret = ec.generate_private_key(CURVE).private_numbers().private_value
        save(FILE, {"key": b64(secret.to_bytes(32, "big")), "phones": []})
    return json.loads(FILE.read_text(encoding="utf-8"))


def laptop_key() -> ec.EllipticCurvePrivateKey:
    return ec.derive_private_key(int.from_bytes(unb64(setup()["key"]), "big"), CURVE)


def point(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def public() -> dict:
    """For the page: the key a phone needs to connect, and fingerprints of the phones that are."""
    return {"key": base64.b64encode(point(laptop_key())).decode(),
            "phones": [hashlib.sha256(p["endpoint"].encode()).hexdigest()[:16] for p in setup()["phones"]]}


# ── one message ─────────────────────────────────────────────────────────
def seal(text: bytes, p256dh: bytes, auth: bytes, salt: bytes | None = None, once: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """RFC 8291. salt and once are new for every message; only the test gives them."""
    salt, once = salt or secrets.token_bytes(16), once or ec.generate_private_key(CURVE)
    derive = lambda salt, key, info, n: HKDF(hashes.SHA256(), n, salt, info).derive(key)
    shared = once.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(CURVE, p256dh))
    key = derive(auth, shared, b"WebPush: info\0" + p256dh + point(once), 32)
    sealed = AESGCM(derive(salt, key, b"Content-Encoding: aes128gcm\0", 16)).encrypt(
        derive(salt, key, b"Content-Encoding: nonce\0", 12), text + b"\2", None)
    return salt + (4096).to_bytes(4, "big") + bytes([65]) + point(once) + sealed


@lru_cache(maxsize=4)
def laptop_pass(service: str, period: int) -> str:
    """Shows the push service that the message comes from this laptop (RFC 8292). One pass lasts 6 to 12 hours: Apple does not want a new one for every message."""
    part = lambda d: b64(json.dumps(d).encode())
    words = part({"typ": "JWT", "alg": "ES256"}) + "." + part({"aud": service, "exp": (period + 2) * 21600, "sub": "https://example.com"})
    r, s = decode_dss_signature(laptop_key().sign(words.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={words}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={b64(point(laptop_key()))}"


def send(phone: dict, title: str, text: str, part: str = "tests") -> None:
    """Raises HTTPError if the push service refuses it, another OSError if there is no way through."""
    # 8030 marks a message that the iPhone shows by itself (Declarative Web Push, iOS 18.4 and newer)
    note = {"web_push": 8030, "notification": {"title": title, "body": text, "navigate": OPENS + part}}
    to = urlsplit(phone["endpoint"])
    urllib.request.urlopen(urllib.request.Request(
        phone["endpoint"], seal(json.dumps(note).encode(), unb64(phone["p256dh"]), unb64(phone["auth"])),
        {"Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "86400", "Urgency": "high",
         "Authorization": laptop_pass(f"{to.scheme}://{to.netloc}", int(time.time() // 21600))}), timeout=20, context=TRUST).close()


# ── what to tell ────────────────────────────────────────────────────────
def tell(news: dict, desk: str = "") -> None:
    """Send what is new. news: {"folder/trade": [title, text]}; a trade is told again when its words change.
    desk: the folder whose trades are on the trade desk. The others are under the other tests."""
    told = json.loads(TOLD.read_text(encoding="utf-8")) if TOLD.exists() else dict(news)     # the first time, all of it is old news
    for name, words in news.items():
        if told.get(name) == words:
            continue
        for phone in setup()["phones"]:
            try:
                send(phone, *words, "desk" if name.split("/")[0] == desk else "tests")
                print(time.strftime("%H:%M:%S"), "notification sent")
            except urllib.error.HTTPError as e:
                if e.code == 429 or e.code >= 500:                # busy: the next round tries again
                    raise
                print(time.strftime("%H:%M:%S"), "notification refused:", e.code, e.read()[:200])
                if e.code in (404, 410):                          # the app was removed, or notifications were switched off
                    save(FILE, dict(setup(), phones=[p for p in setup()["phones"] if p != phone]))
        told[name] = words
        save(TOLD, told)
    save(TOLD, told)


def add(code: str) -> None:
    """Connect the phone that showed this code, and say hello to it."""
    try:
        phone = json.loads(base64.b64decode("".join(code.split()), validate=True))
        phone = {k: phone[k] for k in ("endpoint", "p256dh", "auth")}
    except (ValueError, KeyError, TypeError):
        raise SystemExit("The code is not complete. Copy it again.") from None
    to = urlsplit(phone["endpoint"])
    if to.scheme != "https" or not (to.hostname or "").endswith(".push.apple.com"):
        raise SystemExit("That is not an iPhone's code.")
    send(phone, "Terra notifications are on", "You will hear when a paper trade is taken, changes or closes.")
    save(FILE, dict(setup(), phones=[p for p in setup()["phones"] if p["endpoint"] != phone["endpoint"]] + [phone]))
    print("Connected. The phone should show a message now.")


if __name__ == "__main__":
    add(" ".join(sys.argv[1:]))
