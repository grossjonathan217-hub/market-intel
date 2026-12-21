"""ypa-Sprecher: vertont skript.json eines Projekts mit der festen Stimme (Probe 22).

Aufruf:  <qvenv>/bin/python video/tools/sprecher.py video/projekte/<name>
Liest:   <projekt>/skript.json  {"zeilen": [{"id": "a", "text": "Zu viel im Kopf?", "pause": 0.4}, ...]}
Schreibt: <projekt>/build/stimme.wav (alles am Stück), <projekt>/build/zeiten.json (Start/Ende je Zeile + Wörter)
Nur geänderte Zeilen werden neu erzeugt (Cache in <projekt>/build/zeilen/).
"""
import hashlib, json, os, re, sys
import numpy as np, soundfile as sf

HIER = os.path.dirname(os.path.abspath(__file__))
STIMME = os.path.join(HIER, "..", "stimme")
AUSSPRACHE = {"YPA": "Why Pe Eh"}  # vom Nutzer bestätigt (Probe l)
SR = 24000


def sprechtext(t):
    for k, v in AUSSPRACHE.items():
        t = re.sub(rf"\b{k}\b", v, t)
    return t


def modell():
    import torch
    from qwen_tts import Qwen3TTSModel
    torch.set_num_threads(os.cpu_count() or 4)
    m = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-Base", dtype=torch.float32)
    ref_text = open(os.path.join(STIMME, "referenz.txt")).read().strip()
    return m, m.create_voice_clone_prompt(ref_audio=os.path.join(STIMME, "referenz.wav"), ref_text=ref_text)


def trim(a, thr=0.01):
    idx = np.where(np.abs(a) > thr)[0]
    if not len(idx): return a
    return a[max(0, idx[0] - int(0.03 * SR)): idx[-1] + int(0.08 * SR)]


def main(projekt):
    skript = json.load(open(os.path.join(projekt, "skript.json")))
    cache = os.path.join(projekt, "build", "zeilen"); os.makedirs(cache, exist_ok=True)
    m = prompt = None
    stuecke, zeiten, t = [], [], float(skript.get("vorlauf", 0.3))
    stuecke.append(np.zeros(int(t * SR)))
    for z in skript["zeilen"]:
        say = sprechtext(z["text"])
        h = hashlib.sha1(f"{say}|{z.get('seed', 1)}".encode()).hexdigest()[:10]
        f = os.path.join(cache, f"{z['id']}_{h}.wav")
        if not os.path.exists(f):
            if m is None: m, prompt = modell()
            import torch; torch.manual_seed(z.get("seed", 1))
            wavs, sr = m.generate_voice_clone(say, language="German", voice_clone_prompt=prompt)
            sf.write(f, trim(np.asarray(wavs[0], dtype=np.float32)), sr); print("neu:", z["id"], flush=True)
        a, _ = sf.read(f, dtype="float32")
        dauer = len(a) / SR
        zeiten.append({"id": z["id"], "text": z["text"], "start": round(t, 3), "ende": round(t + dauer, 3), "datei": f})
        pause = float(z.get("pause", skript.get("pause", 0.35)))
        stuecke += [a, np.zeros(int(pause * SR))]; t += dauer + pause
    stuecke.append(np.zeros(int(float(skript.get("nachlauf", 1.5)) * SR)))
    sf.write(os.path.join(projekt, "build", "stimme.wav"), np.concatenate(stuecke), SR)
    woerter(zeiten)
    for z in zeiten: z.pop("datei")
    json.dump({"dauer": round(t + float(skript.get("nachlauf", 1.5)), 3), "zeilen": zeiten},
              open(os.path.join(projekt, "build", "zeiten.json"), "w"), ensure_ascii=False, indent=1)
    print("fertig:", round(t, 1), "s")


def woerter(zeiten):
    """Wortzeiten per Whisper; Untertitel zeigen den Originaltext (YPA statt Lautschrift)."""
    from faster_whisper import WhisperModel
    w = WhisperModel("small", device="cpu", compute_type="int8")
    for z in zeiten:
        segs, _ = w.transcribe(z["datei"], language="de", word_timestamps=True)
        erkannt = [x for s in segs for x in s.words]
        orig = z["text"].split()
        if len(erkannt) == len(orig):
            ts = [(x.start, x.end) for x in erkannt]
        else:  # anteilig nach Zeichen verteilen
            dauer = z["ende"] - z["start"]; ges = sum(len(o) for o in orig); pos = 0; ts = []
            for o in orig:
                a = pos / ges * dauer; pos += len(o); ts.append((a, pos / ges * dauer))
        z["woerter"] = [{"w": o, "s": round(z["start"] + a, 3), "e": round(z["start"] + e, 3)} for o, (a, e) in zip(orig, ts)]
        z["erkannt"] = " ".join(x.word.strip() for x in erkannt)


if __name__ == "__main__":
    main(sys.argv[1])
