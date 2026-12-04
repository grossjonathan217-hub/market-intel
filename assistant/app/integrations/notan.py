"""Platzhalter für die Notan-App.

Sobald klar ist, wie Notan erreichbar ist (Web-Login, Export, Schnittstelle), wird hier
`sync_grade()` umgesetzt. Bis dahin speichert der Assistent Noten selbst (Tabelle `grades`)
und markiert sie als „noch nicht in Notan“.
"""
from __future__ import annotations


class Notan:
    configured = False

    async def sync_grade(self, grade: dict) -> bool:  # pragma: no cover – noch nicht verfügbar
        return False
