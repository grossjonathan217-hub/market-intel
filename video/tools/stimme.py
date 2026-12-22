"""Sprecher für die Videos: spricht jede Zeile mehrfach ein, hört sie selbst ab, schneidet sauber und behält die natürlichste Aufnahme. Lokal und kostenlos.
  python stimme.py <projekt> [zeile …] [n=6]        <projekt>/stimme/zeilen.json -> <projekt>/stimme/<zeile>.wav; alle Versuche + Übersicht (Spektrum, Sprachmelodie) in build/stimme/
  python stimme.py <projekt> nimm <zeile> <nr>      einen anderen Versuch übernehmen
zeilen.json: {"ende": {"text": "Dein Assistent. Jetzt im App Store.", "stimme": "lebhaft"}}    wahlweise "vor": Satz davor (macht die Betonung natürlicher, wird weggeschnitten), "temp"
Stimmen: ../stimme/stimmen.json. Modell-Ordner (einrichten.sh … stimme): $STIMMMODELL, sonst ~/ypa-film/higgs"""
import os, re, sys, json, time, shutil, math, numpy as np, soundfile as sf
P = os.path.abspath(sys.argv[1]); V = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "stimme"); BS = os.path.join(P, "build", "stimme"); M = os.environ.get("STIMMMODELL", os.path.expanduser("~/ypa-film/higgs"))
SR = 24000; WORT = lambda s: re.sub(r"[^a-zäöüß0-9 ]", "", s.lower().replace("-", " ")).split(); NORM = lambda ws: "".join(w[:-1] if len(w) > 3 and w[-1] == "e" else w for w in ws)      # „schreib“ = „schreibe“, „App Store“ = „Appstore“

class Sprecher:
    """Higgs TTS 2 über das Paket transformers (kein Fremdcode aus dem Netz)."""
    def __init__(s):
        import torch; from transformers import AutoProcessor, HiggsAudioV2ForConditionalGeneration, logging; logging.set_verbosity_error(); torch.set_num_threads(os.cpu_count()); s.t = torch
        p = M + "/modell/processor_config.json"; j = json.load(open(p)); j["audio_tokenizer"]["audio_tokenizer_name_or_path"] = M + "/tok"; json.dump(j, open(p, "w"), indent=1)
        s.pr = AutoProcessor.from_pretrained(M + "/modell", local_files_only=True); s.m = HiggsAudioV2ForConditionalGeneration.from_pretrained(M + "/modell", dtype=torch.bfloat16, low_cpu_mem_usage=True, local_files_only=True).eval()
    def __call__(s, text, st, saat, temp=.7):
        T = lambda x: [{"type": "text", "text": x}]; k = [{"role": "system", "content": T("Generate audio following instruction.")}, {"role": "scene", "content": T("Audio is recorded from a quiet room. " + st.get("art", ""))}]
        if st.get("vorlage"): k += [{"role": "user", "content": T(open(f"{V}/{st['vorlage']}.txt", encoding="utf-8").read().strip())}, {"role": "assistant", "content": [{"type": "audio", "url": os.path.abspath(f"{V}/{st['vorlage']}.wav")}]}]
        i = s.pr.apply_chat_template(k + [{"role": "user", "content": T(text)}], add_generation_prompt=True, tokenize=True, return_dict=True, sampling_rate=SR, return_tensors="pt"); s.t.manual_seed(saat)
        with s.t.inference_mode(): o = s.m.generate(**i, max_new_tokens=int(60 + len(text) * 2.6), do_sample=True, temperature=temp, top_p=.95, top_k=50)
        return s.pr.batch_decode(o)[0].float().numpy()

class Ohr:
    """Hört eine Aufnahme ab: Text (Whisper), Anfang/Ende, Pausen, Sprachmelodie, Ruhe – und schneidet Überhängendes weg."""
    def __init__(s): from faster_whisper import WhisperModel; s.w = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=os.cpu_count())
    def worte(s, x):
        from scipy.signal import resample_poly
        return [w for a in s.w.transcribe(resample_poly(x, 2, 3).astype(np.float32), language="de", word_timestamps=True, beam_size=5)[0] for w in a.words]
    @staticmethod
    def pegel(x): e = np.sqrt(np.convolve(x ** 2, np.ones(480) / 480, "same") + 1e-12)[::240]; return 20 * np.log10(e / e.max())      # alle 10 ms, 0 = lauteste Stelle
    def __call__(s, x, text, vor=""):
        x = x / (np.abs(x).max() + 1e-9) * .7; wo = s.worte(x); soll, v = WORT(text), WORT(vor); ist = [w for w in wo if WORT(w.word)]
        ok = NORM([y for w in ist for y in WORT(w.word)]) == NORM(v + soll); db = s.pegel(x); still = db < -38; n = len(db)
        a = ist[len(v)].start if len(ist) > len(v) else 0.; e = ist[min(len(ist), len(v) + len(soll)) - 1].end if ist else n / 100
        if v and len(ist) > len(v):                                                    # Vorlauf-Satz: in der Pause davor schneiden
            q = [k for k in range(max(0, int(ist[len(v) - 1].end * 100) - 20), min(n, int(a * 100) + 25)) if still[k]]; a = (q[-1] + 1) / 100 if q else a
        else: laut = np.flatnonzero(~still); a = laut[0] / 100 if len(laut) else 0.
        i = min(n - 1, int(e * 100) - 8); 
        while i < n - 12 and not still[i:i + 12].all(): i += 1                           # erste echte Ruhe nach dem letzten Wort
        i0, i1 = max(0, int((a - .05) * SR)), min(len(x), int((i / 100 + .10) * SR)); y = x[i0:i1].copy(); b = min(len(y) // 4, int(.09 * SR)); y[-b:] *= np.cos(np.linspace(0, math.pi / 2, b)) ** 2; y[:120] *= np.linspace(0, 1, 120)
        d2 = db[int(a * 100):i]; pausen, l = [], 0
        for q in d2 < -36: 
            if q: l += 1
            else: pausen += [l / 100] if l >= 12 else []; l = 0
        import parselmouth; f = parselmouth.Sound(y, SR).to_pitch_ac(time_step=.01, pitch_floor=70, pitch_ceiling=420, very_accurate=True, voicing_threshold=.35, octave_jump_cost=.6).selected_array["frequency"]; g = f[f > 0]
        h = 12 * np.log2(g / np.median(g)) if len(g) > 20 else np.zeros(21); sp = float(np.percentile(h, 95) - np.percentile(h, 5)); end = float(np.median(h[-7:])); wk = float(np.mean([w.probability for w in ist[len(v):len(v) + len(soll)]] or [0])); vorn = ist and not v and a < .02
        no = 10. * ok + 3 * wk + min(0, (sp - 7) * .4) - max(0, sp - 19) * .15 - max(0, end + 1.5) * .35 - .8 * bool(vorn) - 2 * abs(max(pausen or [0]) - .42) * bool(re.search(r"[.!?…] ", text)) - max(0, np.percentile(db[int(a * 100):max(int(a * 100) + 1, i)], 3) + 55) * .05
        return y, dict(note=round(float(no), 2), text_ok=bool(ok), sicher=round(wk, 2), laenge=round(len(y) / SR, 2), pausen=pausen, spanne=round(sp, 1), ende=round(end, 1), hz=round(float(np.median(g))) if len(g) else 0, gehoert=" ".join(w.word.strip() for w in ist))

def bild(ziel, liste):
    """Übersicht aller Versuche: Spektrum, darunter Sprachmelodie (grün) und Pegel (rot)."""
    import cv2, parselmouth; Z = []
    for name, y, i in liste:
        n = np.lib.stride_tricks.sliding_window_view(np.pad(y, 512), 1024)[::120] * np.hanning(1024); s = 20 * np.log10(np.abs(np.fft.rfft(n))[:, :440].T + 1e-4); s = np.clip((s - s.max() + 74) / 74 * 255, 0, 255).astype(np.uint8)[::-1]; W = int(len(y) / SR * 330); s = cv2.applyColorMap(cv2.resize(s, (W, 170), interpolation=cv2.INTER_AREA), cv2.COLORMAP_INFERNO); u = np.full((80, W, 3), 22, np.uint8)
        p = parselmouth.Sound(y, SR).to_pitch_ac(time_step=.01, pitch_floor=70, pitch_ceiling=420, very_accurate=True, voicing_threshold=.35, octave_jump_cost=.6); f = p.selected_array["frequency"]
        for t, h in zip(p.xs(), f):
            if h > 0: cv2.circle(u, (int(t * 330), int(np.clip(36 - 12 * math.log2(h / i["hz"]) * 2.8, 2, 77))), 2, (120, 240, 160), -1)
        d = Ohr.pegel(y); [cv2.line(u, (int(k * 3.3), 78 - int(max(0, d[k] + 48) * .5)), (int(k * 3.3 + 3.3), 78 - int(max(0, d[k + 1] + 48) * .5)), (90, 90, 210), 1) for k in range(len(d) - 1)]
        z = np.vstack([s, u]); z = np.hstack([z, np.zeros((250, max(0, 1500 - W), 3), np.uint8)])[:, :1500]; cv2.putText(z, f"{name}  Note {i['note']}", (1500 - 330, 24), 0, .6, (255, 255, 255), 1, cv2.LINE_AA); Z.append(z)
    cv2.imwrite(ziel, np.vstack(Z), [cv2.IMWRITE_JPEG_QUALITY, 88])

if __name__ == "__main__":
    os.makedirs(BS, exist_ok=True); Z = json.load(open(P + "/stimme/zeilen.json", encoding="utf-8")); ST = json.load(open(V + "/stimmen.json", encoding="utf-8")); A = sys.argv[2:]
    if A[:1] == ["nimm"]: shutil.copy(f"{BS}/{A[1]}_{A[2]}.wav", f"{P}/stimme/{A[1]}.wav"); sys.exit(print("übernommen:", A[1], A[2]))
    n = int(next((a[2:] for a in A if a.startswith("n=")), 6)); wahl = [a for a in A if "=" not in a] or list(Z); sp = None; ohr = Ohr()
    for z in wahl:
        q = Z[z]; aus = []
        for k in range(1, n + 1):
            r = f"{BS}/{z}_{k}_roh.wav"
            if not os.path.exists(r):
                sp = sp or Sprecher(); t0 = time.time(); sf.write(r, sp((q.get("vor", "") + " " + q["text"]).strip(), ST[q["stimme"]], k, q.get("temp", .7)), SR); print(f"{z} {k}: gesprochen in {time.time() - t0:.0f} s", flush=True)
            y, i = ohr(sf.read(r)[0], q["text"], q.get("vor", "")); sf.write(f"{BS}/{z}_{k}.wav", y, SR); aus.append((f"{z}_{k}", y, i)); print("  ", k, json.dumps(i, ensure_ascii=False), flush=True)
        best = max(aus, key=lambda a: a[2]["note"]); shutil.copy(f"{BS}/{best[0]}.wav", f"{P}/stimme/{z}.wav"); bild(f"{BS}/{z}.jpg", aus); print(f"{z}: genommen {best[0]} ({best[2]['laenge']} s)", "" if best[2]["text_ok"] else "ACHTUNG: Text nicht sicher erkannt, bitte prüfen oder n= erhöhen", flush=True)
