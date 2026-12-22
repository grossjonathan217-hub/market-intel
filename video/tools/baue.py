"""Ein Befehl für ein ganzes ypa-Video.
python3 video/tools/baue.py video/projekte/<name> [--nur-blatt] [--ohne-stimme]
Schritte: Sprecher (nur geänderte Zeilen) -> Kontaktbogen -> Bilder -> Musik -> Mischung -> ausgabe/<name>.mp4
Pfade zu den Python-Umgebungen: env YPA_QVENV (Qwen + Whisper), YPA_VENV (numpy/soundfile).
"""
import json, os, subprocess, sys

HIER = os.path.dirname(os.path.abspath(__file__))
SCR = "/tmp/claude-0/s/732645679756/scratchpad/voice"
QVPY = os.environ.get("YPA_VXVENV", f"{SCR}/vxvenv") + "/bin/python"
PY = os.environ.get("YPA_QVENV", f"{SCR}/qvenv") + "/bin/python"
VPY = os.environ.get("YPA_VXVENV", f"{SCR}/vxvenv") + "/bin/python"
PY = os.environ.get("YPA_VENV", f"{SCR}/venv") + "/bin/python"
ENV = dict(os.environ, HF_HUB_DISABLE_XET="1", SSL_CERT_FILE="/root/.ccr/ca-bundle.crt")


def lauf(*cmd):
    print("»", " ".join(str(c) for c in cmd[:3]), flush=True); subprocess.run(cmd, check=True, env=ENV)


def main():
    p = os.path.abspath(sys.argv[1]); name = os.path.basename(p); b = os.path.join(p, "build")
    if "--ohne-stimme" not in sys.argv:
        eng = json.load(open(f"{p}/skript.json")).get("engine", "voxcpm")
        lauf(VPY if eng == "voxcpm" else QPY, f"{HIER}/sprecher.py", p)
    z = json.load(open(f"{b}/zeiten.json"))
    ts = [round(x["start"] + 0.6, 2) for x in z["zeilen"]] + [round(z["dauer"] - 0.3, 2)]
    lauf("node", f"{HIER}/render.mjs", p, "--blatt", ",".join(map(str, ts)))
    if "--nur-blatt" in sys.argv: return
    lauf("node", f"{HIER}/render.mjs", p)
    skript = json.load(open(f"{p}/skript.json"))
    ohne = skript.get("musik") == "keine"  # Platz für eigene Musik: Video nur mit Stimme + Effekten, plus Einzelspuren
    if ohne:
        lauf("ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", str(z["dauer"]), f"{b}/musik.wav")
    elif skript.get("musik") == "pop":
        zl = {x["id"]: x for x in z["zeilen"]}; dz = zl[skript.get("drop_zeile", "d")]; ez = zl[skript.get("ende_zeile", z["zeilen"][-1]["id"])]
        lauf(PY, f"{HIER}/musik_pop.py", f"{b}/musik.wav", str(z["dauer"]), "--bpm", str(skript.get("bpm", 120)), "--drop", str(dz["start"] - .03), "--ende", str(ez["start"] - .03))
    else:
        lauf(PY, f"{HIER}/musik.py", f"{b}/musik.wav", str(z["dauer"]), "--bpm", str(skript.get("bpm", 100)), *(["--energie"] if skript.get("energie") else []), *(["--ruhig"] if skript.get("ruhig") else []))
    lauf(PY, f"{HIER}/sfx.py", f"{b}/sfx.json", str(z["dauer"]), f"{b}/sfx.wav")
    os.makedirs(os.path.join(HIER, "..", "ausgabe"), exist_ok=True)
    out = os.path.abspath(os.path.join(HIER, "..", "ausgabe", f"{name}.mp4"))
    m = skript.get("musik_lautstaerke", 0.22)
    # Musik wird leiser, sobald der Sprecher redet (Sidechain); Ziel: -14 LUFS für Social Media
    # Werbeklang der Stimme: Rumpeln weg, Mitten entdröhnt, Präsenz + Glanz, Kompressor für Punch
    klang = ("highpass=f=85,equalizer=f=250:t=q:w=1.1:g=-2.5,equalizer=f=3300:t=q:w=1.3:g=3.5,equalizer=f=9500:t=q:w=1.5:g=2,"
             "acompressor=threshold=-24dB:ratio=3.5:attack=4:release=90:makeup=5,alimiter=limit=0.95,") if skript.get("stimm_klang", "werbung") == "werbung" else \
            ("highpass=f=75,equalizer=f=300:t=q:w=1:g=-1.5,equalizer=f=4000:t=q:w=1.5:g=1.5,acompressor=threshold=-20dB:ratio=2:attack=15:release=200:makeup=2,")
    flt = (f"[1:a]aresample=48000,{klang}pan=stereo|c0=c0|c1=c0,asplit=2[v1][v2];"
           f"[2:a]aresample=48000,volume={m}[mu];[mu][v1]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[md];"
           f"[3:a]aresample=48000,pan=stereo|c0=c0|c1=c0,volume={skript.get('sfx_lautstaerke', 0.5)}[fx];"
           f"[v2][md][fx]amix=inputs=3:normalize=0,loudnorm=I={-16 if ohne else -14}:TP=-1.5:LRA=9[a]")
    if skript.get("stimme_im_video") is False:  # nur Sounds (dezent), Platz für eigene Musik
        flt = f"[3:a]aresample=48000,volume={skript.get('sfx_lautstaerke', 0.5)},loudnorm=I={skript.get('ziel_lufs', -20)}:TP=-2:LRA=11[a]"
    lauf("ffmpeg", "-loglevel", "error", "-y", "-i", f"{b}/bild.mp4", "-i", f"{b}/stimme.wav", "-i", f"{b}/musik.wav", "-i", f"{b}/sfx.wav",
         "-filter_complex", flt, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
         "-movflags", "+faststart", out)
    if ohne:  # Einzelspuren zum Selbst-Mischen (Stimme fertig bearbeitet, Effekte, Video ohne Ton)
        sp = out[:-4] + "_spuren"; os.makedirs(sp, exist_ok=True)
        lauf("ffmpeg", "-loglevel", "error", "-y", "-i", f"{b}/stimme.wav", "-af", f"aresample=48000,{klang}loudnorm=I=-16:TP=-1.5", "-ar", "48000", f"{sp}/stimme.wav")
        lauf("ffmpeg", "-loglevel", "error", "-y", "-i", f"{b}/sfx.wav", "-ar", "48000", f"{sp}/effekte.wav")
        lauf("ffmpeg", "-loglevel", "error", "-y", "-i", f"{b}/bild.mp4", "-c", "copy", "-an", f"{sp}/video_ohne_ton.mp4")
    print("FERTIG:", out)


if __name__ == "__main__":
    main()
