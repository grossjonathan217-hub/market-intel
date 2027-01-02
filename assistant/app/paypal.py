"""PayPal-Abo für Premium: Kunden zahlen mit PayPal oder Kredit-/Debitkarte, das Geld landet auf dem
PayPal-Geschäftskonto des Admins.

Ablauf
- Admin trägt in der App Client-ID und Secret seiner PayPal-REST-App ein (developer.paypal.com).
  Der Server legt damit einmal ein Produkt und einen Abo-Plan an: 50 € Einrichtung + 20 € pro Monat.
- Kunde stimmt AGB, Widerrufsverzicht und Volljährigkeit zu, bezahlt über die PayPal-Knöpfe in der App.
- Der Server prüft das Abo direkt bei PayPal (Status, Plan, Kundenkennung) und schaltet Premium bis zum
  nächsten Abbuchungstag frei. Läuft der Zeitraum ab, fragt der Server PayPal erneut (Verlängerung,
  Kündigung, fehlgeschlagene Zahlung).
- Kündigen geht in der App („Verträge hier kündigen“) und wirkt zum Ende des bezahlten Zeitraums.

Die Zugangsdaten liegen verschlüsselt im Speicher des Besitzers, nie im Browser (nur die öffentliche
Client-ID geht an die App, wie von PayPal vorgesehen).
"""
from __future__ import annotations

import base64
import logging
from datetime import date

import httpx

log = logging.getLogger(__name__)

KEY = "paypal"  # im Speicher des Besitzers: {"client_id", "secret" (verschlüsselt), "mode", "product_id", "plan_id"}
BASES = {"live": "https://api-m.paypal.com", "sandbox": "https://api-m.sandbox.paypal.com"}
SETUP_FEE = "0.00"      # keine Einrichtungsgebühr mehr (nur noch für alte PayPal-Abos)
PRO_MONTHLY = "10.00"
MONTHLY = "20.00"
YEARLY = "213.60"        # Pro-Jahresabo: 12 × 20 € minus 11 %, endet nach 12 Monaten von selbst
STUDENT_OFF = 0.30       # Schülerpreis: 30 % weniger (Modul „Schüler“) – auch aufs Jahresabo


def price(plan: str, cycle: str = "monat", schueler: bool = False) -> str:
    """Preis für Pro/Premium: monatlich oder (nur Premium) jährlich, Schüler 30 % günstiger."""
    base = float(PRO_MONTHLY if plan == "pro" else YEARLY if cycle == "jahr" else MONTHLY)
    return f"{base * (1 - STUDENT_OFF) if schueler else base:.2f}"
CURRENCY = "EUR"
ACTIVE = {"ACTIVE"}
_client: httpx.AsyncClient | None = None


class PayPalError(Exception):
    pass


class PayPalDeclined(PayPalError):
    """Bank/PayPal lehnt die Belastung ab (Zahlungsmittel nicht belastbar)."""


DECLINE_WORDS = ("DECLINED", "INSTRUMENT_DECLINED", "PAYER_ACTION_REQUIRED", "TRANSACTION_REFUSED",
                 "CARD_EXPIRED", "INSUFFICIENT_FUNDS", "PAYER_CANNOT_PAY", "COMPLIANCE_VIOLATION",
                 "PAYMENT_DENIED", "MAX_NUMBER_OF_PAYMENT_ATTEMPTS_EXCEEDED")
CARD_BRANDS = {"VISA": "Visa", "MASTERCARD": "Mastercard"}


def _http() -> httpx.AsyncClient:
    global _client
    _client = _client or httpx.AsyncClient(timeout=20)
    return _client


def config(root) -> dict:
    return root.store.get(KEY) or {}


def secret(root) -> str:
    from .tenants import unseal
    return unseal(root.settings.data_dir, config(root).get("secret", ""))


def ready(root) -> bool:
    c = config(root)
    return bool(c.get("client_id") and c.get("secret") and c.get("plan_id"))


def _why(r) -> str:
    """Kurzer Grund aus PayPals Fehlerantwort (Name/Issue, keine Daten)."""
    try:
        j = r.json()
    except Exception:
        return ""
    if not isinstance(j, dict):
        return ""
    d = (j.get("details") or [{}])[0]
    why = (d.get("issue") if isinstance(d, dict) else "") or j.get("name") or j.get("error") or ""
    return f" ({str(why)[:60]})" if why else ""


async def _token(base: str, client_id: str, sec: str) -> str:
    auth = base64.b64encode(f"{client_id}:{sec}".encode()).decode()
    r = await _http().post(f"{base}/v1/oauth2/token", data={"grant_type": "client_credentials"},
                           headers={"Authorization": f"Basic {auth}"})
    if r.status_code in (401, 403):
        raise PayPalError("PayPal lehnt die Zugangsdaten ab – Client-ID und Secret prüfen (und Test/Live).")
    if r.status_code >= 300:
        raise PayPalError(f"PayPal antwortet mit Fehler {r.status_code}{_why(r)}.")
    return r.json()["access_token"]


async def _call(root, method: str, path: str, json: dict | None = None, creds: tuple | None = None,
                rid: str | None = None) -> dict:
    c = config(root)
    mode = (creds[2] if creds else c.get("mode")) or "sandbox"
    base = BASES.get(mode, BASES["sandbox"])
    cid, sec = (creds[0], creds[1]) if creds else (c.get("client_id", ""), secret(root))
    tok = await _token(base, cid, sec)
    r = await _http().request(method, f"{base}{path}", json=json,
                              headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json",
                                       "Prefer": "return=representation", **({"PayPal-Request-Id": rid} if rid else {})})
    if r.status_code == 404:
        raise PayPalError("Bei PayPal nicht gefunden.")
    if r.status_code == 422 and any(w in r.text for w in DECLINE_WORDS):
        log.info("PayPal lehnt Zahlungsmittel ab: %s", r.text[:300])
        raise PayPalDeclined("Das Zahlungsmittel wurde abgelehnt.")
    if r.status_code >= 300:
        log.warning("PayPal %s %s -> %s %s", method, path, r.status_code, r.text[:300])
        raise PayPalError(f"PayPal antwortet mit Fehler {r.status_code}{_why(r)}.")
    return r.json() if r.content else {}


async def connect(root, client_id: str, sec: str, mode: str) -> dict:
    """Zugangsdaten prüfen, Produkt und Abo-Plan anlegen, alles speichern."""
    from .tenants import seal
    mode = "live" if mode == "live" else "sandbox"
    creds = (client_id.strip(), sec.strip(), mode)
    product = await _call(root, "POST", "/v1/catalogs/products", {
        "name": "YPA Premium", "description": "Your Personal Assistant – Premium", "type": "SERVICE",
        "category": "SOFTWARE"}, creds=creds)
    plan = await _call(root, "POST", "/v1/billing/plans", {
        "product_id": product["id"], "name": "YPA Premium (20 € / Monat)",
        "description": "Alle Funktionen, kein Tageslimit. Monatlich kündbar.",
        "billing_cycles": [{"frequency": {"interval_unit": "MONTH", "interval_count": 1}, "tenure_type": "REGULAR",
                            "sequence": 1, "total_cycles": 0,
                            "pricing_scheme": {"fixed_price": {"value": MONTHLY, "currency_code": CURRENCY}}}],
        "payment_preferences": {"auto_bill_outstanding": True, "payment_failure_threshold": 1,
                                "setup_fee_failure_action": "CANCEL"}}, creds=creds)
    cfg = {"client_id": creds[0], "secret": seal(root.settings.data_dir, creds[1]), "mode": mode,
           "product_id": product["id"], "plan_id": plan["id"], "since": root.now().isoformat(timespec="minutes")}
    root.store.set(KEY, cfg)
    return public(root)


def public(root) -> dict:
    """Was die App sehen darf (kein Secret)."""
    c = config(root)
    return {"ready": ready(root), "client_id": c.get("client_id", ""), "mode": c.get("mode", "sandbox"),
            "plan_id": c.get("plan_id", "")}


async def subscription(root, sub_id: str) -> dict:
    return await _call(root, "GET", f"/v1/billing/subscriptions/{sub_id}")


async def cancel(root, sub_id: str, reason: str = "Vom Kunden in der App gekündigt") -> None:
    await _call(root, "POST", f"/v1/billing/subscriptions/{sub_id}/cancel", {"reason": reason[:120]})


def paid_until(sub: dict) -> str | None:
    """Bezahlt bis: nächster Abbuchungstag (der Tag selbst zählt noch dazu)."""
    nxt = ((sub.get("billing_info") or {}).get("next_billing_time") or "")[:10]
    if nxt:
        return nxt
    last = (((sub.get("billing_info") or {}).get("last_payment") or {}).get("time") or "")[:10]
    if last:  # gekündigt: bis einen Monat nach der letzten Zahlung
        d = date.fromisoformat(last)
        y, m = d.year + d.month // 12, d.month % 12 + 1
        import calendar
        return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1])).isoformat()
    return None


def is_ours(root, sub: dict, folder: str) -> bool:
    return sub.get("plan_id") == config(root).get("plan_id") and sub.get("custom_id") == folder


def stamp(root) -> str:
    return root.now().isoformat(timespec="seconds")


async def transactions(root, sub_id: str, since: str) -> list[dict]:
    """Abgeschlossene Zahlungen eines Abos seit einem Datum (JJJJ-MM-TT), neueste zuerst."""
    end = root.now().strftime("%Y-%m-%dT%H:%M:%SZ")
    r = await _call(root, "GET", f"/v1/billing/subscriptions/{sub_id}/transactions"
                                 f"?start_time={since}T00:00:00Z&end_time={end}")
    tx = [t for t in r.get("transactions", []) if t.get("status") == "COMPLETED"]
    return sorted(tx, key=lambda t: t.get("time", ""), reverse=True)


async def refund(root, transaction_id: str, amount: str) -> dict:
    return await _call(root, "POST", f"/v1/payments/sale/{transaction_id}/refund",
                       {"amount": {"total": amount, "currency": CURRENCY}})



# ---------------------------------------------------------------------------------------------------------------
# Hinterlegte Zahlungsmittel (PayPal Vault v3): PayPal-Konto oder Visa/Mastercard. Die App speichert nur die
# Kennung (Token), Kartenmarke, letzte 4 Ziffern, Ablaufdatum bzw. die PayPal-E-Mail – nie Kartennummern.
# ---------------------------------------------------------------------------------------------------------------

async def setup_token(root, kind: str, customer_id: str | None, return_url: str) -> str:
    ctx = {"return_url": return_url, "cancel_url": return_url, "brand_name": "YPA", "locale": "de-DE",
           "shipping_preference": "NO_SHIPPING"}
    if kind == "card":
        src = {"card": {"verification_method": "SCA_WHEN_REQUIRED", "experience_context": ctx}}
    else:
        src = {"paypal": {"description": "YPA Premium – monatliche Abbuchung", "usage_type": "MERCHANT",
                          "customer_type": "CONSUMER", "permit_multiple_payment_tokens": True,
                          "experience_context": ctx}}
    body = {"payment_source": src, **({"customer": {"id": customer_id}} if customer_id else {})}
    return (await _call(root, "POST", "/v3/vault/setup-tokens", body))["id"]


async def payment_token(root, setup_id: str) -> dict:
    """Aus dem bestätigten Einrichtungs-Token ein dauerhaftes Zahlungsmittel machen."""
    r = await _call(root, "POST", "/v3/vault/payment-tokens",
                    {"payment_source": {"token": {"id": setup_id, "type": "SETUP_TOKEN"}}})
    src = r.get("payment_source") or {}
    if "card" in src:
        c = src["card"]
        return {"id": r["id"], "customer": (r.get("customer") or {}).get("id"), "type": "card",
                "brand": (c.get("brand") or "").upper(), "last4": c.get("last_digits", ""), "expiry": c.get("expiry", "")}
    p = src.get("paypal") or {}
    return {"id": r["id"], "customer": (r.get("customer") or {}).get("id"), "type": "paypal",
            "email": p.get("email_address", "")}


async def delete_token(root, token_id: str) -> None:
    try:
        await _call(root, "DELETE", f"/v3/vault/payment-tokens/{token_id}")
    except PayPalError as e:
        log.info("Zahlungsmittel %s nicht gelöscht: %s", token_id, e)


def _source(kind: str, token_id: str, merchant: bool) -> dict:
    if kind == "card":
        return {"card": {"vault_id": token_id, "stored_credential": {
            "payment_initiator": "MERCHANT" if merchant else "CUSTOMER", "payment_type": "RECURRING",
            "usage": "SUBSEQUENT"}}}
    return {"paypal": {"vault_id": token_id}}


def _unit(amount: str, desc: str, custom_id: str, invoice: str) -> dict:
    return {"amount": {"currency_code": CURRENCY, "value": amount}, "description": desc[:127],
            "custom_id": custom_id[:127], "invoice_id": invoice[:127]}


async def charge(root, kind: str, token_id: str, amount: str, desc: str, custom_id: str, invoice: str,
                 merchant: bool) -> str:
    """Betrag sofort abbuchen. Gibt die Capture-ID zurück; PayPalDeclined, wenn nicht belastbar."""
    r = await _call(root, "POST", "/v2/checkout/orders", {
        "intent": "CAPTURE", "purchase_units": [_unit(amount, desc, custom_id, invoice)],
        "payment_source": _source(kind, token_id, merchant)}, rid=invoice)
    if r.get("status") in ("CREATED", "APPROVED"):
        r = await _call(root, "POST", f"/v2/checkout/orders/{r['id']}/capture", {}, rid=invoice + "-c")
    caps = ((r.get("purchase_units") or [{}])[0].get("payments") or {}).get("captures") or []
    if r.get("status") != "COMPLETED" or not caps or caps[0].get("status") not in ("COMPLETED", "PENDING"):
        raise PayPalDeclined("Die Abbuchung wurde abgelehnt.")
    return caps[0]["id"]


async def verify(root, kind: str, token_id: str, ref: str) -> bool:
    """Belastbar? 1 € reservieren und sofort wieder freigeben – es wird nichts abgebucht."""
    try:
        r = await _call(root, "POST", "/v2/checkout/orders", {
            "intent": "AUTHORIZE", "purchase_units": [_unit("1.00", "YPA – Prüfung des Zahlungsmittels (wird "
                                                                    "sofort freigegeben)", ref, ref)],
            "payment_source": _source(kind, token_id, False)}, rid=ref)
        if r.get("status") in ("CREATED", "APPROVED"):
            r = await _call(root, "POST", f"/v2/checkout/orders/{r['id']}/authorize", {}, rid=ref + "-a")
    except PayPalDeclined:
        return False
    auths = ((r.get("purchase_units") or [{}])[0].get("payments") or {}).get("authorizations") or []
    if not auths or auths[0].get("status") not in ("CREATED", "PENDING"):
        return False
    try:
        await _call(root, "POST", f"/v2/payments/authorizations/{auths[0]['id']}/void", {})
    except PayPalError as e:
        log.warning("Prüf-Reservierung %s nicht freigegeben (verfällt von selbst): %s", auths[0]["id"], e)
    return True


async def refund_capture(root, capture_id: str, amount: str) -> dict:
    return await _call(root, "POST", f"/v2/payments/captures/{capture_id}/refund",
                       {"amount": {"value": amount, "currency_code": CURRENCY}})
