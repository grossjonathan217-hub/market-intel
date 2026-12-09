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
SETUP_FEE = "50.00"
MONTHLY = "20.00"
CURRENCY = "EUR"
ACTIVE = {"ACTIVE"}
_client: httpx.AsyncClient | None = None


class PayPalError(Exception):
    pass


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


async def _token(base: str, client_id: str, sec: str) -> str:
    auth = base64.b64encode(f"{client_id}:{sec}".encode()).decode()
    r = await _http().post(f"{base}/v1/oauth2/token", data={"grant_type": "client_credentials"},
                           headers={"Authorization": f"Basic {auth}"})
    if r.status_code in (401, 403):
        raise PayPalError("PayPal lehnt die Zugangsdaten ab – Client-ID und Secret prüfen (und Test/Live).")
    if r.status_code >= 300:
        raise PayPalError(f"PayPal antwortet mit Fehler {r.status_code}.")
    return r.json()["access_token"]


async def _call(root, method: str, path: str, json: dict | None = None, creds: tuple | None = None) -> dict:
    c = config(root)
    mode = (creds[2] if creds else c.get("mode")) or "sandbox"
    base = BASES.get(mode, BASES["sandbox"])
    cid, sec = (creds[0], creds[1]) if creds else (c.get("client_id", ""), secret(root))
    tok = await _token(base, cid, sec)
    r = await _http().request(method, f"{base}{path}", json=json,
                              headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json",
                                       "Prefer": "return=representation"})
    if r.status_code == 404:
        raise PayPalError("Bei PayPal nicht gefunden.")
    if r.status_code >= 300:
        log.warning("PayPal %s %s -> %s %s", method, path, r.status_code, r.text[:300])
        raise PayPalError(f"PayPal antwortet mit Fehler {r.status_code}.")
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
        "product_id": product["id"], "name": "YPA Premium (50 € einmalig + 20 € / Monat)",
        "description": "Alle Funktionen, kein Tageslimit. Monatlich kündbar.",
        "billing_cycles": [{"frequency": {"interval_unit": "MONTH", "interval_count": 1}, "tenure_type": "REGULAR",
                            "sequence": 1, "total_cycles": 0,
                            "pricing_scheme": {"fixed_price": {"value": MONTHLY, "currency_code": CURRENCY}}}],
        "payment_preferences": {"auto_bill_outstanding": True, "payment_failure_threshold": 1,
                                "setup_fee": {"value": SETUP_FEE, "currency_code": CURRENCY},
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
