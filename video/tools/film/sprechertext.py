"""Sprechertext als Word-Dokument (A4, zum Vorlesen gesetzt), mit der Stelle im Video, an der jeder Abschnitt beginnt.
  python sprechertext.py <projekt> [aus.docx]        -> ausgabe/<name>_sprechertext.docx
  python sprechertext.py <projekt> <projekt> … aus.docx   mehrere kurze Videos in einem Dokument (Titel und Zeile je Video aus SPRECHERTEXT in regie.py)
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
def lade(p, i=0): sp = importlib.util.spec_from_file_location(f"regie{i}", p + "/regie.py"); RG = importlib.util.module_from_spec(sp); sp.loader.exec_module(RG); return RG
if __name__ == "__main__":
    PR = [os.path.abspath(p) for p in sys.argv[1:] if not p.endswith(".docx")]; aus = ([os.path.abspath(p) for p in sys.argv[1:] if p.endswith(".docx")] + [os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "ausgabe", os.path.basename(PR[0]) + "_sprechertext.docx"))])[0]; teile = []
    for i, P in enumerate(PR):
        RG = lade(P, i); W = RG.W; o = dict(dict(titel="Sprechertext", zeile=f"Werbevideo, {round(RG.DAUER)} Sekunden. Vor jedem Abschnitt steht, wann er beginnt."), **getattr(RG, "SPRECHERTEXT", {})); da = len(teile)
        for z, k, _ in W.plan:
            t, satz, n = W.ort[(z, k)], " ".join(x[0] for x in worte(RG, z, k)), f"{z}.{k}"
            if len(PR) == 1 and n in RG.KAPITEL or len(teile) == da: teile.append(dict(zeit=f"{int(t) // 60}:{int(t) % 60:02d}" if len(PR) == 1 else f"{i + 1}.", titel=(getattr(RG, "KAPITEL", {}).get(n, "") if len(PR) == 1 else f"{o['titel']} ({round(RG.DAUER)} Sekunden)"), text=satz))
            else: teile[-1]["text"] += " " + satz
    if len(PR) > 1: o = dict(titel="Sprechertexte", zeile=f"{len(PR)} Kurzvideos für ypa, zum Vorlesen gesetzt.")
    subprocess.run(["node", "-e", JS, json.dumps(dict(o, teile=teile, aus=aus))], check=True)
    print(aus, sum(len(x["text"].split()) for x in teile), "Wörter"); [print(x["zeit"], x["titel"], "|", x["text"]) for x in teile]
