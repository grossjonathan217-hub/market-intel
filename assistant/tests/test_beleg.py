"""Kaufbeleg per E-Mail nach dem Abo-Abschluss: Abo-ID (zum Kündigen), Betrag, Anbieter, HTML-Fassung."""
from app.beleg import receipt
from tests.test_newsletter import _setup
from tests.test_tenants import _guest


def test_receipt_text_and_html():
    sub, text, html = receipt(provider={"name": "Test Anbieter", "address": "Weg 1\n12345 Ort", "email": "s@example.org"},
                              price_note="Gemäß § 19 UStG wird keine Umsatzsteuer berechnet.", customer="a@example.org",
                              name="Lena", pkg="Premium", sub_id="YPA-AB12CD34", receipt_no="YPA-AB12CD34-20261222",
                              when="22.12.2026, 10:00 Uhr", item="YPA Premium: erster Monat", amount="19,99",
                              method="PayPal", next_txt="Nächste Abbuchung am 22.01.2027.", base_url="https://app.example",
                              id_label="Abo-Nummer")
    assert sub.startswith("Kaufbeleg") and "YPA-AB12CD34" in sub
    for t in (text, html):
        assert "YPA-AB12CD34" in t and "19,99 €" in t and "Test Anbieter" in t and "§ 19 UStG" in t and "kuendigen" in t


def test_free_upgrade_sends_receipt_with_id(svc, settings, monkeypatch):
    owner, sent = _setup(svc, settings, monkeypatch)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "lena@example.org", "Lena Muster", mails=sent)
    g.post("/app/api/account/birth", json={"birth": "1990-05-01"})
    sent.clear()
    r = g.post("/app/api/pay/free", json={"plan": "premium"}).json()
    assert r["mail_sent"] is True
    m = sent[-1]
    assert m["To"] == "lena@example.org" and m["Subject"].startswith("Kaufbeleg") and r["free_id"] in m["Subject"]
    html = m.get_body(("html",)).get_content()
    assert r["free_id"] in html and "Kündigen" in html and "0,00 €" in m.get_body(("plain",)).get_content()
