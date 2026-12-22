"""Kaufbeleg per E-Mail nach jedem Abo-Abschluss: Text + HTML, Abo-ID (zum Kündigen) hervorgehoben."""
from __future__ import annotations

import html as _h


def receipt(*, provider: dict, price_note: str, customer: str, name: str, pkg: str, sub_id: str, receipt_no: str,
            when: str, item: str, amount: str, method: str, next_txt: str, base_url: str = "",
            id_label: str = "Abo-ID") -> tuple[str, str, str]:
    """Liefert (Betreff, Text, HTML). amount z. B. "9,99" – "0,00" bei kostenlosem Upgrade."""
    base = (base_url or "").rstrip("/")
    cancel = ("in der App unter Profil → Rechtliches → „Verträge hier kündigen“"
              + (f" oder auf {base}/kuendigen" if base else ""))
    who = ", ".join(x for x in (provider.get("name", "").strip(), " ".join(provider.get("address", "").split())) if x)
    rows = [("Beleg-Nr.", receipt_no), ("Datum", when), ("Kunde", customer), ("Leistung", item),
            ("Betrag", f"{amount} €"), ("Zahlungsart", method)]
    subject = f"Kaufbeleg: YPA {pkg} – {id_label} {sub_id}"
    text = (f"Hallo {name},\n\ndanke für deinen Abschluss! YPA {pkg} ist aktiv.\n\n"
            f"DEINE {id_label.upper()} (ZUM KÜNDIGEN): {sub_id}\n\n"
            "KAUFBELEG\n" + "\n".join(f"{k}: {v}" for k, v in rows) + "\n"
            + (f"{next_txt}\n" if next_txt else "") + f"{price_note}\n"
            + (f"Anbieter: {who}" + (f" · {provider.get('email')}" if provider.get("email") else "") + "\n" if who else "")
            + f"\nBitte bewahre diese E-Mail auf: Zum Kündigen brauchst du die {id_label} und diese E-Mail-Adresse.\n"
            f"Kündigen jederzeit {cancel}.\n"
            + (f"AGB: {base}/agb · Widerrufsbelehrung: {base}/widerruf\n" if base else "")
            + "\nViele Grüße\nYPAssistant")
    e = _h.escape
    trs = "".join(f'<tr><td style="padding:6px 0;color:#5f6878">{e(k)}</td>'
                  f'<td style="padding:6px 0;text-align:right;font-weight:600">{e(v)}</td></tr>' for k, v in rows)
    links = (f'<p style="font-size:12px;color:#5f6878"><a href="{e(base)}/agb" style="color:#1a3aa8">AGB</a> · '
             f'<a href="{e(base)}/widerruf" style="color:#1a3aa8">Widerrufsbelehrung</a> · '
             f'<a href="{e(base)}/kuendigen" style="color:#1a3aa8">Kündigen</a></p>') if base else ""
    html = f"""<!DOCTYPE html><html lang="de"><body style="margin:0;background:#eef1f8;font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif;color:#0b1630">
<div style="max-width:560px;margin:0 auto;padding:24px 16px">
<div style="background:linear-gradient(135deg,#0b1f63,#2450d8);color:#fff;border-radius:18px 18px 0 0;padding:22px 24px">
<div style="font-size:13px;opacity:.8">Kaufbeleg</div><div style="font-size:22px;font-weight:700">YPA {e(pkg)} ist aktiv</div></div>
<div style="background:#fff;border-radius:0 0 18px 18px;padding:22px 24px">
<p>Hallo {e(name)},<br>danke für deinen Abschluss!</p>
<div style="border:2px solid #1a3aa8;border-radius:14px;padding:14px 16px;margin:16px 0;text-align:center">
<div style="font-size:13px;color:#5f6878">Deine {e(id_label)} – du brauchst sie zum Kündigen</div>
<div style="font-size:24px;font-weight:700;letter-spacing:1px;color:#1a3aa8;font-family:Menlo,Consolas,monospace">{e(sub_id)}</div></div>
<table style="width:100%;border-collapse:collapse;font-size:15px">{trs}</table>
{f'<p style="font-size:14px">{e(next_txt)}</p>' if next_txt else ''}
<p style="font-size:12px;color:#5f6878">{e(price_note)}{('<br>Anbieter: ' + e(who) + (' · ' + e(provider.get('email', '')) if provider.get('email') else '')) if who else ''}</p>
<p style="font-size:14px">Bitte bewahre diese E-Mail auf. Kündigen jederzeit {e(cancel)}.</p>
{links}<p>Viele Grüße<br>YPAssistant</p></div></div></body></html>"""
    return subject, text, html
