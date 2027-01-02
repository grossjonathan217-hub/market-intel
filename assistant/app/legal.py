"""Rechtstexte für Premium: Impressum, AGB, Widerrufsbelehrung (mit Muster-Widerrufsformular).

Die Anbieter-Angaben (Name, Anschrift, E-Mail, Kleinunternehmer ja/nein) trägt der Admin in der App ein.
Ohne vollständige Angaben bietet die App keine Bezahlung an.

Wichtig: Das sind sorgfältig erstellte VORLAGEN, keine Rechtsberatung. Vor dem echten Verkauf von
einer Anwältin/einem Anwalt oder einem Abmahnschutz-Dienst prüfen lassen.
"""
from __future__ import annotations

import html

KEY = "provider"   # {"name", "address", "email", "small_business": bool}
AGB_VERSION = "2027-01-02"

CSS = ("body{font-family:-apple-system,system-ui,sans-serif;max-width:44rem;margin:0 auto;padding:24px 18px;"
       "line-height:1.55;background:#f2f2f7;color:#111}@media(prefers-color-scheme:dark){body{background:#000;"
       "color:#f2f2f7}.box{background:#1c1c1e!important}}h1{font-size:26px}h2{font-size:18px;margin-top:26px}"
       ".box{background:#fff;border-radius:14px;padding:14px 18px;margin:14px 0}.muted{color:#636366;font-size:14px}@media(prefers-color-scheme:dark){.muted{color:#aeaeb2}}"
       "a{color:#0a84ff}input,textarea,button{box-sizing:border-box;max-width:100%;border-radius:10px;border:1px solid #8e8e93}")


def ai_openai() -> bool:
    """Läuft die KI gerade über OpenAI? Dann nennen alle Texte OpenAI statt Google."""
    try:
        from . import openai_ai
        return openai_ai.on()
    except Exception:  # noqa: BLE001
        return False


def ai_name() -> str:
    return "OpenAI GPT-5 mini" if ai_openai() else "Google Gemini"


def provider(root) -> dict:
    p = root.store.get(KEY) or {}
    return {"name": p.get("name", ""), "address": p.get("address", ""), "email": p.get("email", ""),
            "phone": p.get("phone", ""), "small_business": bool(p.get("small_business", True))}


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
            ' · <a href="/widerruf">Widerrufsbelehrung</a> · <a href="/datenschutz">Datenschutz</a>'
            ' · <a href="/kuendigen"><b>Verträge hier kündigen</b></a> · <a href="/widerrufen"><b>Vertrag widerrufen</b></a></p></body></html>')


def _who(root) -> str:
    p = provider(root)
    if not complete(root):
        return '<p class="muted">Die Anbieter-Angaben werden gerade eingetragen.</p>'
    e = html.escape
    return (f'<div class="box"><b>{e(p["name"])}</b><br>{e(p["address"]).replace(chr(10), "<br>")}<br>'
            f'E-Mail: <a href="mailto:{e(p["email"])}">{e(p["email"])}</a>'
            + (f'<br>Telefon: {e(p["phone"])}' if p.get("phone") else "") + '</div>')


def impressum(root) -> str:
    return _page("Impressum", "<h2>Angaben gemäß § 5 DDG</h2>" + _who(root) +
                 "<h2>Verantwortlich für den Inhalt</h2><p>Die oben genannte Person.</p>"
                 "<h2>Hinweis zur KI</h2><p>YPA ist ein KI-Assistent: Antworten im Chat werden von künstlicher "
                 "Intelligenz (" + ai_name() + ") automatisch erzeugt und können Fehler enthalten.</p>"
                 "<h2>Verbraucherstreitbeilegung</h2><p>Wir sind nicht bereit und nicht verpflichtet, an "
                 "Streitbeilegungsverfahren vor einer Verbraucherschlichtungsstelle teilzunehmen.</p>")


def agb(root) -> str:
    p = provider(root)
    name = html.escape(p["name"] or "der Anbieter")
    body = f"""<p class="muted">Stand: {AGB_VERSION}</p>{_who(root)}
<h2>§ 1 Geltungsbereich und Vertragspartner</h2>
<p>Diese Allgemeinen Geschäftsbedingungen gelten für die kostenpflichtigen Abonnements „YPA Premium“,
„YPA Familie“ und „YPA Familie Plus“ (zusammen „Familien-Abo“) sowie
„Schüler-Pro“, „Berufstätig-Pro“ und „Privat-Pro“ (zusammen „Pro“) der App „Your Personal Assistant“ (YPA).
Vertragspartner ist {name} (nachfolgend „Anbieter“).</p>
<h2>§ 2 Leistungen</h2>
<p>YPA Premium schaltet im eigenen Konto alle Funktionen des Assistenten frei und hebt das tägliche
Nachrichtenlimit auf. Pro erweitert das beim Konto gewählte kostenlose Modul (Schüler, Berufstätig oder Privat):
kein tägliches Nachrichtenlimit, ein leistungsstärkeres KI-Modell für schwierige Aufgaben,
Vorrang im E-Mail-Support vor Nutzern ohne Abonnement (aber nach Premium) sowie drei in der App beschriebene Zusatzfunktionen
des jeweiligen Moduls. Der Assistent nutzt künstliche Intelligenz ({ai_name()}). Antworten können
unvollständig oder falsch sein und ersetzen keine fachliche Beratung (z. B. medizinisch, rechtlich, finanziell).
Für Mängel gelten die gesetzlichen Rechte für digitale Produkte (§§ 327 ff. BGB); der Anbieter stellt die dafür
nötigen Aktualisierungen bereit.
Der Anbieter bemüht sich um eine hohe Verfügbarkeit, schuldet aber keine ununterbrochene Erreichbarkeit;
Wartung, Störungen bei Drittanbietern und höhere Gewalt bleiben vorbehalten.</p>
<p>Das Familien-Abo schaltet Premium für das Konto des Kunden (Hauptkonto) und bis zu drei (Familie) bzw. fünf
(Familie Plus) weitere Konten frei. Das Hauptkonto lädt weitere Personen über Einladungslinks ein; jeder Link gilt
für genau eine Anmeldung und ist danach verbraucht. Jedes Konto bleibt getrennt und privat – das Hauptkonto sieht
keine Inhalte der anderen Konten. Vertragspartner und Zahlungspflichtiger ist allein der Kunde des Hauptkontos.
Endet das Familien-Abo oder entfernt das Hauptkonto ein Mitglied, endet Premium für das betroffene Konto; seine
Daten bleiben erhalten.</p>
<h2>§ 2a Support und individuelle Einrichtungen</h2>
<p>Premium-Kunden können Wünsche, Vorschläge und Anfragen zu individuellen Einrichtungen direkt aus der App an
den Anbieter senden. Diese Anfragen werden vor Anfragen anderer Nutzer bearbeitet. Ziel ist eine erste Antwort
innerhalb von 30 Minuten; dies ist ein Serviceziel und keine garantierte Reaktionszeit (z. B. nachts, an Sonn-
und Feiertagen, bei Krankheit oder Urlaub kann es länger dauern). Ein Anspruch auf Umsetzung bestimmter
Einrichtungen oder Funktionen besteht nicht; der Anbieter prüft Machbarkeit, Sicherheit und Aufwand und teilt
das Ergebnis mit. Pro-Kunden und Nutzer ohne Abonnement erreichen den Support per E-Mail an die im Impressum
genannte Adresse. Anfragen von Pro-Kunden (erkennbar an der E-Mail-Adresse ihres Kontos) werden nach
Premium-Anfragen und vor Anfragen von Nutzern ohne Abonnement bearbeitet; eine bestimmte Antwortzeit ist damit
nicht verbunden.</p>
<h2>§ 3 Kostenloser Test</h2>
<p>Premium kann einmalig 7 Tage kostenlos getestet werden. Der Test endet automatisch und geht nicht von
selbst in ein kostenpflichtiges Abonnement über. Bestellt der Kunde während des Tests ausdrücklich das
Abonnement („Zahlungspflichtig abonnieren“), beginnt es am Ende des Tests; die erste Abbuchung (erster Monat)
erfolgt am letzten Testtag. Bis dahin kann er jederzeit kostenlos kündigen.</p>
<h2>§ 4 Vertragsschluss</h2>
<p>Die Darstellung von Premium und Pro in der App ist kein bindendes Angebot. Mit dem Klick auf „Zahlungspflichtig
abonnieren“ und der anschließenden Bestätigung der Zahlung bei PayPal gibt der Kunde ein verbindliches Angebot
ab. Der Vertrag kommt zustande, wenn das Abonnement in der App freigeschaltet wird.</p>
<h2>§ 5 Preise und Zahlung</h2>
<p>Premium kostet 20,00 € pro Monat oder als Jahresabo 213,60 € für 12 Monate, Familie 40,00 € pro Monat,
Familie Plus 50,00 € pro Monat, Pro 10,00 € pro Monat; eine Einrichtungsgebühr fällt nicht an. Wer in der App
das Modul „Schüler“ nutzt, zahlt für Pro und Premium 30 % weniger (Pro 7,00 € pro Monat, Premium 14,00 € pro Monat
oder 149,52 € für 12 Monate); für Familien-Abos gilt kein Schülerpreis. Beim Monatsabo wird der erste Monat
sofort fällig, danach jeweils der Monatsbeitrag im Voraus für jeden weiteren Monat. Beim Jahresabo wird der
Betrag für 12 Monate sofort im Voraus fällig.
Wechselt der Kunde während eines laufenden Pro-Monats zu Premium, endet Pro sofort und der nicht genutzte Teil des
bezahlten Pro-Monats wird taggenau auf den ersten Premium-Monat angerechnet.
{html.escape(price_note(root))} Bezahlt wird über ein in der App hinterlegtes Zahlungsmittel (PayPal-Konto,
Visa oder Mastercard; abgewickelt über PayPal). Mit dem Abschluss ermächtigt der Kunde den Anbieter, den
Monatsbeitrag jeweils am Fälligkeitstag von seinem als Standard gewählten Zahlungsmittel abzubuchen. Beim
Hinterlegen wird zur Prüfung der Belastbarkeit kurz 1,00 € reserviert und sofort wieder freigegeben; dabei wird
nichts abgebucht. Schlägt eine Abbuchung fehl, wird das Abonnement pausiert und an bis zu drei Tagen erneut versucht;
danach endet das Abonnement.</p>
<h2>§ 6 Laufzeit und Kündigung</h2>
<p>Das Jahresabo läuft 12 Monate und endet danach automatisch, ohne dass es gekündigt werden muss; es verlängert
sich nicht von selbst. Der Anbieter erinnert den Kunden etwa 14 Tage vor dem Ende. Der Kunde kann es in den letzten
30 Tagen vorab um weitere 12 Monate verlängern, die nahtlos anschließen. Eine vorzeitige Kündigung des Jahresabos
ist möglich, beendet aber nur die Laufzeit nicht früher: Premium bleibt bis zum Ende der 12 Monate aktiv, und der
im Voraus gezahlte Betrag wird nach Ablauf der Widerrufsfrist nicht – auch nicht anteilig – erstattet, soweit
gesetzlich nichts anderes gilt.</p>
<p>Das Monatsabo läuft auf unbestimmte Zeit und ist jederzeit zum Ende des laufenden bezahlten Monats kündbar –
über die Schaltfläche „Verträge hier kündigen“ (auch ohne Anmeldung unter <a href="/kuendigen">/kuendigen</a>),
in der App im Profil oder per E-Mail an den Anbieter. Nach der
Kündigung bleibt das Abonnement bis zum Ende des bezahlten Monats aktiv; es erfolgt keine weitere Abbuchung.
Bereits gezahlte Beträge werden nicht anteilig erstattet, soweit
gesetzlich nichts anderes gilt. Das Recht zur außerordentlichen Kündigung bleibt unberührt.</p>
<h2>§ 7 Widerrufsrecht</h2>
<p>Verbrauchern steht ein gesetzliches Widerrufsrecht zu, siehe <a href="/widerruf">Widerrufsbelehrung</a>.
Der Widerruf kann auch über die Schaltfläche
„<a href="/widerrufen">Vertrag widerrufen</a>“ (in der App unter Profil → Rechtliches) erklärt werden.
Verlangt der Kunde ausdrücklich, dass die Leistung vor Ablauf der Widerrufsfrist beginnt, hat er im Fall des
Widerrufs Wertersatz für die bis dahin erbrachte Leistung zu zahlen; das Widerrufsrecht erlischt mit
vollständiger Vertragserfüllung.</p>
<h2>§ 8 Mindestalter</h2>
<p>Die App darf ab 16 Jahren genutzt werden.
Das kostenpflichtige Abonnement können nur volljährige Personen abschließen. Für Minderjährige schließt ein
Elternteil (Erziehungsberechtigter) das Abonnement über einen Link per E-Mail ab; Vertragspartner und Zahler ist
dann der Elternteil, die oder der Minderjährige nutzt die Leistungen. Kündigen kann der Elternteil jederzeit unter
„Verträge hier kündigen“ mit seiner E-Mail-Adresse und der Abo-Nummer.</p>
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
<p>Preiserhöhungen gelten für einen laufenden Vertrag nur, wenn der Kunde ihnen ausdrücklich zustimmt; sie werden
mindestens 30 Tage vorher in der App und per E-Mail angekündigt. Stimmt der Kunde nicht zu, läuft der Vertrag zum
bisherigen Preis weiter; beide Seiten können dann wie in § 6 kündigen.</p>
<p>Der Anbieter darf die App ändern, soweit es dafür einen triftigen Grund gibt (z. B. Sicherheit, neue Technik,
geänderte Gesetze oder Änderungen bei Drittanbietern wie der KI), dem Kunden keine zusätzlichen Kosten entstehen
und er klar informiert wird (§ 327r BGB). Beeinträchtigt eine Änderung die Nutzung mehr als nur unerheblich, wird
der Kunde rechtzeitig vorher per E-Mail informiert und kann den Vertrag innerhalb von 30 Tagen nach der Änderung
kostenlos beenden.</p>
<h2>§ 12a Vertragstext und Sprache</h2>
<p>Vertragssprache ist Deutsch. Vor dem Klick auf „Zahlungspflichtig abonnieren“ kann der Kunde seine Auswahl
prüfen und mit „Zurück“ korrigieren. Nach dem Abschluss erhält er eine Bestätigung mit den Vertragsdaten per
E-Mail. Diese AGB sind jederzeit unter <a href="/agb">/agb</a> abrufbar und können gespeichert oder gedruckt
werden.</p>
<h2>§ 13 Schlussbestimmungen</h2>
<p>Es gilt deutsches Recht unter Ausschluss des UN-Kaufrechts; zwingende Verbraucherschutzvorschriften des
Staates, in dem der Kunde seinen gewöhnlichen Aufenthalt hat, bleiben unberührt. Sollte eine Bestimmung
unwirksam sein, bleibt der Vertrag im Übrigen wirksam.</p>
<h2>§ 14 Streitbeilegung</h2>
<p>Der Anbieter ist nicht bereit und nicht verpflichtet, an Streitbeilegungsverfahren vor einer
Verbraucherschlichtungsstelle teilzunehmen.</p>"""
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
<p>Sie können Ihren Widerruf auch einfach über die Schaltfläche <a href="/widerrufen"><b>„Vertrag widerrufen“</b></a>
erklären (in der App unter Profil → Rechtliches). Wir bestätigen Ihnen den Eingang dann unverzüglich per E-Mail.</p>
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
Vertrag über die Erbringung der folgenden Dienstleistung: YPA-Abonnement (Premium, Pro, Familie oder Familie Plus)<br>Bestellt am (*):<br>Name des/der
Verbraucher(s):<br>Anschrift des/der Verbraucher(s):<br>E-Mail-Adresse des Kontos:<br>Datum:<br><br>
(*) Unzutreffendes streichen.</div>"""
    return _page("Widerrufsbelehrung", body)


PRIVACY_VERSION = "2027-01-02"

# Wohin Daten gehen – einmal in der App bestätigen. Kommt ein Empfänger dazu: DATA_ACK_VERSION erhöhen,
# dann fragt die App alle Nutzer erneut.
DATA_ACK_VERSION = "2026-12-16"
RECIPIENTS = [
    ("🖥️", "Oracle (Server in Frankfurt)", "Speichert dein Konto und deine Inhalte – als Auftragsverarbeiter."),
    ("✨", "Google Gemini (KI)", "Bekommt deine Nachrichten, den Gesprächsverlauf, Gemerktes und angehängte Dateien, "
                                "um zu antworten. Übermittlung auch in die USA (EU-US Data Privacy Framework)."),
    ("✉️", "Google Gmail (E-Mail-Versand)", "Verschickt E-Mails an dich, z. B. Codes und Bestätigungen."),
    ("💳", "PayPal (nur beim Bezahlen)", "Bekommt Zahlungsdaten erst, wenn du ein Abo abschließt oder ein "
                                        "Zahlungsmittel hinterlegst."),
    ("🔗", "Dienste, die du selbst verbindest", "Nur wenn du sie einschaltest, z. B. Stundenplan, Kalender oder "
                                               "E-Mail-Postfach."),
]

OPENAI_RECIPIENT = ("✨", "OpenAI (KI, GPT-5 mini)", "Bekommt deine Nachrichten, den Gesprächsverlauf, Gemerktes und "
                    "angehängte Dateien (auch Sprachaufnahmen), um zu antworten. Kein Training mit deinen Daten; "
                    "Übermittlung auch in die USA (EU-Standardvertragsklauseln).")


SEARCH_RECIPIENT = ("🔎", "Google (Internetsuche)", "Bekommt nur die Suchfrage, wenn YPA etwas im Internet nachschlägt "
                    "– ohne Gesprächsverlauf, Gemerktes oder Konto. Übermittlung auch in die USA "
                    "(EU-US Data Privacy Framework).")


def recipients() -> list[tuple[str, str, str]]:
    if not ai_openai():
        return RECIPIENTS
    out = [OPENAI_RECIPIENT if r[1].startswith("Google Gemini") else r for r in RECIPIENTS]
    return out[:2] + [SEARCH_RECIPIENT] + out[2:]


def ack_version() -> str:
    """Wechselt der KI-Anbieter, bestätigen alle Nutzer die Datenweitergabe neu
    (Endung „-suche“: Google-Internetsuche kam im OpenAI-Betrieb dazu)."""
    return DATA_ACK_VERSION + ("-openai-suche" if ai_openai() else "")


def _ai_section() -> str:
    if ai_openai():
        return """<h2>6. Künstliche Intelligenz (OpenAI)</h2>
<p>Um deine Nachrichten zu beantworten, werden der Nachrichtentext, der bisherige Gesprächsverlauf, gemerkte
Fakten und von dir angehängte Dateien (auch Sprachaufnahmen) an OpenAI übermittelt (OpenAI API, Modell GPT-5 mini;
OpenAI Ireland Ltd. bzw. OpenAI, L.L.C., USA) – als Auftragsverarbeiter nach Art. 28 DSGVO. OpenAI verwendet Daten
aus der API nicht zum Training seiner Modelle und speichert sie höchstens bis zu 30 Tage zur Erkennung von
Missbrauch. Die Übermittlung in die USA stützt sich auf EU-Standardvertragsklauseln. Rechtsgrundlage: Art. 6
Abs. 1 lit. b DSGVO. Die Antworten werden automatisch erzeugt und können Fehler enthalten. Es findet keine
automatisierte Entscheidung mit rechtlicher Wirkung im Sinne von Art. 22 DSGVO statt.</p>
<p><b>Internetsuche:</b> Muss YPA etwas im Internet nachschlagen (z. B. aktuelle Ereignisse), wird nur die
Suchfrage – ohne Gesprächsverlauf, gemerkte Fakten oder Kontodaten – vom Server an Google übermittelt (Google Gemini
API mit Google-Suche; Google Ireland Ltd. bzw. Google LLC, USA; EU-US Data Privacy Framework). Rechtsgrundlage:
Art. 6 Abs. 1 lit. b DSGVO.</p>"""
    return """<h2>6. Künstliche Intelligenz (Google Gemini)</h2>
<p>Um deine Nachrichten zu beantworten, werden der Nachrichtentext, der bisherige Gesprächsverlauf, gemerkte
Fakten und von dir angehängte Dateien an Google übermittelt (Google Gemini API; Google Ireland Ltd. bzw.
Google LLC, USA). Die Übermittlung in die USA stützt sich auf den Angemessenheitsbeschluss der EU-Kommission
(EU-US Data Privacy Framework), unter dem Google zertifiziert ist. Rechtsgrundlage: Art. 6 Abs. 1 lit. b
DSGVO. Die Antworten werden automatisch erzeugt und können Fehler enthalten. Es findet keine automatisierte
Entscheidung mit rechtlicher Wirkung im Sinne von Art. 22 DSGVO statt.</p>"""


MIN_AGE, PARENT_AGE, ADULT_AGE = 16, 16, 18  # ab 16 (OpenAI: unter 16 nur mit Zero Data Retention)
INACTIVE_MONTHS = 12


def datenschutz(root) -> str:
    """Datenschutzerklärung – Verantwortlicher kommt aus den Anbieter-Angaben im Admin-Konto."""
    body = f"""<p class="muted">Stand: {PRIVACY_VERSION}</p>
<h2>1. Verantwortlicher</h2>{_who(root)}
<p>Ein Datenschutzbeauftragter ist nicht bestellt (gesetzlich nicht erforderlich). Für alle Fragen zum
Datenschutz genügt eine E-Mail an die oben genannte Adresse.</p>

<h2>2. Kurz gesagt</h2>
<ul><li>Jedes Konto hat einen eigenen, getrennten Datentresor. Kein anderer Nutzer kann deine Daten sehen.</li>
<li>Der Betreiber liest keine Chats, To-dos oder Notizen; in der Verwaltung sieht er nur Name, E-Mail,
Registrierungs- und Nutzungsdatum, gewählte Nutzungsart und den Premium-Status.</li>
<li>Vor der Registrierung stellen wir ein paar freiwillige Kennenlern-Fragen (z. B. Ansprache, wofür du YPA nutzen
möchtest, wer bezahlen würde, wie du von uns erfahren hast). Daraus berechnen wir eine Tarif-Empfehlung und eine
interne Einschätzung, die nur der Betreiber sieht und die bestimmt, ob ein Konto sofort oder nach wenigen Minuten
freigeschaltet wird. Die gewählte Ansprache merkt sich dein Assistent, damit er dich richtig anspricht – du kannst
sie unter „Gemerktes“ jederzeit löschen. Die Antworten werden mit deinem Konto gelöscht.</li>
<li>Keine Werbung, kein Tracking, keine Analyse-Tools, kein Verkauf von Daten.</li>
<li>Deine Nachrichten werden zur Beantwortung an eine KI ({ai_name()}) geschickt.</li></ul>

<h2>3. Server (Hosting)</h2>
<p>Die App läuft auf einem Server von Oracle (Oracle Cloud Infrastructure) im Rechenzentrum
<b>Frankfurt am Main (Deutschland)</b>. Oracle verarbeitet die Daten als Auftragsverarbeiter nach Art. 28
DSGVO. Beim Aufruf werden technisch notwendige Verbindungsdaten (IP-Adresse, Zeitpunkt, Browser-Kennung)
kurzzeitig in Server-Protokollen verarbeitet, um den Dienst sicher zu betreiben (Art. 6 Abs. 1 lit. f DSGVO;
berechtigtes Interesse: Sicherheit und Missbrauchsabwehr). Die Verbindung ist verschlüsselt (HTTPS).</p>

<h2>4. Konto und Anmeldung</h2>
<p>Wir speichern Vorname, E-Mail-Adresse, Geburtsdatum, einen Passwort-Hash (nie das Passwort selbst),
die angemeldeten Geräte (Gerätetyp, zuletzt aktiv) und die gewählte Nutzungsart. Zweck: Bereitstellung
deines Kontos (Art. 6 Abs. 1 lit. b DSGVO). Das Geburtsdatum brauchen wir, um das Mindestalter, die
Zustimmung der Eltern und die Volljährigkeit für kostenpflichtige Abos zu prüfen (Art. 6 Abs. 1 lit. c und
lit. b DSGVO). Neue Konten bestätigt der Betreiber oder sie werden per Einladungscode freigeschaltet.</p>

<h3>Warteliste</h3>
<p>Auf der Warteliste speichern wir deine E-Mail-Adresse, freiwillig deinen Vornamen und wofür du YPA nutzen
möchtest, sowie den Zeitpunkt der Eintragung und Bestätigung. Wir nutzen das nur, um dir die Bestätigung und
später deinen Einladungscode zu schicken (Art. 6 Abs. 1 lit. a DSGVO, Einwilligung). Unbestätigte Einträge löschen
wir nach 30 Tagen, eingeladene 30 Tage nach der Einladung. Austragen kannst du dich jederzeit über den Link in
jeder E-Mail.</p>

<h3>E-Mails an dich</h3>
<p>E-Mails der App (z. B. Anmelde- und Rücksetz-Codes, Bestätigungen, Abo-Nachrichten, Warteliste) verschicken
wir über ein Postfach bei Google (Gmail, Google Ireland Ltd.). Dabei verarbeitet Google deine E-Mail-Adresse und den
Inhalt der E-Mail (Art. 6 Abs. 1 lit. b DSGVO; bei der Warteliste lit. a).</p>
<h3>Bestätigung der Datenweitergabe</h3>
<p>Beim ersten Öffnen der App (und erneut, wenn ein Empfänger dazukommt) zeigen wir dir, an welche Stellen
Daten gehen, und speichern deine Bestätigung mit Zeitpunkt und Version.</p>

<h2>5. Inhalte im Assistenten</h2>
<p>Chats, To-dos, Erinnerungen, Notizen, Listen, hochgeladene Dateien und das, was sich der Assistent über
dich merkt, liegen in deinem Datentresor auf dem Server (Art. 6 Abs. 1 lit. b DSGVO). Bitte gib keine
besonders sensiblen Daten (z. B. Gesundheitsdaten) ein, wenn das nicht nötig ist.</p>

{_ai_section()}

<h2>7. Dienste, die du selbst verbindest</h2>
<p>Nur wenn du es in der App einschaltest, greift der Assistent auf weitere Dienste zu, z. B. deinen
Stundenplan (WebUntis, Untis GmbH, Österreich), dein E-Mail-Postfach (Gmail, Google Ireland Ltd.) oder deinen
Kalender (iCloud, Apple Distribution International Ltd., Irland). Deine Zugangsdaten werden
verschlüsselt in deinem Tresor gespeichert und nur für den Abruf verwendet. Rechtsgrundlage ist deine
Einwilligung (Art. 6 Abs. 1 lit. a DSGVO), die du jederzeit durch Ausschalten widerrufen kannst.</p>

<h2>8. Weitere Abrufe ohne Kontodaten</h2>
<p>Für Wetter, Orte, Bus und Bahn, Wechselkurse, Nachrichten und Aktienkurse fragt der Server öffentliche
Dienste ab (Open-Meteo, OpenStreetMap/Nominatim, Transitous, db.transport.rest, Frankfurter, Wikipedia,
Google News, tagesschau.de, Yahoo Finance, OpenLigaDB für Fußball-Ergebnisse). Dabei wird nur die Anfrage selbst (z. B. Ort oder Haltestelle) vom Server aus gesendet – nicht dein
Name, deine E-Mail oder deine IP-Adresse.
Wenn du es in der App erlaubst, schickt dein Gerät deinen Standort (auf etwa 1 km gerundet) an den Server – beim
Öffnen von „Heute“ und des Wetters, damit er das Wetter und den Ortsnamen abruft, und bei Chat-Nachrichten, die nach
dem Ort fragen (z. B. „Wetter“, „hier“, „in der Nähe“, „wie komme ich nach …“). Bei „A nach B“ schickt es ihn auf etwa
100 m gerundet; der Server fragt damit beim Fahrplandienst die nächste Haltestelle und deine Verbindung ab. Bei solchen
Chat-Nachrichten geht der
gerundete Standort mit dem Ortsnamen zusammen mit der Nachricht an den KI-Anbieter (siehe „Künstliche Intelligenz“),
nur für diese eine Antwort. Auf dem Server wird der Standort nicht gespeichert und steht nicht im Chatverlauf. Damit
du nicht bei jeder Funktion neu gefragt wirst, merkt sich nur dein Gerät die letzte Position (auf etwa 100 m gerundet,
verwendet wird sie höchstens 1 Stunde lang). Solange du Heute, Wetter oder „A nach B“ geöffnet hast, wird sie etwa alle
2 Minuten aktualisiert. Du wählst beim ersten Mal „Immer erlauben“, „Nur dieses Mal“ oder „Nicht erlauben“ und
kannst das unter Ich › Datenschutz & Konto › Standort oder im Wetter unter „Orte“ (Lupe) jederzeit ändern. Selbst hinzugefügte Orte liegen in deinem Tresor.</p>
<p>Die Finanz-Übersicht (Premium) – Kontostand, Sparkonten, Buchungen – liegt nur in deinem Tresor; es gibt keine Verbindung
zu einer Bank. Schickst du ein Foto eines Belegs oder einen Screenshot einer Überweisung, wird das Bild wie jede
Chat-Nachricht von der KI (Google Gemini) ausgelesen. Artikelpreise aus deinen Belegen merkt sich die App
in deinem Tresor, um Preise zu schätzen. Tippst du bei einer Wunschliste auf „Assistent fragen“, sucht die KI im
Hintergrund im Internet nach Preisen; dafür werden nur die Namen der Wünsche verwendet.</p>

<h2>9. Bezahlung (Premium)</h2>
<p>Zahlungen wickelt PayPal (Europe) S.à r.l. et Cie, S.C.A., Luxemburg, ab – als eigener Verantwortlicher.
Kartendaten gibst du nur bei PayPal ein; wir erhalten sie nie. Hinterlegst du ein Zahlungsmittel, speichert
PayPal es für uns; wir speichern nur eine Kennung, die Kartenmarke, die letzten 4 Ziffern und das Ablaufdatum
bzw. deine PayPal-E-Mail-Adresse und ob es belastbar ist. Entfernst du ein Zahlungsmittel oder löschst dein
Konto, wird es auch bei PayPal gelöscht. Wir speichern außerdem die Vertragsnummer, den Status, den
bezahlten Zeitraum, die Abbuchungen und einen Nachweis deiner Zustimmungen (Zeitpunkt, Wortlaut, gekürzter Hash der
IP-Adresse) – zur Vertragserfüllung und um Rechtsansprüche nachweisen zu können (Art. 6 Abs. 1 lit. b, c und
f DSGVO). Erst wenn du bezahlst oder ein Zahlungsmittel hinterlegst, lädt die App Bausteine von PayPal; dabei erhält PayPal technisch bedingt deine IP-Adresse und Geräteangaben. Vorher wird nichts von PayPal geladen. Es gilt zusätzlich die Datenschutzerklärung von PayPal.</p>

<h3>Sprache und Stimme</h3>
<p>Sprichst du mit YPA (Gesprächsmodus oder Sprachnachricht), wird die Aufnahme zur Beantwortung an {ai_name()}
geschickt (wie eine angehängte Datei, siehe Nr. 6). Nutzt du das Mikrofon in der Suchleiste, erkennt die
Spracherkennung deines Browsers bzw. Geräts den Text (z. B. Apple oder Google, je nach Gerät); YPA erhält nur
den erkannten Text. Mikrofon-Zugriff gibt es nur nach deiner Erlaubnis.</p>

<h3>Geteilte Listen und Familien-Abo</h3>
<p>Teilst du eine Liste, sehen alle eingeladenen Mitglieder deren Inhalt sowie die Vornamen der Mitglieder. Beim
Familien-Abo sieht das Hauptkonto nur, welche Konten dazugehören (Vorname, E-Mail), aber keine Inhalte.</p>

<h2>10. Mitteilungen (Push)</h2>
<p>Schaltest du Mitteilungen ein, wird eine Geräte-Adresse gespeichert. Die Zustellung läuft über den
Push-Dienst deines Geräts bzw. Browsers (z. B. Apple). Der Inhalt ist verschlüsselt. Ausschalten jederzeit in
den Einstellungen (Art. 6 Abs. 1 lit. a DSGVO).</p>

<h2>10a. Newsletter (E-Mail)</h2>
<p>Den Newsletter (Tipps und neue Funktionen, etwa einmal im Monat) bekommst du nur, wenn du ausdrücklich zustimmst –
per Häkchen bei der Anmeldung, im Profil oder im Hinweis in der App. Deine E-Mail-Adresse ist dabei bestätigt
(Code bei der Anmeldung oder Bestätigungs-Link). Gespeichert werden Zeitpunkt und Weg der Zustimmung als Nachweis.
Verschickt wird über den Mail-Server unseres Hosters. Es gibt keine Öffnungs- oder Klick-Messung. Abmelden geht
jederzeit mit dem Link in jeder Mail oder im Profil; danach bekommst du keinen Newsletter mehr. Mit dem Konto werden
auch diese Angaben gelöscht (Art. 6 Abs. 1 lit. a DSGVO).</p>

<h2>11. Nachrichten an den Entwickler und Fehlerberichte</h2>
<p>Was du über „Nachricht ans Entwickler-Team“ schickst (Text, Screenshots), sieht nur der Betreiber. Der
Betreiber wird darüber per Telegram (Telegram FZ-LLC, Dubai) benachrichtigt – ohne deinen Namen und ohne
Inhalte. Technische Fehler werden ohne persönliche Inhalte (Namen, E-Mails und Texte werden entfernt) zur
Fehlerbehebung als Eintrag in einem Projekt bei GitHub (GitHub Inc., USA) erfasst (Art. 6 Abs. 1 lit. f DSGVO).
Diese Einträge enthalten nur den technischen Fehler (Programmstelle und Fehlermeldung), keine Daten, die auf dich
schließen lassen.</p>

<h2>12. Cookies und Speicher im Browser</h2>
<p>Wir setzen nur ein technisch notwendiges Anmelde-Cookie und speichern App-Einstellungen (z. B. Design)
im Speicher deines Browsers. Damit Seiten sofort erscheinen, merkt sich dein Gerät dort außerdem den zuletzt geladenen Stand
(z. B. Termine, Listen, Mitschriften-Übersicht, Finanzen); beim Abmelden wird er gelöscht. Keine Werbe- oder Tracking-Cookies, daher kein Cookie-Banner
(§ 25 Abs. 2 TDDDG).</p>

<h2>13. Kinder und Jugendliche</h2>
<p>YPA darf ab {MIN_AGE} Jahren genutzt werden. Konten von Personen unter {MIN_AGE} Jahren, die vor dieser Regel
angelegt wurden, ruhen bis zum {MIN_AGE}. Geburtstag: Es gehen keine Daten an die KI; die Daten können jederzeit
heruntergeladen oder gelöscht werden. Früher gegebene Zustimmungen von Eltern (Name, E-Mail, Zeitpunkt) bewahren wir
als Nachweis auf, bis das Konto gelöscht wird. Bei Konten unter 18 Jahren speichern wir die bei der Anmeldung
angegebene E-Mail-Adresse eines Elternteils (Art. 6 Abs. 1 lit. b und f DSGVO): Der Elternteil bekommt eine kurze
Info über das Konto und – nur wenn das Kind es anfordert – einen Link, um ein Abo abzuschließen und zu bezahlen.
Schließt ein Elternteil ein Abo ab (bezahlt wird dann nur über PayPal, weil es PayPal-Konten erst ab 18 gibt),
speichern wir Name, E-Mail, die Adresse des PayPal-Kontos, Zeitpunkt und Zustimmung als Vertragsnachweis
(Aufbewahrung wie bei Zahlungen). Kostenpflichtige Abos schließen nur Volljährige ab.</p>

<h2>14. Wie lange wir speichern</h2>
<ul><li>Inhalte und Konto: bis du sie bzw. dein Konto löschst.</li>
<li>Konten, die {INACTIVE_MONTHS} Monate nicht genutzt wurden, werden nach vorheriger Mitteilung automatisch
gelöscht.</li>
<li>Datensicherungen werden nach spätestens 7 Tagen überschrieben.</li>
<li>Zahlungs- und Abrechnungsdaten: 10 Jahre (steuerliche Aufbewahrungspflicht, § 147 AO, § 257 HGB);
Nachweise über Zustimmungen und Kündigungen: bis zum Ablauf der Verjährung (in der Regel 3 Jahre nach
Vertragsende).</li></ul>

<h2>15. Deine Rechte</h2>
<p>Du hast das Recht auf Auskunft (Art. 15), Berichtigung (Art. 16), Löschung (Art. 17), Einschränkung
(Art. 18), Datenübertragbarkeit (Art. 20) und Widerspruch (Art. 21 DSGVO) sowie das Recht, eine Einwilligung
jederzeit für die Zukunft zu widerrufen. In der App kannst du im Profil → Datenschutz alle deine Daten
herunterladen und dein Konto mit allen Daten sofort löschen. Du kannst dich außerdem bei einer
Datenschutz-Aufsichtsbehörde beschweren, z. B. bei der Behörde deines Bundeslandes.</p>
<div class="box"><b>Widerspruchsrecht (Art. 21 DSGVO):</b> Verarbeiten wir Daten auf Grundlage eines berechtigten
Interesses (Art. 6 Abs. 1 lit. f DSGVO, z. B. Server-Protokolle, Fehlerberichte), kannst du dem aus Gründen, die
sich aus deiner besonderen Situation ergeben, jederzeit widersprechen – eine E-Mail an die oben genannte Adresse
genügt.</div>
<p>Ohne E-Mail-Adresse, Passwort und Geburtsdatum können wir kein Konto anlegen; alle anderen Angaben sind
freiwillig.</p>

<h2>16. Sicherheit</h2>
<p>Verschlüsselte Verbindung (HTTPS), Passwörter nur als Hash, Zugangsdaten zu anderen Diensten
verschlüsselt, getrennte Datentresore je Konto, Schutz vor zu vielen Anmeldeversuchen.</p>

<h2>17. Übersicht: alle eingesetzten Dienste</h2>
<ul><li><b>Immer:</b> Oracle Cloud (Server, Frankfurt) · {ai_name()} (KI){' · Google (Internetsuche, nur die Suchfrage)' if ai_openai() else ''} · Google Gmail (E-Mails der App)</li>
<li><b>Nur wenn du es nutzt:</b> PayPal (Bezahlung) · Push-Dienst deines Geräts (Apple, Google oder Mozilla) ·
Spracherkennung deines Browsers · WebUntis · Gmail-Postfach · iCloud-Kalender</li>
<li><b>Ohne deine Kontodaten, nur vom Server:</b> Open-Meteo · OpenStreetMap/Nominatim · Transitous ·
db.transport.rest · Frankfurter · Wikipedia · Google News · tagesschau.de · Yahoo Finance · OpenLigaDB (Fußball)</li>
<li><b>Nur für den Betreiber:</b> Telegram (Hinweise ohne Inhalte) · GitHub (Fehlerberichte ohne persönliche
Daten, Programmcode)</li>
<li><b>Nicht eingesetzt:</b> Analyse- oder Tracking-Tools, Werbenetzwerke, Social-Media-Plugins, externe
Schriftarten (z. B. Google Fonts) oder Inhalte von fremden Servern (CDN). Schriften kommen von deinem Gerät.
Ein Link zu Chefkoch öffnet sich nur, wenn du ihn antippst.</li></ul>

<h2>18. Änderungen</h2>
<p>Ändert sich die Verarbeitung, passen wir diese Erklärung an und weisen in der App darauf hin.</p>"""
    return _page("Datenschutzerklärung", body)
