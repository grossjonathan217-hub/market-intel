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
    if skript.get("engine") == "gemini":
        return gemini(projekt, skript)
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


GEMINI_STIL = ("Du bist ein junger deutscher Creator (Mitte zwanzig) und sprichst einen Werbeclip für Instagram und TikTok. "
    "Sprich locker, natürlich und mitreißend wie zu einem Freund, mit echter Betonung und kleinen Pausen, nicht wie ein Werbesprecher. "
    "Der App-Name YPA wird englisch buchstabiert: Why-Pee-Ay. Lies jetzt genau diesen Text:")


def gemini(projekt, skript):
    """Ganzes Skript in einem Durchgang (natürlicher Fluss), danach Zeilenzeiten per Whisper."""
    import base64, urllib.request
    b = os.path.join(projekt, "build"); os.makedirs(b, exist_ok=True)
    stimme = skript.get("stimme", "Puck"); modell_ = skript.get("modell", "gemini-2.5-flash-preview-tts")
    text = "\n".join(z["text"] for z in skript["zeilen"])
    prompt = skript.get("stil", GEMINI_STIL) + "\n\n" + text
    h = hashlib.sha1(f"{prompt}|{stimme}|{modell_}|{skript.get('seed', 0)}".encode()).hexdigest()[:10]
    roh = os.path.join(b, f"gemini_{h}.wav")
    if not os.path.exists(roh):
        body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": stimme}}}}}
        req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{modell_}:generateContent",
            data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "x-goog-api-key": os.environ.get("GEMINI_API_KEY", "platzhalter")})
        try:
            r = json.load(urllib.request.urlopen(req, timeout=300))
        except Exception as e:  # ohne Schlüssel: nur geschätzte Zeiten + Stille, damit die Optik testbar bleibt
            print("WARNUNG: Gemini nicht erreichbar (", e, ") – Zeiten nur geschätzt, keine Stimme!", flush=True)
            return schaetzen(projekt, skript)
        pcm = base64.b64decode(r["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
        a = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        sf.write(roh, a, 24000); print("neu: gemini", stimme, flush=True)
    a, sr = sf.read(roh, dtype="float32"); a = trim(a)
    vor = float(skript.get("vorlauf", 0.2)); nach = float(skript.get("nachlauf", 1.5))
    a = np.concatenate([np.zeros(int(vor * sr)), a, np.zeros(int(nach * sr))])
    sf.write(os.path.join(b, "stimme.wav"), a, sr)
    zeiten = ausrichten(os.path.join(b, "stimme.wav"), skript["zeilen"])
    json.dump({"dauer": round(len(a) / sr, 3), "zeilen": zeiten}, open(os.path.join(b, "zeiten.json"), "w"), ensure_ascii=False, indent=1)
    print("fertig:", round(len(a) / sr, 1), "s")


def schaetzen(projekt, skript):
    t = float(skript.get("vorlauf", 0.2)); out = []
    for z in skript["zeilen"]:
        ws = []
        for w in z["text"].split(): d = .12 + .055 * len(w); ws.append({"w": w, "s": round(t, 3), "e": round(t + d, 3)}); t += d + .04
        out.append({"id": z["id"], "text": z["text"], "start": ws[0]["s"], "ende": ws[-1]["e"], "woerter": ws}); t += float(z.get("pause", .35))
    dauer = t + float(skript.get("nachlauf", 1.5))
    sf.write(os.path.join(projekt, "build", "stimme.wav"), np.zeros(int(dauer * 24000), dtype=np.float32), 24000)
    json.dump({"dauer": round(dauer, 3), "zeilen": out, "geschaetzt": True}, open(os.path.join(projekt, "build", "zeiten.json"), "w"), ensure_ascii=False, indent=1)


def _norm(w): return re.sub(r"[^a-zäöüß0-9]", "", w.lower())


def ausrichten(wav, zeilen):
    """Ordnet die Skriptwörter den von Whisper erkannten Wörtern zu (difflib), Lücken werden interpoliert."""
    import difflib
    from faster_whisper import WhisperModel
    segs, _ = WhisperModel("small", device="cpu", compute_type="int8").transcribe(wav, language="de", word_timestamps=True)
    rec = [x for s in segs for x in s.words]
    orig = [(zi, w) for zi, z in enumerate(zeilen) for w in z["text"].split()]
    sm = difflib.SequenceMatcher(a=[_norm(w) for _, w in orig], b=[_norm(x.word) for x in rec], autojunk=False)
    t = [None] * len(orig)
    for blk in sm.get_matching_blocks():
        for k in range(blk.size): t[blk.a + k] = (rec[blk.b + k].start, rec[blk.b + k].end)
    bek = [i for i, x in enumerate(t) if x]
    for i in range(len(t)):
        if t[i]: continue
        l = max([j for j in bek if j < i], default=None); r = min([j for j in bek if j > i], default=None)
        a0 = t[l][1] if l is not None else (rec[0].start if rec else 0); a1 = t[r][0] if r is not None else (rec[-1].end if rec else a0 + .4)
        n = (r if r is not None else len(t)) - (l if l is not None else -1); k = i - (l if l is not None else -1)
        t[i] = (a0 + (a1 - a0) * (k - 1) / n, a0 + (a1 - a0) * k / n)
    out = []
    for zi, z in enumerate(zeilen):
        ws = [(w, t[i]) for i, (zj, w) in enumerate(orig) if zj == zi]
        out.append({"id": z["id"], "text": z["text"], "start": round(ws[0][1][0], 3), "ende": round(ws[-1][1][1], 3),
                    "woerter": [{"w": w, "s": round(a, 3), "e": round(e, 3)} for w, (a, e) in ws]})
    print("erkannt:", " ".join(x.word.strip() for x in rec))
    return out


if __name__ == "__main__":
    main(sys.argv[1])
