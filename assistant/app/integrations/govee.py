"""Govee-Lampen über die offizielle Govee-Developer-API (funktioniert von überall, nicht nur im WLAN)."""
from __future__ import annotations

import uuid

import httpx

BASE = "https://openapi.api.govee.com/router/api/v1"

COLORS = {
    "rot": (255, 0, 0), "grün": (0, 255, 0), "gruen": (0, 255, 0), "blau": (0, 0, 255),
    "gelb": (255, 200, 0), "orange": (255, 120, 0), "lila": (150, 0, 255), "violett": (150, 0, 255),
    "pink": (255, 0, 150), "rosa": (255, 120, 180), "türkis": (0, 220, 200), "tuerkis": (0, 220, 200),
    "cyan": (0, 255, 255), "weiß": (255, 255, 255), "weiss": (255, 255, 255),
    "warmweiß": (255, 180, 100), "warmweiss": (255, 180, 100),
}


def parse_color(color: str) -> int:
    c = color.strip().lower()
    if c in COLORS:
        r, g, b = COLORS[c]
    elif c.startswith("#") and len(c) == 7:
        r, g, b = int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)
    else:
        raise ValueError(f"Unbekannte Farbe '{color}'. Möglich: {', '.join(sorted(COLORS))} oder #RRGGBB")
    return (r << 16) + (g << 8) + b


class GoveeOffline(RuntimeError):
    """Lampe ist nicht im WLAN – kein Programmfehler, nur Bescheid geben (kein Fehlerbericht)."""
    not_a_bug = True


class Govee:
    def __init__(self, api_key: str, client: httpx.AsyncClient | None = None):
        self.api_key = api_key
        self.client = client or httpx.AsyncClient(timeout=15)
        self._devices: list[dict] | None = None

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    @property
    def _headers(self) -> dict:
        return {"Govee-API-Key": self.api_key, "Content-Type": "application/json"}

    async def devices(self, refresh: bool = False) -> list[dict]:
        if self._devices is None or refresh:
            r = await self.client.get(f"{BASE}/user/devices", headers=self._headers)
            r.raise_for_status()
            data = r.json().get("data", [])
            self._devices = [d for d in data if "light" in d.get("type", "") or "light" in d.get("deviceName", "").lower()
                             or any(c.get("instance") == "powerSwitch" for c in d.get("capabilities", []))]
        return self._devices

    async def _select(self, name: str | None) -> list[dict]:
        devs = await self.devices()
        if not name or name.strip().lower() in ("alle", "all", "licht", "lichter", "lampen"):
            return devs
        n = name.strip().lower()
        match = [d for d in devs if n in d.get("deviceName", "").lower()]
        if not match:
            raise ValueError(f"Keine Lampe '{name}' gefunden. Vorhanden: {', '.join(d.get('deviceName', '?') for d in devs)}")
        return match

    async def _control(self, dev: dict, cap_type: str, instance: str, value) -> None:
        body = {"requestId": str(uuid.uuid4()), "payload": {
            "sku": dev["sku"], "device": dev["device"],
            "capability": {"type": cap_type, "instance": instance, "value": value},
        }}
        r = await self.client.post(f"{BASE}/device/control", json=body, headers=self._headers)
        r.raise_for_status()
        data = r.json()
        if data.get("code") not in (200, None):
            msg = str(data.get("msg") or data)
            raise (GoveeOffline if "offline" in msg.lower() else RuntimeError)(f"Govee: {msg}")

    async def control(self, name: str | None = None, power: bool | None = None, brightness: int | None = None,
                      color: str | None = None, color_temp_k: int | None = None) -> list[str]:
        devs = await self._select(name)
        rgb = parse_color(color) if color else None
        for d in devs:
            if power is not None:
                await self._control(d, "devices.capabilities.on_off", "powerSwitch", 1 if power else 0)
            if rgb is not None:
                await self._control(d, "devices.capabilities.color_setting", "colorRgb", rgb)
            if color_temp_k is not None:
                await self._control(d, "devices.capabilities.color_setting", "colorTemperatureK", int(color_temp_k))
            if brightness is not None:
                await self._control(d, "devices.capabilities.range", "brightness", max(1, min(100, int(brightness))))
        return [d.get("deviceName", d["device"]) for d in devs]

    async def power_states(self) -> list[dict]:
        """Name und An/Aus jeder Lampe (on=None, wenn die Lampe den Zustand nicht meldet)."""
        out = []
        for dev in await self.devices():
            on = None
            body = {"requestId": str(uuid.uuid4()), "payload": {"sku": dev["sku"], "device": dev["device"]}}
            try:
                r = await self.client.post(f"{BASE}/device/state", json=body, headers=self._headers)
                r.raise_for_status()
                for cap in (r.json().get("payload") or {}).get("capabilities") or []:
                    if cap.get("instance") == "powerSwitch":
                        on = bool((cap.get("state") or {}).get("value"))
            except Exception:  # noqa: BLE001
                pass
            out.append({"name": dev.get("deviceName", dev["device"]), "on": on})
        return out

    async def dynamic_scene(self, name: str | None, wanted: list[str]) -> list[str]:
        """Startet eine eingebaute Govee-Szene, deren Name einen der Begriffe enthält (z. B. 'Party').

        Gibt die Lampen zurück, bei denen es geklappt hat (leer = keine passende Szene gefunden)."""
        done = []
        for dev in await self._select(name):
            body = {"requestId": str(uuid.uuid4()), "payload": {"sku": dev["sku"], "device": dev["device"]}}
            try:
                r = await self.client.post(f"{BASE}/device/scenes", json=body, headers=self._headers)
                r.raise_for_status()
                caps = (r.json().get("payload") or {}).get("capabilities") or []
            except Exception:  # noqa: BLE001 – nicht jede Lampe kann Szenen
                continue
            for cap in caps:
                for opt in (cap.get("parameters") or {}).get("options") or []:
                    if any(w in str(opt.get("name", "")).lower() for w in wanted):
                        await self._control(dev, cap.get("type", "devices.capabilities.dynamic_scene"),
                                            cap.get("instance", "lightScene"), opt.get("value"))
                        done.append(dev.get("deviceName", dev["device"]))
                        break
                else:
                    continue
                break
        return done
