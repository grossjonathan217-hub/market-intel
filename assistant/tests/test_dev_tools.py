"""Tests für die Entwickler-Werkzeuge in dev/ (start.py, lies.py, hoch.py)."""
import os
from pathlib import Path
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dev"))

import design  # noqa: E402
import erreichbar  # noqa: E402
import hoch  # noqa: E402
import kapazitaet  # noqa: E402
import lies  # noqa: E402
import start  # noqa: E402
import wo  # noqa: E402

def t(xs):  # Zeilennummer (7 Zeichen) entfernen
    return [x[7:].rstrip() for x in xs]


MD = ["# Titel", "Text", "## A", "eins", "### A1", "tief", "## B", "zwei"]


def test_lies_toc_and_section():
    assert t(lies.toc(MD)) == ["# Titel", "## A", "### A1", "## B"]
    part = t(lies.part(MD, "a"))
    assert part == ["## A", "eins", "### A1", "tief"]  # Unterabschnitt gehört dazu, B nicht
    assert "nicht gefunden" in lies.part(MD, "zzz")[0]


def test_lies_python_function_and_range():
    src = ["import x", "def f():", "    return 1", "", "def g():", "    pass"]
    assert t(lies.part(src, "def f")) == ["def f():", "    return 1", ""]
    assert len(lies.rng(src, ["2-3"])) == 2 and len(lies.rng(src, ["1", "+2"])) == 2


def test_start_section():
    assert start.section("## 🔧 In Arbeit (x)\n- Wetter\n\n## Andere\n- y", "In Arbeit") == ["- Wetter"]
    lines = start.summary()
    assert lines[0].startswith("Version v") and lines[2].startswith("In Arbeit:")


def test_hoch_scan_finds_private_data():
    # Beispielwerte zur Laufzeit zusammensetzen, damit sie nicht wörtlich im Repo stehen (sonst schlägt hoch.py an)
    ip, alt = ".".join(["203", "0", "113", "7"]), ".".join(["198", "51", "100", "1"])
    mail, key = "jemand" + "@" + "gmx.de", "api_key = '" + "abcdefghijklmnop'"
    diff = "\n".join(["+++ b/app/x.py", f"+host = '{ip}'", "+lokal = '127.0.0.1'", f"+mail = '{mail}'",
                      "+muster = 'test" + "@" + "example.com'", f"+{key}", f"-alt = '{alt}'"])
    hits = hoch.scan(diff)
    assert any("IP-Adresse" in h and ip in h for h in hits)
    assert any("E-Mail" in h for h in hits) and any("Zugangsdaten" in h for h in hits)
    assert not any("127.0.0.1" in h or "example.com" in h or alt in h for h in hits)
    assert hoch.scan("+++ b/a.md\n+Version 1.91.2 und 999.1.1.1") == []
    deko = "\n+" + "@pytest.fixture" + "\n+    " + "@app.get('/x')"
    assert hoch.scan("+++ b/t.py" + deko) == []  # Dekoratoren sind keine E-Mails


def test_design_admin_opens_as_owner():
    assert design.who_for("admin", "") == "owner" and design.who_for("admin:400", "") == "owner"
    assert design.who_for("heute", "") == "guest" and design.who_for("admin", "guest") == "guest"
    assert design.who_for("heute", "owner") == "owner"


def test_kapazitaet_reads_limits():
    assert kapazitaet.wert("X = 3  # k\nMAX_BODY = 21_000\n", "MAX_BODY") == 21000
    assert kapazitaet.wert("A = 1\n", "B") is None
    w = kapazitaet.lesen()
    assert w["GUEST_SLOTS"] and w["MAX_QUEUE"] and w["DAY_LIMIT_MIN"]
    assert kapazitaet.schaetzung(3, 5) == {"pro_min": 36, "aktiv": 36, "ohne_warten": 3}


def test_wo_constants(capsys):
    out = wo.constants("guest_slots")
    assert out and out[0].startswith("GUEST_SLOTS = ") and "load.py" in out[0]


def test_erreichbar(tmp_path):
    p = tmp_path / "i.html"
    p.write_text("<script>\nfunction page(){\n  return `<b onclick=\"sheetA()\">`;\n}\n"
                 "window.sheetA = () => api('/x/alpha');\nfunction lost(){ api('/x/beta'); }\n"
                 "const api = (u) => u;\nconst TXT = 'beta';\n</script>\n", encoding="utf-8")
    out = erreichbar.check(["page"], ["sheetA", "~/x/alpha", "lost", "~beta", "nix"], path=str(p))
    assert out[0] == "✓ sheetA: page › sheetA" and out[1].startswith("✓ ~/x/alpha")
    assert out[2].startswith("✗ lost") and out[3].startswith("✗ ~beta: NICHT erreichbar (steht in lost)")
    assert out[4].startswith("? nix")
    assert erreichbar.where([6], path=str(p)) == ["6: lost"]
    assert erreichbar.callers("sheetA", 1, path=str(p)) == ["sheetA ← page"]


def test_tarife_matrix_and_app_gates():
    import importlib
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dev"))
    t = importlib.import_module("tarife")
    rows = t.matrix()
    st = next(r for r in rows if r.startswith("Stundenplan"))
    assert st.split("|")[0].split()[-3:] == ["✓", "✓", "✓"]          # Schüler: immer
    assert next(r for r in rows if r.startswith("Finanzen buchen")).count("✓") == 3  # nur Premium
    assert next(r for r in rows if r.startswith("Abos & Fristen")).count("✓") == 5   # Premium + Beruf-/Privat-Pro
    from app import tenants as T
    assert T.is_premium.__name__ == "is_premium"                        # danach wieder die echte Logik
    gates = t.app_gates()
    assert gates[-1].endswith("Funktionen mit Tarif-Weichen") and any(g.startswith("premiumSheet") or "→Premium" in g for g in gates)


def test_zurueck_finds_page_openers():
    import importlib.util, os
    spec = importlib.util.spec_from_file_location("zurueck", os.path.join(os.path.dirname(__file__), "..", "dev", "zurueck.py"))
    Z = importlib.util.module_from_spec(spec); spec.loader.exec_module(Z)
    html = """window.aPage = async () => { const p = listPage("A"); }
window.bArg = (x) => { listPage(x); }
function cSheet(){ sheet("C", "", async () => {}); }
window.dNone = () => { toast("x"); }"""
    assert Z.openers(html) == ["aPage", "cSheet"]
    assert Z.openers(html, "csh") == ["cSheet"]


def test_tempo_table_marks_slow_pages():
    import tempo
    out = tempo.tabelle({"listen": {"erst": 20, "wieder": 10}, "kalender": {"erst": 1600, "wieder": -1}, "_fehler": ["kaputt"]})
    assert out[1].startswith("kalender") and "1600✗" in out[1] and "–" in out[1]
    assert "✗ langsam: kalender" in out and out[-1] == "JS-Fehler: kaputt"
    assert "✓ alles schnell" in tempo.tabelle({"a": {"erst": 5, "wieder": 5}})


def test_farben_finds_apple_blue(tmp_path):
    import farben
    f = tmp_path / "a.css"; f.write_text(".a{color:#007aff}.b{color:#1a3aa8}.c{background:rgba(10,132,255,.5)}\n")
    out = farben.main(["hellblau", str(f)])
    assert any("#007aff" in o for o in out) and any("rgba(10,132,255" in o for o in out)
    assert not any("#1a3aa8" in o for o in out)                       # YPA-Dunkelblau zählt nicht


def test_entwurf_lists_screens():
    import importlib.util, os
    spec = importlib.util.spec_from_file_location("entwurf", os.path.join(os.path.dirname(__file__), "..", "dev", "entwurf.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    html = '<section class="screen a" data-name="Heute"></section><div></div><section class="screen" data-name="Chat">'
    assert m.screens(html) == ["Heute", "Chat"]
    assert "Chat" in m.board_html("x.html", [(1, "Chat")], "T") and "x.html#1" in m.board_html("x.html", [(1, "Chat")], "T")
    assert m.read_auswahl("# x\na.html 2 Heute ✓\n\nb.html 0") == [("a.html", 2, "Heute ✓"), ("b.html", 0, "b.html 0")]
    mixed = m.board_html("", [("a.html", 2, "A"), ("b.html", 2, "B")], "Vergleich")
    assert "a.html#2" in mixed and "b.html#2" in mixed
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        sp = m.make_solo(os.path.join(d, "a.html"), "<head></head><body>x</body>", "a", ".k{color:red}")
        assert ".k{color:red}" in open(sp, encoding="utf-8").read()


def test_design_pruef_kennt_leiste_und_ueberlappung():
    js = (Path(__file__).resolve().parents[1] / "dev" / "design.js").read_text(encoding="utf-8")
    for art in ("Leiste durchsichtig", "Lücke über der Leiste", "Leiste scrollt weg", "Überlappung", "Kästen ohne Abstand", "SHOT_W", "An/Aus ohne Schalter", "Zahl nicht mittig", "Leerer Platz"):
        assert art in js


def test_design_kennt_neue_seiten():
    for k in ("geburtstag", "wetter", "unterwegs", "zuhause", "finanzen", "tarife", "pro", "hilfe"):
        assert k in design.PAGES and k in design.TITLES


def test_shot_kann_lange_ausgabe():
    js = (Path(__file__).resolve().parents[1] / "dev" / "shot.js").read_text(encoding="utf-8")
    assert "SHOT_MAX" in js and "[js, +(process.env.SHOT_MAX || 300)]" in js


def test_design_kennt_symbol_pruefung():
    root = Path(__file__).resolve().parents[1] / "dev"
    assert "symbole" in (root / "design.py").read_text(encoding="utf-8")
    js = (root / "design.js").read_text(encoding="utf-8")
    for art in ("Emoji statt Linien-Symbol", "zu klein", "Linie zu dünn", "zu blass"):
        assert art in js


def test_nur_ein_pro():
    """Es gibt nur Kostenlos und Pro: kein „Premium“ und kein doppeltes „Pro & Pro“ in sichtbaren Texten."""
    import premium_rest as P
    web = open(os.path.join(P.ROOT, "app/web/index.html"), encoding="utf-8").read()
    assert P.app(os.path.join(P.ROOT, "app/web/index.html")) == []
    assert "tf-prem" not in web and "utag gold" not in web          # nur ein Schild, eine Farbe
    assert P.main() == 0


def test_premium_rest_findet_altes(tmp_path):
    import premium_rest as P
    f = tmp_path / "x.py"
    f.write_text('"""Premium im Docstring"""\nA = "Nur mit Premium."\nB = "Pro & Pro"  # Premium\n', encoding="utf-8")
    assert [n for n, _ in P.server(str(f))] == [2, 3]
