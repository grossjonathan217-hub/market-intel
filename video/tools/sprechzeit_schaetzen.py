"""Schätzt, wann Katja welches Wort sagen wird – damit lässt sich ein Video fertig bauen, bevor die Stimme freigegeben ist (kostet kein Guthaben, erzeugt keinen Ton).
  python sprechzeit_schaetzen.py <projekt>       liest stimme/zeilen.json {"p1": {"text": "Satz eins. | Satz zwei."}, …}, schreibt stimme/p1.json … mit "geschaetzt": true
Gemessen an ihrer Aufnahme für test6 (154 Wörter): 0,057 s je Buchstabe, letztes Wort +0,22 s, Wort vor einem Komma +0,14 s, Pause nach Satzzeichen 0,12 s. Eine echte Aufnahme wird nie überschrieben."""
import json, os, re, sys
P = os.path.join(os.path.abspath(sys.argv[1]), "stimme"); Z = json.load(open(P + "/zeilen.json", encoding="utf-8")); LANG = {"YPA": .62, "App": .20, "Store": .34, "€": .3}
for z, d in Z.items():
    f = f"{P}/{z}.json"
    if os.path.exists(f) and not json.load(open(f, encoding="utf-8")).get("geschaetzt"): print(z, "echte Aufnahme, bleibt"); continue
    t = .06; W, beginn, ende, grenzen = [], [], [], [0.]
    for i, st in enumerate(x.strip() for x in d["text"].split("|")):
        w = st.split(); beginn.append(round(t, 3))
        for j, x in enumerate(w):
            k = re.sub(r"[^A-Za-zÄÖÜäöüß]", "", x); da = LANG.get(k, max(.10, .057 * len(k))) + (.20 if j == len(w) - 1 else .13 if x[-1] in ",:;.!?…" else 0); W.append([x, round(t, 3), round(t + da, 3)]); t += da + (.12 if x[-1] in ",:;.!?…" else .028)
        ende.append(W[-1][2]); t = W[-1][2] + (.16 if st[-1] == "," else .30); grenzen.append(round((ende[-1] + t) / 2, 3))
    json.dump(dict(text=d["text"], geschaetzt=True, grenzen=grenzen, beginn=beginn, ende=ende, worte=W), open(f, "w", encoding="utf-8"), ensure_ascii=False); print(z, "%.1f s" % ende[-1], "|".join("%.2f" % (b - a) for a, b in zip(beginn, ende)))
print("Zeichen:", sum(len(d["text"].replace(" | ", " ")) for d in Z.values()))
