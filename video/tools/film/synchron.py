"""Hört die fertige Sprecherspur (oder das fertige Video) ab: Ist jedes Wort da, verständlich und genau dann zu hören, wann regie.py es erwartet?
  python synchron.py <projekt> [datei]      datei: Standard build/film/ton/stimme.wav, auch das MP4      (braucht faster-whisper; Modell $STIMMMODELL/hoer oder „small“)"""
import os, re, sys, subprocess, tempfile, difflib, numpy as np, importlib.util
P = os.path.abspath(sys.argv[1]); D = sys.argv[2] if len(sys.argv) > 2 else P + "/build/film/ton/stimme.wav"; sp = importlib.util.spec_from_file_location("regie", P + "/regie.py"); G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G)
from faster_whisper import WhisperModel; M = os.environ.get("STIMMMODELL", os.path.expanduser("~/ypa-film/stimmmodell")) + "/hoer"; norm = lambda s: re.sub(r"[^a-zäöüß0-9]", "", s.lower().replace("100", "hundert"))
t = tempfile.mktemp(".wav"); subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", D, "-ac", "1", "-ar", "16000", t], check=True); ist = [w for a in WhisperModel(M if os.path.isdir(M) else "small", device="cpu", compute_type="int8", cpu_threads=os.cpu_count()).transcribe(t, language="de", word_timestamps=True, beam_size=5, condition_on_previous_text=False)[0] for w in a.words]; os.remove(t)
W = G.W; soll = []
for z in dict.fromkeys(z for z, *_ in W.plan):
    j = W.j[z]; zahl = {}
    for w, a, e in j["worte"]:
        m = (a + e) / 2; k = next(i for i in range(len(j["beginn"])) if m < j["grenzen"][i + 1] or i == len(j["beginn"]) - 1); soll.append((w, W.ort[(z, k + 1)] + a - j["beginn"][k], W.ort[(z, k + 1)] + e - j["beginn"][k]))
A = "".join(norm(w) for w, *_ in soll); ia = [i for i, (w, *_) in enumerate(soll) for _ in norm(w)]; B = "".join(norm(w.word) for w in ist); ib = [i for i, w in enumerate(ist) for _ in norm(w.word)]; paar = {}
for b in difflib.SequenceMatcher(None, A, B, autojunk=False).get_matching_blocks():
    for k in range(b.size): paar.setdefault(ia[b.a + k], ib[b.b + k])
d = {i: min(ist[j].start - soll[i][1], ist[j].end - soll[i][2], key=abs) for i, j in paar.items()}      # Whisper zieht Wortanfänge nach einer Pause vor, dort zählt das Wortende
weg = [soll[i][0] for i in range(len(soll)) if i not in paar and norm(soll[i][0])]; schief = [(soll[i][0], round(soll[i][1], 2), round(float(x), 2)) for i, x in d.items() if abs(x) > .3]
print("gehört:", "".join(w.word for w in ist).strip()); print(f"{len(paar)} von {len(soll)} Wörtern gefunden, mittlere Abweichung {np.median(np.abs(list(d.values()))) * 1000:.0f} ms, Text gleich {difflib.SequenceMatcher(None, A, B, autojunk=False).ratio() * 100:.1f} %")
print("fehlt:", weg or "nichts", "| mehr als 0,3 s daneben:", schief or "nichts", "| unsicher:", [(w.word.strip(), round(w.probability, 2)) for w in ist if w.probability < .5] or "nichts")
