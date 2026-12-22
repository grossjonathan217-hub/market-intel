"""Sprecher für die Videos: spricht jede Zeile mehrfach ein, hört sie selbst ab, schneidet sauber und behält die beste Aufnahme. Lokal und kostenlos.
  python stimme.py <projekt> [zeile …] [n=6]        <projekt>/stimme/zeilen.json -> <projekt>/stimme/<zeile>.wav; alle Versuche + Übersicht (Spektrum, Sprachmelodie) in build/stimme/
  python stimme.py <projekt> nimm <zeile> <nr>      einen anderen Versuch übernehmen
zeilen.json: {"ende": {"text": "Dein Assistent! Jetzt im App Store!", "stimme": "motiviert"}}    wahlweise "stil": Regieanweisung (vox), "pause": längste Pause in s (0.5),
                                                        "vor": Anlauf-Satz davor (bringt die Stimme in Stimmung, wird weggeschnitten; "" = keiner), "temp" (higgs)
Stimmen und Lizenzen: ../stimme/stimmen.json, ../stimme/README.md. Modell-Ordner (einrichten.sh … stimme): $STIMMMODELL, sonst ~/ypa-film/stimmmodell"""
import os, re, sys, json, time, shutil, math, difflib, numpy as np, soundfile as sf
P = os.path.abspath(sys.argv[1]); V = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "stimme"); BS = os.path.join(P, "build", "stimme"); M = os.environ.get("STIMMMODELL", os.path.expanduser("~/ypa-film/stimmmodell"))
AR = 24000; WORT = lambda s: re.sub(r"[^a-zäöüß0-9 ]", "", s.lower().replace("-", " ")).split(); NORM = lambda ws: "".join(w[:-1] if len(w) > 3 and w[-1] == "e" else w for w in ws)      # „schreib“ = „schreibe“, „App Store“ = „Appstore“
def rate(x, a, b): from scipy.signal import resample_poly; g = math.gcd(a, b); return x if a == b else resample_poly(x, b // g, a // g)
def vorlauf(q, st): return q.get("vor", st.get("vor", ""))
def lies(p): x, r = sf.read(p); return (x.mean(1) if x.ndim > 1 else x), r

class Vox:
    """VoxCPM2: übernimmt eine Stimme aus der Vorlage und folgt einer Regieanweisung („begeistert, motiviert …“). 48 kHz."""
    def __init__(s):
        import torch
        if not hasattr(torch.jit, "script"): torch.jit.script = lambda f=None, *a, **k: f
        from voxcpm import VoxCPM; torch.set_num_threads(os.cpu_count()); s.t = torch; s.m = VoxCPM.from_pretrained(M + "/vox" if os.path.isdir(M + "/vox") else "openbmb/VoxCPM2", load_denoiser=False)
    def __call__(s, q, st, saat):
        s.t.manual_seed(saat); return s.m.generate(text=f"({q.get('stil') or st['stil']})" + (vorlauf(q, st) + " " + q["text"]).strip(), reference_wav_path=f"{V}/{st['vorlage']}.wav", cfg_value=2.0, inference_timesteps=20), s.m.tts_model.sample_rate
class Higgs:
    """Higgs TTS 2 über das Paket transformers: folgt Klang und Laune der Vorlage. 24 kHz."""
    def __init__(s):
        import torch; from transformers import AutoProcessor, HiggsAudioV2ForConditionalGeneration, logging; logging.set_verbosity_error(); torch.set_num_threads(os.cpu_count()); s.t = torch
        p = M + "/modell/processor_config.json"; j = json.load(open(p)); j["audio_tokenizer"]["audio_tokenizer_name_or_path"] = M + "/tok"; json.dump(j, open(p, "w"), indent=1)
        s.pr = AutoProcessor.from_pretrained(M + "/modell", local_files_only=True); s.m = HiggsAudioV2ForConditionalGeneration.from_pretrained(M + "/modell", dtype=torch.bfloat16, low_cpu_mem_usage=True, local_files_only=True).eval()
    def __call__(s, q, st, saat):
        T = lambda x: [{"type": "text", "text": x}]; text = (vorlauf(q, st) + " " + q["text"]).strip(); k = [{"role": "system", "content": T("Generate audio following instruction.")}, {"role": "scene", "content": T("Audio is recorded from a quiet room. " + st.get("stil", ""))},
            {"role": "user", "content": T(open(f"{V}/{st['vorlage']}.txt", encoding="utf-8").read().strip())}, {"role": "assistant", "content": [{"type": "audio", "url": os.path.abspath(f"{V}/{st['vorlage']}.wav")}]}, {"role": "user", "content": T(text)}]
        i = s.pr.apply_chat_template(k, add_generation_prompt=True, tokenize=True, return_dict=True, sampling_rate=AR, return_tensors="pt"); s.t.manual_seed(saat)
        with s.t.inference_mode(): o = s.m.generate(**i, max_new_tokens=int(60 + len(text) * 2.6), do_sample=True, temperature=q.get("temp", .7), top_p=.95, top_k=50)
        return s.pr.batch_decode(o)[0].float().numpy(), AR

def melodie(y): import parselmouth; p = parselmouth.Sound(y, AR).to_pitch_ac(time_step=.01, pitch_floor=70, pitch_ceiling=420, very_accurate=True, voicing_threshold=.35, octave_jump_cost=.6); return p.xs(), p.selected_array["frequency"]
def pegel(x): e = np.sqrt(np.convolve(x ** 2, np.ones(480) / 480, "same") + 1e-12)[::240]; return 20 * np.log10(e / e.max())      # alle 10 ms, 0 = lauteste Stelle
class Ohr:
    """Hört eine Aufnahme ab: Text (Whisper), gleiche Stimme wie die Vorlage (WavLM), Anfang/Ende, Pausen, Sprachmelodie, Stimmkraft – und schneidet Überhängendes weg."""
    def __init__(s): from faster_whisper import WhisperModel; s.w = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=os.cpu_count()); s.e = s.v = None; s.vorl = {}
    def worte(s, x): return [w for a in s.w.transcribe(rate(x, AR, 16000).astype(np.float32), language="de", word_timestamps=True, beam_size=5)[0] for w in a.words]
    def klang(s, x):
        import torch
        if s.e is None: from transformers import AutoFeatureExtractor, WavLMForXVector; s.v, s.e = AutoFeatureExtractor.from_pretrained(M + "/klang", local_files_only=True), WavLMForXVector.from_pretrained(M + "/klang", local_files_only=True).eval()
        with torch.inference_mode(): e = s.e(**s.v((x / np.abs(x).max() * .7).astype(np.float32), sampling_rate=16000, return_tensors="pt")).embeddings[0].numpy()
        return e / np.linalg.norm(e)
    def gleich(s, y, vorlage):                              # -> Klangähnlichkeit zur Vorlage (1 = gleich), Grundton der Vorlage in Hz
        da = os.path.isdir(M + "/klang")
        if vorlage not in s.vorl: x, r = lies(f"{V}/{vorlage}.wav"); f = melodie(rate(x, r, AR))[1]; s.vorl[vorlage] = (s.klang(rate(x, r, 16000)) if da else None, float(np.median(f[f > 0])))
        return float(s.klang(rate(y, AR, 16000)) @ s.vorl[vorlage][0]) if da else 1., s.vorl[vorlage][1]
    def __call__(s, roh, sr, q, st):
        from scipy.signal import butter, sosfiltfilt
        text, vor = q["text"], vorlauf(q, st); x = rate(roh, sr, AR); x = x / (np.abs(x).max() + 1e-9) * .7; wo = s.worte(x); soll, v = WORT(text), WORT(vor); ist = [w for w in wo if WORT(w.word)]; ganz = lambda l: NORM([y for w in l for y in WORT(w.word)])
        j = next((k for k in range(len(ist), -1, -1) if ganz(ist[k:]) == NORM(soll)), None); ok = j is not None and (difflib.SequenceMatcher(None, ganz(ist[:j]), NORM(v)).ratio() > .8 if v else j == 0); nv = j if ok else min(len(v), max(0, len(ist) - 1)); db = pegel(x); still = db < -38; n = len(db)
        a = ist[nv].start if len(ist) > nv else 0.; e = ist[-1].end if ist else n / 100
        if v and len(ist) > nv > 0: k = [k for k in range(max(0, int(ist[nv - 1].end * 100) - 20), min(n, int(a * 100) + 25)) if still[k]]; a = (k[-1] + 1) / 100 if k else a      # Vorlauf-Satz: in der Pause davor schneiden
        else: laut = np.flatnonzero(~still); a = laut[0] / 100 if len(laut) else 0.
        i = min(n - 1, int(e * 100) - 8)
        while i < n - 12 and not still[i:i + 12].all(): i += 1                           # erste echte Ruhe nach dem letzten Wort
        lange, pausen, l = [], [], 0; hoch = q.get("pause", .5)
        for k in range(int(a * 100), i + 1):
            if k < i and db[k] < -36: l += 1
            else: lange += [(k - l, k)] if l >= 12 and k < i else []; l = 0
        weg = [((u + v_) / 200 - (v_ - u) / 200 + hoch / 2, v_ / 100 - hoch / 2) for u, v_ in lange if (v_ - u) / 100 > hoch]; pausen = [round(min(hoch, (v_ - u) / 100), 2) for u, v_ in lange]      # zu lange Pausen in der Mitte kürzen
        def schnitt(z, r):
            g = [max(0., a - .05)] + [t for w in weg for t in w] + [min(len(z) / r, i / 100 + .10)]; c = r // 200; T = [z[int(g[j] * r):int(g[j + 1] * r)].copy() for j in range(0, len(g), 2)]
            for t in T: t[:c] *= np.linspace(0, 1, c); t[-c:] *= np.linspace(1, 0, c)
            z = np.concatenate(T); b = min(len(z) // 4, int(.09 * r)); z[-b:] *= np.cos(np.linspace(0, math.pi / 2, b)) ** 2; return z
        y = schnitt(x, AR)
        f = melodie(y)[1]; g = f[f > 0]; h = 12 * np.log2(g / np.median(g)) if len(g) > 20 else np.zeros(21); sp = float(np.percentile(h, 95) - np.percentile(h, 5)); end = float(np.median(h[-7:])); wk = float(np.mean([w.probability for w in ist[nv:]] or [0])); vorn = bool(ist) and not v and a < .02
        r = lambda lo, hi: 20 * np.log10(np.sqrt((sosfiltfilt(butter(4, (lo, hi), "bandpass", fs=AR, output="sos"), y) ** 2).mean()) + 1e-9); kraft = float(r(1000, 4500) - r(80, 1000)); gl, grund = s.gleich(y, st["vorlage"]); hz = float(np.median(g)) if len(g) else 1.; hoeher = 12 * math.log2(hz / grund); aussen = lambda x, k, d: max(0, st.get(k, d)[0] - x) + max(0, x - st.get(k, d)[1]); g0 = st.get("gleich", .95); boden = float(np.percentile(db[int(a * 100):max(int(a * 100) + 1, i)], 3))
        no = 10. * ok + 3 * wk - .3 * aussen(sp, "umfang", (7, 19)) - .5 * aussen(hoeher, "ton", (-4, 4)) - .25 * aussen(kraft, "kraft", (-99, 99)) - 25 * max(0, g0 - gl) - .35 * max(0, end + 1.5) - .8 * vorn - st.get("pausen", 2) * abs(max(pausen or [0]) - .42) * bool(re.search(r"[.!?…] ", text)) - .05 * max(0, boden + 55)
        return schnitt(roh / (np.abs(roh).max() + 1e-9) * .7, sr), y, dict(note=round(float(no), 2), text_ok=bool(ok), gleich=round(gl, 2), sicher=round(wk, 2), laenge=round(len(y) / AR, 2), pausen=pausen, umfang=round(sp, 1), ende=round(end, 1), kraft=round(kraft, 1), ton=round(hoeher, 1), hz=round(hz), passt=bool(ok and gl > g0 - .03), gehoert=" ".join(w.word.strip() for w in ist))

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
    if A[:1] == ["nimm"]: shutil.copy(f"{BS}/{A[1]}_{A[2]}.wav", f"{P}/stimme/{A[1]}.wav"); sys.exit(print("übernommen:", A[1], A[2]))
    n = int(next((a[2:] for a in A if a.startswith("n=")), 6)); wahl = [a for a in A if "=" not in a] or list(Z)
    for art in ("vox", "higgs"):                                   # erst alles sprechen (Modell braucht viel Speicher), dann abhören
        offen = [(z, k) for z in wahl for k in range(1, n + 1) if ST[Z[z]["stimme"]]["modell"] == art and not os.path.exists(f"{BS}/{z}_{k}_roh.wav")]; sp = {"vox": Vox, "higgs": Higgs}[art]() if offen else None
        for z, k in offen: t0 = time.time(); w, r = sp(Z[z], ST[Z[z]["stimme"]], k); sf.write(f"{BS}/{z}_{k}_roh.wav", w, r); print(f"{z} {k}: gesprochen in {time.time() - t0:.0f} s", flush=True)
        del sp
    ohr = Ohr()
    for z in wahl:
        aus = []
        for k in range(1, n + 1): g, y, i = ohr(*lies(f"{BS}/{z}_{k}_roh.wav"), Z[z], ST[Z[z]["stimme"]]); sf.write(f"{BS}/{z}_{k}.wav", g, sf.info(f"{BS}/{z}_{k}_roh.wav").samplerate); aus.append((f"{z}_{k}", y, i)); print("  ", k, json.dumps(i, ensure_ascii=False), flush=True)
        best = max(aus, key=lambda a: a[2]["note"]); shutil.copy(f"{BS}/{best[0]}.wav", f"{P}/stimme/{z}.wav"); bild(f"{BS}/{z}.jpg", aus); print(f"{z}: genommen {best[0]} ({best[2]['laenge']} s)", "" if best[2]["passt"] else "ACHTUNG: Text oder Stimme nicht sicher, bitte prüfen oder n= erhöhen", flush=True)
