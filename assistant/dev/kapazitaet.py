"""Wie viele Leute können die App gerade nutzen? Liest die Grenzen direkt aus dem Code (ohne App zu starten).

python dev/kapazitaet.py            -> kurze Übersicht (Plätze, Schlange, Tageslimits, Anmeldung, Schätzung)
python dev/kapazitaet.py --sek 6    -> Schätzung mit anderer Antwortzeit pro KI-Nachricht (Standard 5 s)
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (Datei, Name, Bedeutung)
WERTE = [
    ("app/load.py", "GUEST_SLOTS", "gleichzeitige KI-Anfragen aller Nutzerkonten (Besitzer extra, mit Vorrang)"),
    ("app/load.py", "WAIT_INLINE", "Sekunden Warten auf einen Platz, danach Antwort im Hintergrund"),
    ("app/main.py", "MAX_QUEUE", "ab so vielen Wartenden wird im Hintergrund beantwortet (nichts geht verloren)"),
    ("app/tenants.py", "MAX_LOADED", "Konten gleichzeitig geöffnet (mehr = kurz nachladen)"),
    ("app/tenants.py", "GUEST_DAILY_MESSAGES", "KI-Nachrichten pro Konto und Tag (Obergrenze)"),
    ("app/tenants.py", "SOFT_DAILY_MESSAGES", "Kostenlos: ausführliche Antworten am Tag, danach Kurzmodus"),
    ("app/talklive.py", "DAY_LIMIT_MIN", "Minuten Live-Gespräch pro Konto und Tag"),
    ("app/premium.py", "SPEAK_LIMIT", "Vorlesen pro Konto und Tag"),
]


def wert(text: str, name: str):
    m = re.search(rf"^{name}\s*=\s*([0-9_]+)", text, re.M)
    return int(m.group(1).replace("_", "")) if m else None


def lesen() -> dict:
    out, cache = {}, {}
    for datei, name, _ in WERTE:
        if datei not in cache:
            try:
                cache[datei] = open(os.path.join(ROOT, datei), encoding="utf-8").read()
            except OSError:
                cache[datei] = ""
        out[name] = wert(cache[datei], name)
    try:
        t = open(os.path.join(ROOT, "app/tenants.py"), encoding="utf-8").read()
        out["FAMILIE"] = [int(x) for x in re.findall(r'"slots":\s*(\d+)', t)]
    except OSError:
        out["FAMILIE"] = []
    return out


def schaetzung(slots: int, sek: float, pro_min: float = 1.0) -> dict:
    """Plätze → Nachrichten pro Minute → wie viele gleichzeitig aktiv chatten können (1 Nachricht/Min. je Person)."""
    msgs = slots * 60 / max(sek, 0.5)
    return {"pro_min": round(msgs), "aktiv": int(msgs / pro_min), "ohne_warten": slots}


def main(argv: list[str]) -> None:
    sek = float(argv[argv.index("--sek") + 1]) if "--sek" in argv else 5.0
    w = lesen()
    for datei, name, text in WERTE:
        print(f"{name:<21}{w[name] if w[name] is not None else '?':>5}  {text}")
    if w["FAMILIE"]:
        print(f"{'Familien-Abo':<21}{'/'.join(map(str, w['FAMILIE'])):>5}  Konten je Abo")
    if w["GUEST_SLOTS"]:
        s = schaetzung(w["GUEST_SLOTS"], sek)
        print(f"\nSchätzung (≈{sek:g} s pro KI-Antwort): {s['ohne_warten']} Nutzerkonten ganz ohne Warten, "
              f"≈{s['pro_min']} KI-Nachrichten/Min. → ≈{s['aktiv']} Leute aktiv gleichzeitig (je 1 Nachricht/Min.).")
    print("Konten insgesamt: keine feste Grenze im Code (Anmeldung: Einladung, Freigabe durch Admin oder offen; "
          "Schalter app_open_signup).")
    print("Nicht im Code: Google/OpenAI-Limits des Schlüssels und Server-Leistung → Admin › Auslastung.")


if __name__ == "__main__":
    main(sys.argv[1:])
