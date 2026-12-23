"""Sprecher für die Videos: spricht jede Zeile mehrfach ein, hört sie selbst ab, schneidet sauber und behält die beste Aufnahme. Lokal und kostenlos.
  python stimme.py <projekt> [zeile …] [n=4]        <projekt>/stimme/zeilen.json -> <projekt>/stimme/<zeile>.wav; alle Versuche + Übersicht (Spektrum, Sprachmelodie) in build/stimme/
  python stimme.py <projekt> nimm <zeile> <nr>      einen anderen Versuch übernehmen
  python stimme.py <projekt> mische <zeile> 1:1-2 2:3-8      Stücke 1–2 aus Versuch 1, 3–8 aus Versuch 2
zeilen.json: {"ende": {"text": "Dein Assistent! | Jetzt im App Store!", "stimme": "power"}}      | = hier darf eine Extra-Pause hinein (Stück 1, 2 …). <zeile>.json: Grenzen und Zeit jedes Wortes, daraus rechnet regie.py (Sprechzeit) den ganzen Bildablauf
  wahlweise "stil": Regieanweisung (vox), "pause": längste Pause in s (0.5), "vor": Anlauf-Satz davor (bringt die Stimme in Stimmung, wird weggeschnitten; "" = keiner), "schritte"/"cfg" (vox), "temp" (higgs),
  Stimmen mit "entwurf": erst n schnelle Entwürfe zum Aussuchen, dann den besten noch einmal mit voller Schrittzahl (fast dieselbe Aufnahme, meist sauberer; die bessere bleibt),
  "melodie" (0.9 = etwas weniger stark betont) und "hoeher" (Halbtöne): formt die fertige Aufnahme sanft nach
  Stimmen mit "echt": 1 (Vorlage = echter Mensch) werden nach Natürlichkeit ausgewählt: natur = Abstand zu echten Aufnahmen bei Betonung, Stimm-Unruhe, Zittern, Dynamik (0 = Mensch, ab 2 Computer)
  Sonst nach Text, Stimmgleichheit, Hörqualität (güte = Microsoft DNSMOS 1–5, klar = Harmonischen-Abstand in dB; rau unter 8) und den Zielbereichen der Stimme
Stimmen und Lizenzen: ../stimme/stimmen.json, ../stimme/README.md. Modell-Ordner (einrichten.sh … stimme): $STIMMMODELL, sonst ~/ypa-film/stimmmodell"""
import os, re, sys, json, time, shutil, math, difflib, numpy as np, soundfile as sf
P = os.path.abspath(sys.argv[1]); V = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "stimme"); BS = os.path.join(P, "build", "stimme"); M = os.environ.get("STIMMMODELL", os.path.expanduser("~/ypa-film/stimmmodell"))
AR = 24000; WORT = lambda s: re.sub(r"[^a-zäöüß0-9 ]", "", re.sub(r"\b100\b", "hundert", s.lower()).replace("-", " ")).split(); NORM = lambda ws: "".join(ws).replace("e", "")      # „schreib“ = „schreibe“, „gibt's“ = „gibt es“, „Probe-Abo“ = „Probeabo“
def rate(x, a, b): from scipy.signal import resample_poly; g = math.gcd(a, b); return x if a == b else resample_poly(x, b // g, a // g)
OHNE = lambda t: re.sub(r"\s*\|\s*", " ", t).strip()
def vorlauf(q, st): return q.get("vor", st.get("vor", ""))
def lies(p): x, r = sf.read(p); return (x.mean(1) if x.ndim > 1 else x), r

class Vox:
    """VoxCPM2: übernimmt eine Stimme aus der Vorlage und folgt einer Regieanweisung („begeistert, motiviert …“). 48 kHz."""
    def __init__(s):
        import torch
        if not hasattr(torch.jit, "script"): torch.jit.script = lambda f=None, *a, **k: f
        from voxcpm import VoxCPM; torch.set_num_threads(os.cpu_count()); s.t = torch; s.m = VoxCPM.from_pretrained(M + "/vox" if os.path.isdir(M + "/vox") else "openbmb/VoxCPM2", load_denoiser=False)
    def __call__(s, q, st, saat, fein=False):
        s.t.manual_seed(saat); return s.m.generate(text=f"({q.get('stil') or st['stil']})" + (vorlauf(q, st) + " " + OHNE(q["text"])).strip(), reference_wav_path=f"{V}/{st['vorlage']}.wav", cfg_value=q.get("cfg", st.get("cfg", 1.7)), inference_timesteps=st["entwurf"] if "entwurf" in st and not fein else q.get("schritte", st.get("schritte", 26))), s.m.tts_model.sample_rate
class Higgs:
    """Higgs TTS 2 über das Paket transformers: folgt Klang und Laune der Vorlage. 24 kHz."""
    def __init__(s):
        import torch; from transformers import AutoProcessor, HiggsAudioV2ForConditionalGeneration, logging; logging.set_verbosity_error(); torch.set_num_threads(os.cpu_count()); s.t = torch
        p = M + "/modell/processor_config.json"; j = json.load(open(p)); j["audio_tokenizer"]["audio_tokenizer_name_or_path"] = M + "/tok"; json.dump(j, open(p, "w"), indent=1)
        s.pr = AutoProcessor.from_pretrained(M + "/modell", local_files_only=True); s.m = HiggsAudioV2ForConditionalGeneration.from_pretrained(M + "/modell", dtype=torch.bfloat16, low_cpu_mem_usage=True, local_files_only=True).eval()
    def __call__(s, q, st, saat):
        T = lambda x: [{"type": "text", "text": x}]; text = (vorlauf(q, st) + " " + OHNE(q["text"])).strip(); k = [{"role": "system", "content": T("Generate audio following instruction.")}, {"role": "scene", "content": T("Audio is recorded from a quiet room. " + st.get("stil", ""))},
            {"role": "user", "content": T(open(f"{V}/{st['vorlage']}.txt", encoding="utf-8").read().strip())}, {"role": "assistant", "content": [{"type": "audio", "url": os.path.abspath(f"{V}/{st['vorlage']}.wav")}]}, {"role": "user", "content": T(text)}]
        i = s.pr.apply_chat_template(k, add_generation_prompt=True, tokenize=True, return_dict=True, sampling_rate=AR, return_tensors="pt"); s.t.manual_seed(saat)
        with s.t.inference_mode(): o = s.m.generate(**i, max_new_tokens=int(60 + len(text) * 2.6), do_sample=True, temperature=q.get("temp", .7), top_p=.95, top_k=50)
        return s.pr.batch_decode(o)[0].float().numpy(), AR

def melodie(y): import parselmouth; p = parselmouth.Sound(y, AR).to_pitch_ac(time_step=.01, pitch_floor=70, pitch_ceiling=420, very_accurate=True, voicing_threshold=.35, octave_jump_cost=.6); return p.xs(), p.selected_array["frequency"]
def spanne(y): f = melodie(y)[1]; g = f[f > 0]; h = 12 * np.log2(g / np.median(g)) if len(g) > 20 else np.zeros(21); return float(np.percentile(h, 95) - np.percentile(h, 5)), float(np.median(g)) if len(g) else 1., float(np.median(h[-7:]))      # Tonumfang (Halbtöne), Grundton (Hz), Ton am Schluss
def formen(x, sr, melodie, hoeher):
    """Sprachmelodie nachträglich formen (Praat PSOLA): melodie < 1 = weniger krass betont, hoeher in Halbtönen. Glättet dabei das Zittern der Stimme, das klingt klarer."""
    import parselmouth; from parselmouth.praat import call; s = parselmouth.Sound(x, sr); m = call(s, "To Manipulation", .01, 75, 520); pt = call(m, "Extract pitch tier"); g = s.to_pitch_ac(time_step=.01, pitch_floor=75, pitch_ceiling=520, very_accurate=True, voicing_threshold=.35, octave_jump_cost=.6).selected_array["frequency"]; med = float(np.median(g[g > 0]))
    call(pt, "Formula", f"{med} * 2^({hoeher}/12) * (self / {med}) ^ {melodie}"); call([pt, m], "Replace pitch tier"); return call(m, "Get resynthesis (overlap-add)").values[0]
MENSCH = {"betonung": (1.46, .18), "unruhe": (12.4, 1.3), "zittern": (3.2, .45), "dynamik": (12.2, 1.8), "umfang": (12.8, 2.)}      # so spricht ein echter Mensch: Mittel und Streuung aus 160 Aufnahmen (Thorsten-Voice 2022, CC0)
def menschlich(y):
    """Betonungen je Sekunde, Unruhe (Shimmer %), Zittern (Jitter %), Lautstärke-Dynamik (dB), Tonumfang -> Werte und Abstand zum Menschen (0 = wie ein Mensch, ab 2 klingt es nach Computer)."""
    import parselmouth; from parselmouth.praat import call; from scipy.signal import find_peaks; from scipy.ndimage import uniform_filter1d; y = y / np.abs(y).max() * .8; s = parselmouth.Sound(y, AR)
    f = s.to_pitch_ac(time_step=.01, pitch_floor=70, pitch_ceiling=420, voicing_threshold=.35, octave_jump_cost=.6).selected_array["frequency"]; g = f[f > 0]; h = 12 * np.log2(g / np.median(g)); db = pegel(y); akt = db > -32; v = db[akt]; k = uniform_filter1d(np.interp(np.arange(len(f)), np.flatnonzero(f > 0), h), 7); pp = call(s, "To PointProcess (periodic, cc)", 70, 420)
    w = dict(betonung=len(find_peaks(k, height=3.2, prominence=3., distance=12)[0]) / (akt.sum() / 100), unruhe=call([s, pp], "Get shimmer (local)", 0, 0, .0001, .02, 1.3, 1.6) * 100, zittern=call(pp, "Get jitter (local)", 0, 0, .0001, .02, 1.3) * 100, dynamik=np.percentile(v, 95) - np.percentile(v, 35), umfang=np.percentile(h, 95) - np.percentile(h, 5))
    z = {k: (w[k] - m) / sd for k, (m, sd) in MENSCH.items()}; z["umfang"] = min(0, z["umfang"]) + max(0, z["umfang"] - 4) ; z["betonung"] = z["betonung"] if z["betonung"] < 0 else max(0, z["betonung"] - 1.5); return {k: round(float(x), 2) for k, x in w.items()}, float(np.sqrt(np.mean(np.square([np.clip(x, -5, 5) for x in z.values()]))))
def mische(teile):
    """Beste Stücke aus mehreren Aufnahmen derselben Stimme zu einer machen (wie im Tonstudio). teile: [(ton, sr, zeiten, von_stück, bis_stück)] -> Ton, sr, zeiten"""
    X, g, b, e, w, txt, t = [], [0.], [], [], [], [], 0.
    for x, sr, j, u, v in teile:
        a, z = j["grenzen"][u - 1], j["grenzen"][v]; y = x[round(a * sr):round(z * sr)].copy(); c = sr // 200; y[:c] *= np.linspace(0, 1, c); y[-c:] *= np.linspace(1, 0, c); X.append(y); d = t - a; m = lambda q: round(q + d, 3)
        g += [m(q) for q in j["grenzen"][u:v + 1]]; b += [m(q) for q in j["beginn"][u - 1:v]]; e += [m(q) for q in j["ende"][u - 1:v]]; w += [[n, m(p), m(q)] for n, p, q in j["worte"] if a <= (p + q) / 2 < z]; txt += j["text"].split("|")[u - 1:v]; t += len(y) / sr
    return np.concatenate(X), sr, dict(text="|".join(txt).strip(), grenzen=g, beginn=b, ende=e, worte=w)
def pegel(x): e = np.sqrt(np.convolve(x ** 2, np.ones(480) / 480, "same") + 1e-12)[::240]; return 20 * np.log10(e / e.max())      # alle 10 ms, 0 = lauteste Stelle
class Ohr:
    """Hört eine Aufnahme ab: Text (Whisper), gleiche Stimme wie die Vorlage (WavLM), Anfang/Ende, Pausen, Sprachmelodie, Stimmkraft – und schneidet Überhängendes weg."""
    def __init__(s): from faster_whisper import WhisperModel; s.w = WhisperModel(M + "/hoer" if os.path.isdir(M + "/hoer") else "small", device="cpu", compute_type="int8", cpu_threads=os.cpu_count()); s.e = s.v = s.g = None; s.vorl = {}      # „hoer“ = Whisper large-v3-turbo: versteht viel genauer als „small“, Fehler sind dann wirklich Fehler der Aufnahme
    def worte(s, x): return [w for a in s.w.transcribe(rate(x, AR, 16000).astype(np.float32), language="de", word_timestamps=True, beam_size=5, condition_on_previous_text=False)[0] for w in a.words]
    def klang(s, x):
        import torch
        if s.e is None: from transformers import AutoFeatureExtractor, WavLMForXVector; s.v, s.e = AutoFeatureExtractor.from_pretrained(M + "/klang", local_files_only=True), WavLMForXVector.from_pretrained(M + "/klang", local_files_only=True).eval()
        with torch.inference_mode(): e = s.e(**s.v((x / np.abs(x).max() * .7).astype(np.float32), sampling_rate=16000, return_tensors="pt")).embeddings[0].numpy()
        return e / np.linalg.norm(e)
    def muster(s, vorlage):                                 # -> Klang und Grundton (Hz) der Vorlage
        if vorlage not in s.vorl: x, r = lies(f"{V}/{vorlage}.wav"); s.vorl[vorlage] = (s.klang(rate(x, r, 16000)) if os.path.isdir(M + "/klang") else None, spanne(rate(x, r, AR))[1])
        return s.vorl[vorlage]
    def gleich(s, y, vorlage): k = s.muster(vorlage)[0]; return 1. if k is None else float(s.klang(rate(y, AR, 16000)) @ k)      # Klangähnlichkeit zur Vorlage (1 = gleich)
    def guete(s, y):                                        # -> Hörqualität 1–5 (DNSMOS P.835 gesamt), Gesamteindruck (P.808), Klarheit in dB (rau = niedrig)
        import parselmouth; h = parselmouth.Sound(y, AR).to_harmonicity_cc(time_step=.01, minimum_pitch=75).values[0]; hnr = float(np.median(h[h > -50])); D = M + "/guete/"
        if not os.path.exists(D + "p835.onnx"): return 3.4, 4., hnr
        import librosa, onnxruntime as ort; s.g = s.g or [ort.InferenceSession(D + n) for n in ("p835.onnx", "p808.onnx")]; x = rate(y, AR, 16000); x = np.tile(x / np.abs(x).max() * .7, 9 * 16000 // len(x) + 2).astype(np.float32); n = 144160; r = []
        for i in range(0, max(1, min(4 * 16000, len(x) - n)), 16000):
            z = x[i:i + n]; m = (librosa.power_to_db(librosa.feature.melspectrogram(y=z[:-160], sr=16000, n_fft=321, hop_length=160, n_mels=120), ref=np.max) + 40) / 40; r.append((np.polyval([-.06766283, 1.11546468, .04602535], s.g[0].run(None, {"input_1": z[None]})[0][0][2]), s.g[1].run(None, {"input_1": m.T[None].astype(np.float32)})[0][0][0]))
        return float(np.mean([a for a, _ in r])), float(np.mean([b for _, b in r])), hnr
    def teile(s, y, sr, text):                              # Grenzen der mit | getrennten Stücke in der fertigen Aufnahme, in Sekunden: Mitte der längsten Ruhe zwischen den beiden Wörtern
        x = rate(y, sr, AR); ist = [w for w in s.worte(x) if WORT(w.word)]; db = pegel(x); z = np.cumsum([0] + [len(NORM(WORT(w.word))) for w in ist]); soll = np.cumsum([len(NORM(WORT(t))) for t in text.split("|")]); g = [0.]
        for n, t in enumerate(soll[:-1]):
            k = min(len(ist) - 1, max(1, int(np.argmin(np.abs(z * soll[-1] / z[-1] - t))))); v, w = ist[k - 1], ist[k]; a, e = int((v.start + v.end) * 50), min(len(db), int((w.start + w.end) * 50)); a = max(a, int(g[-1] * 100) + 5); lauf, beste = 0, (0, a)
            for q in range(a, e + 1):
                if q < e and db[q] < -30: lauf += 1
                else: beste = max(beste, (lauf, q - lauf)); lauf = 0
            if beste[0] < 6: print(f"   ACHTUNG: keine Pause vor „{text.split('|')[n + 1].strip()}“ – dieses Stück nicht einzeln setzen (anderen Versuch nehmen)")
            g.append(round((beste[1] + beste[0] / 2) / 100, 2))
        return g + [round(len(y) / sr, 2)]
    def zeiten(s, y, sr, text):
        """Zeitplan der fertigen Aufnahme für regie.py (Sprechzeit): grenzen der Stücke, beginn/ende (erster/letzter Laut je Stück) und jedes Wort des Textes mit von/bis."""
        x = rate(y, sr, AR); ist = [w for w in s.worte(x) if WORT(w.word)]; db = pegel(x); g = s.teile(y, sr, text) if "|" in text else [0., round(len(y) / sr, 2)]; C = [(c, w.start + (w.end - w.start) * i / len(t), w.start + (w.end - w.start) * (i + 1) / len(t)) for w in ist for t in ["".join(WORT(w.word))] for i, c in enumerate(t)]
        W = OHNE(text).split(); soll = "".join("".join(WORT(w)) for w in W); auf = {}; [auf.update({b.a + i: b.b + i for i in range(b.size)}) for b in difflib.SequenceMatcher(None, soll, "".join(c[0] for c in C), autojunk=False).get_matching_blocks()]; aus, n = [], 0; k = sorted(auf)
        for w in W:
            l = len("".join(WORT(w))); a, e = auf[min(k, key=lambda j: abs(j - n))], auf[min(k, key=lambda j: abs(j - n - l + 1))]; aus.append([w, round(C[a][1], 3), round(max(C[e][2], C[a][1] + .05), 3)]); n += l
        lin = 10 ** (db / 20); b, z = [], []
        for u, v in zip(g, g[1:]): h = lin[int(u * 100):max(int(u * 100) + 1, int(v * 100))]; l = np.flatnonzero(h > h.max() * .05); b.append(round(u + l[0] / 100, 3)); z.append(round(u + (l[-1] + 1) / 100, 3))
        n = 0
        for k, t in enumerate(text.split("|")): j = n; n += len(t.split()); aus[j][1] = b[k]; aus[j][2] = max(aus[j][2], b[k] + .05); aus[n - 1][2] = z[k]; aus[n - 1][1] = min(aus[n - 1][1], z[k] - .05)      # erstes und letztes Wort jedes Stücks genau an den hörbaren Laut
        return dict(text=text, grenzen=g, beginn=b, ende=z, worte=aus)
    def __call__(s, roh, sr, q, st):
        from scipy.signal import butter, sosfiltfilt
        text, vor = OHNE(q["text"]), vorlauf(q, st); x = rate(roh, sr, AR); x = x / (np.abs(x).max() + 1e-9) * .7; wo = s.worte(x); soll, v = WORT(text), WORT(vor); ist = [w for w in wo if WORT(w.word)]; ganz = lambda l: NORM([y for w in l for y in WORT(w.word)])
        j = next((k for k in range(len(ist), -1, -1) if ganz(ist[k:]) == NORM(soll)), None); ok = j is not None and (difflib.SequenceMatcher(None, ganz(ist[:j]), NORM(v)).ratio() > .8 if v else j == 0); nv = j if ok else min(len(v), max(0, len(ist) - 1)); db = pegel(x); still = db < -38; n = len(db)
        a = ist[nv].start if len(ist) > nv else 0.; e = ist[-1].end if ist else n / 100
        if v and len(ist) > nv > 0: k = [k for k in range(max(0, int(ist[nv - 1].end * 100) - 20), min(n, int(a * 100) + 25)) if still[k]]; a = (k[-1] + 1) / 100 if k else a      # Vorlauf-Satz: in der Pause davor schneiden
        else: laut = np.flatnonzero(~still); a = laut[0] / 100 if len(laut) else 0.
        i = min(n - 1, int(e * 100) - 8)
        while i < n - 12 and not still[i:i + 12].all(): i += 1                           # erste echte Ruhe nach dem letzten Wort
        lange, pausen, l = [], [], 0; hoch = q.get("pause", st.get("pause", .5))
        for k in range(int(a * 100), i + 1):
            if k < i and db[k] < -36: l += 1
            else: lange += [(k - l, k)] if l >= 12 and k < i else []; l = 0
        weg = [((u + v_) / 200 - (v_ - u) / 200 + hoch / 2, v_ / 100 - hoch / 2) for u, v_ in lange if (v_ - u) / 100 > hoch]; pausen = [round(min(hoch, (v_ - u) / 100), 2) for u, v_ in lange]      # zu lange Pausen in der Mitte kürzen
        def schnitt(z, r):
            g = [max(0., a - .05)] + [t for w in weg for t in w] + [min(len(z) / r, i / 100 + .10)]; c = r // 200; T = [z[int(g[j] * r):int(g[j + 1] * r)].copy() for j in range(0, len(g), 2)]
            for t in T: t[:c] *= np.linspace(0, 1, c); t[-c:] *= np.linspace(1, 0, c)
            z = np.concatenate(T); b = min(len(z) // 4, int(.09 * r)); z[-b:] *= np.cos(np.linspace(0, math.pi / 2, b)) ** 2; return z
        fertig = schnitt(roh / (np.abs(roh).max() + 1e-9) * .7, sr); y = schnitt(x, AR); grund = s.muster(st["vorlage"])[1]; m, hh = q.get("melodie"), q.get("hoeher"); sp, hz, _ = spanne(y)
        if m is hh is None and st.get("formen"): (a_, b_), (c_, d_), t_ = st["umfang"], st["ton"], 12 * math.log2(hz / grund); m, hh = float(np.clip(np.clip(sp, a_, b_) / max(sp, 1), .8, 1.25)), float(np.clip(np.clip(t_, c_, d_) - t_, -2, 2))      # in den Zielbereich der Stimme holen
        m, hh = m or 1., hh or 0.
        if abs(m - 1) > .02 or abs(hh) > .1: fertig = formen(fertig, sr, m, hh); y = rate(fertig, sr, AR)
        sp, hz, end = spanne(y); wk = float(np.mean([w.probability for w in ist[nv:]] or [0])); vorn = bool(ist) and not v and a < .02
        r = lambda lo, hi: 20 * np.log10(np.sqrt((sosfiltfilt(butter(4, (lo, hi), "bandpass", fs=AR, output="sos"), y) ** 2).mean()) + 1e-9); kraft = float(r(1000, 4500) - r(80, 1000)); gl = s.gleich(y, st["vorlage"]); hoeher = 12 * math.log2(hz / grund); aussen = lambda x, k, d: max(0, st.get(k, d)[0] - x) + max(0, x - st.get(k, d)[1]); g0 = st.get("gleich", .95); boden = float(np.percentile(db[int(a * 100):max(int(a * 100) + 1, i)], 3))
        mw, natur = menschlich(y); echt = st.get("echt"); ges, p8, klar = s.guete(y); no = 10. * ok + 3 * wk - 1.6 * max(0., natur - .8) + 1.5 * min(0., ges - 3.1) - .3 * aussen(sp, "umfang", (9, 21)) - .5 * aussen(hoeher, "ton", (-3, 4)) - 25 * max(0, g0 - gl) - .35 * max(0, end + 1.5) - .8 * vorn if echt else 10. * ok + 3 * wk + 5 * min(0., ges - 3.4) + min(0., p8 - 4.) + .3 * min(0., klar - 9) - .3 * aussen(sp, "umfang", (7, 19)) - .5 * aussen(hoeher, "ton", (-4, 4)) - .25 * aussen(kraft, "kraft", (-99, 99)) - 25 * max(0, g0 - gl) - .35 * max(0, end + 1.5) - .8 * vorn - st.get("pausen", 2) * abs(max(pausen or [0]) - .42) * bool(re.search(r"[.!?…] ", text)) - .05 * max(0, boden + 55)
        return fertig, y, dict(note=round(float(no), 2), text_ok=bool(ok), gleich=round(gl, 2), sicher=round(wk, 2), laenge=round(len(y) / AR, 2), pausen=pausen, umfang=round(sp, 1), geformt=[round(m, 2), round(hh, 1)], ende=round(end, 1), kraft=round(kraft, 1), ton=round(hoeher, 1), hz=round(hz), guete=round(ges, 2), eindruck=round(p8, 2), klar=round(klar, 1), natur=round(natur, 2), betonung=mw["betonung"], passt=bool(ok and gl > g0 - .03 and (natur < 2 if echt else ges > 3.05)), gehoert=" ".join(w.word.strip() for w in ist))

def bild(ziel, liste):
    """Übersicht aller Versuche: Spektrum, darunter Sprachmelodie (grün) und Pegel (rot)."""
    import cv2; Z = []
    for name, y, i in liste:
        n = np.lib.stride_tricks.sliding_window_view(np.pad(y, 512), 1024)[::120] * np.hanning(1024); s = 20 * np.log10(np.abs(np.fft.rfft(n))[:, :440].T + 1e-4); s = np.clip((s - s.max() + 74) / 74 * 255, 0, 255).astype(np.uint8)[::-1]; W = int(len(y) / AR * 330); s = cv2.applyColorMap(cv2.resize(s, (W, 170), interpolation=cv2.INTER_AREA), cv2.COLORMAP_INFERNO); u = np.full((80, W, 3), 22, np.uint8)
        for t, h in zip(*melodie(y)):
            if h > 0: cv2.circle(u, (int(t * 330), int(np.clip(36 - 12 * math.log2(h / i["hz"]) * 2.8, 2, 77))), 2, (120, 240, 160), -1)
        d = pegel(y); [cv2.line(u, (int(k * 3.3), 78 - int(max(0, d[k] + 48) * .5)), (int(k * 3.3 + 3.3), 78 - int(max(0, d[k + 1] + 48) * .5)), (90, 90, 210), 1) for k in range(len(d) - 1)]
        z = np.vstack([s, u]); z = np.hstack([z, np.zeros((250, max(0, 1500 - W), 3), np.uint8)])[:, :1500]; cv2.putText(z, f"{name}  Note {i['note']}", (1500 - 330, 24), 0, .6, (255, 255, 255), 1, cv2.LINE_AA); Z.append(z)
    cv2.imwrite(ziel, np.vstack(Z), [cv2.IMWRITE_JPEG_QUALITY, 88])

if __name__ == "__main__":
    os.makedirs(BS, exist_ok=True); Z = json.load(open(P + "/stimme/zeilen.json", encoding="utf-8")); ST = json.load(open(V + "/stimmen.json", encoding="utf-8")); A = sys.argv[2:]
    def nimm(ohr, z, k):
        shutil.copy(f"{BS}/{z}_{k}.wav", f"{P}/stimme/{z}.wav"); json.dump(ohr.zeiten(*lies(f"{BS}/{z}_{k}.wav"), Z[z]["text"]), open(f"{P}/stimme/{z}.json", "w", encoding="utf-8"), ensure_ascii=False)
    def fein(ohr, L):                                              # Gewählte Entwürfe mit voller Schrittzahl neu sprechen: gleiche Nummer = fast dieselbe Aufnahme, meist sauberer (Timing kann sich ändern) – die bessere von beiden bleibt
        L = [x for x in L if "entwurf" in ST[Z[x[0]]["stimme"]]]; sp = Vox() if L else None
        for z, k in L:
            st = ST[Z[z]["stimme"]]; alt = ohr(*lies(f"{BS}/{z}_{k}_roh.wav"), Z[z], st)[2]; w, r = sp(Z[z], st, int(k), True); g, y, i = ohr(w, r, Z[z], st); sf.write(f"{BS}/{z}_{k}f.wav", g, r); besser = i["text_ok"] and i["note"] > alt["note"] - .3
            print(f"{z} {k} fein: natur {alt['natur']} -> {i['natur']}, güte {alt['guete']} -> {i['guete']}, note {alt['note']} -> {i['note']}:", "übernommen" if besser else "Entwurf bleibt", flush=True)
            if besser: nimm(ohr, z, f"{k}f")
    if A[:1] == ["mische"]:                                        # die feinen Fassungen müssen schon da sein („nimm“); sonst die Entwürfe
        o = Ohr(); T = []
        for a in A[2:]: k, st = a.split(":"); u, v = (st.split("-") * 2)[:2]; f = f"{BS}/{A[1]}_{k}"; x, sr = lies(f + ("f.wav" if os.path.exists(f + "f.wav") else ".wav")); T.append((x, sr, o.zeiten(x, sr, Z[A[1]]["text"]), int(u), int(v)))
        x, sr, j = mische(T); assert j["text"].split() == Z[A[1]]["text"].split(), "Stücke unvollständig: " + j["text"]; sf.write(f"{P}/stimme/{A[1]}.wav", x, sr); json.dump(j, open(f"{P}/stimme/{A[1]}.json", "w", encoding="utf-8"), ensure_ascii=False); sys.exit(print("gemischt:", A[1], A[2:]))
    if A[:1] == ["nimm"]: o = Ohr(); nimm(o, A[1], A[2]); fein(o, [(A[1], A[2])]); sys.exit(print("übernommen:", A[1], A[2]))
    n = int(next((a[2:] for a in A if a.startswith("n=")), 4)); wahl = [a for a in A if "=" not in a] or list(Z)
    for art in ("vox", "higgs"):                                   # erst alles sprechen (Modell braucht viel Speicher), dann abhören
        offen = [(z, k) for z in wahl for k in range(1, n + 1) if ST[Z[z]["stimme"]]["modell"] == art and not os.path.exists(f"{BS}/{z}_{k}_roh.wav")]; sp = {"vox": Vox, "higgs": Higgs}[art]() if offen else None
        for z, k in offen: t0 = time.time(); w, r = sp(Z[z], ST[Z[z]["stimme"]], k); sf.write(f"{BS}/{z}_{k}_roh.wav", w, r); print(f"{z} {k}: gesprochen in {time.time() - t0:.0f} s", flush=True)
        del sp
    ohr = Ohr(); beste = []
    for z in wahl:
        aus = []
        for k in range(1, n + 1): g, y, i = ohr(*lies(f"{BS}/{z}_{k}_roh.wav"), Z[z], ST[Z[z]["stimme"]]); sf.write(f"{BS}/{z}_{k}.wav", g, sf.info(f"{BS}/{z}_{k}_roh.wav").samplerate); aus.append((f"{z}_{k}", y, i)); print("  ", k, json.dumps(i, ensure_ascii=False), flush=True)
        best = max(aus, key=lambda a: a[2]["note"]); beste.append((z, best[0].rsplit("_", 1)[1])); nimm(ohr, z, best[0].rsplit("_", 1)[1]); bild(f"{BS}/{z}.jpg", aus); print(f"{z}: genommen {best[0]} ({best[2]['laenge']} s)", "" if best[2]["passt"] else "ACHTUNG: Text, Stimme oder Qualität nicht sicher, bitte prüfen oder n= erhöhen", flush=True)
    fein(ohr, beste)
