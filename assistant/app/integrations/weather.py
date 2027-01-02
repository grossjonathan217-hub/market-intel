"""Wetter von Open-Meteo (kostenlos, ohne Anmeldung, ohne Schlüssel)."""
from __future__ import annotations

from datetime import date

import httpx

GEO = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"

WMO = {
    0: ("klar", "☀️"), 1: ("überwiegend klar", "🌤️"), 2: ("teils bewölkt", "⛅"), 3: ("bedeckt", "☁️"),
    45: ("Nebel", "🌫️"), 48: ("Reifnebel", "🌫️"),
    51: ("leichter Nieselregen", "🌦️"), 53: ("Nieselregen", "🌦️"), 55: ("starker Nieselregen", "🌧️"),
    56: ("gefrierender Niesel", "🧊"), 57: ("gefrierender Niesel", "🧊"),
    61: ("leichter Regen", "🌦️"), 63: ("Regen", "🌧️"), 65: ("starker Regen", "🌧️"),
    66: ("gefrierender Regen", "🧊"), 67: ("gefrierender Regen", "🧊"),
    71: ("leichter Schneefall", "🌨️"), 73: ("Schneefall", "🌨️"), 75: ("starker Schneefall", "❄️"),
    77: ("Schneegriesel", "🌨️"), 80: ("Regenschauer", "🌦️"), 81: ("Regenschauer", "🌧️"),
    82: ("heftige Schauer", "⛈️"), 85: ("Schneeschauer", "🌨️"), 86: ("starke Schneeschauer", "❄️"),
    95: ("Gewitter", "⛈️"), 96: ("Gewitter mit Hagel", "⛈️"), 99: ("Gewitter mit Hagel", "⛈️"),
}
SNOW = {71, 73, 75, 77, 85, 86}
NIGHT = {0: "🌙", 1: "🌙", 2: "☁️"}  # nachts kein Sonnen-Symbol


def sky(code, day: bool = True) -> str:
    """Wetterlage für den Hintergrund der Wetter-Seite."""
    if code in (95, 96, 99, 82):
        return "gewitter"
    if code in SNOW or code in ICE:
        return "schnee"
    if code in (45, 48):
        return "nebel"
    if code is not None and code >= 51:
        return "regen"
    if code == 3:
        return "wolken"
    if not day:
        return "nacht"
    return "sonne" if code in (0, 1) else "teils"
ICE = {56, 57, 66, 67}


def tips(day: dict) -> list[str]:
    """Praktische Tipps für einen Tag (Schirm, Jacke, Glätte …)."""
    out = []
    prob, rain, code = day.get("rain_prob") or 0, day.get("rain_mm") or 0, day.get("code")
    tmin, tmax = day.get("tmin"), day.get("tmax")
    if code in SNOW:
        out.append("Schnee ❄️ – warme, rutschfeste Schuhe")
    elif prob >= 60 or rain >= 2:
        out.append("Nimm einen Schirm mit ☔")
    elif prob >= 30:
        out.append("Vielleicht einen Schirm einpacken 🌂")
    if code in ICE or (tmin is not None and tmin <= 0 and (prob >= 40 or rain > 0)):
        out.append("Glättegefahr – vorsichtig auf dem Weg 🧊")
    if tmax is not None:
        if tmax <= 2:
            out.append("Richtig kalt – Mütze, Schal & Handschuhe 🧤")
        elif tmax < 8:
            out.append("Warme Jacke anziehen 🧥")
        elif tmax < 15:
            out.append("Jacke mitnehmen")
        elif tmax >= 28:
            out.append("Heiß – viel trinken 💧")
    if (day.get("uv") or 0) >= 6:
        out.append("Sonnencreme nicht vergessen 🧴")
    if (day.get("wind") or 0) >= 50:
        out.append("Starker Wind 💨")
    return out


def format_day(day: dict, label: str = "Heute", with_tips: bool = True) -> str:
    text, icon = WMO.get(day.get("code"), ("", "🌡️"))
    line = (f"{icon} *{label}:* {text}, {round(day['tmin'])}° bis {round(day['tmax'])}°C, "
            f"Regen {day.get('rain_prob') or 0} %")
    t = tips(day) if with_tips else []
    return line + (("\n💡 " + " · ".join(t)) if t else "")


def parse_forecast(data: dict) -> list[dict]:
    d = data.get("daily", {})
    days = []
    for i, day in enumerate(d.get("time", [])):
        def g(k):
            v = d.get(k)
            return v[i] if v and i < len(v) else None
        days.append({"date": date.fromisoformat(day), "code": g("weather_code"), "tmin": g("temperature_2m_min"),
                     "tmax": g("temperature_2m_max"), "rain_prob": g("precipitation_probability_max"),
                     "rain_mm": g("precipitation_sum"), "wind": g("wind_speed_10m_max"), "uv": g("uv_index_max"),
                     "sunrise": g("sunrise"), "sunset": g("sunset")})
    return days


class Weather:
    def __init__(self, city: str, tz_name: str, store=None, client: httpx.AsyncClient | None = None):
        self.city, self.tz_name, self.store = city, tz_name, store
        self.client = client or httpx.AsyncClient(timeout=15)

    @property
    def configured(self) -> bool:
        return bool(self.city)

    async def locate(self, city: str | None = None) -> dict:
        city = (city or self.city).strip()
        if not city:
            raise RuntimeError("Kein Ort eingerichtet (HOME_CITY) – nenn mir eine Stadt.")
        key = f"geo:{city.lower()}"
        if self.store is not None and (cached := self.store.get(key)):
            return cached
        r = await self.client.get(GEO, params={"name": city, "count": 1, "language": "de"})
        r.raise_for_status()
        res = (r.json().get("results") or [])
        if not res:
            raise ValueError(f"Ort '{city}' nicht gefunden")
        loc = {"lat": res[0]["latitude"], "lon": res[0]["longitude"], "name": res[0].get("name", city)}
        if self.store is not None:
            self.store.set(key, loc)
        return loc

    async def forecast(self, city: str | None = None, days: int = 3) -> tuple[str, list[dict]]:
        loc = await self.locate(city)
        r = await self.client.get(FORECAST, params={
            "latitude": loc["lat"], "longitude": loc["lon"], "timezone": self.tz_name,
            "forecast_days": max(1, min(int(days), 7)),
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                     "precipitation_sum,wind_speed_10m_max,uv_index_max,sunrise,sunset",
        })
        r.raise_for_status()
        return loc["name"], parse_forecast(r.json())

    async def overview(self) -> dict:
        """Für die Seite „Wetter“: jetzt, die nächsten 12 Stunden und 5 Tage – ein einziger Abruf."""
        loc = await self.locate()
        return await self.overview_at(loc["lat"], loc["lon"], loc["name"])

    async def search(self, q: str, n: int = 6) -> list[dict]:
        """Orte für die Wetter-Suche (Lupe)."""
        r = await self.client.get(GEO, params={"name": q, "count": n, "language": "de"})
        r.raise_for_status()
        return [{"name": x.get("name", ""), "region": ", ".join(v for v in (x.get("admin1"), x.get("country")) if v),
                 "lat": round(x["latitude"], 3), "lon": round(x["longitude"], 3)} for x in (r.json().get("results") or [])]

    async def overview_at(self, lat: float, lon: float, name: str) -> dict:
        r = await self.client.get(FORECAST, params={
            "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 5,
            "current": "temperature_2m,apparent_temperature,weather_code,is_day",
            "hourly": "temperature_2m,weather_code,precipitation_probability,is_day",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                     "precipitation_sum,wind_speed_10m_max,uv_index_max,sunrise,sunset",
        })
        r.raise_for_status()
        return build_overview(name, r.json())


def build_overview(name: str, data: dict) -> dict:
    cur = data.get("current") or {}
    days = parse_forecast(data)
    code = cur.get("weather_code")
    txt, icon = WMO.get(code, ("", "🌡️"))
    day = cur.get("is_day", 1) != 0
    if not day and code in NIGHT:
        icon = NIGHT[code]
    now_iso = (cur.get("time") or "")[:13]
    H = data.get("hourly") or {}
    hours, rain_at = [], None
    for i, t in enumerate(H.get("time") or []):
        if t[:13] < now_iso:
            continue
        c = (H.get("weather_code") or [None])[i] if i < len(H.get("weather_code") or []) else None
        p = (H.get("precipitation_probability") or [0])[i] if i < len(H.get("precipitation_probability") or []) else 0
        temp = (H.get("temperature_2m") or [None])[i] if i < len(H.get("temperature_2m") or []) else None
        if len(hours) < 12:
            dark = i < len(H.get("is_day") or []) and H["is_day"][i] == 0
            hours.append({"t": t[11:13], "icon": NIGHT[c] if dark and c in NIGHT else WMO.get(c, ("", "🌡️"))[1], "temp": round(temp) if temp is not None else None,
                          "p": p or 0})
        if rain_at is None and len(hours) <= 12 and (p or 0) >= 50 and t[:10] == now_iso[:10]:
            rain_at = t[11:13]
    d0 = days[0] if days else {}
    rain = f"Regen ab {int(rain_at)} Uhr" if rain_at and rain_at != now_iso[11:13] else (
        "gerade Regen" if rain_at else f"Regen {d0.get('rain_prob') or 0} %")
    return {"ort": name, "now": round(cur["temperature_2m"]) if cur.get("temperature_2m") is not None else None,
            "feel": round(cur["apparent_temperature"]) if cur.get("apparent_temperature") is not None else None,
            "txt": txt, "icon": icon, "sky": sky(code, day), "rain": rain, "tips": tips(d0) if d0 else [],
            "hi": round(d0["tmax"]) if d0.get("tmax") is not None else None,
            "lo": round(d0["tmin"]) if d0.get("tmin") is not None else None,
            "hours": hours,
            "days": [{"date": x["date"].isoformat(), "icon": WMO.get(x.get("code"), ("", "🌡️"))[1],
                      "lo": round(x["tmin"]) if x.get("tmin") is not None else None,
                      "hi": round(x["tmax"]) if x.get("tmax") is not None else None,
                      "p": x.get("rain_prob") or 0} for x in days]}
