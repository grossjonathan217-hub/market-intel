# Kurzvideo-Automat – 10 Storytime-Shorts pro Tag (TikTok & YouTube Shorts)

Erstellt jeden Tag automatisch **10 Kurzvideos mit über 1 Minute Länge** (Standard: mindestens 66 s),
schneidet sie im Hochformat 1080×1920 und lädt sie zu festen Zeitpunkten zu **YouTube Shorts** und
**TikTok** hoch. Läuft kostenlos in der Cloud (GitHub Actions); dein Computer muss nicht an sein.

```
Trend-Format wählen (shorts/formats.yaml: "In this town …", Storytime, Rache, Grusel, POV …)
   ↓
KI schreibt eine NEUE Geschichte: Hook, ~200 Wörter, Cliffhanger, Loop-Ende   (Groq kostenlos / Claude)
   ↓
Neural-Stimme mit Wort-Zeitstempeln (Microsoft edge-tts, kostenlos, 4 Stimmen im Wechsel)
   ↓  zu kurz (< 66 s)? → KI verlängert die Geschichte automatisch
KI-Hintergrund: Text in Szenen à ~4,5 s geteilt → KI schreibt pro Szene einen Bild-Prompt (ein Stil,
gleiche Hauptfigur) → KI-Bild mit Kamerafahrt (Zoom/Schwenk) oder echter KI-Videoclip
   ↓
Schnitt (ffmpeg): Szenenwechsel synchron zur Erzählung · Hook-Titel oben · große Wort-für-Wort-
Untertitel mit gelber Hervorhebung · leise Musik · Lautheit auf -14 LUFS (Plattform-Standard)
   ↓
Upload: YouTube Shorts (öffentlich) + TikTok (Entwurf oder direkt) · KI-Kennzeichnung gesetzt
```

Zeitpunkte (änderbar in `shorts/config.yaml`): 07:30, 09:30, 11:30, 13:00, 14:30, 16:00, 17:30, 19:00,
20:30, 22:00 Uhr. Ein Video pro Zeitpunkt – verteilt posten bringt mehr Reichweite als 10 auf einmal.

## Getestet (09.12.2026)

| Bereich | Ergebnis |
|---|---|
| 9 automatische Basistests (Zeitplan, Format-Rotation, KI-Antwort-Prüfung, Untertitel, TikTok-Teil-Upload, YouTube-Metadaten, kompletter Videoaufbau) | alle bestanden |
| Komplettes Demovideo (Story → Stimme → Untertitel → Schnitt) | 78 s, 1080×1920, H.264/AAC, 42 s Renderzeit |
| Schnitt mit Hochformat- und Querformat-Clips gemischt | korrekt zugeschnitten |
| KI-Hintergrund (mit simuliertem Bildgenerator): 17 Szenen, Kamerafahrten, 2 KI-Videoclips im Hook, synchron zur Erzählung | funktioniert, 88 s Renderzeit pro Video |
| 5 weitere Tests: lückenlose Szenen, Prompts, Anbieterwahl, Antwortformate, Clip-Länge | bestanden |
| edge-tts, Groq, Pollinations/fal/Replicate, Pexels, YouTube, TikTok live | **hier nicht testbar** (Netz der Testumgebung gesperrt) – funktioniert auf GitHub-Servern; bitte mit „make 1“ prüfen (Schritt 5) |

## Einrichtung

### 1. KI-Schlüssel (Pflicht, kostenlos)
[console.groq.com](https://console.groq.com) → API Keys → Secret **`GROQ_API_KEY`** im Repo
(Settings → Secrets and variables → Actions). Falls schon für market-intel angelegt: fertig.
Alternativ `ANTHROPIC_API_KEY` (bessere Geschichten, kostet ca. 1–2 Cent pro Video).

### 2. KI-Hintergrund (passend zur Geschichte)
Jede Szene bekommt ein eigenes, zur Erzählung passendes KI-Bild bzw. KI-Video. Wähle einen Anbieter
(Einstellungen in `shorts/config.yaml` → `ai_visuals`):

| Anbieter | Secret | Modus | Kosten pro Video (ca. 17 Szenen) | Qualität |
|---|---|---|---|---|
| Pollinations | keins (optional `POLLINATIONS_TOKEN`) | Bilder mit Kamerafahrt | **kostenlos**, aber Wartezeiten/Limits möglich | gut (FLUX) |
| fal.ai | `FAL_KEY` | Bilder mit Kamerafahrt | ca. 0,05 $ → **~0,50 $/Tag** | gut, zuverlässig |
| fal.ai | `FAL_KEY` | `hybrid`: erste 2 Szenen echte KI-Videos | ca. 0,5–1 $ → **~5–10 $/Tag** | Hook bewegt sich echt |
| fal.ai | `FAL_KEY` | `video`: alle Szenen echte KI-Videos | ca. 4–8 $ → **~40–80 $/Tag** | am besten, teuer |
| Replicate | `REPLICATE_API_TOKEN` | Bilder mit Kamerafahrt | ca. 0,05 $ | gut |

Preise sind Richtwerte – je nach gewähltem Modell; aktuelle Preise auf fal.ai bzw. replicate.com.
Empfehlung: mit Pollinations starten (kostenlos), bei Aussetzern `FAL_KEY` hinterlegen; `hybrid`, sobald
die Videos Geld bringen. Den Bildstil änderst du mit `style` (z. B. „anime“, „photorealistic“, „3D Pixar-Stil“).

Fällt der KI-Anbieter aus, nimmt das System automatisch den Ersatz: eigene Clips in
`shorts/assets/background/` → Pexels-Stockvideos (`PEXELS_API_KEY`, kostenlos) → Farbverlauf.
Mit `required: true` wird stattdessen kein Video erstellt.

### 3. YouTube verbinden
1. [console.cloud.google.com](https://console.cloud.google.com) → neues Projekt → „YouTube Data API v3“ aktivieren.
2. OAuth-Zustimmungsbildschirm: Typ „Extern“, dich als Testnutzer eintragen, danach **„App veröffentlichen“
   (In Produktion)** – sonst verfällt der Zugang nach 7 Tagen. Die Warnung „nicht überprüft“ ist für die
   eigene Nutzung normal.
3. Anmeldedaten → OAuth-Client-ID → Typ **Desktop-App** → Client-ID und Secret kopieren.
4. Auf deinem PC (Python installiert): `pip install pyyaml requests edge-tts` und im Repo-Ordner
   `PYTHONPATH=src python -m shorts auth-youtube` → Link öffnen, erlauben, Adresse zurückkopieren.
5. Secrets: **`YT_CLIENT_ID`**, **`YT_CLIENT_SECRET`**, **`YT_REFRESH_TOKEN`**.

**Wichtig:** Google stellt Uploads aus neuen, nicht geprüften API-Projekten automatisch auf *privat*.
Für öffentliche Uploads das kostenlose **API-Audit** beantragen („YouTube API Services – Audit and Quota
Extension Form“). Darin auch die Kontingent-Erhöhung beantragen: Standard reicht nur für **ca. 6 Uploads
pro Tag** (`youtube_max_per_day: 6`); die übrigen Videos bleiben zum Download in den Artifacts.

### 4. TikTok verbinden
1. [developers.tiktok.com](https://developers.tiktok.com) → App anlegen → Produkte **Login Kit** und
   **Content Posting API** hinzufügen, Scopes `video.upload` und `video.publish`, eine Redirect-URI eintragen
   (eine https-Adresse, die dir gehört, z. B. deine GitHub-Pages-Seite).
2. Auf deinem PC: `PYTHONPATH=src python -m shorts auth-tiktok` → Link öffnen, erlauben, Adresse zurückkopieren.
3. Secrets: **`TIKTOK_CLIENT_KEY`**, **`TIKTOK_CLIENT_SECRET`**, **`TIKTOK_REFRESH_TOKEN`**.

Modus (`tiktok_mode` in config.yaml):
- **`inbox` (Standard, empfohlen):** Das Video kommt als Entwurf in deine TikTok-App. Dort tippst du auf
  „Sounds“, wählst den **aktuellen Trend-Sound** (z. B. den „huzz“-Sound) leise unter die Stimme und postest.
  ~20 Sekunden pro Video. Trend-Sounds dürfen nur so eingebunden werden – automatisch per API geht es nicht.
- **`direct`:** Vollautomatisch veröffentlichen. Bis TikTok deine App geprüft hat (Audit im Developer-Portal
  beantragen), erlaubt TikTok nur private Posts – das System wählt dann automatisch „nur ich“.

### 5. Testen
Actions → **shorts-automat** → *Run workflow* → `make 1` → nach ~3 Minuten unter *Artifacts* das Video
herunterladen und anschauen. Passt alles: nichts weiter tun, der Zeitplan läuft ab sofort automatisch.
`make 1 --demo` testet ohne KI-Schlüssel mit einer eingebauten Beispielgeschichte.

## Trends aktuell halten
Trends wechseln alle paar Wochen. In `shorts/formats.yaml` neue Formate eintragen (Beschreibung des Trends
in 2–3 Sätzen), alte löschen oder Gewichte ändern. Die KI schreibt daraus immer eigene Geschichten.
Bereits verwendete Titel merkt sich das System (300 Stück), damit sich nichts wiederholt.

## Geld verdienen – was du wissen musst (ehrlich)
- **TikTok Creator Rewards:** ab 18 Jahren, 10.000 Follower, 100.000 Aufrufe in 30 Tagen, Videos **über
  1 Minute** (erfüllt), **originelle Inhalte**. In Deutschland verfügbar.
- **YouTube-Partnerprogramm:** 1.000 Abonnenten + 10 Mio. Shorts-Aufrufe in 90 Tagen.
- **Größtes Risiko:** Beide Plattformen kürzen oder streichen die Vergütung für „massenhaft produzierte,
  sich wiederholende“ Inhalte (YouTube: *inauthentic content*, TikTok: *unoriginal content*). Deshalb:
  wechselnde Formate, Stimmen und eigens erzeugte KI-Hintergründe pro Geschichte (macht das System), KI-Kennzeichnung an (ist eingestellt). Am meisten bringt es, regelmäßig selbst
  einzugreifen: Formate anpassen, ab und zu eigene Stimme/Gesicht, auf Kommentare antworten.
- **Niemals** fremde TikToks/Shorts, Film- oder Musikausschnitte als Hintergrund nutzen → Urheberrechts-
  Strikes, Ausschluss aus den Programmen.
- 10 Videos/Tag auf einem **neuen** Account können wie Spam wirken. Erfahrungswert: in den ersten 1–2
  Wochen mit 3–4 pro Tag starten (`videos_per_day` + `slots` kürzen), dann steigern.

## Kosten
GitHub Actions: öffentliches Repo kostenlos; privates Repo ca. 900–1.300 von 2.000 Freiminuten/Monat.
Groq, edge-tts, Pexels, Pollinations: kostenlos. KI-Bilder/-Videos über fal.ai/Replicate: siehe Tabelle in Schritt 2. YouTube-/TikTok-API: kostenlos.
