"""YouTube-Upload über die offizielle YouTube Data API v3 (OAuth, ohne zusätzliche Google-Bibliotheken)."""
from __future__ import annotations

import json
import logging
import os
import urllib.parse
from pathlib import Path

import requests

log = logging.getLogger("shorts.youtube")
TOKEN_URL = "https://oauth2.googleapis.com/token"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
SCOPE = "https://www.googleapis.com/auth/youtube.upload"
REDIRECT = "http://localhost:8080/"


def configured() -> bool:
    return all(os.environ.get(k, "").strip() for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))


def auth_url(client_id: str) -> str:
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": REDIRECT, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent"})


def exchange_code(client_id: str, client_secret: str, code: str) -> dict:
    r = requests.post(TOKEN_URL, data={"client_id": client_id, "client_secret": client_secret, "code": code,
                                       "grant_type": "authorization_code", "redirect_uri": REDIRECT}, timeout=30)
    r.raise_for_status()
    return r.json()


def access_token() -> str:
    r = requests.post(TOKEN_URL, timeout=30, data={
        "client_id": os.environ["YT_CLIENT_ID"].strip(), "client_secret": os.environ["YT_CLIENT_SECRET"].strip(),
        "refresh_token": os.environ["YT_REFRESH_TOKEN"].strip(), "grant_type": "refresh_token"})
    if r.status_code >= 400:
        raise RuntimeError(f"YouTube-Anmeldung fehlgeschlagen ({r.status_code}): {r.text[:300]} – "
                           "Refresh-Token neu erzeugen (python -m shorts auth-youtube). Läuft die Google-App noch im "
                           "Testmodus, verfallen Tokens nach 7 Tagen → App auf 'In Produktion' stellen.")
    return r.json()["access_token"]


def metadata(story: dict, ucfg: dict) -> dict:
    tags = story.get("hashtags", [])
    title = story.get("youtube_title") or story["title"]
    if "#shorts" not in title.lower() and len(title) <= 90:
        title = f"{title} #shorts"
    desc = f"{story['caption']}\n\n" + " ".join(f"#{t}" for t in tags + ["shorts"])
    if ucfg.get("label_ai_content", True):
        desc += "\n\nErzählt mit KI-Stimme. Geschichte ist fiktiv, sofern nicht anders angegeben."
    return {
        "snippet": {"title": title[:100], "description": desc[:4900], "tags": tags[:15],
                    "categoryId": str(ucfg.get("youtube_category", "24")),
                    "defaultLanguage": story.get("language", "de"), "defaultAudioLanguage": story.get("language", "de")},
        "status": {"privacyStatus": ucfg.get("youtube_privacy", "public"), "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": bool(ucfg.get("label_ai_content", True))},
    }


def upload(video: Path, story: dict, ucfg: dict) -> dict:
    token = access_token()
    meta = metadata(story, ucfg)
    size = video.stat().st_size
    init = requests.post(UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status"}, timeout=60,
                         headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
                                  "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)},
                         data=json.dumps(meta))
    if init.status_code == 403 and "quota" in init.text.lower():
        raise QuotaError("YouTube-Tageskontingent erschöpft (Standard: ca. 6 Uploads/Tag) – wird morgen nachgeholt")
    if init.status_code >= 400:
        raise RuntimeError(f"YouTube-Upload-Start fehlgeschlagen ({init.status_code}): {init.text[:400]}")
    with open(video, "rb") as f:
        r = requests.put(init.headers["Location"], data=f, timeout=900,
                         headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4",
                                  "Content-Length": str(size)})
    if r.status_code >= 400:
        raise RuntimeError(f"YouTube-Upload fehlgeschlagen ({r.status_code}): {r.text[:400]}")
    vid = r.json()["id"]
    status = r.json().get("status", {}).get("privacyStatus")
    log.info("YouTube: hochgeladen https://youtube.com/shorts/%s (%s)", vid, status)
    return {"platform": "youtube", "id": vid, "url": f"https://youtube.com/shorts/{vid}", "privacy": status}


class QuotaError(RuntimeError):
    pass
