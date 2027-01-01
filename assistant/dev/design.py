"""Design-Werkzeug: Seiten der Test-App aufnehmen, eigenes CSS ausprobieren, Vorher/Nachher-Tafel bauen.
Startet den Test-Server selbst (und beendet ihn wieder). Bilder: dev/shots/ (nicht im Repo).

  python dev/design.py heute listen                 Tafel mit diesen Seiten (hell)
  python dev/design.py heute --beide                hell + dunkel
  python dev/design.py heute chat --css dev/design.css --vergleich
                                                    vorher / neu nebeneinander (CSS nur im Test)
  python dev/design.py heute --klasse d2,d3         Klassen am <body> setzen
  python dev/design.py heute:400                    vorher 400 px scrollen
  python dev/design.py stil ".hero2 .hg" heute      berechnete Stile als Text (statt Bild)
  python dev/design.py gliederung einrichtung --wer guest   Seite als kurze Gliederung (Abschnitte, ▸ zu/▾ offen, Zeilen) – für Aufbau/Reihenfolge
  python dev/design.py pruef [seiten] [--beide]     Darstellungsfehler finden (Streifen oben, zu breit, abgeschnitten,
                                                    kleine Tippflächen, unter Leiste versteckt, Kontrast) – mit Lösung
  python dev/design.py symbole [seiten] [--beide]      Alle Symbole prüfen: Emoji statt Linien-Symbol, zu klein, zu dünn, zu blass (Text)
  python dev/design.py knoepfe [seiten]              Knöpfe nach Aussehen gruppiert + alle hellblauen Stellen (Text) –
                                                    für einheitliches Design und Farbwechsel
  python dev/design.py "show('more')"               eigenes JS statt Seitenname

Seiten: heute, chat, listen, einrichtung, profil, liste, personen, bearbeiten, leeren, planung, admin
Ausgabe: <name>.png (groß, für den Nutzer) und <name>_klein.png (halbe Größe, spart Token beim Ansehen).
Weitere Schalter: --name NAME, --wer owner|guest (Standard: Admin als Besitzer, sonst Gast), --lassen (Server läuft weiter), --nur-klein
"""
import json, os, socket, subprocess, sys, tempfile, time

DEV = os.path.dirname(os.path.abspath(__file__)); SHOTS = os.path.join(DEV, "shots")
RESET = "localStorage.removeItem('ypa-today'); const t=document.querySelector('#today'); if(t) t.innerHTML='';"
PAGES = {
    "heute": RESET + "show('today'); await wait(900);",
    "chat": "show('chat'); await wait(700);",
    "listen": "show('todos'); await wait(700);",
    "einrichtung": "show('setup'); await wait(800);",
    "profil": "show('more'); await wait(800);",
    "cockpit": "show('today'); await wait(900); show('cockpit'); await wait(700);",
    "admin": "show('admin'); await wait(900);",
    "liste": "show('todos'); await wait(600); openList(1); await wait(700);",
    "personen": "show('todos'); await wait(600); openList(1); await wait(700); listPeople(); await wait(700);",
    "bearbeiten": "show('todos'); await wait(600); openList(1); await wait(700); listSettings(); await wait(500);",
    "leeren": "show('todos'); await wait(600); openList(1); await wait(700); listClearAll(); await wait(500);",
    "planung": RESET + "show('today'); await wait(900); todayPage('planung'); await wait(700);",
    "geburtstag": RESET + "show('today'); await wait(900); const D=window._todayD; D.birthday={age:27,name:'Test'}; await renderTodayInner(D, window._todayTd); await wait(500);",
    "verlauf": "show('history'); await wait(800);",
    "wetter": "show('today'); await wait(800); wxPage(); await wait(900);",
    "unterwegs": "show('today'); await wait(800); abPage(); await wait(900);",
    "mitschriften": "show('today'); await wait(800); notesPage(); await wait(800);",
    "schule": "show('today'); await wait(800); todayPage('schule'); await wait(800);",
    "termine": "show('today'); await wait(800); todayPage('termine'); await wait(800);",
    "zuhause": "show('today'); await wait(800); homePage(); await wait(900);",
    "finanzen": "show('today'); await wait(800); finPage(); await wait(900);",
    "monatsbericht": "show('today'); await wait(800); monthReport(); await wait(900);",
    "tarife": "show('more'); await wait(800); tarifPage(); await wait(800);",
    "pro": "show('more'); await wait(800); premiumSheet(); await wait(800);",
    "hilfe": "show('more'); await wait(900); ichSub('hilfe','Hilfe & Support'); await wait(500);",
}
TITLES = {"heute": "Heute", "chat": "Chat", "listen": "Listen", "einrichtung": "Einrichtung", "cockpit": "Cockpit", "profil": "Profil",
          "admin": "Admin", "liste": "Liste", "personen": "Teilen & Personen", "bearbeiten": "Bearbeiten", "planung": "Anstehend", "leeren": "Liste leeren", "geburtstag": "Heute mit Geburtstag", "verlauf": "Verlauf", "wetter": "Wetter", "unterwegs": "Unterwegs", "mitschriften": "Mitschriften", "schule": "Schule", "termine": "Termine", "zuhause": "Zuhause", "finanzen": "Finanzen", "monatsbericht": "Monatsbericht", "tarife": "Tarife", "pro": "Pro", "hilfe": "Hilfe"}


def port_open():
    with socket.socket() as s:
        s.settimeout(0.3); return s.connect_ex(("127.0.0.1", 8765)) == 0


def server():
    if port_open():
        return None
    log = open(os.path.join(tempfile.gettempdir(), "ypa-dev-server.log"), "w")
    pr = subprocess.Popen([sys.executable, os.path.join(DEV, "server.py")], stdout=log, stderr=subprocess.STDOUT)
    for _ in range(60):
        time.sleep(0.25)
        if port_open():
            return pr
    sys.exit("Test-Server startet nicht – siehe " + log.name)


def page_js(arg):
    name, _, scroll = arg.partition(":")
    js = PAGES.get(name, name if not scroll else arg)
    label = TITLES.get(name, "eigenes JS")
    if scroll.isdigit() and name in PAGES:
        js += f"await wait(700); const sh=[...document.querySelectorAll('.sheet-bg .sheet')].pop(); if(sh) sh.scrollTop={scroll}; else scrollTo(0,{scroll}); await wait(400);"
        label += f" ↓{scroll}"
    return js, label


def board(items, out):
    from PIL import Image, ImageDraw, ImageFont
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 20)
    except OSError:
        f = ImageFont.load_default()
    o = Image.new("RGB", (20 + 410 * len(items), 904), "white"); d = ImageDraw.Draw(o)
    for i, (png, label) in enumerate(items):
        d.text((20 + i * 410, 18), label, fill="black", font=f)
        o.paste(Image.open(png).convert("RGB").crop((0, 0, 390, 844)), (20 + i * 410, 50))
    o.save(out)
    o.resize((o.width // 2, o.height // 2)).save(out.replace(".png", "_klein.png"))
    for png, _ in items:
        os.remove(png)


OWNER_PAGES = {"admin"}  # nur der Besitzer darf sie sehen (Gast bekäme HTTP 403)


def who_for(page: str, wer: str | None) -> str:
    """Welches Test-Konto die Seite öffnet: --wer gilt, sonst Admin-Seiten als Besitzer, alles andere als Gast."""
    if wer:
        return wer
    return "owner" if page.split(":")[0] in OWNER_PAGES else "guest"


def main(argv):
    opt = {"css": "", "klasse": "", "name": "", "wer": ""}; flags = set(); args = []
    it = iter(argv)
    for a in it:
        if a.startswith("--") and a[2:] in opt:
            opt[a[2:]] = next(it, "")
        elif a.startswith("--"):
            flags.add(a[2:])
        else:
            args.append(a)
    stil = None; pruef = False; glied = False; knoe = False; symb = False
    if args and args[0] == "stil":
        stil = args[1]; args = args[2:] or ["heute"]
    elif args and args[0] == "gliederung":
        glied = True; args = args[1:] or ["heute"]
    elif args and args[0] == "knoepfe":
        knoe = True; args = args[1:] or ["heute", "chat", "listen", "einrichtung", "profil"]
    elif args and args[0] == "symbole":
        symb = True; args = args[1:] or [k for k in PAGES if k not in OWNER_PAGES or opt["wer"] != "guest"]
    elif args and args[0] == "pruef":
        pruef = True; args = args[1:] or [k for k in PAGES if k not in OWNER_PAGES or opt["wer"] != "guest"]
    if not args:
        sys.exit(__doc__)
    css = open(opt["css"]).read() if opt["css"] else ""
    themes = [False, True] if "beide" in flags else [True] if "dark" in flags else [False]
    variants = [("vorher", "", ""), ("neu", css, opt["klasse"])] if "vergleich" in flags else [("", css, opt["klasse"])]
    os.makedirs(SHOTS, exist_ok=True)
    shots = []
    for a in args:
        js, label = page_js(a)
        for dark in themes:
            for vname, vcss, vcls in variants:
                lab = " · ".join(x for x in (label, vname, "dunkel" if dark else "") if x)
                out = None if (stil or pruef or glied or knoe or symb) else os.path.join(SHOTS, f"_t{len(shots)}.png")
                shots.append({"label": lab, "js": js, "dark": dark, "css": vcss, "cls": vcls, "who": who_for(a, opt["wer"]), "out": out, "stil": stil, "pruef": pruef, "gliederung": glied, "knoepfe": knoe, "symbole": symb})
    pr = server()
    try:
        job = os.path.join(tempfile.gettempdir(), "ypa-design-job.json")
        json.dump({"shots": shots}, open(job, "w"))
        r = subprocess.run(["node", os.path.join(DEV, "design.js"), job], capture_output=True, text=True, cwd=os.path.dirname(DEV))
    finally:
        if pr and "lassen" not in flags:
            pr.terminate(); pr.wait(10)
    if r.returncode:
        sys.exit(r.stderr[-800:])
    res = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    errs = [f"{x['label']}: {' | '.join(x['errs'])}" for x in res if x["errs"]]
    if pruef:
        n = 0
        for x in res:
            for pr_ in x.get("pruef") or []:
                n += 1; print(f"✗ {x['label']}: {pr_['art']} – {pr_['info']}\n    Lösung: {pr_['loesung']}")
        print(f"{n} Auffälligkeiten" if n else "✓ keine Auffälligkeiten")
    elif symb:
        bad = 0
        for x in res:
            L = x.get("symbole") or []
            bad += len(L) - 1 if L else 0
            if len(L) > 1: print(f"== {x['label']} ({L[0]})\n" + "\n".join("  " + k for k in L[1:]))
        print(f"{bad} Arten von Problemen" if bad else "✓ alle Symbole gut sichtbar")
    elif knoe:
        for x in res:
            print(f"== {x['label']} – Knöpfe (Anzahl × Klasse | Hintergrund | Schrift | Rundung | Höhe)")
            print("\n".join("  " + k for k in (x.get("knoepfe") or ["(keine)"])))
            print("  -- hellblau:")
            print("\n".join("  " + k for k in (x.get("hellblau") or ["(keine)"])))
    elif glied:
        for x in res:
            print(f"== {x['label']}")
            print("\n".join(x.get("gliederung") or ["  (leer)"]))
    elif stil:
        for x in res:
            print(f"== {x['label']}")
            for i, s in enumerate(x["stil"] or []):
                print(f"  [{i}] " + "; ".join(f"{k}: {v}" for k, v in s.items()))
            if not x["stil"]:
                print("  (nichts gefunden)")
    else:
        name = opt["name"] or "design_" + "_".join(a.split(":")[0] for a in args if a in PAGES or ":" in a)[:40] or "design"
        out = os.path.join(SHOTS, name + ".png")
        board([(x["out"], x["label"]) for x in res], out)
        if "nur-klein" in flags:
            os.remove(out)
        print(out.replace(".png", "_klein.png") + ("" if "nur-klein" in flags else "\n" + out))
    print("JS-Fehler: " + " ;; ".join(errs) if errs else "keine JS-Fehler")


if __name__ == "__main__":
    main(sys.argv[1:])
