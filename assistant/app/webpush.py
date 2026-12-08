"""Web-Push (RFC 8291 + VAPID RFC 8292) ohne Zusatzpakete außer `cryptography`.

Damit bekommt die Web-App auf dem iPhone (ab iOS 16.4, als Home-Bildschirm-App) echte Benachrichtigungen.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import struct
import time
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64u_dec(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _raw_pub(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


class Vapid:
    def __init__(self, path: str):
        if os.path.exists(path):
            with open(path, "rb") as f:
                self.key = serialization.load_pem_private_key(f.read(), password=None)
        else:
            self.key = ec.generate_private_key(ec.SECP256R1())
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "wb") as f:
                f.write(self.key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                               serialization.NoEncryption()))
            os.chmod(path, 0o600)

    @property
    def public_key(self) -> str:
        """Für pushManager.subscribe({applicationServerKey})."""
        return b64u(_raw_pub(self.key.public_key()))

    def header(self, endpoint: str, sub: str) -> str:
        u = urlsplit(endpoint)
        claims = {"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": sub}
        signing = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}).encode()) + "." + b64u(json.dumps(claims).encode())
        r, s = decode_dss_signature(self.key.sign(signing.encode(), ec.ECDSA(hashes.SHA256())))
        jwt = signing + "." + b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
        return f"vapid t={jwt}, k={self.public_key}"


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:length]


def encrypt(payload: bytes, p256dh: str, auth: str, salt: bytes | None = None,
            server_key: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """aes128gcm-Inhalt nach RFC 8291 (ein Datensatz)."""
    ua_pub_raw = b64u_dec(p256dh)
    ua_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub_raw)
    server_key = server_key or ec.generate_private_key(ec.SECP256R1())
    as_pub_raw = _raw_pub(server_key.public_key())
    secret = server_key.exchange(ec.ECDH(), ua_pub)
    ikm = _hkdf(b64u_dec(auth), secret, b"WebPush: info\x00" + ua_pub_raw + as_pub_raw, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    body = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack("!I", 4096) + bytes([len(as_pub_raw)]) + as_pub_raw + body


async def send(client: httpx.AsyncClient, vapid: Vapid, sub: dict, data: dict, contact: str, ttl: int = 86400) -> int:
    """Schickt eine Benachrichtigung. Gibt den HTTP-Status zurück (404/410 = Abo abgelaufen)."""
    body = encrypt(json.dumps(data).encode(), sub["p256dh"], sub["auth"])
    r = await client.post(sub["endpoint"], content=body, headers={
        "Authorization": vapid.header(sub["endpoint"], contact), "TTL": str(ttl), "Urgency": "normal",
        "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream"}, timeout=15)
    return r.status_code
