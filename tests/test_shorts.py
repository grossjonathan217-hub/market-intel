"""Offline-Tests für den Kurzvideo-Automaten (kein Netz nötig)."""
from __future__ import annotations

import random
import shutil
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from shorts import main, story, subtitles, tts
from shorts.upload import tiktok, youtube

CFG = main.load_cfg()


def test_config_has_ten_slots_and_min_duration_over_one_minute():
    assert CFG["videos_per_day"] == 10 and len(CFG["slots"]) >= 10
    assert CFG["duration"]["min_seconds"] > 60
    assert CFG["slots"] == sorted(CFG["slots"])


def test_due_count_follows_slots_and_caps_per_run():
    tz = ZoneInfo("Europe/Berlin")
    assert main.due_count(CFG, datetime(2026, 12, 9, 6, 0, tzinfo=tz), 0) == 0
    assert main.due_count(CFG, datetime(2026, 12, 9, 7, 31, tzinfo=tz), 0) == 1
    assert main.due_count(CFG, datetime(2026, 12, 9, 14, 0, tzinfo=tz), 1) == CFG["max_per_run"]
    assert main.due_count(CFG, datetime(2026, 12, 9, 23, 0, tzinfo=tz), 10) == 0


def test_format_choice_never_repeats_last():
    rng = random.Random(0)
    for _ in range(50):
        f = story.pick_format(CFG["formats"], ["in_this_town"], rng)
        assert f["id"] != "in_this_town"


def test_story_validation_cleans_output():
    raw = story._clean_json('```json\n{"title":"Hook","narration":"Hallo **Welt** #fyp  test","caption":"c",'
                            '"hashtags":"#a, #b c"}\n```')
    s = story.validate(raw)
    assert s["narration"] == "Hallo Welt fyp test" and s["segments"][0]["speaker"] == "erzaehler"
    assert s["hashtags"] == ["a", "b", "c"]
    with pytest.raises(ValueError):
        story.validate({"title": "x"})


def test_word_estimate_covers_audio():
    words = tts.estimate_words("Eins zwei drei. Vier, fünf.", 5.0)
    assert len(words) == 5 and words[0].start >= 0 and words[-1].end <= 5.0
    assert all(a.start < b.start for a, b in zip(words, words[1:]))


def test_subtitles_highlight_each_word_once():
    words = tts.estimate_words("Das ist ein Test. Und noch ein Satz hier.", 4.0)
    ass = subtitles.build_ass(words, "Titel", 4.0, CFG["video"])
    lines = [line for line in ass.splitlines() if line.startswith("Dialogue: 0")]
    assert len(lines) == len(words)
    assert "TEST." in ass and "Titel" not in ass  # Titel standardmäßig aus: nur Gesprochenes
    groups = subtitles.group_words(words, 3)
    assert all(len(g) <= 3 for g in groups) and [w.text for w in groups[1]] == ["Test."] and groups[2][0].text == "Und"


def test_tiktok_chunking_and_caption():
    assert tiktok.chunk_plan(30 * 1024 * 1024) == (30 * 1024 * 1024, 1)
    size = 95 * 1024 * 1024
    chunk, n = tiktok.chunk_plan(size)
    assert n == 9 and size - chunk * (n - 1) < 2 * chunk  # letztes Teil nimmt den Rest auf
    cap = tiktok.caption({"caption": "Wer hat recht?", "hashtags": ["storytime", "fyp"]})
    assert cap == "Wer hat recht? #storytime #fyp"


def test_youtube_metadata_marks_short_and_ai():
    m = youtube.metadata({"title": "T", "youtube_title": "Die Ampel hasst Montage", "caption": "C",
                          "hashtags": ["storytime"], "language": "de"}, CFG["upload"])
    assert m["snippet"]["title"].endswith("#shorts")
    assert m["status"]["containsSyntheticMedia"] is True
    assert m["status"]["selfDeclaredMadeForKids"] is False


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("espeak-ng"), reason="ffmpeg/espeak-ng fehlt")
def test_demo_video_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "OUT_DIR", tmp_path)
    monkeypatch.setattr(main, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(tts, "_edge", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline")))
    cfg = {**CFG, "ai_visuals": {**CFG["ai_visuals"], "enabled": False}}
    st = {"history": [], "days": {}, "uploads": [], "tokens": {}}
    work = main.create_video(cfg, st, random.Random(1), demo=True)
    dur = tts.probe_duration(work / "video.mp4")
    assert dur > CFG["duration"]["min_seconds"]
    assert (work / "caption.txt").read_text().startswith("Wer hat hier")


# ------------------------------------------------------------------ KI-Hintergrund
from shorts import visuals  # noqa: E402


def test_scenes_cover_whole_video_without_gaps_and_hook_is_fast():
    words = tts.estimate_words(story.DEMO_STORY["narration"], 78.0)
    scenes = visuals.plan_scenes(words, 78.6)
    assert scenes[0].start == 0 and scenes[-1].end == 78.6
    assert all(abs(a.end - b.start) < 1e-9 for a, b in zip(scenes, scenes[1:]))
    assert 14 <= len(scenes) <= 30
    assert all(s.length <= 3.6 for s in scenes if s.start < 8)  # schnelle Schnitte im Hook
    assert all(1.5 <= s.length <= 7 for s in scenes)
    assert " ".join(s.text for s in scenes) == " ".join(w.text for w in words)


def test_video_provider_selection(monkeypatch):
    for k in ("FAL_KEY", "REPLICATE_API_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    assert visuals.video_provider("pollinations") is None
    monkeypatch.setenv("REPLICATE_API_TOKEN", "x")
    assert visuals.video_provider("auto") == "replicate"
    monkeypatch.setenv("FAL_KEY", "x")
    assert visuals.video_provider("fal") == "fal"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg fehlt")
def test_build_makes_every_scene_an_ai_video(tmp_path, monkeypatch):
    import subprocess
    monkeypatch.setenv("FAL_KEY", "x")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    def fake_image(provider, prompt, seed, dest, cfg):
        dest.write_bytes(b"x")
        return dest, "https://img"

    def fake_animate(vprov, url, sc, dest, cfg):
        assert vprov == "fal" and url == "https://img" and sc.motion
        if "Richter" in sc.text:
            raise RuntimeError("Anbieter-Fehler")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=90x160:r=10", "-t", "1",
                        str(dest)], check=True)
        return dest

    monkeypatch.setattr(visuals, "generate_image", fake_image)
    monkeypatch.setattr(visuals, "animate", fake_animate)
    monkeypatch.setattr(visuals, "kenburns", lambda img, out, *a, **k: out.write_bytes(b"k") or out)
    words = tts.estimate_words(story.DEMO_STORY["narration"], 78.0)
    segs, info = visuals.build(story.DEMO_STORY, words, 78.6, tmp_path, {**CFG["ai_visuals"]}, CFG["video"],
                               random.Random(0))
    assert abs(sum(s[2] for s in segs) - 78.6) < 0.01
    kinds = [x["type"] for x in info["scenes"]]
    assert kinds.count("image") >= 1 and "error" in info["scenes"][kinds.index("image")]  # Ersatz bei Fehler
    assert info["video_clips"] == len(kinds) - kinds.count("image")


def test_scene_prompts_without_llm(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    scenes = [visuals.Scene(0, 4, "Ein Dackel fährt Roller.")]
    visuals.scene_prompts({"title": "T"}, scenes, {"style": "anime"})
    assert scenes[0].prompt.startswith("anime") and "Dackel" in scenes[0].prompt


def test_result_url_parsing():
    assert visuals.result_url({"images": [{"url": "https://a/x.jpg"}]}, "image") == "https://a/x.jpg"
    assert visuals.result_url({"video": {"url": "https://a/v.mp4"}}, "video") == "https://a/v.mp4"
    assert visuals.result_url(["https://r/1.jpg"], "image") == "https://r/1.jpg"
    with pytest.raises(RuntimeError):
        visuals.result_url({"nothing": 1}, "image")


def test_provider_selection(monkeypatch):
    for k in ("FAL_KEY", "REPLICATE_API_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    assert visuals.choose_provider({"provider": "auto"}) == "pollinations"
    monkeypatch.setenv("REPLICATE_API_TOKEN", "x")
    assert visuals.choose_provider({"provider": "auto"}) == "replicate"
    monkeypatch.setenv("FAL_KEY", "x")
    assert visuals.choose_provider({"provider": "auto"}) == "fal"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg fehlt")
def test_kenburns_clip_has_requested_length(tmp_path):
    import subprocess
    img = tmp_path / "a.jpg"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=432x768", "-frames:v", "1", str(img)], check=True)
    vcfg = {**CFG["video"], "width": 270, "height": 480}
    out = visuals.kenburns(img, tmp_path / "a.mp4", 2.0, 2, vcfg)
    assert abs(tts.probe_duration(out) - 2.0) < 0.1



# ------------------------------------------------------------------ mehrere Stimmen, Untertitel, Gameplay
def test_segments_merge_and_normalise_speakers():
    s = story.validate({"title": "t", "caption": "c", "narrator_gender": "weiblich",
                        "characters": [{"name": "Tom", "gender": "m"}],
                        "segments": [{"speaker": "Erzähler", "text": "„Hallo“ sagte ich."},
                                     {"speaker": "narrator", "text": "Dann kam Tom."},
                                     {"speaker": "Tom", "text": "Was willst du?"}, {"speaker": "Tom", "text": ""}]})
    assert [x["speaker"] for x in s["segments"]] == ["erzaehler", "Tom"]
    assert s["segments"][0]["text"] == "Hallo sagte ich. Dann kam Tom."
    assert s["narrator_gender"] == "f" and s["characters"] == [{"name": "Tom", "gender": "m"}]


def test_each_person_gets_own_voice_matching_gender():
    vm = tts.assign_voices(story.DEMO_STORY, CFG["voices"], random.Random(1), 3)
    assert set(vm) == {"erzaehler", "Herr Brandt", "Lena"}
    assert len(set(vm.values())) == 3
    assert vm["Lena"] in CFG["voices"]["f"] and vm["Herr Brandt"] in CFG["voices"]["m"]
    two = tts.assign_voices(story.DEMO_STORY, CFG["voices"], random.Random(1), 2)  # Limit 2 Stimmen
    assert len(set(two.values())) <= 3 and two["erzaehler"] not in (two["Lena"], two["Herr Brandt"])


def test_captions_show_only_spoken_words_in_one_style():
    ws = [tts.Word("Eins", 0, .4), tts.Word("zwei", .5, .9), tts.Word("drei.", 1, 1.4),
          tts.Word("Nein!", 1.6, 2.0, "Lena")]
    ass = subtitles.build_ass(ws, "T", 2.5, {**CFG["video"], "caption_mode": "build"}, ["erzaehler", "Lena"])
    lines = [x.split(",,", 2)[-1] for x in ass.splitlines() if x.startswith("Dialogue: 0")]
    assert "ZWEI" not in lines[0] and "DREI" not in lines[1] and "DREI" in lines[2]
    assert "&H00FFFFFF" in lines[3] and lines[3].count("&H0000E5FF") == 1  # gleicher Textstil auch für Lena
    colored = subtitles.build_ass(ws, "T", 2.5, {**CFG["video"], "speaker_colors": ["&H00FFD27A"]}, ["erzaehler", "Lena"])
    assert "&H00FFD27A" in colored  # nur wenn ausdrücklich eingestellt
    starts = [x.split(",")[1] for x in ass.splitlines() if x.startswith("Dialogue: 0")]
    assert starts[-1] == "0:00:01.60"  # Text erst, wenn gesprochen wird


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg fehlt")
def test_prepare_background_removes_sound_and_makes_vertical(tmp_path):
    import subprocess
    from shorts import footage
    src = tmp_path / "gameplay.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=3", "-f", "lavfi",
                    "-i", "sine=d=3", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src)], check=True)
    made = footage.prepare([src], tmp_path / "bg", height=320, part_seconds=120)
    assert len(made) == 1
    info = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "csv=p=0",
                           str(made[0])], capture_output=True, text=True).stdout.split()
    assert info == ["video,180,320"]  # nur Bild, keine Tonspur, Hochformat
