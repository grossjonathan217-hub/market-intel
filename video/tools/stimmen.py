"""Stimmen von ElevenLabs finden und vorstellen – nur kostenlose Leseabfragen (GET), dieses Werkzeug erzeugt nie etwas und verbraucht kein Guthaben.
  python tools/stimmen.py guthaben                          # Tarif, verbrauchte und freie Zeichen
  python tools/stimmen.py suchen [m|w] [wort …]             # deutsche Muttersprachler ohne Aufpreis, meistgenutzte zuerst (Wörter auf Englisch: young, friendly, energetic …)
  python tools/stimmen.py vorstellen <auswahl.json> <ziel>  # fertige Hörproben laden, gleich laut machen: <ziel>/1_Name.mp3 … und <ziel>/Stimmen.mp4 (mit großer Nummer)
auswahl.json: [{"id": "KJGvwDt0zADAAvDmMQEN", "name": "Leon", "art": "jung, freundlich, erklärt locker"}, …]   Der Schlüssel wird vom Netz-Proxy eingesetzt, hier steht keiner."""
import os, sys, json, signal, subprocess, tempfile, numpy as np, cv2; from concurrent.futures import ThreadPoolExecutor
API, HIER, B, H, FPS, SR = "https://api.elevenlabs.io/v1/", os.path.dirname(os.path.abspath(__file__)), 1080, 1920, 30, 44100; VOR, NACH, ENDE, BLENDE = .5, .75, 4.5, .4; LISTE = os.path.join(HIER, "..", "build", "stimmen.json")
def lies(pfad): return json.loads(subprocess.run(["curl", "-sS", "--fail-with-body", "--max-time", "40", "--get", API + pfad], capture_output=True, check=True).stdout)

def bibliothek(seiten=10):
    """Alle Einträge der ersten Seiten (100 je Seite, meistgenutzte zuerst); wird für weitere Suchen in build/ gemerkt."""
    if os.path.exists(LISTE): return json.load(open(LISTE))
    with ThreadPoolExecutor(5) as p: S = p.map(lambda n: lies(f"shared-voices?language=de&page_size=100&page={n}&sort=usage_character_count_1y")["voices"], range(seiten))
    V = list({v["voice_id"]: v for s in S for v in s}.values()); os.makedirs(os.path.dirname(LISTE), exist_ok=True); json.dump(V, open(LISTE, "w")); return V

def passt(v, art, worte):
    text = (v["name"] + " " + (v.get("description") or "") + " " + str(v.get("descriptive")) + " " + str(v.get("use_case")) + " " + str(v.get("age"))).lower()
    return v.get("language") == "de" and (v.get("locale") or "de-DE") == "de-DE" and (v.get("accent") or "standard") in ("standard", "de-standard") and float(v.get("rate") or 1) == 1 and not v.get("fiat_rate") and not v.get("add_blocked_reason") \
        and v.get("age") != "old" and (v.get("notice_period") or 0) >= 365 and (not art or v["gender"] == {"m": "male", "w": "female"}[art]) and all(w.lower() in text for w in worte)

def karten(L, ordner):
    """Je Stimme ein Standbild (Chromium), zum Schluss die Übersicht."""
    kopf = """<style>*{margin:0;box-sizing:border-box}body{width:1080px;height:1920px;overflow:hidden;position:relative;font-family:'Inter Display','Inter',system-ui,sans-serif;color:#fff;text-align:center;background:linear-gradient(168deg,#5a74bd,#3a5196 46%,#263a73)}
    .bogen{position:absolute;left:150px;top:190px;width:780px;height:1900px;border-radius:390px 390px 0 0;background:linear-gradient(#31478a,#2b407f);box-shadow:inset 26px 30px 70px #1b2b5c99,0 0 2px #7f97d8}.licht{position:absolute;left:-300px;top:-200px;width:1900px;height:2300px;filter:blur(46px);opacity:.5;background:repeating-linear-gradient(118deg,transparent 0 420px,#e9a98a44 520px 640px,transparent 740px 900px)}
    p{position:absolute;left:0;width:1080px}.k{top:296px;font:600 44px/1 inherit;font-size:44px;font-weight:600;color:#c9d6ff}.n{top:400px;font-size:470px;line-height:1;font-weight:700;letter-spacing:-.04em;text-shadow:0 18px 60px #0d1a4488}.name{top:902px;font-size:132px;line-height:1;font-weight:700;letter-spacing:-.025em}.a{top:1066px;left:170px;width:740px;font-size:50px;line-height:1.3;color:#dfe7ff;font-weight:500}
    .f{top:1742px;font-size:34px;color:#b9c8f7;font-weight:500}.z{position:absolute;left:128px;width:824px;height:148px;display:flex;align-items:center;gap:34px;text-align:left;background:#ffffff14;border:2px solid #ffffff26;border-radius:44px;padding:0 34px}.z b{font-size:76px;width:64px;text-align:center}.z i{font-style:normal;font-size:50px;font-weight:650;display:block;line-height:1.15}.z s{text-decoration:none;font-size:33px;color:#cdd9ff}</style><div class=bogen></div><div class=licht></div>"""
    S = [kopf + f"<p class=k>Stimme {n} von {len(L)}</p><p class=n>{n}</p><p class=name>{v['name']}</p><p class=a>{v['art']}</p><p class=f>Kostenlose Hörprobe – noch nicht dein Werbetext</p>" for n, v in enumerate(L, 1)]
    S.append(kopf + "<p class=k style='top:120px;font-size:66px;color:#fff;font-weight:700'>Welche Nummer gefällt dir?</p>" + "".join(f"<div class=z style='top:{250 + (n - 1) * 1480 / len(L):.0f}px'><b>{n}</b><span><i>{v['name']}</i><s>{v['art']}</s></span></div>" for n, v in enumerate(L, 1))); S.append(kopf)      # letztes Bild: nur der Hintergrund, durch ihn wird überblendet
    json.dump(S, open(ordner + "/seiten.json", "w")); subprocess.run(["node", "-e", f"const {{chromium}}=require('playwright');(async()=>{{const s=JSON.parse(require('fs').readFileSync(process.argv[1]));const b=await chromium.launch();const p=await b.newPage({{viewport:{{width:{B},height:{H}}}}});for(let i=0;i<s.length;i++){{await p.setContent(s[i]);await p.evaluate(()=>document.fonts.ready);await p.screenshot({{path:process.argv[2]+'/karte'+i+'.png'}})}}await b.close()}})()", ordner + "/seiten.json", ordner], check=True)
    return [cv2.imread(f"{ordner}/karte{i}.png") for i in range(len(S))]

def balken(y, n, anz=36):
    """Höhe jedes Balkens je Bild aus der Stimme (0…1), weich nachlaufend, in der Mitte am höchsten."""
    w = np.hanning(2048); F = np.array([np.abs(np.fft.rfft(w * np.pad(y[max(0, int(i * SR / FPS) - 1024):int(i * SR / FPS) + 1024], (0, 2048))[:2048])) for i in range(n)]); g = np.geomspace(5, 230, anz // 2 + 1).astype(int); E = np.array([F[:, a:max(b, a + 1)].mean(1) for a, b in zip(g, g[1:])]).T; E = E / (np.percentile(E, 97, axis=0) + 1e-6)
    E = np.clip(E, 0, 1.15) ** .6 * np.linspace(1, .45, anz // 2); 
    for i in range(1, n): E[i] = np.maximum(E[i], E[i - 1] * .8)
    return np.hstack([E[:, ::-1], E])

def film(L, Y, K, aus, ordner):
    def teil(i):
        n = round((VOR + len(Y[i]) / SR + NACH) * FPS) if i < len(L) else round(ENDE * FPS); z = f"{ordner}/t{i}.mp4"; p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{B}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-threads", "2", "-pix_fmt", "yuv420p", z], stdin=subprocess.PIPE)
        E = balken(np.concatenate([np.zeros(int(VOR * SR), np.float32), Y[i], np.zeros(SR, np.float32)]), n) if i < len(L) else None
        for j in range(n):
            f = K[i].copy()
            if E is not None:
                for q, h in enumerate(E[j]): x = B / 2 + (q - 17.5) * 20; hh = 5 + 118 * h; cv2.line(f, (round(x * 16), round((1420 - hh) * 16)), (round(x * 16), round((1420 + hh) * 16)), (255, 240, 226), 10, cv2.LINE_AA, 4)
            a = min(1., (j + 1) / (BLENDE * FPS), (n - j) / (BLENDE * FPS) if i < len(L) else 1.); a = a * a * (3 - 2 * a); p.stdin.write((f if a == 1 else cv2.addWeighted(f, a, K[-1], 1 - a, 0)).tobytes())
        p.stdin.close(); assert p.wait() == 0; return z, n
    with ThreadPoolExecutor(3) as q: T = list(q.map(teil, range(len(L) + 1)))
    ton = np.zeros(round(sum(n for _, n in T) * SR / FPS), np.float32); s = 0
    for (z, n), y in zip(T, Y): a = round((s / FPS + VOR) * SR); ton[a:a + len(y)] = y; s += n
    open(ordner + "/liste.txt", "w").write("".join(f"file '{z}'\n" for z, _ in T)); subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", ordner + "/liste.txt", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", aus], input=ton.tobytes(), check=True)

if __name__ == "__main__":
    was = sys.argv[1] if len(sys.argv) > 1 else ""
    if was == "guthaben": s = lies("user/subscription"); print(f"Tarif {s['tier']}: {s['character_count']} von {s['character_limit']} Zeichen verbraucht, {s['character_limit'] - s['character_count']} frei")
    elif was == "suchen":
        signal.signal(signal.SIGPIPE, signal.SIG_DFL); w = sys.argv[2:]; art = w.pop(0) if w and w[0] in ("m", "w") else ""; T = [v for v in bibliothek() if passt(v, art, w)]; print(len(T), "Stimmen")
        for v in T[:60]: print(v["voice_id"], v["gender"][0], v["age"][:5], "echte Aufnahme" if v["category"] == "professional" else "              ", f"{(v.get('usage_character_count_1y') or 0) / 1e6:6.0f} Mio.", v["name"][:44], "|", (v.get("description") or "").replace("\n", " ")[:110])
    elif was == "vorstellen":
        L, ziel = json.load(open(sys.argv[2])), os.path.abspath(sys.argv[3]); os.makedirs(ziel, exist_ok=True); V = {v["voice_id"]: v for v in bibliothek()}; Y = []
        with tempfile.TemporaryDirectory() as T:
            for n, l in enumerate(L, 1):
                u = l.get("probe") or V[l["id"]]["preview_url"]; assert u.startswith("https://storage.googleapis.com/"), f"{l['name']}: keine fertige Datei, wird übersprungen, damit nichts verbraucht wird"; subprocess.run(["curl", "-sS", "--fail", "--max-time", "40", "-o", f"{T}/{n}.mp3", u], check=True)
                i = float([z for z in subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", f"{T}/{n}.mp3", "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr.splitlines() if " I: " in z][-1].split()[-2])
                y = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", f"{T}/{n}.mp3", "-af", f"highpass=f=60,volume={-17.5 - i}dB,alimiter=limit=0.84:level=false:attack=2:release=60,aresample={SR}", "-ac", "1", "-f", "f32le", "-"], capture_output=True, check=True).stdout, np.float32); Y.append(y)
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-b:a", "192k", "-metadata", f"title={n} {l['name']}", f"{ziel}/{n}_{l['name']}.mp3"], input=y.tobytes(), check=True)
            film(L, Y, karten(L, T), ziel + "/Stimmen.mp4", T)
        print(ziel, *sorted(os.listdir(ziel)))
    else: sys.exit(__doc__)
