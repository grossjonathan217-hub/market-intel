"""Sprecher von ElevenLabs, mit eingebauter Sparregel: genau eine bezahlte Aufnahme je Freigabe des Nutzers.
  python tools/sprecher_el.py zeigen    <projekt>               # kostenlos: der genaue Text, die Zeichenzahl und das freie Guthaben
  python tools/sprecher_el.py aufnehmen <projekt> go=<zeichen>  # KOSTET GUTHABEN – nur nach ausdrücklichem "Go"; <zeichen> = Zahl aus "zeigen"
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
    else: sys.exit(__doc__)
