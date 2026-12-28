"""Tipp-Knöpfe an gespeicherten Nachrichten: '[[Knöpfe: A | B]]' am Ende – die App zeigt sie unter der letzten
Nachricht (auch bei Nachrichten, die YPA von selbst schickt, z. B. Erinnerungen)."""


def stored(text: str, buttons: list[str]) -> str:
    btns = [b.replace("|", "/").replace("]", "").strip() for b in buttons[:3] if b and b.strip()]
    return f"{text}\n[[Knöpfe: {' | '.join(btns)}]]" if btns else text
