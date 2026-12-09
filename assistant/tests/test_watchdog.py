import asyncio
import time

from app import watchdog


def test_watchdog_restarts_only_when_loop_hangs(monkeypatch):
    monkeypatch.setattr(watchdog, "BEAT_EVERY", 0.05)
    exits = []

    async def run():
        task = watchdog.start(max_silence=0.4, exit_fn=exits.append)
        await asyncio.sleep(0.6)        # Schleife läuft normal -> kein Neustart
        assert exits == []
        time.sleep(0.8)                 # Schleife blockiert -> Wächter greift ein
        await asyncio.sleep(0.1)
        task.cancel()

    asyncio.run(run())
    assert exits == [1]


def test_guest_background_ai_shares_the_slots():
    from types import SimpleNamespace
    from app import load

    async def run():
        load.gate.__init__(1)
        order = []

        async def bg(name, svc):
            async with load.guest_slot(svc):
                order.append(name + "+")
                await asyncio.sleep(0.05)
                order.append(name + "-")
        guest, owner = SimpleNamespace(guest=True), SimpleNamespace(guest=False)
        await asyncio.gather(bg("a", guest), bg("b", guest), bg("admin", owner))
        assert order.index("a-") < order.index("b+")        # Nutzerkonten nacheinander (1 Platz)
        assert order.index("admin+") < order.index("a-")    # Admin wartet nie
        assert load.gate.waiting == 0 and load.level() in ("ok", "busy")  # kein „ausgelastet“ durch Hintergrund
        load.gate.__init__()
    asyncio.run(run())


def test_weekly_backup_reminder_for_admin(svc):
    import dataclasses
    from app import jobs
    svc.settings = dataclasses.replace(svc.settings, public_base_url="https://ypa.example.org")
    text = jobs.backup_reminder_text(svc)
    assert "ubuntu@ypa.example.org" in text and "`mkdir -p ~/ypa-backup" in text
    asyncio.run(jobs.job_backup_reminder(svc))
    texts = [r[0] for r in svc.store._exec("SELECT text FROM messages")]
    assert any("Wochen-Sicherung" in t for t in texts)
