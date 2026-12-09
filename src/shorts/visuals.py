"""KI-Hintergrund passend zur Geschichte: Szene für Szene eigene KI-Bilder bzw. KI-Videoclips.

Ablauf: Sprechtext nach Zeit in Szenen (~4–5 s) teilen → KI schreibt pro Szene einen Bild-Prompt
(einheitlicher Stil, gleiche Hauptfigur) → Bildgenerator erzeugt Hochkant-Bilder → jedes Bild wird mit
Kamerafahrt (Zoom/Schwenk) zum Clip ODER (Modus video/hybrid) von einem KI-Videomodell animiert.

Anbieter:
- pollinations: kostenlos, ohne Schlüssel (optional POLLINATIONS_TOKEN gegen Wartezeiten)
- fal:          FAL_KEY – Bilder (FLUX) und echte KI-Videos (Bild→Video), bezahlt pro Stück
- replicate:    REPLICATE_API_TOKEN – Bilder (FLUX), bezahlt pro Stück
"""
from __future__ import annotations

import json
import logging
import os
import random
import subprocess
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

import requests

from . import story as story_mod
from .tts import Word

log = logging.getLogger("shorts.visuals")


@dataclass
class Scene:
    start: float
    end: float
    text: str
    prompt: str = ""

    @property
    def length(self) -> float:
        return self.end - self.start


# ------------------------------------------------------------------ Szenen planen
def plan_scenes(words: list[Word], total: float, target: float = 4.5, max_len: float = 6.0) -> list[Scene]:
    """Teilt den Text in Szenen; Schnitte bevorzugt an Satz-/Kommagrenzen. Szenen decken 0..total lückenlos ab."""
    scenes: list[Scene] = []
    cur: list[Word] = []
    start = 0.0
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1].start if i + 1 < len(words) else total
        length = nxt - start
        boundary = w.text[-1:] in ".!?" or (w.text[-1:] in ",;:" and length >= target)
        if (boundary and length >= target * 0.7) or length >= max_len:
            scenes.append(Scene(start, nxt, " ".join(x.text for x in cur)))
            cur, start = [], nxt
    if cur:
        scenes.append(Scene(start, total, " ".join(x.text for x in cur)))
    if len(scenes) > 1 and scenes[-1].length < 1.5:  # zu kurzen Rest anhängen
        last = scenes.pop()
        scenes[-1] = Scene(scenes[-1].start, last.end, scenes[-1].text + " " + last.text)
    if scenes:
        scenes[-1].end = total
    return scenes


PROMPT_SYSTEM = """You are a storyboard artist for vertical short videos. For every scene of a narrated story \
you write one image prompt in English for an AI image generator. Rules: one visual style for the whole video; \
describe the main character identically every time (age, hair, clothes) so they stay recognisable; cinematic \
composition for a 9:16 vertical frame, subject in the middle third; vivid, dramatic lighting; no text, letters, \
logos or watermarks in the image; no real or famous people, no brands; nothing gory, sexual or hateful. \
Answer only with JSON."""


def scene_prompts(story: dict, scenes: list[Scene], cfg: dict) -> str:
    """Füllt scene.prompt; gibt den Stil zurück. Ohne KI (Demo): einfache Prompts aus dem Text."""
    style = cfg.get("style") or "cinematic digital painting, moody lighting, highly detailed"
    if story_mod.provider() is None:
        for s in scenes:
            s.prompt = f"{style}, scene: {s.text[:180]}"
        return style
    listing = "\n".join(f"{i + 1}. {s.text}" for i, s in enumerate(scenes))
    user = (f"Story title: {story['title']}\nPreferred style (adapt to the story mood): {style}\n\n"
            f"Scenes ({len(scenes)}):\n{listing}\n\n"
            f'Return JSON: {{"style": "<one style line incl. main character description>", '
            f'"prompts": [<exactly {len(scenes)} strings, one per scene, max 60 words each>]}}')
    try:
        d = story_mod._clean_json(story_mod.complete(PROMPT_SYSTEM, user, cfg.get("_llm", {})))
        style = str(d.get("style") or style)
        prompts = [str(p) for p in d.get("prompts", [])]
    except Exception as e:  # noqa: BLE001
        log.warning("Szenen-Prompts nicht erhalten (%s) – einfache Prompts", e)
        prompts = []
    for i, s in enumerate(scenes):
        p = prompts[i] if i < len(prompts) else (prompts[-1] if prompts else s.text[:180])
        s.prompt = f"{p}. Style: {style}. Vertical 9:16, no text."
    return style


# ------------------------------------------------------------------ Bild-/Video-Anbieter
def choose_provider(cfg: dict) -> str:
    p = cfg.get("provider", "auto")
    if p != "auto":
        return p
    if os.environ.get("FAL_KEY", "").strip():
        return "fal"
    if os.environ.get("REPLICATE_API_TOKEN", "").strip():
        return "replicate"
    return "pollinations"


def _download(url: str, dest: Path, kind: str = "image") -> Path:
    for attempt in range(3):
        try:
            with requests.get(url, stream=True, timeout=180) as r:
                r.raise_for_status()
                ctype = r.headers.get("content-type", "")
                if kind == "image" and "image" not in ctype and "octet" not in ctype:
                    raise RuntimeError(f"keine Bilddatei ({ctype})")
                with open(dest, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
            if dest.stat().st_size < 5000:
                raise RuntimeError("Datei zu klein")
            return dest
        except Exception as e:  # noqa: BLE001
            if attempt == 2:
                raise
            log.info("Download-Versuch %d fehlgeschlagen (%s) – neuer Versuch", attempt + 1, e)
            time.sleep(5 * (attempt + 1))
    return dest


def pollinations_image(prompt: str, seed: int, dest: Path, cfg: dict) -> tuple[Path, str]:
    q = urllib.parse.urlencode({"width": 1080, "height": 1920, "seed": seed, "model": cfg.get("pollinations_model", "flux"),
                                "nologo": "true", "enhance": "false"})
    url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt[:900])}?{q}"
    headers = {}
    if os.environ.get("POLLINATIONS_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['POLLINATIONS_TOKEN'].strip()}"
    for attempt in range(4):
        r = requests.get(url, headers=headers, timeout=240)
        if r.status_code == 429:
            time.sleep(15 * (attempt + 1))
            continue
        r.raise_for_status()
        if "image" not in r.headers.get("content-type", ""):
            raise RuntimeError(f"Pollinations: keine Bilddatei ({r.headers.get('content-type')})")
        dest.write_bytes(r.content)
        return dest, url
    raise RuntimeError("Pollinations: Limit erreicht (429)")


def fal_run(model: str, payload: dict, timeout: float = 600) -> dict:
    """fal.ai Warteschlange: Auftrag senden, auf Ergebnis warten."""
    h = {"Authorization": f"Key {os.environ['FAL_KEY'].strip()}", "Content-Type": "application/json"}
    r = requests.post(f"https://queue.fal.run/{model}", headers=h, json=payload, timeout=60)
    if r.status_code >= 400:
        raise RuntimeError(f"fal {model}: HTTP {r.status_code} {r.text[:300]}")
    job = r.json()
    status_url, response_url = job["status_url"], job["response_url"]
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = requests.get(status_url, headers=h, timeout=30).json()
        if s.get("status") == "COMPLETED":
            break
        if s.get("status") in ("FAILED", "ERROR"):
            raise RuntimeError(f"fal {model}: {s}")
        time.sleep(3)
    else:
        raise RuntimeError(f"fal {model}: Zeitüberschreitung")
    res = requests.get(response_url, headers=h, timeout=60)
    if res.status_code >= 400:
        raise RuntimeError(f"fal {model}: Ergebnis HTTP {res.status_code} {res.text[:300]}")
    return res.json()


def result_url(data, kind: str) -> str:
    """Findet die Ergebnis-URL in typischen Antwortformaten (fal: images/video, replicate: output)."""
    if isinstance(data, str):
        return data
    if isinstance(data, list) and data:
        return result_url(data[0], kind)
    if isinstance(data, dict):
        for key in (("images", "image", "output") if kind == "image" else ("video", "videos", "output")):
            if key in data and data[key]:
                return result_url(data[key], kind)
        if "url" in data:
            return data["url"]
    raise RuntimeError(f"Keine {kind}-URL in Antwort: {json.dumps(data)[:300]}")


def fal_image(prompt: str, seed: int, dest: Path, cfg: dict) -> tuple[Path, str]:
    data = fal_run(cfg.get("fal_image_model", "fal-ai/flux/schnell"),
                   {"prompt": prompt, "image_size": {"width": 864, "height": 1536}, "seed": seed,
                    "num_images": 1, "enable_safety_checker": True})
    url = result_url(data, "image")
    return _download(url, dest), url


def replicate_image(prompt: str, seed: int, dest: Path, cfg: dict) -> tuple[Path, str]:
    model = cfg.get("replicate_image_model", "black-forest-labs/flux-schnell")
    h = {"Authorization": f"Bearer {os.environ['REPLICATE_API_TOKEN'].strip()}", "Content-Type": "application/json",
         "Prefer": "wait"}
    r = requests.post(f"https://api.replicate.com/v1/models/{model}/predictions", headers=h, timeout=120,
                      json={"input": {"prompt": prompt, "aspect_ratio": "9:16", "seed": seed, "output_format": "jpg"}})
    if r.status_code >= 400:
        raise RuntimeError(f"Replicate: HTTP {r.status_code} {r.text[:300]}")
    pred = r.json()
    t0 = time.time()
    while pred.get("status") not in ("succeeded", "failed", "canceled") and time.time() - t0 < 300:
        time.sleep(2)
        pred = requests.get(pred["urls"]["get"], headers=h, timeout=30).json()
    if pred.get("status") != "succeeded":
        raise RuntimeError(f"Replicate: {pred.get('status')} {pred.get('error')}")
    url = result_url(pred["output"], "image")
    return _download(url, dest), url


def generate_image(provider: str, prompt: str, seed: int, dest: Path, cfg: dict) -> tuple[Path, str]:
    fn = {"pollinations": pollinations_image, "fal": fal_image, "replicate": replicate_image}[provider]
    return fn(prompt, seed, dest, cfg)


def fal_animate(image_url: str, prompt: str, dest: Path, cfg: dict) -> Path:
    """Echter KI-Videoclip aus dem Szenenbild (Bild→Video). Modell in config.yaml änderbar."""
    payload = {"prompt": prompt[:900] + " Smooth cinematic camera motion, natural movement.", "image_url": image_url}
    payload.update(cfg.get("fal_video_params", {}))
    data = fal_run(cfg.get("fal_video_model", "fal-ai/kling-video/v2.1/standard/image-to-video"), payload, timeout=900)
    return _download(result_url(data, "video"), dest, kind="video")


# ------------------------------------------------------------------ Bewegung für Standbilder
MOTIONS = [
    ("1+{z}*on/{n}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),            # langsam heranzoomen
    ("1+{z}-{z}*on/{n}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),        # herauszoomen
    ("1+{z}", "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*(1-on/{n})"),             # Schwenk nach oben
    ("1+{z}", "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*on/{n}"),                 # Schwenk nach unten
    ("1+{z}", "(iw-iw/zoom)*on/{n}", "ih/2-(ih/zoom/2)"),                 # Schwenk nach rechts
    ("1+{z}", "(iw-iw/zoom)*(1-on/{n})", "ih/2-(ih/zoom/2)"),             # Schwenk nach links
]


def kenburns(image: Path, out: Path, duration: float, motion: int, vcfg: dict, zoom: float = 0.14) -> Path:
    W, H, fps = vcfg.get("width", 1080), vcfg.get("height", 1920), vcfg.get("fps", 30)
    n = max(int(round(duration * fps)), 1)
    z, x, y = (s.format(z=zoom, n=n) for s in MOTIONS[motion % len(MOTIONS)])
    vf = (f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2},"
          f"zoompan=z='{z}':x='{x}':y='{y}':d={n}:s={W}x{H}:fps={fps},format=yuv420p")
    res = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(image), "-vf", vf, "-frames:v", str(n),
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", str(out)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Kamerafahrt fehlgeschlagen: {res.stderr[-500:]}")
    return out


# ------------------------------------------------------------------ alles zusammen
def build(story: dict, words: list[Word], total: float, work: Path, cfg: dict, vcfg: dict,
          rng: random.Random) -> tuple[list[tuple[Path, float, float]], dict]:
    """Erzeugt die Hintergrund-Segmente (Datei, Start, Länge) für render.render()."""
    provider = choose_provider(cfg)
    mode = cfg.get("mode", "images")  # images | hybrid | video
    if mode != "images" and provider != "fal":
        log.warning("KI-Videoclips brauchen FAL_KEY – verwende bewegte KI-Bilder")
        mode = "images"
    max_len = 5.0 if mode == "video" else cfg.get("scene_max_seconds", 6.0)
    scenes = plan_scenes(words, total, cfg.get("scene_seconds", 4.5), max_len)
    style = scene_prompts(story, scenes, cfg)
    n_video = len(scenes) if mode == "video" else (cfg.get("hybrid_video_scenes", 2) if mode == "hybrid" else 0)
    log.info("KI-Hintergrund: %d Szenen, Anbieter %s, Modus %s (%d echte KI-Videoclips)", len(scenes), provider, mode, n_video)

    folder = work / "scenes"
    folder.mkdir(exist_ok=True)
    seed = rng.randint(1, 2**31 - 1)  # gleicher Seed → einheitlicherer Look
    segs: list[tuple[Path, float, float]] = []
    info = {"provider": provider, "mode": mode, "style": style, "scenes": []}
    last_img: Path | None = None
    failures = 0
    for i, sc in enumerate(scenes):
        img = folder / f"{i:02d}.jpg"
        clip = folder / f"{i:02d}.mp4"
        url = None
        try:
            img, url = generate_image(provider, sc.prompt, seed + i, img, cfg)
            last_img = img
        except Exception as e:  # noqa: BLE001
            failures += 1
            log.warning("Szene %d: Bild fehlgeschlagen (%s)%s", i + 1, e, " – nehme vorheriges Bild" if last_img else "")
            if last_img is None:
                if failures >= 3:
                    raise RuntimeError(f"KI-Bilder nicht verfügbar: {e}") from e
                continue
            img = last_img
        used = "image"
        if i < n_video and url:
            try:
                fal_animate(url, sc.prompt, clip, cfg)
                used = "video"
            except Exception as e:  # noqa: BLE001
                log.warning("Szene %d: KI-Video fehlgeschlagen (%s) – Kamerafahrt auf Bild", i + 1, e)
        if used == "image":
            kenburns(img, clip, sc.length + 0.1, rng.randrange(len(MOTIONS)), vcfg, cfg.get("zoom", 0.14))
        segs.append((clip, 0.0, round(sc.length, 3)))
        info["scenes"].append({"start": round(sc.start, 2), "end": round(sc.end, 2), "type": used, "prompt": sc.prompt})
        if provider == "pollinations" and i + 1 < len(scenes):
            time.sleep(cfg.get("pollinations_pause_seconds", 2))
    if not segs:
        raise RuntimeError("Keine Szene erzeugt")
    # Lücken durch ausgefallene Anfangsszenen: erste vorhandene Szene verlängern
    covered = sum(s[2] for s in segs)
    if covered < total - 0.05:
        p, st, ln = segs[0]
        segs[0] = (p, st, round(ln + total - covered, 3))
    return segs, info

