"""Statische Prüfungen der App-Oberfläche (index.html)."""
import os
import re

HTML = os.path.join(os.path.dirname(__file__), "..", "app", "web", "index.html")


def _src():
    with open(HTML, encoding="utf-8") as f:
        return f.read()


def test_no_code_swallowed_by_line_comment():
    # Behebt #3: „const L = …“ stand hinter einem //-Kommentar -> Einstellungen leer bei kostenlosen Nutzern
    bad = [n for n, line in enumerate(_src().splitlines(), 1)
           if re.search(r"//[^\"`']*\b(const|let) [A-Za-z_$][\w$]* = ", line)]
    assert not bad, f"Code steht hinter einem Kommentar (Zeilen {bad})"


def test_settings_have_fallback():
    s = _src()
    assert "async function renderMoreInner()" in s and "moreFallback(" in s
    assert "withTimeout(navigator.serviceWorker.ready" in s
