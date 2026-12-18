"""Passkeys (WebAuthn) – Anmelden mit Face ID / Touch ID ohne Passwort.

Bewusst klein gehalten und ohne Zusatz-Paket: Bescheinigung „none“ (wir prüfen nicht, welches Gerät es ist),
dafür jede Anmeldung mit der Signatur des gespeicherten öffentlichen Schlüssels.
Unterstützt ES256 (Apple, Google, Microsoft), RS256 und EdDSA.
"""
from __future__ import annotations

import base64
import hashlib
import json
import struct

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa


class PasskeyError(ValueError):
    pass


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    s = str(s or "")
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# --- kleiner CBOR-Leser (reicht für attestationObject und COSE-Schlüssel) ---
def _cbor(b: bytes, i: int = 0):
    if i >= len(b):
        raise PasskeyError("CBOR zu kurz")
    ib = b[i]
    mt, ai = ib >> 5, ib & 31
    i += 1
    if ai < 24:
        val = ai
    elif ai in (24, 25, 26, 27):
        n = 1 << (ai - 24)
        if i + n > len(b):
            raise PasskeyError("CBOR zu kurz")
        val = int.from_bytes(b[i:i + n], "big")
        i += n
    else:
        raise PasskeyError("CBOR nicht unterstützt")
    if mt == 0:
        return val, i
    if mt == 1:
        return -1 - val, i
    if mt in (2, 3):
        if i + val > len(b):
            raise PasskeyError("CBOR zu kurz")
        s = b[i:i + val]
        return (s if mt == 2 else s.decode()), i + val
    if mt == 4:
        out = []
        for _ in range(val):
            x, i = _cbor(b, i)
            out.append(x)
        return out, i
    if mt == 5:
        out = {}
        for _ in range(val):
            k, i = _cbor(b, i)
            v, i = _cbor(b, i)
            out[k] = v
        return out, i
    if mt == 7:
        return {20: False, 21: True, 22: None}.get(ai), i
    raise PasskeyError("CBOR nicht unterstützt")


def cbor_decode(b: bytes):
    return _cbor(b, 0)


def _client(data_b64: str, typ: str, challenge: str, origin: str) -> bytes:
    raw = unb64u(data_b64)
    try:
        cd = json.loads(raw)
    except ValueError:
        raise PasskeyError("Ungültige Antwort") from None
    if cd.get("type") != typ:
        raise PasskeyError("Falscher Typ")
    if cd.get("challenge") != challenge:
        raise PasskeyError("Abgelaufen – bitte nochmal versuchen")
    if cd.get("origin") != origin:
        raise PasskeyError("Falsche Adresse")
    return raw


def _auth(ad: bytes, rp_id: str) -> tuple[int, int]:
    if len(ad) < 37:
        raise PasskeyError("Ungültige Antwort")
    if ad[:32] != hashlib.sha256(rp_id.encode()).digest():
        raise PasskeyError("Falsche Adresse")
    flags = ad[32]
    if not flags & 0x01:
        raise PasskeyError("Nicht bestätigt")
    return flags, struct.unpack(">I", ad[33:37])[0]


def _load_key(cose: dict):
    kty, alg = cose.get(1), cose.get(3)
    if kty == 2 and alg == -7:
        x, y = cose.get(-2), cose.get(-3)
        return ec.EllipticCurvePublicNumbers(int.from_bytes(x, "big"), int.from_bytes(y, "big"),
                                             ec.SECP256R1()).public_key()
    if kty == 3 and alg == -257:
        return rsa.RSAPublicNumbers(int.from_bytes(cose[-2], "big"), int.from_bytes(cose[-1], "big")).public_key()
    if kty == 1 and alg == -8:
        return ed25519.Ed25519PublicKey.from_public_bytes(cose[-2])
    raise PasskeyError("Schlüssel-Art wird nicht unterstützt")


def register_verify(cred: dict, challenge: str, origin: str, rp_id: str) -> dict:
    """Neuen Passkey prüfen. Gibt {"id", "key" (COSE als b64u), "count"} zurück."""
    resp = cred.get("response") or {}
    _client(resp.get("clientDataJSON"), "webauthn.create", challenge, origin)
    att, _ = cbor_decode(unb64u(resp.get("attestationObject")))
    if not isinstance(att, dict) or not isinstance(att.get("authData"), bytes):
        raise PasskeyError("Ungültige Antwort")
    ad = att["authData"]
    flags, count = _auth(ad, rp_id)
    if not flags & 0x40 or len(ad) < 55:
        raise PasskeyError("Kein Schlüssel in der Antwort")
    n = struct.unpack(">H", ad[53:55])[0]
    cid = ad[55:55 + n]
    if len(cid) != n or not n or n > 1023:
        raise PasskeyError("Ungültige Antwort")
    cose_raw = ad[55 + n:]
    cose, used = cbor_decode(cose_raw)
    if not isinstance(cose, dict):
        raise PasskeyError("Ungültige Antwort")
    _load_key(cose)  # wirft, wenn die Art nicht passt
    if b64u(cid) != str(cred.get("id") or cred.get("rawId") or ""):
        raise PasskeyError("Ungültige Antwort")
    return {"id": b64u(cid), "key": b64u(cose_raw[:used]), "count": count}


def login_verify(cred: dict, stored: dict, challenge: str, origin: str, rp_id: str) -> int:
    """Anmeldung prüfen (Signatur mit dem gespeicherten Schlüssel). Gibt den neuen Zähler zurück."""
    resp = cred.get("response") or {}
    raw = _client(resp.get("clientDataJSON"), "webauthn.get", challenge, origin)
    ad = unb64u(resp.get("authenticatorData"))
    _, count = _auth(ad, rp_id)
    if count and stored.get("count") and count <= stored["count"]:
        raise PasskeyError("Passkey wurde kopiert – bitte neu einrichten")
    cose, _ = cbor_decode(unb64u(stored["key"]))
    key = _load_key(cose)
    msg = ad + hashlib.sha256(raw).digest()
    sig = unb64u(resp.get("signature"))
    try:
        if isinstance(key, ec.EllipticCurvePublicKey):
            key.verify(sig, msg, ec.ECDSA(hashes.SHA256()))
        elif isinstance(key, rsa.RSAPublicKey):
            key.verify(sig, msg, padding.PKCS1v15(), hashes.SHA256())
        else:
            key.verify(sig, msg)
    except InvalidSignature:
        raise PasskeyError("Passkey ungültig") from None
    return count
