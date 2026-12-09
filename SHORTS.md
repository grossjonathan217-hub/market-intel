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
KI-Video-Hintergrund: Text in Szenen geteilt (Hook ~2,5 s, danach ~4 s) → KI-Storyboard (Scroll-Stopper
zuerst, ständige Bewegung, gleiche Hauptfigur) → Startbild (FLUX) → KI-Videomodell macht daraus einen Clip
   ↓  alle Clips parallel
Schnitt (ffmpeg): Szenenwechsel synchron zur Erzählung, Zoom-Punch bei jedem Schnitt, Fortschrittsbalken · Hook-Titel oben · große Wort-für-Wort-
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
| KI-Video-Hintergrund (mit simuliertem Videomodell): 19 von 19 Szenen als Videoclip, Hook-Schnitte alle ~2,5 s, Zoom-Punch, Fortschrittsbalken, synchron zur Erzählung | funktioniert, 92 s Schnittzeit (ohne KI-Wartezeit) |
| 7 weitere Tests: lückenlose Szenen, schneller Hook, Anbieterwahl, Ersatz bei Clip-Ausfall, Antwortformate | bestanden |
| edge-tts, Groq, Pollinations/fal/Replicate, Pexels, YouTube, TikTok live | **hier nicht testbar** (Netz der Testumgebung gesperrt) – funktioniert auf GitHub-Servern; bitte mit „make 1“ prüfen (Schritt 5) |

## Einrichtung

### 1. KI-Schlüssel (Pflicht, kostenlos)
[console.groq.com](https://console.groq.com) → API Keys → Secret **`GROQ_API_KEY`** im Repo
(Settings → Secrets and variables → Actions). Falls schon für market-intel angelegt: fertig.
Alternativ `ANTHROPIC_API_KEY` (bessere Geschichten, kostet ca. 1–2 Cent pro Video).

### 2. KI-Video-Hintergrund (jede Szene ein echtes KI-Video)
Der Hintergrund besteht komplett aus KI-Videoclips, die für jede Geschichte neu erzeugt werden:

- **Scroll-Stopper zuerst:** Szene 1 zeigt das überraschendste/dramatischste Motiv der ganzen Geschichte.
- **Schnelle Schnitte im Hook:** in den ersten 8 s alle ~2,5 s ein neuer Clip, danach alle ~4 s.
- **Immer Bewegung:** jede Szene mit Kamerafahrt (Dolly, Whip-Pan, Drohne, Crash-Zoom) und Action; wechselnde
  Einstellungen (Nahaufnahme, Totale, POV); kräftige Farben und Kontrast; gleiche Hauptfigur in jedem Clip.
- **Hält Zuschauer:** kurzer Zoom-„Punch“ bei jedem Schnitt, gelber Fortschrittsbalken, Ende geht in den
  Anfang über (Loop → mehrfaches Anschauen zählt für den Algorithmus).

Dafür brauchst du **einen** Video-Anbieter (Secret anlegen, Guthaben aufladen):

| Anbieter | Secret | Standardmodell (änderbar in config.yaml) |
|---|---|---|
| fal.ai (empfohlen) | `FAL_KEY` | Kling 2.1 Standard (Bild→Video) + FLUX für das Startbild |
| Replicate | `REPLICATE_API_TOKEN` | Kling 2.1 + FLUX |

**Kosten (Richtwerte, aktuelle Preise beim Anbieter prüfen):** ein Video hat ca. 18–20 Clips à 5 s.
Mit Kling Standard ca. 0,25 $ pro Clip → **ca. 5 $ pro Video, ca. 50 $ pro Tag** bei 10 Videos. Günstigere
Videomodelle auf fal.ai (z. B. Wan, LTX, Seedance Lite) kosten oft nur einen Bruchteil – Modellnamen in
`fal_video_model` eintragen. Sparvarianten: `mode: hybrid` (nur die ersten 3 Szenen als KI-Video, Rest bewegte
KI-Bilder, ca. 0,80 $/Video) oder weniger Videos pro Tag.

Dauer: Die Clips werden parallel erzeugt (`parallel: 6`), ein Video braucht so ca. 5–12 Minuten.
Fällt ein einzelner Clip aus, wird für diese Szene das Startbild mit Kamerafahrt verwendet. Ohne
Video-Anbieter entstehen ersatzweise bewegte KI-Bilder (kostenlos über Pollinations) – im Lauf-Protokoll
steht dann eine Warnung. Mit `required: true` wird in dem Fall gar kein Video erstellt.
Den Bildstil änderst du mit `style` (z. B. „anime“, „photorealistic“, „3D animated movie style“).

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
Groq, edge-tts, Pexels: kostenlos. **KI-Videos sind der größte Kostenpunkt** – siehe Schritt 2. YouTube-/TikTok-API: kostenlos.
