"""Sprechertext als Word-Dokument (A4, zum Vorlesen gesetzt), mit der Stelle im Video, an der jeder Abschnitt beginnt.
  python sprechertext.py <projekt> [aus.docx]        -> ausgabe/<name>_sprechertext.docx
Text und Zeiten kommen aus der Aufnahme; in regie.py nur die Überschriften:  KAPITEL = {"p1.1": "Begrüßung", "p1.4": "Die drei Tarife", …}   (Satz, mit dem der Abschnitt beginnt)
wahlweise dazu:  SPRECHERTEXT = dict(titel="Sprechertext", zeile="Werbevideo …")"""
import os, sys, json, subprocess, importlib.util; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from untertitel import worte
JS = """const D = require('docx'), fs = require('fs'), a = JSON.parse(process.argv[1]); const F = 'Calibri', blau = '2456C4', grau = '5F6673';
const stil = (size, color, before, after, x) => ({ run: { font: F, size, color, bold: true, language: { value: 'de-DE' } }, paragraph: { spacing: { before, after }, keepNext: true, ...x } });
const kinder = [new D.Paragraph({ heading: D.HeadingLevel.TITLE, children: [new D.TextRun(a.titel)] }), new D.Paragraph({ spacing: { after: 200 }, children: [new D.TextRun({ text: a.zeile, color: grau, size: 22 })] })];
for (const k of a.teile) { kinder.push(new D.Paragraph({ heading: D.HeadingLevel.HEADING_1, children: [new D.TextRun({ text: k.zeit, color: grau, bold: false }), new D.TextRun({ text: '\\u2002' + k.titel })] })); kinder.push(new D.Paragraph({ keepLines: true, children: [new D.TextRun(k.text)] })); }
const doc = new D.Document({ creator: 'YPA', title: a.titel, description: a.zeile, styles: { default: { document: { run: { font: F, size: 28, language: { value: 'de-DE' } }, paragraph: { spacing: { line: 350, after: 0 } } }, title: stil(56, '14213D', 0, 40, { spacing: { before: 0, after: 40, line: 240 } }), heading1: stil(23, blau, 340, 50, { spacing: { before: 340, after: 50, line: 240 } }) } },
  sections: [{ properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1304, bottom: 1304, left: 1440, right: 1440 } } }, children: kinder }] });
D.Packer.toBuffer(doc).then(b => fs.writeFileSync(a.aus, b));"""
if __name__ == "__main__":
    P = os.path.abspath(sys.argv[1]); sp = importlib.util.spec_from_file_location("regie", P + "/regie.py"); RG = importlib.util.module_from_spec(sp); sp.loader.exec_module(RG); W, NAME = RG.W, os.path.basename(P)
    aus = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "ausgabe", NAME + "_sprechertext.docx")); teile = []
    for z, k, _ in W.plan:
        t, satz, n = W.ort[(z, k)], " ".join(x[0] for x in worte(RG, z, k)), f"{z}.{k}"
        if n in RG.KAPITEL or not teile: teile.append(dict(zeit=f"{int(t) // 60}:{int(t) % 60:02d}", titel=RG.KAPITEL.get(n, ""), text=satz))
        else: teile[-1]["text"] += " " + satz
    o = dict(dict(titel="Sprechertext", zeile=f"Werbevideo, {round(RG.DAUER)} Sekunden. Vor jedem Abschnitt steht, wann er beginnt."), **getattr(RG, "SPRECHERTEXT", {})); subprocess.run(["node", "-e", JS, json.dumps(dict(o, teile=teile, aus=aus))], check=True)
    subprocess.run(["zip", "-q", "-d", aus, "*/"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)      # Ordner-Einträge stören Word beim Öffnen aus der Cloud
    print(aus, sum(len(x["text"].split()) for x in teile), "Wörter"); [print(x["zeit"], x["titel"], "|", x["text"]) for x in teile]
