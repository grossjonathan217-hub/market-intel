"""ypa-Sprecher: vertont skript.json eines Projekts mit der festen Stimme (Probe 22).

Aufruf:  <qvenv>/bin/python video/tools/sprecher.py video/projekte/<name>
Liest:   <projekt>/skript.json  {"zeilen": [{"id": "a", "text": "Zu viel im Kopf?", "pause": 0.4}, ...]}
Schreibt: <projekt>/build/stimme.wav (alles am Stück), <projekt>/build/zeiten.json (Start/Ende je Zeile + Wörter)
Nur geänderte Zeilen werden neu erzeugt (Cache in <projekt>/build/zeilen/).
"""
import subprocess, hashlib, json, os, re, sys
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


def energie(wav, sr, woerter):
    """Grobes Maß für Lebendigkeit: Sprechtempo + Tonhöhen-Bewegung + Lautstärke-Dynamik."""
    import librosa
    y = librosa.resample(wav, orig_sr=sr, target_sr=16000)
    f0 = librosa.yin(y, fmin=70, fmax=400, sr=16000, frame_length=1024)
    rms = librosa.feature.rms(y=y, frame_length=1024, hop_length=256)[0]
    an = rms[:len(f0)] > rms.max() * .08; st = 12 * np.log2(f0[an] / np.median(f0[an]))
    st = st[np.abs(st) < 12]; tempo = woerter / (an.sum() * 256 / 16000)
    db = 20 * np.log10(rms[rms > rms.max() * .08] + 1e-6)
    en = (tempo - 2.5) * 1.0 + (np.std(st) - 2.5) * .5 + (np.std(db) - 5) * .15
    return en, f"Tempo {tempo:.2f} W/s, Melodie {np.std(st):.1f} HT, Dynamik {np.std(db):.1f} dB"


def trim(a, thr=0.01):
    idx = np.where(np.abs(a) > thr)[0]
    if not len(idx): return a
    return a[max(0, idx[0] - int(0.03 * SR)): idx[-1] + int(0.08 * SR)]


def main(projekt):
    skript = json.load(open(os.path.join(projekt, "skript.json")))
    if skript.get("engine") == "gemini":
        return gemini(projekt, skript)
    if skript.get("engine", "voxcpm") == "voxcpm":
        return voxcpm(projekt, skript)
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


# Feste Stimme für alle Videos (vom Nutzer gewählt): VoxCPM2 „vx_22_lebhaft“ als Vorlage, YPA wie Probe 6
VX_STIL = "(begeistert, lebendig, etwas schneller, wie ein Creator; englische Wörter englisch aussprechen)"
VX_AUSSPRACHE = {"YPA": "Why P. A."}  # Probe 6, vom Nutzer bestätigt


def _norm_s(t):
    t = re.sub(r"(\w)['’]s\b", r"\1 es", t)
    t = re.sub(r"\bY\s*P\s*[AI]\b|\bYPA\b|\bYPI\b", "ypa", t, flags=re.I)
    return re.sub(r"[^a-zäöüß ]", "", t.lower()).split()


def voxcpm(projekt, skript):
    if skript.get("modus") == "ganz":
        return voxcpm_ganz(projekt, skript)
    import torch
    if not hasattr(torch.jit, "script"): torch.jit.script = lambda f=None, *a, **k: f
    cache = os.path.join(projekt, "build", "zeilen"); os.makedirs(cache, exist_ok=True)
    ref = os.path.join(STIMME, "final_referenz.wav"); ref_text = open(os.path.join(STIMME, "final_referenz.txt")).read().strip()
    m = None; stuecke, zeiten = [], []; t = float(skript.get("vorlauf", 0.2)); sr = 48000
    for z in skript["zeilen"]:
        say = z["text"]
        for k, v in {**VX_AUSSPRACHE, **skript.get("aussprache", {})}.items(): say = re.sub(rf"\b{re.escape(k)}\b", v, say)
        stil = z.get("stil", skript.get("stil", VX_STIL))
        h = hashlib.sha1(f"vx|{stil}|{say}|{z.get('seed', 1)}|{skript.get('kandidaten', 1)}|{skript.get('cfg', 2.0)}|{skript.get('schritte', 10)}".encode()).hexdigest()[:10]
        f = os.path.join(cache, f"{z['id']}_{h}.wav")
        if not os.path.exists(f):
            if m is None:
                from voxcpm import VoxCPM
                from faster_whisper import WhisperModel
                torch.set_num_threads(os.cpu_count() or 4); m = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False)
                wm = WhisperModel("small", device="cpu", compute_type="int8")
            best = None; n_k = int(skript.get("kandidaten", 1)); stilw = [w for w in re.findall(r"[a-zäöüß]{5,}", stil.lower()) if w not in z["text"].lower()]
            for versuch in range(max(4, n_k + 2)):  # Qualitätsprüfung + Auswahl der ausdrucksstärksten Fassung
                torch.manual_seed(z.get("seed", 1) + versuch * 101)
                wav = trim(np.asarray(m.generate(text=stil + say, reference_wav_path=ref, cfg_value=float(skript.get("cfg", 2.0)), inference_timesteps=int(skript.get("schritte", 10))), dtype=np.float32))
                srr = m.tts_model.sample_rate; sf.write(f + ".tmp.wav", wav, srr)
                erk = " ".join(x.text for x in wm.transcribe(f + ".tmp.wav", language="de")[0])
                import difflib
                q = difflib.SequenceMatcher(a=_norm_s(z["text"]), b=_norm_s(erk)).ratio()
                n_w = len(z["text"].split()); lang = len(wav) / srr > 1.2 + 0.6 * n_w
                fremd = any(w in erk.lower() for w in stilw + ["begeistert", "lebendig", "creator", "aussprechen"])
                ok = q > .85 and not fremd and not lang
                en, info = energie(wav, srr, n_w)
                punkte = ok * 10 + q * 15 + en - (0.3 if lang else 0)  # Text-Treue zählt stark (kein verschlucktes Wort)
                print(f"  {z['id']} Fassung {versuch + 1}: {q:.2f} {'FREMD ' if fremd else ''}{'LANG ' if lang else ''}{info} -> {punkte:.2f} | {erk.strip()[:70]}", flush=True)
                if best is None or punkte > best[0]: best = (punkte, wav, srr)
                if best[0] >= 10 and versuch + 1 >= n_k: break
            sf.write(f, best[1], best[2]); os.remove(f + ".tmp.wav"); print("neu:", z["id"], flush=True)
        tempo = float(skript.get("tempo", 1.0))
        if abs(tempo - 1) > .005:
            g = f[:-4] + f"_t{tempo:.3f}.wav"
            if not os.path.exists(g): subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", f, "-af", f"atempo={tempo}", g], check=True)
            f = g
        a, sr = sf.read(f, dtype="float32")
        if not stuecke: stuecke.append(np.zeros(int(t * sr)))
        zeiten.append({"id": z["id"], "text": z["text"], "start": round(t, 3), "ende": round(t + len(a) / sr, 3), "datei": f})
        pause = float(z.get("pause", skript.get("pause", 0.3)))
        stuecke += [a, np.zeros(int(pause * sr))]; t += len(a) / sr + pause
    nach = float(skript.get("nachlauf", 1.5)); stuecke.append(np.zeros(int(nach * sr)))
    sf.write(os.path.join(projekt, "build", "stimme.wav"), np.concatenate(stuecke), sr)
    woerter(zeiten)
    for z in zeiten: z.pop("datei")
    json.dump({"dauer": round(t + nach, 3), "zeilen": zeiten}, open(os.path.join(projekt, "build", "zeiten.json"), "w"), ensure_ascii=False, indent=1)
    print("fertig:", round(t, 1), "s")


def atmen(a, sr, skript, b):
    """Natürliche Satzpausen + echtes Einatmen vor neuen Sätzen. Der Atem wird aus der Aufnahme selbst geschnitten
    (leise, rauschige Stellen zwischen Wörtern); sonst aus der Referenz; sonst synthetisch."""
    from faster_whisper import WhisperModel
    wm = WhisperModel("small", device="cpu", compute_type="int8")
    def woerter_von(x):
        sf.write(os.path.join(b, "_atem_tmp.wav"), x, sr)
        return [w for s_ in wm.transcribe(os.path.join(b, "_atem_tmp.wav"), language="de", word_timestamps=True)[0] for w in s_.words]
    def atemzuege(x, ws):
        fr = int(.02 * sr); kand = []
        spitze = np.percentile(np.abs(x), 99.5)
        luecken = [(ws[i].end, ws[i + 1].start) for i in range(len(ws) - 1)] + ([(0, ws[0].start)] if ws else [])
        for g0, g1 in luecken:
            if g1 - g0 < .2: continue
            seg = x[int(g0 * sr):int(g1 * sr)]; n = len(seg) // fr
            if n < 6: continue
            rms = np.sqrt((seg[:n * fr].reshape(n, fr) ** 2).mean(1)); an = (rms > spitze * .012) & (rms < spitze * .2)
            # längste zusammenhängende „rauschige" Strecke
            best, cur = (0, 0), 0
            for i, v in enumerate(an):
                cur = cur + 1 if v else 0
                if cur > best[1]: best = (i - cur + 1, cur)
            if best[1] * .02 >= .16:
                st_ = seg[best[0] * fr:(best[0] + best[1]) * fr]
                sp = np.abs(np.fft.rfft(st_ * np.hanning(len(st_)))); f = np.fft.rfftfreq(len(st_), 1 / sr)
                zentrum = (sp * f).sum() / (sp.sum() + 1e-9)
                if 600 < zentrum < 4500: kand.append(st_.copy())
        return kand
    ws = woerter_von(a)
    kand = atemzuege(a, ws)
    if not kand:
        r, rsr = sf.read(os.path.join(STIMME, "final_referenz.wav"), dtype="float32")
        if r.ndim > 1: r = r.mean(1)
        if rsr == sr: kand = atemzuege(r, woerter_von(r))
    rng = np.random.default_rng(3)
    if not kand:  # synthetisches Einatmen: gefiltertes Rauschen mit Atem-Hüllkurve
        n = int(.33 * sr); t = np.arange(n) / n; z = rng.standard_normal(n)
        Z = np.fft.rfft(z); f = np.fft.rfftfreq(n, 1 / sr); Z *= np.exp(-((f - 1400) / 900) ** 2) + .4 * np.exp(-((f - 2800) / 700) ** 2)
        kand = [np.fft.irfft(Z, n) * np.sin(np.pi * t ** .7) ** 1.5]
    print(f"  Atem: {len(kand)} echte Atemzüge gefunden" if len(kand) and len(kand[0]) != int(.33 * sr) else "  Atem: synthetisch", flush=True)
    sprech = np.sqrt(np.mean(a[np.abs(a) > np.percentile(np.abs(a), 60)] ** 2))
    def atem(i):
        x = kand[i % len(kand)].astype(np.float32)
        fk = .88 + .24 * rng.random(); x = np.interp(np.arange(0, len(x) - 1, fk), np.arange(len(x)), x).astype(np.float32)  # jedes Einatmen etwas anders
        x = x / (np.sqrt(np.mean(x ** 2)) + 1e-9) * sprech * float(skript.get("atem_laut", .16)) * (.75 + .5 * rng.random())
        fade = min(len(x) // 3, int(.04 * sr)); x[:fade] *= np.linspace(0, 1, fade); x[-fade:] *= np.linspace(1, 0, fade); return x
    sp_satz, sp_frage, sp_komma = float(skript.get("satzpause", .5)), float(skript.get("fragepause", .6)), float(skript.get("kommapause", .16))
    raus = []; pos = 0; nat = 0; laenge = 0; atem_an = []
    for i in range(len(ws) - 1):
        w = ws[i].word.strip(); g0, g1 = ws[i].end, ws[i + 1].start
        ziel = sp_frage if w.endswith("?") else sp_satz if re.search(r"[.!…]$", w) else sp_komma if w.endswith(",") else 0
        if not ziel: continue
        schnitt = g0 + min((g1 - g0) / 2, .1)
        mitte = int(schnitt * sr); extra = int(max(0, ziel - (g1 - g0)) * sr)
        stueck = a[pos:mitte].copy(); fl = min(len(stueck), int(.03 * sr))
        if fl: stueck[-fl:] *= np.linspace(1, 0, fl) ** 2  # weich ausblenden, kein Knacksen
        if raus and pos: fi = min(len(stueck), int(.015 * sr)); stueck[:fi] *= np.linspace(0, 1, fi)
        raus.append(stueck); laenge += mitte - pos
        raus.append(np.zeros(extra, dtype=np.float32)); laenge += extra; pos = mitte
        if ziel >= sp_satz * .9: atem_an.append(laenge + int((g1 - schnitt) * sr))  # Beginn des nächsten Satzes (neue Zeitachse)
    raus.append(a[pos:]); out = np.concatenate(raus)
    if float(skript.get("atem_laut", .16)) <= 0: atem_an = []  # Atem aus (gefundene „Atemzüge“ können stimmhaft sein -> klingt wie „e“)
    for p0 in atem_an:  # Einatmen endet kurz vor dem nächsten Satz – nur wenn dort noch kein Atem/Geräusch ist
        x = atem(nat); ende = p0 - int(.05 * sr); L = min(len(x), ende)
        luecke = out[ende - L:ende]
        if L < int(.15 * sr) or np.sqrt(np.mean(luecke ** 2)) > sprech * .06: continue
        out[ende - L:ende] += x[len(x) - L:]; nat += 1
    print(f"  Pausen/Atem eingefügt: {nat} Atemzüge, {len(a) / sr:.1f}s -> {len(out) / sr:.1f}s", flush=True)
    try: os.remove(os.path.join(b, "_atem_tmp.wav"))
    except OSError: pass
    return out


def voxcpm_ganz(projekt, skript):
    import torch, difflib
    if not hasattr(torch.jit, "script"): torch.jit.script = lambda f=None, *a, **k: f
    b = os.path.join(projekt, "build"); os.makedirs(b, exist_ok=True)
    ref = os.path.join(os.path.dirname(STIMME), skript["referenz"]) if skript.get("referenz") else os.path.join(STIMME, "final_referenz.wav")
    fort = bool(skript.get("fortsetzung"))  # True: die echte Aufnahme wird "weitergesprochen" -> natürlichste Betonung
    ref_txt = open(os.path.splitext(ref)[0] + ".txt").read().strip() if fort else ""
    text = " ".join(z["text"] for z in skript["zeilen"])
    say = text
    for k, v in {**VX_AUSSPRACHE, **skript.get("aussprache", {})}.items(): say = re.sub(rf"\b{re.escape(k)}\b", v, say)
    stil = skript.get("stil", VX_STIL); schritte = int(skript.get("schritte", 10))
    h = hashlib.sha1(f"vxganz|{stil}|{skript.get('stile')}|{skript.get('kandidaten')}|{say}|{schritte}|{skript.get('seed', 1)}|{ref}|{fort}|{skript.get('cfg')}".encode()).hexdigest()[:10]
    roh = os.path.join(b, f"ganz_{h}.wav")
    if not os.path.exists(roh):
        from voxcpm import VoxCPM
        from faster_whisper import WhisperModel
        torch.set_num_threads(os.cpu_count() or 4); m = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False)
        wm = WhisperModel("small", device="cpu", compute_type="int8"); best = None
        # Kandidaten: (Stil, Seed). Gewählt wird der lebendigste Kandidat, der die Textprüfung besteht.
        stile = skript.get("stile") or [stil]; n = int(skript.get("kandidaten", 3))
        plan = [(stile[i % len(stile)], skript.get("seed", 1) + i * 101) for i in range(n)]
        for versuch, (st_, seed) in enumerate(plan):
            torch.manual_seed(seed)
            kw = dict(text=say, prompt_wav_path=ref, prompt_text=ref_txt) if fort else dict(text=st_ + say, reference_wav_path=ref)
            wav = trim(np.asarray(m.generate(**kw, cfg_value=float(skript.get("cfg", 2.0)), inference_timesteps=schritte), dtype=np.float32))
            sr = m.tts_model.sample_rate; kd = os.path.join(b, f"kandidat_{versuch + 1}.wav"); sf.write(kd, wav, sr)
            erk = " ".join(x.text for x in wm.transcribe(kd, language="de")[0])
            q = difflib.SequenceMatcher(a=_norm_s(text), b=_norm_s(erk)).ratio()
            stilw = [w for w in re.findall(r"[a-zäöüß]{5,}", st_.lower()) if w not in text.lower()]
            fremd = any(w in erk.lower() for w in stilw)
            en, info = energie(wav, sr, len(text.split()))
            p_ = (q >= .9 and not fremd) * 10 + q * 15 + en
            print(f"  Kandidat {versuch + 1}: Text {q:.2f} {'FREMD ' if fremd else ''}{info} -> {p_:.2f} | {erk.strip()[:90]}", flush=True)
            if best is None or p_ > best[0]: best = (p_, wav, sr, versuch + 1)
        print("gewählt: Kandidat", best[3], flush=True)
        sf.write(roh, best[1], best[2]); print("neu: ganz", flush=True)
    tempo = float(skript.get("tempo", 1.0))
    if abs(tempo - 1) > .005:  # Tempo anheben ohne Tonhöhe zu ändern (ffmpeg atempo)
        sch = roh[:-4] + f"_t{tempo:.3f}.wav"
        if not os.path.exists(sch): subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", roh, "-af", f"atempo={tempo}", sch], check=True)
        roh = sch
    a, sr = sf.read(roh, dtype="float32")
    if skript.get("atmung"): a = atmen(a, sr, skript, b)
    vor = float(skript.get("vorlauf", 0.4)); nach = float(skript.get("nachlauf", 2.0))
    a = np.concatenate([np.zeros(int(vor * sr)), a, np.zeros(int(nach * sr))])
    sf.write(os.path.join(b, "stimme.wav"), a, sr)
    zeiten = ausrichten(os.path.join(b, "stimme.wav"), skript["zeilen"])
    json.dump({"dauer": round(len(a) / sr, 3), "zeilen": zeiten}, open(os.path.join(b, "zeiten.json"), "w"), ensure_ascii=False, indent=1)
    print("fertig:", round(len(a) / sr, 1), "s")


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
