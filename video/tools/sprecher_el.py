"""Sprecher von ElevenLabs, mit eingebauter Sparregel: genau eine bezahlte Aufnahme je Freigabe des Nutzers.
  python tools/sprecher_el.py zeigen    <projekt>               # kostenlos: der genaue Text, die Zeichenzahl und das freie Guthaben
  python tools/sprecher_el.py aufnehmen <projekt> go=<zeichen>  # KOSTET GUTHABEN – nur nach ausdrücklichem "Go"; <zeichen> = Zahl aus "zeigen"
  python tools/sprecher_el.py schneiden <projekt> [p1:2 p6:1 …] # kostenlos: aus dem Original stimme/<zeile>.wav und .json machen (Wortzeiten, Pausen; Format wie stimme.py); p1:2 = Zeile p1 aus dem 2. Durchgang, sonst gilt "fassung" aus elevenlabs.json
Text: <projekt>/stimme/zeilen.json (" | " trennt nur Stücke für den Schnitt; geplante Änderungen unter "texte" in elevenlabs.json). Stimme, Modell, Stimmung je Absatz und Aussprache: <projekt>/stimme/elevenlabs.json
  durchgaenge 2 = ganzer Text zweimal in derselben Aufnahme (beim Schnitt gewinnt je Satz die bessere Fassung); 1 = einmal, nur Zeilen mit Aussprache-Wörtern kommen in allen Schreibweisen vor
Ergebnis: <projekt>/stimme/original/<kennung>.mp3 und .json (Text, Zeiten je Zeichen, Verbrauch). Liegt zu genau diesem Text schon ein Original da, wird nichts mehr aufgenommen."""
import os, sys, json, base64, hashlib, subprocess, time
API = os.environ.get("EL_API", "https://api.elevenlabs.io/v1/")

def ruf(pfad, koerper=None, aus=None, frist=40):
    """Eine Anfrage, ohne Wiederholung. Die Antwort landet zuerst auf der Platte -> (Status, Datei)."""
    aus = aus or f"/tmp/el_{os.getpid()}_{time.time_ns()}.json"; b = ["curl", "-sS", "--max-time", str(frist), "-o", aus, "-w", "%{http_code}", API + pfad]
    if koerper is not None: b += ["-X", "POST", "-H", "Content-Type: application/json", "--data-binary", "@-"]
    r = subprocess.run(b, input=json.dumps(koerper).encode() if koerper is not None else None, capture_output=True); return (int(r.stdout or 0) if not r.returncode else 0), aus      # 0 = Verbindung abgebrochen
def lies(pfad):
    c, f = ruf(pfad); d = json.load(open(f)); os.remove(f)
    if c != 200: raise SystemExit(f"{pfad}: {c} {json.dumps(d)[:300]}")
    return d
def guthaben(): s = lies("user/subscription"); return s["character_count"], s["character_limit"]

def baue(P):
    """-> (Einstellungen, Text für das Modell, Plan [(durchgang, zeile)])"""
    o, Z = json.load(open(P + "/stimme/elevenlabs.json")), json.load(open(P + "/stimme/zeilen.json")); Z = {z: o.get("texte", {}).get(z, v["text"]) for z, v in Z.items()}; A = o.get("aussprache") or [{}]; teile, plan = [], []
    for d in range(max(o.get("durchgaenge", 1), len(A))):
        for z, v in Z.items():
            if d >= o.get("durchgaenge", 1) and not any(w in v for w in A[d]): continue
            t = v.replace(" | ", " ")
            for w, s in A[d % len(A)].items(): t = t.replace(w, s)
            teile.append(f"[{o['art'][z]}] {t}"); plan.append((d, z))
    return o, "\n\n".join(teile), plan

def stimme(o):
    """Kennung der Stimme im Konto; fehlt sie dort, wird sie aus der Bibliothek dazugelegt (kostenlos)."""
    s = o["stimme"]; da = lambda: next((v["voice_id"] for v in lies("voices")["voices"] if s["id"] in (v["voice_id"], (v.get("sharing") or {}).get("original_voice_id")) or v["name"] == s["name"]), None); k = da()
    if not k:
        c, f = ruf(f"voices/add/{s['besitzer']}/{s['id']}", dict(new_name=s["name"])); d = json.load(open(f))
        if c != 200: raise SystemExit(f"Stimme konnte nicht hinzugefügt werden ({c}): {json.dumps(d)[:300]}\nNichts verbraucht. Beim Schlüssel fehlt wohl das Recht Voices: Write.")
        k = d["voice_id"]
    return k

def schneide(P, o, orig, wahl):
    """Original -> je Zeile eine WAV (48 kHz) mit dem gewünschten Durchgang und eine JSON mit grenzen (Mitte der Stille zwischen den Stücken), beginn/ende (erster/letzter Laut) und worte."""
    import numpy as np, soundfile as sf; SR = 48000; d = json.load(open(orig + ".json")); z = d["zeiten"]; C, A, E = "".join(z["characters"]), z["character_start_times_seconds"], z["character_end_times_seconds"]; Z = {k: o.get("texte", {}).get(k, v["text"]) for k, v in json.load(open(P + "/stimme/zeilen.json")).items()}
    y = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", orig + ".mp3", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, check=True).stdout, np.float32); e = np.sqrt(np.convolve(y ** 2, np.ones(240) / 240, "same") + 1e-12)[::240]; db = 20 * np.log10(e / np.percentile(e, 99)); buch = lambda w: [i for i, c in enumerate(w) if c.isalnum() or c in "ˌˈː"]
    i, L, AU = 0, [], o.get("aussprache") or [{}]                     # alle Stücke der ganzen Aufnahme, der Reihe nach: (durchgang, zeile, nr, [[wort, von, bis] …])
    for dg, k in d["plan"]:
        i = C.index("]", i) + 1
        for n, st in enumerate(Z[k].split(" | "), 1):
            W = []
            for w in st.split():
                q = w
                for a, b in AU[dg % len(AU)].items(): q = q.replace(a, b)
                u = C.index(q, i); i = u + len(q); b = buch(q); W.append([w, A[u + b[0]], E[u + b[-1]]])
            L.append((dg, k, n, W))
    G = []                                                            # Stille vor jedem Stück: längste Ruhe zwischen letztem Wort davor und erstem Wort danach
    for (_, _, _, V), (_, _, _, W) in zip(L, L[1:]):
        a, b = int((V[-1][1] + V[-1][2]) * 100), int((W[0][1] + W[0][2]) * 100); lauf, beste = 0, None
        for q in range(a, b + 1):
            if q < b and db[q] < -44: lauf += 1
            else: beste = (lauf, q - lauf, q) if lauf and (not beste or lauf > beste[0]) else beste; lauf = 0
        m = a + int(np.argmin(db[a:b])); G.append((beste[1] / 200, beste[2] / 200) if beste else (m / 200, m / 200))
    for _, _, _, W in L:                                              # Wortanfänge einrasten: hörbare Pause davor (ab 40 ms) -> genau an den Laut, sonst 60 ms früher (so viel melden die Zeiten zu spät)
        for V, w in zip(W, W[1:]):
            a, b = int((V[1] + V[2]) * 100), int((w[1] + w[2]) * 100); lauf, beste = 0, (0, 0)
            for q in range(a, b + 1):
                if q < b and db[q] < -34: lauf += 1
                else: beste = max(beste, (lauf, q)); lauf = 0
            if beste[0] >= 8: w[1], V[2] = beste[1] / 200, (beste[1] - beste[0]) / 200
            else: w[1] = max(w[1] - .06, V[1] + .05); V[2] = min(V[2], w[1])
    laut = np.flatnonzero(db > -44) / 200; G = [(max(0, laut[0] - .2), laut[0])] + G + [(laut[-1] + .005, len(y) / SR)]; erg = {}
    for k in Z:
        dg = wahl.get(k, 1) - 1; N = [n for n, l in enumerate(L) if l[:2] == (dg, k)] or sys.exit(f"{k} gibt es im {dg + 1}. Durchgang nicht"); von, bis = max(G[N[0]][0], G[N[0]][1] - .06), min(G[N[-1] + 1][1], G[N[-1] + 1][0] + .10); x = y[round(von * SR):round(bis * SR)].copy(); c = SR // 200; x[:c] *= np.linspace(0, 1, c); m = min(len(x) // 4, int(.05 * SR)); x[-m:] *= np.cos(np.linspace(0, np.pi / 2, m)) ** 2; r = lambda t: round(float(t - von), 3)
        gr = [0.] + [r(sum(G[n]) / 2) for n in N[1:]] + [round(len(x) / SR, 3)]; be, en = [r(G[n][1]) for n in N], [r(G[n + 1][0]) for n in N]; W = [[w, max(r(a), 0.), r(b)] for n in N for w, a, b in L[n][3]]; j = 0
        for q, n in enumerate(N): l = len(L[n][3]); W[j][1] = be[q]; W[j + l - 1][2] = en[q]; j += l                                                                      # erstes und letztes Wort jedes Stücks genau am hörbaren Laut
        for a, b in zip(W, W[1:]): b[1] = max(b[1], a[1] + .03); a[2] = min(max(a[2], a[1] + .03), max(b[1], a[1] + .03))
        sf.write(f"{P}/stimme/{k}.wav", x, SR, subtype="PCM_16"); json.dump(dict(text=Z[k], grenzen=gr, beginn=be, ende=en, worte=W, stimme=f"{d['stimme']['name']}, Durchgang {dg + 1}"), open(f"{P}/stimme/{k}.json", "w"), ensure_ascii=False); erg[k] = (dg + 1, round(len(x) / SR, 2), len(W))
    return erg

if __name__ == "__main__":
    if len(sys.argv) < 3: sys.exit(__doc__)
    was, P = sys.argv[1], os.path.abspath(sys.argv[2]); o, text, plan = baue(P); n = len(text); O = P + "/stimme/original"
    k = hashlib.sha256(json.dumps([o["stimme"]["id"], o["modell"], o["einstellungen"], text], ensure_ascii=False).encode()).hexdigest()[:10]; ziel = f"{O}/{o['stimme']['name']}_{k}"
    if was == "zeigen": a, b = guthaben(); print(text, f"\n\n{n} Zeichen, {len(plan)} Absätze, Stimme {o['stimme']['name']}, {o['modell']} | Guthaben: {b - a} von {b} frei | Original dazu vorhanden: {'ja' if os.path.exists(ziel + '.mp3') else 'nein'}")
    elif was == "aufnehmen":
        if f"go={n}" not in sys.argv[3:]: sys.exit(f"Nicht freigegeben. Erst nach dem Go des Nutzers: go={n}")
        if os.path.exists(ziel + ".mp3") or os.path.exists(ziel + ".antwort"): sys.exit(f"Dazu gibt es schon ein bezahltes Original: {ziel} – nichts aufgenommen.")
        vor, grenze = guthaben(); id_ = stimme(o); os.makedirs(O, exist_ok=True)
        if grenze - vor < n: sys.exit(f"Guthaben reicht nicht: {grenze - vor} frei, {n} nötig.")
        koerper = dict(text=text, model_id=o["modell"], voice_settings=o["einstellungen"], seed=o.get("seed", 7))
        for weg in ("/with-timestamps", ""):                          # lehnt das Modell Zeitangaben ab, die gewöhnliche Aufnahme – aber nur, wenn wirklich nichts abgebucht wurde
            c, f = ruf(f"text-to-speech/{id_}{weg}?output_format=mp3_44100_128", koerper, ziel + ".antwort", 600); nach = guthaben()[0]
            if c == 200: break
            fehler = open(f, "rb").read()[:400].decode(errors="replace") if os.path.exists(f) else ""; print(f"Antwort {c}: {fehler} | abgebucht: {nach - vor}")
            if c == 0 or nach != vor: sys.exit("Abgebrochen: Verbindung oder Abbuchung unklar. Nicht wiederholen, sondern die Aufnahme im ElevenLabs-Verlauf (History) holen.")
            if os.path.exists(f): os.remove(f)
            if c in (401, 402, 403, 429): sys.exit("Nichts aufgenommen, nichts abgebucht.")
        else: sys.exit("Nichts aufgenommen, nichts abgebucht.")
        d = json.load(open(f)) if weg else {}; open(ziel + ".mp3", "wb").write(base64.b64decode(d["audio_base64"]) if weg else open(f, "rb").read())
        json.dump(dict(stimme=o["stimme"], modell=o["modell"], einstellungen=o["einstellungen"], text=text, plan=plan, zeichen=n, abgebucht=nach - vor, zeiten=d.get("alignment")), open(ziel + ".json", "w"), ensure_ascii=False); os.remove(f)
        print(f"Aufgenommen: {ziel}.mp3 | Zeichen {n}, abgebucht {nach - vor}, frei {grenze - nach}")
    elif was == "schneiden":
        if not os.path.exists(ziel + ".json"): sys.exit(f"Kein Original zu diesem Text: {ziel}.json")
        for z, (dg, l, w) in schneide(P, o, ziel, {**o.get("fassung", {}), **{a.split(":")[0]: int(a.split(":")[1]) for a in sys.argv[3:]}}).items(): print(f"{z}: Durchgang {dg}, {l} s, {w} Wörter")
    else: sys.exit(__doc__)
