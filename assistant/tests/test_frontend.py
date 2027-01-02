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


def test_admin_braucht_dich_oeffnet_das_richtige():
    """„Fehler ansehen“ führte zu den Nutzernachrichten (Zeile wurde nach dem Wort „Fehler“ gesucht)."""
    from pathlib import Path
    html = (Path(__file__).parents[1] / "app/web/index.html").read_text(encoding="utf-8")
    needs = html[html.index("function admNeeds(){"):html.index("function admNeedsHtml(){")]
    assert "adminErrors()" in needs and "adminFeedback()" in needs and "textContent.includes" not in needs
    inbox = html[html.index("async function adminInbox("):html.index("window.adminFeedbackOpen")]
    assert "/app/api/admin/errors" in inbox and "/app/api/admin/feedback" in inbox


def test_spenden_knopf_fuehrt_zur_spendenseite():
    """„Teil des Traums werden“ suchte einen Knopf auf „Heute“, den es nicht mehr gab – es passierte nichts."""
    s = _src()
    page = s[s.index("window.donFromPage"):s.index("window.adminWaitlist")]
    assert "dstep" in page and "donAsk()" in page and "show(" not in page and ".don2" not in page
    ask = s[s.index("window.donAsk"):s.index("window.donSeg")]
    assert 'href="${esc(D.url)}" target="_blank"' in ask  # echter Link, den Safari nicht blockiert


def test_tarif_auswahl_nach_der_anmeldung():
    """Kostenlos und Pro nebeneinander; kommt wieder, bis man sich entschieden hat; Preise kommen vom Server."""
    s = _src()
    plan = s[s.index("function planHtml()"):s.index("function openWant()")]
    assert "P.premium" in plan and "P.year" in plan and "/app/api/premium/trial" in plan
    assert 'localStorage.setItem("ypa-want", "1")' in s and "showRec(" not in s
