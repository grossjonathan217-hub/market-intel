"""TikTok-Upload über die offizielle Content Posting API.

Modi:
- inbox:  Video landet als Entwurf in der TikTok-App (Benachrichtigung). Dort Trend-Sound wählen und posten.
- direct: Direkt veröffentlichen. Solange die eigene TikTok-Entwickler-App nicht von TikTok geprüft ist,
          erlaubt TikTok nur private Posts (SELF_ONLY).
"""
from __future__ import annotations

import logging
import math
import os
import time
import urllib.parse
from pathlib import Path

import requests

log = logging.getLogger("shorts.tiktok")
API = "https://open.tiktokapis.com/v2"
AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
SCOPES = "user.info.basic,video.upload,video.publish"
CHUNK = 10 * 1024 * 1024


def configured() -> bool:
    return all(os.environ.get(k, "").strip() for k in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN"))


def auth_url(client_key: str, redirect_uri: str) -> str:
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_key": client_key, "scope": SCOPES, "response_type": "code",
        "redirect_uri": redirect_uri, "state": "shorts"})


def exchange_code(client_key: str, client_secret: str, code: str, redirect_uri: str) -> dict:
    r = requests.post(f"{API}/oauth/token/", timeout=30, headers={"Content-Type": "application/x-www-form-urlencoded"},
                      data={"client_key": client_key, "client_secret": client_secret, "code": code,
                            "grant_type": "authorization_code", "redirect_uri": redirect_uri})
    r.raise_for_status()
    return r.json()


def access_token(st: dict) -> str:
    """Erneuert das Zugriffstoken. Ein neues Refresh-Token wird im Zustand gespeichert (gilt 365 Tage)."""
    refresh = st.get("tokens", {}).get("tiktok_refresh") or os.environ["TIKTOK_REFRESH_TOKEN"].strip()
    r = requests.post(f"{API}/oauth/token/", timeout=30, headers={"Content-Type": "application/x-www-form-urlencoded"},
                      data={"client_key": os.environ["TIKTOK_CLIENT_KEY"].strip(),
                            "client_secret": os.environ["TIKTOK_CLIENT_SECRET"].strip(),
                            "grant_type": "refresh_token", "refresh_token": refresh})
    j = r.json() if r.content else {}
    if r.status_code >= 400 or "access_token" not in j:
        if st.get("tokens", {}).get("tiktok_refresh"):  # gespeichertes Token ungültig → Secret versuchen
            st["tokens"].pop("tiktok_refresh", None)
            return access_token(st)
        raise RuntimeError(f"TikTok-Anmeldung fehlgeschlagen: {str(j)[:300]} – Token neu erzeugen (python -m shorts auth-tiktok)")
    if j.get("refresh_token") and j["refresh_token"] != refresh:
        st.setdefault("tokens", {})["tiktok_refresh"] = j["refresh_token"]
    return j["access_token"]


def _post(path: str, token: str, body: dict) -> dict:
    r = requests.post(f"{API}{path}", json=body, timeout=60,
                      headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"})
    j = r.json() if r.content else {}
    err = j.get("error", {})
    if r.status_code >= 400 or (err.get("code") not in (None, "ok")):
        raise RuntimeError(f"TikTok {path}: HTTP {r.status_code} {err.get('code')} {err.get('message', '')[:300]}")
    return j.get("data", {})


def chunk_plan(size: int) -> tuple[int, int]:
    """TikTok: Teile 5–64 MB, das letzte Teil darf größer sein; Dateien < 64 MB als ein Teil."""
    if size <= 64 * 1024 * 1024:
        return size, 1
    return CHUNK, math.floor(size / CHUNK)


def caption(story: dict) -> str:
    tags = " ".join(f"#{t}" for t in story.get("hashtags", []))
    return f"{story['caption']} {tags}".strip()[:2200]


def upload(video: Path, story: dict, ucfg: dict, st: dict) -> dict:
    token = access_token(st)
    size = video.stat().st_size
    chunk, count = chunk_plan(size)
    source = {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": count}
    mode = ucfg.get("tiktok_mode", "inbox")
    if mode == "direct":
        info = _post("/post/publish/creator_info/query/", token, {})
        wanted = ucfg.get("tiktok_privacy", "PUBLIC_TO_EVERYONE")
        options = info.get("privacy_level_options") or ["SELF_ONLY"]
        privacy = wanted if wanted in options else ("SELF_ONLY" if "SELF_ONLY" in options else options[0])
        if privacy != wanted:
            log.warning("TikTok erlaubt '%s' nicht (erlaubt: %s) – verwende %s. Für öffentliche Posts muss die "
                        "TikTok-App geprüft sein (Audit).", wanted, options, privacy)
        post_info = {"title": caption(story), "privacy_level": privacy, "disable_comment": False,
                     "disable_duet": False, "disable_stitch": False, "video_cover_timestamp_ms": 1500,
                     "is_aigc": bool(ucfg.get("label_ai_content", True))}
        data = _post("/post/publish/video/init/", token, {"post_info": post_info, "source_info": source})
    else:
        privacy = "draft"
        data = _post("/post/publish/inbox/video/init/", token, {"source_info": source})

    url, pid = data["upload_url"], data["publish_id"]
    with open(video, "rb") as f:
        for i in range(count):
            start = i * chunk
            end = size - 1 if i == count - 1 else start + chunk - 1
            f.seek(start)
            part = f.read(end - start + 1)
            r = requests.put(url, data=part, timeout=600, headers={
                "Content-Type": "video/mp4", "Content-Length": str(len(part)),
                "Content-Range": f"bytes {start}-{end}/{size}"})
            if r.status_code not in (200, 201, 206):
                raise RuntimeError(f"TikTok-Upload Teil {i + 1}/{count} fehlgeschlagen: HTTP {r.status_code} {r.text[:200]}")

    status = "PROCESSING"
    for _ in range(30):
        time.sleep(5)
        try:
            status = _post("/post/publish/status/fetch/", token, {"publish_id": pid}).get("status", status)
        except RuntimeError as e:
            log.warning("TikTok-Status nicht abrufbar: %s", e)
            break
        if status in ("SEND_TO_USER_INBOX", "PUBLISH_COMPLETE", "FAILED"):
            break
    if status == "FAILED":
        raise RuntimeError(f"TikTok meldet Fehler bei Verarbeitung (publish_id {pid})")
    log.info("TikTok: %s (%s, Status %s)", "Entwurf gesendet" if mode != "direct" else "veröffentlicht", privacy, status)
    return {"platform": "tiktok", "id": pid, "mode": mode, "privacy": privacy, "status": status}
