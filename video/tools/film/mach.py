"""Endfertigung eines Film-Projekts.
  python mach.py <projekt> bilder [von_s bis_s] [prozesse]   Einzelbilder rechnen (setzt fort, überspringt Vorhandenes)  -> build/film/bilder/0000.png
  python mach.py <projekt> neu <von_s> <bis_s>               Bilder in diesem Zeitraum verwerfen (z. B. nach einer Änderung)
  python mach.py <projekt> schnitt [ohne | text]             Ton erzeugen und fertiges Video schreiben -> ausgabe/<name>.mp4 + Tonspuren einzeln; "ohne": ohne die Schrift aus SCHRIFT -> <name>_ohne_schrift.mp4;
                                                             "text": mit mitlaufendem Sprechertext (siehe untertitel.py) -> <name>_mit_text.mp4
  python mach.py <projekt> ton [LISTE]                       nur Stimme/Geräusche neu: ersetzt den Ton in den fertigen Videos in Sekunden, das Bild bleibt; mit LISTE eine zweite Fassung mit anderem Sprecher,
                                                             z. B. "ton SCHLUSS" = SCHLUSS statt STIMME aus regie.py -> <name>_schluss.mp4; "ton OHNE_STIMME" = nur Geräusche -> <name>_ohne_stimme.mp4
                                                             (beides auch für <name>_mit_text.mp4, wenn es da ist)
  python mach.py <projekt> pruefen                           fehlende/schwarze/doppelte Bilder, Blitzer, Länge, Lautheit
  python mach.py <projekt> folge                             schreibt auf, welche bewegten Platten der Film wirklich zeigt (folge/nur.json); platten.py rechnet dann nur diese, bei neuen Zeiten nur die fehlenden
  python mach.py <projekt> ansicht                           12 Bilder aus dem fertigen Video (mit Text, wenn vorhanden) auf einem Blatt -> <projekt>/ansicht.jpg: das ganze Video auf einen Blick
  python mach.py <projekt> sichern [set] | holen             Set-Bilder, Kurzvideos und App-Aufnahmen klein nach <projekt>/vorrat packen (kommt ins Git) bzw. von dort nach build/ zurück; "set": nur die Set-Bilder (die teuerste Rechnung), z. B. solange die Stimme noch fehlt
  python mach.py <projekt> zurueck [bis_s]                   Einzelbilder aus dem fertigen ausgabe/<name>.mp4 zurückholen (bis zur Schrift am Ende): danach nur geänderte Sekunden mit "neu" verwerfen und "bilder" rechnen"""
import os, sys, json, math, subprocess, importlib.util, glob, shutil
T = os.path.dirname(os.path.abspath(__file__)); P = os.path.abspath(sys.argv[1]); m = sys.argv[2]; Z = os.path.join(P, "build", "film", "bilder"); os.makedirs(Z, exist_ok=True); NAME = os.path.basename(P); A = os.path.abspath(os.path.join(T, "..", "..", "ausgabe")); os.makedirs(A, exist_ok=True)
sp = importlib.util.spec_from_file_location("regie", os.path.join(P, "regie.py")); RG = importlib.util.module_from_spec(sp); sp.loader.exec_module(RG); FPS, N = RG.FPS, round(RG.DAUER * RG.FPS)
V, U = os.path.join(P, "vorrat"), os.path.join(P, "build"); G = os.path.join(P, RG.VORRAT_VON, "vorrat") if hasattr(RG, "VORRAT_VON") else V      # VORRAT_VON = "../test5" in regie.py: Set-Bilder und Kurzvideos von dort benutzen, nicht doppelt speichern
def ff(*a): subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *map(str, a)], check=True)
def platten_klein(q, z):                                            # Licht-Ebenen mit DWAB (Abweichung im Mittel 0,002, ein Drittel der Größe); Ort (P…) und schon Gepacktes unverändert
    import OpenEXR; dwa = (OpenEXR.DWAA_COMPRESSION, OpenEXR.DWAB_COMPRESSION)
    for d, _, fs in os.walk(q):
        if d.endswith("/folge") and len(fs) > 90: print(f"nicht gesichert: {len(fs)} bewegte Platten (zu groß fürs Git); bei Bedarf neu rechnen: platten.py <projekt> 16 810 folge"); continue
        o = os.path.normpath(os.path.join(z, os.path.relpath(d, q))); os.makedirs(o, exist_ok=True)
        for f in fs:
            e = OpenEXR.File(f"{d}/{f}") if f.endswith(".exr") and f[0] != "P" else None
            if e is None or e.header().get("compression") in dwa: shutil.copy(f"{d}/{f}", o); continue
            OpenEXR.File({"compression": OpenEXR.DWAB_COMPRESSION, "dwaCompressionLevel": 25., "type": OpenEXR.scanlineimage}, {"RGB": next(iter(e.channels().values())).pixels[..., :3].copy()}).write(f"{o}/{f}")
if m == "sichern" and sys.argv[3:] == ["set"]:
    shutil.rmtree(V + "/platten", ignore_errors=True); platten_klein(U + "/film/platten", V + "/platten"); print("gesichert:", round(sum(os.path.getsize(os.path.join(a, f)) for a, _, fs in os.walk(V) for f in fs) / 1e6, 1), "MB"); sys.exit()
if m == "sichern":                                                # Bildfolgen als fast verlustfreies Video (4:4:4), alles andere als Kopie
    shutil.rmtree(V, ignore_errors=True); os.makedirs(V + "/clips"); os.makedirs(V + "/app"); G != V or platten_klein(U + "/film/platten", V + "/platten"); folge = lambda q, z, crf: ff("-framerate", FPS, "-start_number", min(int(f[:4]) for f in os.listdir(os.path.dirname(q)) if f[:4].isdigit()), "-i", q, "-c:v", "libx264", "-preset", "slow", "-crf", crf, "-pix_fmt", "yuv444p", "-vf", "scale=out_color_matrix=bt709:out_range=pc", "-color_range", "pc", "-colorspace", "bt709", z)
    for d in {c.get("ordner") or (n + "_foto" if os.path.isdir(f"{U}/clips/{n}_foto") else n) for n, c in RG.CLIPS.items()}: glob.glob(f"{G}/clips/{d}.*.mkv") or folge(f"{U}/clips/{d}/%04d.png", f"{V}/clips/{d}.{min(int(f[:4]) for f in os.listdir(f'{U}/clips/{d}') if f[:4].isdigit())}.mkv", 10)
    for d in sorted(os.listdir(U + "/app")):
        q = f"{U}/app/{d}"
        if os.path.isfile(q): shutil.copy(q, V + "/app/") if d.startswith("status_") or d[3:-4] in RG.HEBEN and d[3:-4] not in getattr(RG, "LEBENDIG", ()) else None; continue
        if not os.path.exists(q + "/meta.json"): continue
        os.makedirs(f"{V}/app/{d}"); shutil.copy(q + "/meta.json", f"{V}/app/{d}/")
        if os.path.exists(q + "/0000.png"): [shutil.copy(x, f"{V}/app/{d}/") for x in glob.glob(q + "/*.png")]
        else: folge(q + "/%04d.jpg", f"{V}/app/{d}/bild.mkv", 9)
    print("gesichert:", round(sum(os.path.getsize(os.path.join(a, f)) for a, _, fs in os.walk(V) for f in fs) / 1e6, 1), "MB")
if m == "holen" or m == "bilder" and os.path.isdir(V) and not os.path.isdir(U + "/film/platten"):
    if not os.path.isdir(U + "/film/platten"): shutil.copytree(G + "/platten", U + "/film/platten")
    for z in {*glob.glob(V + "/clips/*.mkv"), *glob.glob(G + "/clips/*.mkv")}:
        d, a0, _ = os.path.basename(z).rsplit(".", 2)
        if not os.path.isdir(f"{U}/clips/{d}"): os.makedirs(f"{U}/clips/{d}"); ff("-i", z, "-start_number", a0, f"{U}/clips/{d}/%04d.png")
    for q in glob.glob(V + "/app/*"):
        z = f"{U}/app/{os.path.basename(q)}"
        if os.path.exists(z): continue
        os.makedirs(U + "/app", exist_ok=True); shutil.copytree(q, z, ignore=shutil.ignore_patterns("*.mkv")) if os.path.isdir(q) else shutil.copy(q, z)
        if os.path.exists(q + "/bild.mkv"): ff("-i", q + "/bild.mkv", "-start_number", 0, "-q:v", 1, "-qmin", 1, z + "/%04d.jpg")
    print("Vorrat ausgepackt")
if m == "bilder":
    a, b = (round(float(sys.argv[3]) * FPS), round(float(sys.argv[4]) * FPS)) if len(sys.argv) > 4 else (0, N); n = int(sys.argv[5]) if len(sys.argv) > 5 else 2; offen = [i for i in range(a, min(b, N)) if not os.path.exists(f"{Z}/{i:04d}.png")]; print(len(offen), "Bilder offen", flush=True)
    # zusammenhängende Stücke (Zwischenspeicher für Clips/Texturen bleiben warm), n gleichzeitig; Abbruch beendet auch die Rechenprozesse
    from concurrent.futures import ThreadPoolExecutor; import signal
    st = [offen[k:k + 45] for k in range(0, len(offen), 45)]; laufend = set(); um = {**os.environ, "FAEDEN": str(max(1, (os.cpu_count() or 4) // n + (1 if n > 1 else 0)))}
    def halt(*_): [p.kill() for p in list(laufend)]; os._exit(1)
    signal.signal(signal.SIGTERM, halt); signal.signal(signal.SIGINT, halt)
    def rechne(s): p = subprocess.Popen([sys.executable, T + "/komp.py", P, "liste", Z, ",".join(map(str, s))], env=um); laufend.add(p); r = p.wait(); laufend.discard(p); return r
    with ThreadPoolExecutor(n) as ex: r = list(ex.map(rechne, st))
    print("fertig" if not any(r) else "FEHLER %s" % r, len(glob.glob(Z + "/*.png")), "von", N); sys.exit(1 if any(r) else 0)
if m == "zurueck":                                               # neue Sitzung, kleine Änderung: nicht alles neu rechnen
    bis = N; glob.glob(Z + "/*.png") and sys.exit("Es sind schon Bilder in " + Z + " – die sind besser als die aus dem Video.")
    if getattr(RG, "SCHRIFT", None): sys.path.insert(0, T); from schrift import Schrift; bis = min(N, int(Schrift(RG.SCHRIFT, os.path.join(P, "build", "film", "schrift")).ab * FPS))
    if len(sys.argv) > 3: bis = min(bis, round(float(sys.argv[3]) * FPS))
    ff("-i", f"{A}/{NAME}.mp4", "-vf", "scale=in_color_matrix=bt709:in_range=tv,format=rgb24", "-frames:v", bis, "-start_number", 0, "-compression_level", 1, Z + "/%04d.png"); print(len(glob.glob(Z + "/*.png")), "von", N, "Bildern da; der Rest entsteht mit: bilder")
if m == "folge":
    d = P + "/build/film/platten/folge/"; nr = json.load(open(d + "folge.json")); L = nr["nr"]; N_ = {nr["indirekt"]} if "indirekt" in nr else set()
    for i in range(round(RG.DAUER * RG.FPS) + 1):
        n = RG.folge(i / RG.FPS); n, w = n if isinstance(n, tuple) else (n, 0 if n is None else 1)
        if w > .001: N_.add(L[min(len(L) - 1, max(0, int(round(n))))])
    json.dump(sorted(N_), open(d + "nur.json", "w")); print("gebraucht:", len(N_), "von", len(set(L)), "| fehlen noch:", len([n for n in N_ if not all(os.path.exists(f"{d}{k}{n:04d}.exr") for k in "ADP")]))
if m == "ansicht":
    q = next(f for f in (f"{A}/{NAME}_mit_text.mp4", f"{A}/{NAME}.mp4") if os.path.exists(f)); ff("-i", q, "-vf", f"fps=12/{RG.DAUER - .1:.3f}:round=near,scale=300:-2:flags=area,tile=6x2:padding=6:color=white", "-frames:v", 1, "-q:v", 4, P + "/ansicht.jpg"); print(P + "/ansicht.jpg")
if m == "neu":
    for i in range(round(float(sys.argv[3]) * FPS), min(N, round(float(sys.argv[4]) * FPS))):
        if os.path.exists(f"{Z}/{i:04d}.png"): os.remove(f"{Z}/{i:04d}.png")
def spuren(ton): d = f"{A}/{NAME}_spuren"; os.makedirs(d, exist_ok=True); [ff("-i", f"{ton}/{x}.wav", f"{d}/{x}.flac") for x in ("effekte", "ambiente") + (("stimme",) if getattr(RG, "STIMME", None) else ())]
if m == "schnitt":
    fehlt = [i for i in range(N) if not os.path.exists(f"{Z}/{i:04d}.png")]
    if fehlt: sys.exit("es fehlen noch %d Bilder (ab %d)" % (len(fehlt), fehlt[0]))
    subprocess.run([sys.executable, T + "/klang.py", P], check=True); ton = os.path.join(P, "build", "film", "ton"); crf = os.environ.get("CRF", "18")
    import cv2; cv2.setNumThreads(1); from collections import deque; from concurrent.futures import ProcessPoolExecutor; import multiprocessing; sys.path.insert(0, T); art = (sys.argv[3:] + [""])[0]; ziel = f"{A}/{NAME}{dict(ohne='_ohne_schrift', text='_mit_text').get(art, '')}.mp4"; drauf = []
    if getattr(RG, "SCHRIFT", None) and art != "ohne": from schrift import Schrift; sch = Schrift(RG.SCHRIFT, os.path.join(P, "build", "film", "schrift")); drauf.append(lambda b, t: sch(b, t) if t > sch.ab else b)
    if art == "text": from untertitel import Untertitel; drauf.append(Untertitel(RG, P))
    # (cv2.setNumThreads(1) steht oben, vor dem ersten cv2-Aufruf: sonst hängen die abgespaltenen Prozesse)
    def fertig(i):                                                # ein Bild lesen, Schrift darauf setzen, roh weiterreichen (nichts landet auf der Platte)
        b = cv2.imread(f"{Z}/{i:04d}.png")
        for d in drauf: b = d(b, i / FPS)
        return b.tobytes()
    globals()["fertig"] = fertig; h, w = cv2.imread(f"{Z}/0000.png").shape[:2]
    v = subprocess.Popen(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-framerate", str(FPS), "-i", "-", "-i", ton + "/mischung.wav", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "slow", "-crf", crf, "-maxrate", "24M", "-bufsize", "36M", "-profile:v", "high", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-c:a", "aac", "-b:a", "256k", "-t", str(RG.DAUER), "-movflags", "+faststart", ziel + ".neu.mp4"], stdin=subprocess.PIPE)
    with ProcessPoolExecutor(os.cpu_count(), mp_context=multiprocessing.get_context("fork")) as ex:
        offen, i = deque(), 0
        while i < N or offen:
            while i < N and len(offen) < 16: offen.append(ex.submit(fertig, i)); i += 1
            v.stdin.write(offen.popleft().result())
    v.stdin.close(); v.wait() and sys.exit("ffmpeg: Fehler"); os.replace(ziel + ".neu.mp4", ziel)
    spuren(ton); print(ziel, os.path.getsize(ziel) // 1024 // 1024, "MB")
if m == "ton":                                                    # Bild bleibt, wie es ist (wird nur kopiert): neue Stimme oder Geräusche in Sekunden
    nur = sys.argv[3].upper() if len(sys.argv) > 3 else ""; nur in ("", "OHNE_STIMME") or hasattr(RG, nur) or sys.exit(f"{nur} gibt es in regie.py nicht"); subprocess.run([sys.executable, T + "/klang.py", P], env={**os.environ, "SPRECHER": nur or "STIMME"}, check=True); ton = os.path.join(P, "build", "film", "ton"); nur or spuren(ton)
    for v, z in [(f"{A}/{NAME}{x}.mp4", f"{A}/{NAME}{x}_{nur.lower()}.mp4") for x in ("", "_mit_text") if os.path.exists(f"{A}/{NAME}{x}.mp4")] if nur else [(x, x) for x in (f"{A}/{NAME}.mp4", f"{A}/{NAME}_ohne_schrift.mp4", f"{A}/{NAME}_mit_text.mp4") if os.path.exists(x)]:
        ff("-i", v, "-i", ton + "/mischung.wav", "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-t", str(RG.DAUER), "-movflags", "+faststart", z + ".neu.mp4"); os.replace(z + ".neu.mp4", z); print(z, "neuer Ton")
if m == "pruefen":
    import cv2, numpy as np
    from concurrent.futures import ProcessPoolExecutor; import multiprocessing
    lade = lambda i: cv2.GaussianBlur(cv2.resize(cv2.imread(f"{Z}/{i:04d}.png"), (270, 480), interpolation=cv2.INTER_AREA), (0, 0), 1.2).astype(np.float32); grau = lambda a: cv2.cvtColor(np.clip(a, 0, 255).astype(np.uint8), cv2.COLOR_BGR2GRAY)
    def stueck(ab):                                               # 60 Bilder am Stück, jedes gegen seinen Vorgänger
        cv2.setNumThreads(1); fl_ = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST); yy, xx = np.mgrid[0:480, 0:270].astype(np.float32); vor = lade(ab - 1) if ab else None; doppelt, dunkel, d, feld = [], [], [], []
        for i in range(ab, min(N, ab + 60)):
            im = lade(i); dunkel += [i] if im.mean() < 25 else []
            if vor is not None:
                q = float(np.abs(im - vor).mean()); d.append(q); doppelt += [i] if q < .035 else []; F = fl_.calc(grau(im), grau(vor), None)
                feld.append(cv2.resize(np.abs(im - cv2.remap(vor, xx + F[..., 0], yy + F[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)).mean(-1), (27, 48), interpolation=cv2.INTER_AREA))      # was nach Abzug der Bewegung an Veränderung bleibt
            vor = im
        return doppelt, dunkel, d, feld
    globals()["stueck"] = stueck
    with ProcessPoolExecutor(os.cpu_count(), mp_context=multiprocessing.get_context("fork")) as ex: doppelt, dunkel, d, feld = (sum(x, []) for x in zip(*ex.map(stueck, range(0, N, 60))))
    d = np.array(d); med = np.array([np.median(d[max(0, i - 4):i + 5]) for i in range(len(d))]); sprung = [(i + 1, round(float(d[i]), 1)) for i in range(len(d)) if d[i] > 2.5 and d[i] > 2.2 * med[i]]
    # Kurzblitzer: örtliche Helligkeitssprünge, die keine Bewegung sind und in den Nachbarbildern nicht vorkommen
    feld = np.array(feld); blitz = []
    for i in range(len(feld)):
        a_, b_ = max(0, i - 6), min(len(feld), i + 7); x = feld[i] - np.median(feld[a_:b_], 0) - 14; n = int((x > 0).sum())
        if n >= 6: y_, x_ = np.unravel_index(x.argmax(), x.shape); blitz.append((round(float(np.maximum(x, 0).sum())), i + 1, n, (int(x_) * 40, int(y_) * 40)))
    print("Auffällige Helligkeitssprünge (Stärke, Bild, Felder, Ort), stärkste zuerst – bitte ansehen:", sorted(blitz, reverse=True)[:14] or "keine")
    if getattr(RG, "SCHRIFT", None): sys.path.insert(0, T); from schrift import Schrift; k = Schrift(RG.SCHRIFT, P + "/build/film/schrift").kontrast(cv2.imread(f"{Z}/{N - 1:04d}.png"), RG.DAUER); print("Endkarte, Kontrast je Zeile:", k, "| ZU SCHWACH, am Ende das Licht dimmen (letzte Stufe in stimmung(…))" if min(x[1] for x in k) < 2.8 else "| gut lesbar")
    print("Bilder", N, "| Standbilder:", doppelt or "keine", "| dunkel:", dunkel or "keine", "| Schnitte/Sprünge:", sprung or "keine")
    v = f"{A}/{NAME}.mp4"; print(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height,r_frame_rate,duration,bit_rate", "-of", "csv=p=0", v], capture_output=True, text=True).stdout.strip())
    e = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", v, "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"], capture_output=True, text=True).stderr; print("Ton:", " ".join(x.strip() for x in e[e.rfind("Summary"):].splitlines() if "I:" in x or "Peak:" in x))
