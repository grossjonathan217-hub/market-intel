"""Farben im Code finden: alle Hex-/rgb-Farben einer Datei nach Farbton gruppiert, mit Anzahl und Beispielzeile.

  python dev/farben.py                       hellblaue Farben in app/web/index.html (Apple-Blau & Co.)
  python dev/farben.py alle [datei]          alle bunten Farben, nach Farbton
  python dev/farben.py hellblau [datei] -z   zusätzlich die Zeilennummern
"""
import colorsys, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEX = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
RGB = re.compile(r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})")


def parse(m):
    if m.re is HEX:
        h = m.group(1); h = "".join(c * 2 for c in h) if len(h) == 3 else h
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    return tuple(int(m.group(i)) for i in (1, 2, 3))


def kind(rgb):
    h, l, s = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    if s < 0.3 or l < 0.08 or l > 0.95:
        return None
    h *= 360
    if 195 <= h <= 222 and 0.40 <= l <= 0.72 and s >= 0.55:
        return "hellblau"          # kräftiges Apple-Blau (#007aff & Co.)
    if 195 <= h <= 222 and l > 0.72:
        return "blau-pastell"      # helle Tönung (oft Schrift im Dunkel-Modus)
    if 200 <= h <= 240:
        return "dunkelblau"
    return "rot/orange" if h < 45 or h >= 330 else "gelb" if h < 70 else "grün" if h < 170 else "türkis" if h < 195 else "lila" if h < 330 else "?"


def scan(path):
    found = {}
    for n, line in enumerate(open(path, encoding="utf-8"), 1):
        for rx in (HEX, RGB):
            for m in rx.finditer(line):
                rgb = parse(m); k = kind(rgb)
                if k:
                    e = found.setdefault((k, m.group(0).lower().replace(" ", "")), [0, []]); e[0] += 1; e[1].append(n)
    return found


def main(argv):
    zeilen = "-z" in argv; argv = [a for a in argv if a != "-z"]
    mode = argv[0] if argv and argv[0] in ("alle", "hellblau") else "hellblau"
    rest = argv[1:] if argv and argv[0] in ("alle", "hellblau") else argv
    path = rest[0] if rest else os.path.join(ROOT, "app/web/index.html")
    found = scan(path); out = []
    for (k, c), (n, lines) in sorted(found.items(), key=lambda x: (x[0][0], -x[1][0])):
        if mode == "alle" or k == mode:
            out.append(f"{k:11} {c:22} {n:4}×" + (f"  Z. {','.join(map(str, lines[:12]))}{' …' if len(lines) > 12 else ''}" if zeilen else ""))
    print("\n".join(out) or "keine")
    return out


if __name__ == "__main__":
    main(sys.argv[1:])
