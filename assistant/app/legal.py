"""Rechtstexte für Premium: Impressum, AGB, Widerrufsbelehrung (mit Muster-Widerrufsformular).

Die Anbieter-Angaben (Name, Anschrift, E-Mail, Kleinunternehmer ja/nein) trägt der Admin in der App ein.
Ohne vollständige Angaben bietet die App keine Bezahlung an.

Wichtig: Das sind sorgfältig erstellte VORLAGEN, keine Rechtsberatung. Vor dem echten Verkauf von
einer Anwältin/einem Anwalt oder einem Abmahnschutz-Dienst prüfen lassen.
"""
from __future__ import annotations

import html

KEY = "provider"   # {"name", "address", "email", "small_business": bool}
AGB_VERSION = "2026-12-09.2"

CSS = ("body{font-family:-apple-system,system-ui,sans-serif;max-width:44rem;margin:0 auto;padding:24px 18px;"
       "line-height:1.55;background:#f2f2f7;color:#111}@media(prefers-color-scheme:dark){body{background:#000;"
       "color:#f2f2f7}.box{background:#1c1c1e!important}}h1{font-size:26px}h2{font-size:18px;margin-top:26px}"
       ".box{background:#fff;border-radius:14px;padding:14px 18px;margin:14px 0}.muted{color:#8e8e93;font-size:14px}"
       "a{color:#0a84ff}")


def provider(root) -> dict:
    p = root.store.get(KEY) or {}
    return {"name": p.get("name", ""), "address": p.get("address", ""), "email": p.get("email", ""),
            "small_business": bool(p.get("small_business", True))}


def complete(root) -> bool:
    p = provider(root)
    return bool(p["name"].strip() and p["address"].strip() and "@" in p["email"])


def price_note(root) -> str:
    return ("Gemäß § 19 UStG wird keine Umsatzsteuer berechnet." if provider(root)["small_business"]
            else "Alle Preise inklusive 19 % Umsatzsteuer.")


def _page(title: str, body: str) -> str:
    return (f'<!DOCTYPE html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{title}</title><style>{CSS}</style></head>'
            f'<body><h1>{title}</h1>{body}<p class="muted"><a href="/impressum">Impressum</a> · <a href="/agb">AGB</a>'
            ' · <a href="/widerruf">Widerrufsbelehrung</a> · <a href="/datenschutz">Datenschutz</a></p></body></html>')


def _who(root) -> str:
    p = provider(root)
    if not complete(root):
        return '<p class="muted">Die Anbieter-Angaben werden gerade eingetragen.</p>'
    e = html.escape
    return (f'<div class="box"><b>{e(p["name"])}</b><br>{e(p["address"]).replace(chr(10), "<br>")}<br>'
            f'E-Mail: <a href="mailto:{e(p["email"])}">{e(p["email"])}</a></div>')


def impressum(root) -> str:
    return _page("Impressum", "<h2>Angaben gemäß § 5 DDG</h2>" + _who(root) +
                 "<h2>Verantwortlich für den Inhalt</h2><p>Die oben genannte Person.</p>"
                 "<h2>Verbraucherstreitbeilegung</h2><p>Wir sind nicht bereit und nicht verpflichtet, an "
                 "Streitbeilegungsverfahren vor einer Verbraucherschlichtungsstelle teilzunehmen.</p>")


def agb(root) -> str:
    p = provider(root)
    name = html.escape(p["name"] or "der Anbieter")
    body = f"""<p class="muted">Stand: {AGB_VERSION}</p>{_who(root)}
<h2>§ 1 Geltungsbereich und Vertragspartner</h2>
<p>Diese Allgemeinen Geschäftsbedingungen gelten für das kostenpflichtige Abonnement „YPA Premium“ der App
„Your Personal Assistant“ (YPA). Vertragspartner ist {name} (nachfolgend „Anbieter“).</p>
<h2>§ 2 Leistungen</h2>
<p>YPA Premium schaltet im eigenen Konto alle Funktionen des Assistenten frei und hebt das tägliche
Nachrichtenlimit auf. Der Assistent nutzt künstliche Intelligenz (Google Gemini). Antworten können
unvollständig oder falsch sein und ersetzen keine fachliche Beratung (z. B. medizinisch, rechtlich, finanziell).
Der Anbieter bemüht sich um eine hohe Verfügbarkeit, schuldet aber keine ununterbrochene Erreichbarkeit;
Wartung, Störungen bei Drittanbietern und höhere Gewalt bleiben vorbehalten.</p>
<h2>§ 2a Premium-Support und individuelle Einrichtungen</h2>
<p>Premium-Kunden können Wünsche, Vorschläge und Anfragen zu individuellen Einrichtungen direkt aus der App an
den Anbieter senden. Diese Anfragen werden vor Anfragen anderer Nutzer bearbeitet. Ziel ist eine erste Antwort
innerhalb von 30 Minuten; dies ist ein Serviceziel und keine garantierte Reaktionszeit (z. B. nachts, an Sonn-
und Feiertagen, bei Krankheit oder Urlaub kann es länger dauern). Ein Anspruch auf Umsetzung bestimmter
Einrichtungen oder Funktionen besteht nicht; der Anbieter prüft Machbarkeit, Sicherheit und Aufwand und teilt
das Ergebnis mit.</p>
<h2>§ 3 Kostenloser Test</h2>
<p>Premium kann einmalig 7 Tage kostenlos getestet werden. Für den Test werden keine Zahlungsdaten erhoben;
er endet automatisch und geht nicht in ein kostenpflichtiges Abonnement über.</p>
<h2>§ 4 Vertragsschluss</h2>
<p>Die Darstellung von Premium in der App ist kein bindendes Angebot. Mit dem Klick auf „Zahlungspflichtig
abonnieren“ und der anschließenden Bestätigung der Zahlung bei PayPal gibt der Kunde ein verbindliches Angebot
ab. Der Vertrag kommt zustande, wenn das Abonnement in der App freigeschaltet wird.</p>
<h2>§ 5 Preise und Zahlung</h2>
<p>Premium kostet einmalig 50,00 € (Einrichtung) und 20,00 € pro Monat. Beim Abschluss werden die Einrichtung
und der erste Monat sofort fällig (70,00 €), danach jeweils 20,00 € im Voraus für jeden weiteren Monat.
{html.escape(price_note(root))} Die Zahlung erfolgt über PayPal (PayPal-Konto oder Kredit-/Debitkarte).
Schlägt eine Abbuchung fehl, wird Premium bis zur erfolgreichen Zahlung pausiert.</p>
<h2>§ 6 Laufzeit und Kündigung</h2>
<p>Das Abonnement läuft auf unbestimmte Zeit und ist jederzeit zum Ende des laufenden bezahlten Monats kündbar –
in der App unter Einstellungen → Premium → „Verträge hier kündigen“ oder per E-Mail an den Anbieter. Nach der
Kündigung bleibt Premium bis zum Ende des bezahlten Monats aktiv; es erfolgt keine weitere Abbuchung. Bereits
gezahlte Beträge, insbesondere die einmalige Einrichtungsgebühr, werden nicht anteilig erstattet, soweit
gesetzlich nichts anderes gilt. Das Recht zur außerordentlichen Kündigung bleibt unberührt.</p>
<h2>§ 7 Widerrufsrecht</h2>
<p>Verbrauchern steht ein gesetzliches Widerrufsrecht zu, siehe <a href="/widerruf">Widerrufsbelehrung</a>.
Verlangt der Kunde ausdrücklich, dass die Leistung vor Ablauf der Widerrufsfrist beginnt, hat er im Fall des
Widerrufs Wertersatz für die bis dahin erbrachte Leistung zu zahlen; das Widerrufsrecht erlischt mit
vollständiger Vertragserfüllung.</p>
<h2>§ 8 Minderjährige</h2>
<p>Das kostenpflichtige Abonnement dürfen nur volljährige Personen abschließen oder Minderjährige mit
Zustimmung ihrer Erziehungsberechtigten.</p>
<h2>§ 9 Pflichten des Kunden</h2>
<p>Der Kunde nutzt den Assistenten nicht für rechtswidrige Zwecke und hält seine Zugangsdaten geheim. Bei
schweren Verstößen kann der Anbieter das Konto nach vorheriger Abmahnung sperren.</p>
<h2>§ 10 Haftung</h2>
<p>Der Anbieter haftet unbeschränkt bei Vorsatz und grober Fahrlässigkeit, bei Verletzung von Leben, Körper oder
Gesundheit sowie nach dem Produkthaftungsgesetz. Bei leichter Fahrlässigkeit haftet er nur bei Verletzung einer
wesentlichen Vertragspflicht (Kardinalpflicht) und begrenzt auf den vertragstypischen, vorhersehbaren Schaden.
Im Übrigen ist die Haftung ausgeschlossen.</p>
<h2>§ 11 Datenschutz</h2>
<p>Siehe <a href="/datenschutz">Datenschutzerklärung</a>. Zahlungsdaten verarbeitet PayPal; der Anbieter
erhält keine Kartendaten.</p>
<h2>§ 12 Änderungen</h2>
<p>Preis- oder Leistungsänderungen werden mindestens 30 Tage vorher in der App angekündigt. Der Kunde kann bis
zum Inkrafttreten kündigen.</p>
<h2>§ 13 Schlussbestimmungen</h2>
<p>Es gilt deutsches Recht unter Ausschluss des UN-Kaufrechts; zwingende Verbraucherschutzvorschriften des
Staates, in dem der Kunde seinen gewöhnlichen Aufenthalt hat, bleiben unberührt. Sollte eine Bestimmung
unwirksam sein, bleibt der Vertrag im Übrigen wirksam.</p>"""
    return _page("Allgemeine Geschäftsbedingungen (AGB)", body)


def widerruf(root) -> str:
    p = provider(root)
    e = html.escape
    who = (f'{e(p["name"])}, {e(p["address"]).replace(chr(10), ", ")}, E-Mail: {e(p["email"])}'
           if complete(root) else "[Anbieter-Angaben folgen]")
    body = f"""<h2>Widerrufsrecht</h2>
<p>Sie haben das Recht, binnen vierzehn Tagen ohne Angabe von Gründen diesen Vertrag zu widerrufen. Die
Widerrufsfrist beträgt vierzehn Tage ab dem Tag des Vertragsabschlusses.</p>
<p>Um Ihr Widerrufsrecht auszuüben, müssen Sie uns ({who}) mittels einer eindeutigen Erklärung (z. B. eine
E-Mail) über Ihren Entschluss, diesen Vertrag zu widerrufen, informieren. Sie können dafür das beigefügte
Muster-Widerrufsformular verwenden, das jedoch nicht vorgeschrieben ist. Zur Wahrung der Widerrufsfrist reicht
es aus, dass Sie die Mitteilung über die Ausübung des Widerrufsrechts vor Ablauf der Widerrufsfrist absenden.</p>
<h2>Folgen des Widerrufs</h2>
<p>Wenn Sie diesen Vertrag widerrufen, haben wir Ihnen alle Zahlungen, die wir von Ihnen erhalten haben,
unverzüglich und spätestens binnen vierzehn Tagen ab dem Tag zurückzuzahlen, an dem die Mitteilung über Ihren
Widerruf dieses Vertrags bei uns eingegangen ist. Für diese Rückzahlung verwenden wir dasselbe
Zahlungsmittel, das Sie bei der ursprünglichen Transaktion eingesetzt haben, es sei denn, mit Ihnen wurde
ausdrücklich etwas anderes vereinbart; in keinem Fall werden Ihnen wegen dieser Rückzahlung Entgelte
berechnet.</p>
<p>Haben Sie verlangt, dass die Dienstleistung während der Widerrufsfrist beginnen soll, so haben Sie uns
einen angemessenen Betrag zu zahlen, der dem Anteil der bis zu dem Zeitpunkt, zu dem Sie uns von der Ausübung
des Widerrufsrechts hinsichtlich dieses Vertrags unterrichten, bereits erbrachten Dienstleistungen im Vergleich
zum Gesamtumfang der im Vertrag vorgesehenen Dienstleistungen entspricht.</p>
<h2>Erlöschen des Widerrufsrechts</h2>
<p>Das Widerrufsrecht erlischt bei einem Vertrag über die Erbringung von Dienstleistungen, wenn wir die
Dienstleistung vollständig erbracht haben und mit der Ausführung erst begonnen haben, nachdem Sie dazu Ihre
ausdrückliche Zustimmung gegeben haben und gleichzeitig Ihre Kenntnis davon bestätigt haben, dass Sie Ihr
Widerrufsrecht bei vollständiger Vertragserfüllung durch uns verlieren.</p>
<h2>Muster-Widerrufsformular</h2>
<div class="box">(Wenn Sie den Vertrag widerrufen wollen, dann füllen Sie bitte dieses Formular aus und senden
Sie es zurück.)<br><br>An: {who}<br><br>Hiermit widerrufe(n) ich/wir (*) den von mir/uns (*) abgeschlossenen
Vertrag über die Erbringung der folgenden Dienstleistung: YPA Premium<br>Bestellt am (*):<br>Name des/der
Verbraucher(s):<br>Anschrift des/der Verbraucher(s):<br>E-Mail-Adresse des Kontos:<br>Datum:<br><br>
(*) Unzutreffendes streichen.</div>"""
    return _page("Widerrufsbelehrung", body)
