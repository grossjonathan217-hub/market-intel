"""Kurzvideo-Automat: Story → Stimme → Schnitt → Upload (YouTube Shorts, TikTok).

Befehle:
  python -m shorts run              Fällige Zeitpunkte abarbeiten (für den Zeitplan; erstellt + lädt hoch)
  python -m shorts make [N]         N Videos nur erstellen (Vorschau, kein Upload)
  python -m shorts make 1 --demo    Testvideo ohne KI-Schlüssel (eingebaute Beispielgeschichte)
  python -m shorts upload DIR       Ein fertiges Video (Ordner mit video.mp4 + meta.json) hochladen
  python -m shorts prepare-bg V.mp4  Eigene Videos (z. B. Gameplay) als Hintergrund aufbereiten (ohne Ton)
  python -m shorts auth-youtube     Einmalig: YouTube-Zugang einrichten (auf deinem PC ausführen)
  python -m shorts auth-tiktok      Einmalig: TikTok-Zugang einrichten (auf deinem PC ausführen)
  python -m shorts due              Anzahl jetzt fälliger Videos (für den Workflow)
  python -m shorts status           Zeigt Einstellungen, verbundene Plattformen und heutige Videos
"""
from __future__ import annotations

import json
import logging
import os
import random
import shutil
import sys
import time
import urllib.parse
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from . import footage, render, state as state_mod, story as story_mod, subtitles, tts, visuals
from .upload import tiktok, youtube

log = logging.getLogger("shorts")
ROOT = Path(__file__).resolve().parents[2]
CFG_DIR = ROOT / "shorts"
STATE_PATH = Path(os.environ.get("SHORTS_STATE", ROOT / "shorts_state" / "state.json"))
OUT_DIR = Path(os.environ.get("SHORTS_OUT", ROOT / "shorts_out"))
BG_CACHE = Path(os.environ.get("SHORTS_BG_CACHE", ROOT / "shorts_bg_cache"))
WORDS_PER_SEC = 2.6


def load_cfg() -> dict:
    cfg = yaml.safe_load((CFG_DIR / "config.yaml").read_text("utf-8"))
    cfg["formats"] = yaml.safe_load((CFG_DIR / "formats.yaml").read_text("utf-8"))["formats"]
    return cfg


def now_local(cfg: dict) -> datetime:
    return datetime.now(ZoneInfo(cfg.get("timezone", "Europe/Berlin")))


def due_count(cfg: dict, now: datetime, done_today: int) -> int:
    slots = cfg.get("slots", [])[: cfg.get("videos_per_day", 10)]
    due = sum(1 for s in slots if now.strftime("%H:%M") >= s)
    return max(0, min(due - done_today, cfg.get("max_per_run", 2)))


# ------------------------------------------------------------------ ein Video erstellen
def create_video(cfg: dict, st: dict, rng: random.Random, demo: bool = False) -> Path:
    dcfg, vcfg = cfg["duration"], cfg["video"]
    recent = [h.get("format") for h in st["history"]]
    fmt = story_mod.pick_format(cfg["formats"], recent, rng)
    titles = [h["title"] for h in st["history"]]
    stamp = now_local(cfg).strftime("%Y%m%d-%H%M%S")
    work = OUT_DIR / now_local(cfg).strftime("%Y-%m-%d") / f"{stamp}-{fmt['id']}"
    work.mkdir(parents=True, exist_ok=True)

    story = dict(story_mod.DEMO_STORY) if demo else story_mod.generate(fmt, cfg, titles, dcfg.get("target_words", 200))
    story["language"] = cfg.get("language", "de")
    log.info("Story [%s]: %s (%d Wörter)", story["format"], story["title"], len(story["narration"].split()))

    voice_map = tts.assign_voices(story, cfg["voices"], rng, cfg.get("max_voices", 3))
    voice = voice_map["erzaehler"]
    rate = cfg.get("voice_rate", "+0%")
    audio = work / "voice.mp3"
    for attempt in range(3):
        voice_map = {**tts.assign_voices(story, cfg["voices"], rng, cfg.get("max_voices", 3)), **voice_map}
        words, dur = tts.synthesize_segments(story["segments"], voice_map, rate, audio)
        log.info("Sprachausgabe: %.1f s (%s)", dur, ", ".join(f"{k}={v}" for k, v in voice_map.items()))
        if dur >= dcfg["min_seconds"]:
            break
        deficit = dcfg["min_seconds"] - dur
        if demo:
            raise RuntimeError(f"Demo-Audio zu kurz ({dur:.1f}s)")
        if deficit < 4 and attempt == 0:
            rate = "-4%"  # minimal langsamer sprechen reicht
            continue
        story = story_mod.extend(story, int(deficit * WORDS_PER_SEC) + 20, cfg)
    else:
        raise RuntimeError(f"Video bleibt unter {dcfg['min_seconds']} s ({dur:.1f} s) – verworfen")
    if dur > dcfg.get("max_seconds", 170):
        raise RuntimeError(f"Video zu lang ({dur:.0f} s) – verworfen")

    ass = work / "subs.ass"
    speakers = list(voice_map)
    ass.write_text(subtitles.build_ass(words, story["title"], dur, vcfg, speakers), "utf-8")

    bg_dir, music_dir = CFG_DIR / "assets" / "background", CFG_DIR / "assets" / "music"
    segs, visual_info = [], None
    acfg = {**cfg.get("ai_visuals", {}), "_llm": cfg.get("llm", {})}
    if acfg.get("enabled"):
        try:
            segs, visual_info = visuals.build(story, words, dur + 0.6, work, acfg, vcfg, rng)
        except Exception as e:  # noqa: BLE001
            log.warning("KI-Hintergrund fehlgeschlagen (%s) – Ersatz: eigene Clips/Stockvideos", e)
            if acfg.get("required"):
                raise
    if not segs:
        clips = footage.local_files(bg_dir, footage.VIDEO_EXT)
        clips += footage.download_urls(cfg["background"].get("urls", []), BG_CACHE)
        if not clips:
            queries = story.get("bg_keywords", []) + fmt.get("keywords", []) + cfg["background"]["pexels_queries"]
            clips = footage.pexels_clips(queries, OUT_DIR / "_pexels_cache", rng)
        segs = footage.plan_segments(clips, dur + 0.6, tuple(vcfg.get("cut_every_seconds", [3.5, 6])), rng)
    music_files = footage.local_files(music_dir, footage.AUDIO_EXT)
    music = rng.choice(music_files) if music_files else None

    video = render.render(work / "video.mp4", audio, ass, dur, segs, music, vcfg, rng)
    final = tts.probe_duration(video)
    background = visual_info or ([str(s[0].name) for s in segs] or "gradient")
    meta = {**story, "voice": voice, "voices": voice_map, "duration": round(final, 2), "background": background,
            "music": music.name if music else None, "demo": demo, "created": now_local(cfg).isoformat()}
    (work / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")
    (work / "caption.txt").write_text(tiktok.caption(story) + "\n", "utf-8")
    audio.unlink(missing_ok=True)
    shutil.rmtree(work / "scenes", ignore_errors=True)  # Zwischenclips löschen (Platz sparen)
    st["history"].append({"title": story["title"], "format": story["format"], "date": meta["created"]})
    log.info("Fertig: %s (%.1f s)", video, final)
    return work


# ------------------------------------------------------------------ hochladen
def upload_dir(work: Path, cfg: dict, st: dict) -> list[dict]:
    meta = json.loads((work / "meta.json").read_text("utf-8"))
    if meta.get("demo"):
        log.info("Demo-Video wird nicht hochgeladen")
        return []
    video, ucfg = work / "video.mp4", cfg.get("upload", {})
    day = now_local(cfg).strftime("%Y-%m-%d")
    dstat = st["days"].setdefault(day, {"made": 0, "youtube": 0, "tiktok": 0})
    results = []
    targets = []
    if ucfg.get("youtube"):
        if not youtube.configured():
            log.warning("YouTube übersprungen: Secrets YT_CLIENT_ID/YT_CLIENT_SECRET/YT_REFRESH_TOKEN fehlen")
        elif dstat["youtube"] >= ucfg.get("youtube_max_per_day", 6):
            log.warning("YouTube übersprungen: Tageslimit %s erreicht (API-Kontingent)", ucfg.get("youtube_max_per_day", 6))
        else:
            targets.append("youtube")
    if ucfg.get("tiktok"):
        if tiktok.configured():
            targets.append("tiktok")
        else:
            log.warning("TikTok übersprungen: Secrets TIKTOK_CLIENT_KEY/TIKTOK_CLIENT_SECRET/TIKTOK_REFRESH_TOKEN fehlen")
    for t in targets:
        try:
            res = youtube.upload(video, meta, ucfg) if t == "youtube" else tiktok.upload(video, meta, ucfg, st)
            dstat[t] += 1
        except Exception as e:  # noqa: BLE001
            log.error("%s-Upload fehlgeschlagen: %s", t, e)
            res = {"platform": t, "error": str(e)[:300]}
        res.update({"title": meta["title"], "time": now_local(cfg).isoformat(), "dir": work.name})
        results.append(res)
        st["uploads"].append(res)
    (work / "uploads.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), "utf-8")
    return results


def summary(lines: list[str]) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    text = "\n".join(lines) + "\n"
    print(text)
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text)


# ------------------------------------------------------------------ Befehle
def cmd_run(cfg: dict, force: int | None = None) -> int:
    st = state_mod.load(STATE_PATH)
    now = now_local(cfg)
    day = now.strftime("%Y-%m-%d")
    dstat = st["days"].setdefault(day, {"made": 0, "youtube": 0, "tiktok": 0})
    n = force if force is not None else due_count(cfg, now, dstat["made"])
    if n == 0:
        log.info("Nichts fällig (%s, heute %d/%d erstellt)", now.strftime("%H:%M"), dstat["made"], cfg["videos_per_day"])
        return 0
    rng = random.Random()
    lines, errors = [f"## Kurzvideos {now:%d.%m.%Y %H:%M}"], 0
    for _ in range(n):
        try:
            work = create_video(cfg, st, rng)
        except Exception as e:  # noqa: BLE001
            log.exception("Video konnte nicht erstellt werden")
            lines.append(f"- ❌ Erstellung fehlgeschlagen: {e}")
            errors += 1
            continue
        dstat["made"] += 1
        state_mod.save(STATE_PATH, st)
        res = upload_dir(work, cfg, st)
        meta = json.loads((work / "meta.json").read_text("utf-8"))
        up = ", ".join(f"{r['platform']}: {r.get('url') or r.get('privacy') or ''}" if "error" not in r
                       else f"{r['platform']}: ❌ {r['error'][:120]}" for r in res) or "kein Upload konfiguriert"
        lines.append(f"- ✅ **{meta['title']}** ({meta['duration']:.0f} s, {meta['format']}) → {up}")
        state_mod.save(STATE_PATH, st)
    lines.append(f"\nHeute: {dstat['made']}/{cfg['videos_per_day']} erstellt · YouTube {dstat['youtube']} · TikTok {dstat['tiktok']}")
    summary(lines)
    return 1 if errors == n else 0


def cmd_make(cfg: dict, n: int, demo: bool) -> int:
    st = state_mod.load(STATE_PATH)
    rng = random.Random()
    ok = 0
    for _ in range(n):
        try:
            work = create_video(cfg, st, rng, demo=demo)
            ok += 1
            print(work / "video.mp4")
        except Exception:  # noqa: BLE001
            log.exception("Video konnte nicht erstellt werden")
        if not demo:
            state_mod.save(STATE_PATH, st)
    summary([f"## Vorschau: {ok}/{n} Videos erstellt (Download unter 'Artifacts')"])
    return 0 if ok else 1


def _ask(prompt: str) -> str:
    return input(prompt).strip()


def cmd_auth_youtube() -> int:
    cid = os.environ.get("YT_CLIENT_ID") or _ask("YouTube Client-ID: ")
    secret = os.environ.get("YT_CLIENT_SECRET") or _ask("YouTube Client-Secret: ")
    print("\n1) Öffne diesen Link, melde dich mit dem YouTube-Kanal an und erlaube den Zugriff:\n")
    print(youtube.auth_url(cid))
    print("\n2) Danach landest du auf einer Seite 'localhost' (darf eine Fehlermeldung zeigen).")
    url = _ask("   Kopiere die komplette Adresse aus der Adresszeile hierher: ")
    code = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("code", [url])[0]
    tok = youtube.exchange_code(cid, secret, code)
    if "refresh_token" not in tok:
        print("Kein Refresh-Token erhalten. Zugriff unter myaccount.google.com/permissions entfernen und erneut versuchen.")
        return 1
    print(f"\nFertig! Als GitHub-Secret YT_REFRESH_TOKEN speichern:\n\n{tok['refresh_token']}\n")
    return 0


def cmd_auth_tiktok() -> int:
    key = os.environ.get("TIKTOK_CLIENT_KEY") or _ask("TikTok Client Key: ")
    secret = os.environ.get("TIKTOK_CLIENT_SECRET") or _ask("TikTok Client Secret: ")
    redirect = os.environ.get("TIKTOK_REDIRECT_URI") or _ask("Redirect-URI (genau wie in der TikTok-App eingetragen): ")
    print("\n1) Öffne diesen Link, melde dich mit dem TikTok-Account an und erlaube den Zugriff:\n")
    print(tiktok.auth_url(key, redirect))
    url = _ask("\n2) Kopiere die komplette Adresse, auf der du danach landest, hierher: ")
    code = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("code", [url])[0]
    tok = tiktok.exchange_code(key, secret, urllib.parse.unquote(code), redirect)
    if "refresh_token" not in tok:
        print(f"Fehler: {tok}")
        return 1
    print(f"\nFertig! Als GitHub-Secret TIKTOK_REFRESH_TOKEN speichern:\n\n{tok['refresh_token']}\n")
    return 0


def cmd_status(cfg: dict) -> int:
    st = state_mod.load(STATE_PATH)
    day = now_local(cfg).strftime("%Y-%m-%d")
    print(f"KI: {story_mod.provider() or 'NICHT eingerichtet'}")
    print(f"YouTube: {'verbunden' if youtube.configured() else 'nicht eingerichtet'} · "
          f"TikTok: {'verbunden' if tiktok.configured() else 'nicht eingerichtet'} ({cfg['upload'].get('tiktok_mode')})")
    ac = cfg.get("ai_visuals", {})
    vp = visuals.video_provider(visuals.choose_provider(ac))
    print(f"KI-Hintergrund: {'aus' if not ac.get('enabled') else ac.get('mode')} · KI-Videos: "
          f"{vp or 'NICHT möglich – FAL_KEY oder REPLICATE_API_TOKEN fehlt'}")
    print(f"Pexels (Ersatz): {'ja' if os.environ.get('PEXELS_API_KEY') else 'nein'} · eigene Clips: "
          f"{len(footage.local_files(CFG_DIR / 'assets' / 'background', footage.VIDEO_EXT))}")
    print(f"Heute: {st['days'].get(day, {})} · Zeitpunkte: {', '.join(cfg['slots'])}")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    cfg = load_cfg()
    t0 = time.time()
    try:
        if cmd == "run":
            return cmd_run(cfg)
        if cmd == "make":
            nums = [a for a in argv[1:] if a.isdigit()]
            return cmd_make(cfg, int(nums[0]) if nums else 1, "--demo" in argv)
        if cmd == "upload":
            st = state_mod.load(STATE_PATH)
            res = upload_dir(Path(argv[1]), cfg, st)
            state_mod.save(STATE_PATH, st)
            print(json.dumps(res, ensure_ascii=False, indent=1))
            return 0 if res and all("error" not in r for r in res) else 1
        if cmd == "prepare-bg":  # eigene Videos als Hintergrund aufbereiten
            files = [Path(a) for a in argv[1:] if not a.startswith("--")]
            made = footage.prepare(files, CFG_DIR / "assets" / "background")
            print(f"{len(made)} Hintergrund-Clips in shorts/assets/background")
            return 0 if made else 1
        if cmd == "auth-youtube":
            return cmd_auth_youtube()
        if cmd == "auth-tiktok":
            return cmd_auth_tiktok()
        if cmd == "due":  # für den Workflow: lohnt sich der Lauf? (Ausgabe: Anzahl fälliger Videos)
            st = state_mod.load(STATE_PATH)
            made = st["days"].get(now_local(cfg).strftime("%Y-%m-%d"), {}).get("made", 0)
            print(due_count(cfg, now_local(cfg), made))
            return 0
        if cmd == "status":
            return cmd_status(cfg)
        print(__doc__)
        return 2
    finally:
        log.info("Laufzeit %.0f s", time.time() - t0)


if __name__ == "__main__":
    sys.exit(main())
