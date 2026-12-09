"""KI-Video-Hintergrund passend zur Geschichte – jede Szene ein eigener, echter KI-Videoclip.

Ablauf: Sprechtext in Szenen teilen (im Hook ~2,5 s, danach ~4 s) → KI-Storyboard: pro Szene ein
auffälliges Startbild + Bewegung/Kamerafahrt, stärkstes Motiv zuerst (Scroll-Stopper) → Startbild (FLUX)
→ KI-Videomodell animiert es (Bild→Video, 5-s-Clips). Alle Szenen werden parallel erzeugt.

Anbieter für KI-Videos: fal.ai (FAL_KEY) oder Replicate (REPLICATE_API_TOKEN).
Ohne Video-Anbieter (nur Pollinations, kostenlos) entstehen ersatzweise KI-Bilder mit Kamerafahrt.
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
    motion: str = ""

    @property
    def length(self) -> float:
        return self.end - self.start


# ------------------------------------------------------------------ Szenen planen
def plan_scenes(words: list[Word], total: float, target: float = 4.0, max_len: float = 5.0,
                hook_window: float = 8.0, hook_target: float = 2.5) -> list[Scene]:
    """Teilt den Text in Szenen; im Hook (erste Sekunden) schnellere Schnitte. Schnitte bevorzugt an
    Satz-/Kommagrenzen. Die Szenen decken 0..total lückenlos ab."""
    scenes: list[Scene] = []
    cur: list[Word] = []
    start = 0.0
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1].start if i + 1 < len(words) else total
        length = nxt - start
        tgt = hook_target if start < hook_window else target
        boundary = w.text[-1:] in ".!?" or (w.text[-1:] in ",;:" and length >= tgt)
        if (boundary and length >= tgt * 0.7) or length >= (tgt if start < hook_window else max_len):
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


PROMPT_SYSTEM = """You are the storyboard director of a viral TikTok/Shorts channel. Your clips must stop doom-scrollers on their For You page within the first second and keep them watching. For every scene of a narrated story you write (a) a start-frame prompt for an AI image model and (b) a motion prompt for an AI image-to-video model.
Rules:
- Scene 1 is the SCROLL-STOPPER: the most surprising, surreal or dramatic image of the whole story (it may hint at the ending), extreme close-up or bold composition, strong motion from frame one.
- Constant motion in every clip: dynamic camera (fast dolly-in, whip pan, orbit, crash zoom, FPV drone, handheld tracking) plus subject action. Never a static shot.
- Vary shot types from scene to scene (extreme close-up, wide establishing, low angle, top-down, POV).
- Bold, high-contrast, saturated cinematic look; dramatic light (neon, golden hour, lightning, volumetric fog); one consistent visual style for the whole video; the main character looks identical every time (describe age, hair, clothes in every prompt).
- Vertical 9:16, subject in the middle third (captions sit in the centre, keep it readable).
- No text, letters, logos or watermarks; no real or famous people, no brands; nothing gory, sexual or hateful.
Answer only with JSON."""


def scene_prompts(story: dict, scenes: list[Scene], cfg: dict) -> str:
    """Füllt scene.prompt (Startbild) und scene.motion (Bewegung); gibt den Stil zurück."""
    style = cfg.get("style") or "cinematic, high contrast, saturated colors, dramatic lighting"
    if story_mod.provider() is None:  # Demo ohne KI
        for s in scenes:
            s.prompt = f"{style}, scene: {s.text[:180]}"
            s.motion = "fast cinematic dolly-in, dynamic movement"
        return style
    listing = "\n".join(f"{i + 1}. ({s.length:.1f}s) {s.text}" for i, s in enumerate(scenes))
    user = (f"Story title: {story['title']}\nPreferred style (adapt to the story mood): {style}\n\n"
            f"Scenes ({len(scenes)}):\n{listing}\n\n"
            f'Return JSON: {{"style": "<one style line incl. main character description>", '
            f'"scenes": [<exactly {len(scenes)} objects {{"image": "<start frame, max 60 words>", '
            f'"motion": "<camera + subject motion, max 30 words>"}}>]}}')
    items: list[dict] = []
    try:
        d = story_mod._clean_json(story_mod.complete(PROMPT_SYSTEM, user, cfg.get("_llm", {})))
        style = str(d.get("style") or style)
        items = [x if isinstance(x, dict) else {"image": str(x)} for x in d.get("scenes", [])]
    except Exception as e:  # noqa: BLE001
        log.warning("Storyboard nicht erhalten (%s) – einfache Prompts", e)
    for i, s in enumerate(scenes):
        it = items[i] if i < len(items) else (items[-1] if items else {"image": s.text[:180]})
        s.prompt = f"{it.get('image', s.text[:180])}. Style: {style}. Vertical 9:16, no text."
        s.motion = str(it.get("motion") or "fast cinematic dolly-in, dynamic subject movement")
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


def replicate_run(model: str, inp: dict, timeout: float = 900) -> object:
    h = {"Authorization": f"Bearer {os.environ['REPLICATE_API_TOKEN'].strip()}", "Content-Type": "application/json",
         "Prefer": "wait"}
    r = requests.post(f"https://api.replicate.com/v1/models/{model}/predictions", headers=h, timeout=120,
                      json={"input": inp})
    if r.status_code >= 400:
        raise RuntimeError(f"Replicate {model}: HTTP {r.status_code} {r.text[:300]}")
    pred = r.json()
    t0 = time.time()
    while pred.get("status") not in ("succeeded", "failed", "canceled") and time.time() - t0 < timeout:
        time.sleep(3)
        pred = requests.get(pred["urls"]["get"], headers=h, timeout=30).json()
    if pred.get("status") != "succeeded":
        raise RuntimeError(f"Replicate {model}: {pred.get('status')} {pred.get('error')}")
    return pred["output"]


def replicate_image(prompt: str, seed: int, dest: Path, cfg: dict) -> tuple[Path, str]:
    out = replicate_run(cfg.get("replicate_image_model", "black-forest-labs/flux-schnell"),
                        {"prompt": prompt, "aspect_ratio": "9:16", "seed": seed, "output_format": "jpg"}, 300)
    url = result_url(out, "image")
    return _download(url, dest), url


def generate_image(provider: str, prompt: str, seed: int, dest: Path, cfg: dict) -> tuple[Path, str]:
    """Startbild. Für KI-Videos muss das Bild per URL erreichbar sein (fal/Replicate liefern URLs)."""
    fn = {"pollinations": pollinations_image, "fal": fal_image, "replicate": replicate_image}[provider]
    return fn(prompt, seed, dest, cfg)


def video_provider(provider: str) -> str | None:
    """Wer kann echte KI-Videos erzeugen? fal bevorzugt, sonst Replicate."""
    if provider == "fal" or (provider != "replicate" and os.environ.get("FAL_KEY", "").strip()):
        return "fal" if os.environ.get("FAL_KEY", "").strip() else None
    if os.environ.get("REPLICATE_API_TOKEN", "").strip():
        return "replicate"
    return None


def _motion_prompt(sc: Scene) -> str:
    return (f"{sc.motion}. {sc.prompt[:500]} Continuous dynamic motion from the very first frame, "
            f"cinematic, no slow-motion, no text.")


def fal_animate(image_url: str, sc: Scene, dest: Path, cfg: dict) -> Path:
    payload = {"prompt": _motion_prompt(sc), "image_url": image_url}
    payload.update(cfg.get("fal_video_params", {}))
    data = fal_run(cfg.get("fal_video_model", "fal-ai/kling-video/v2.1/standard/image-to-video"), payload, timeout=900)
    return _download(result_url(data, "video"), dest, kind="video")


def replicate_animate(image_url: str, sc: Scene, dest: Path, cfg: dict) -> Path:
    inp = {"prompt": _motion_prompt(sc), cfg.get("replicate_video_image_key", "start_image"): image_url}
    inp.update(cfg.get("replicate_video_params", {}))
    out = replicate_run(cfg.get("replicate_video_model", "kwaivgi/kling-v2.1"), inp)
    return _download(result_url(out, "video"), dest, kind="video")


def animate(vprov: str, image_url: str, sc: Scene, dest: Path, cfg: dict) -> Path:
    return (fal_animate if vprov == "fal" else replicate_animate)(image_url, sc, dest, cfg)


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
def _make_scene(i: int, sc: Scene, provider: str, vprov: str | None, want_video: bool, seed: int,
                folder: Path, cfg: dict, vcfg: dict, motion_idx: int) -> tuple[Path | None, str, str | None]:
    """Erzeugt einen Szenenclip. Rückgabe: (Clip, Typ, Fehler)."""
    img, clip = folder / f"{i:02d}.jpg", folder / f"{i:02d}.mp4"
    img_provider = provider if provider != "pollinations" or not vprov else vprov
    try:
        img, url = generate_image(img_provider, sc.prompt, seed + i, img, cfg)
    except Exception as e:  # noqa: BLE001
        return None, "none", f"Bild: {e}"
    err = None
    if want_video and vprov:
        for attempt in range(2):
            try:
                animate(vprov, url, sc, clip, cfg)
                return clip, "video", None
            except Exception as e:  # noqa: BLE001
                err = f"Video: {e}"
                log.warning("Szene %d: KI-Video Versuch %d fehlgeschlagen (%s)", i + 1, attempt + 1, e)
    kenburns(img, clip, sc.length + 0.1, motion_idx, vcfg, cfg.get("zoom", 0.14))
    return clip, "image", err


def build(story: dict, words: list[Word], total: float, work: Path, cfg: dict, vcfg: dict,
          rng: random.Random) -> tuple[list[tuple[Path, float, float]], dict]:
    """Erzeugt die Hintergrund-Segmente (Datei, Start, Länge) für render.render()."""
    from concurrent.futures import ThreadPoolExecutor

    provider = choose_provider(cfg)
    mode = cfg.get("mode", "video")  # video | hybrid | images
    vprov = video_provider(provider) if mode != "images" else None
    if mode != "images" and not vprov:
        log.warning("KI-VIDEOS NICHT MÖGLICH: FAL_KEY oder REPLICATE_API_TOKEN fehlt – ersatzweise KI-Bilder mit Kamerafahrt")
        if cfg.get("required"):
            raise RuntimeError("KI-Video-Anbieter fehlt (FAL_KEY oder REPLICATE_API_TOKEN)")
    clip_len = float(cfg.get("clip_seconds", 5))
    scenes = plan_scenes(words, total, cfg.get("scene_seconds", 4.0), clip_len if vprov else 6.0,
                         cfg.get("hook_seconds", 8.0), cfg.get("hook_scene_seconds", 2.5))
    style = scene_prompts(story, scenes, cfg)
    n_video = len(scenes) if mode == "video" else (cfg.get("hybrid_video_scenes", 2) if mode == "hybrid" else 0)
    if not vprov:
        n_video = 0
    log.info("KI-Hintergrund: %d Szenen, Bilder %s, Videos %s, %d echte KI-Videoclips", len(scenes), provider,
             vprov or "–", n_video)

    folder = work / "scenes"
    folder.mkdir(exist_ok=True)
    seed = rng.randint(1, 2**31 - 1)  # gleicher Grund-Seed → einheitlicherer Look
    motions = [rng.randrange(len(MOTIONS)) for _ in scenes]
    workers = 1 if provider == "pollinations" and not vprov else int(cfg.get("parallel", 6))
    with ThreadPoolExecutor(max_workers=max(workers, 1)) as ex:
        futures = [ex.submit(_make_scene, i, sc, provider, vprov, i < n_video, seed, folder, cfg, vcfg, motions[i])
                   for i, sc in enumerate(scenes)]
        results = [f.result() for f in futures]

    segs: list[tuple[Path, float, float]] = []
    info = {"provider": provider, "video_provider": vprov, "mode": mode, "style": style, "scenes": []}
    errors = [r[2] for r in results if r[2]]
    if sum(1 for r in results if r[0] is None) > len(scenes) // 3:
        raise RuntimeError(f"Zu viele Szenen fehlgeschlagen: {errors[:3]}")
    for sc, (clip, kind, err) in zip(scenes, results):
        if clip is None:  # ausgefallene Szene: vorherigen Clip verlängern
            if segs:
                p, st, ln = segs[-1]
                segs[-1] = (p, st, round(ln + sc.length, 3))
                continue
            clip, kind = next(r[0] for r in results if r[0] is not None), "reused"
        segs.append((clip, 0.0, round(sc.length, 3)))
        info["scenes"].append({"start": round(sc.start, 2), "end": round(sc.end, 2), "type": kind,
                               "prompt": sc.prompt, "motion": sc.motion, **({"error": err[:200]} if err else {})})
    info["video_clips"] = sum(1 for x in info["scenes"] if x["type"] == "video")
    return segs, info
