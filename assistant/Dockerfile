FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/data
WORKDIR /srv
# graphviz zeichnet Mindmaps/Diagramme, fonts-dejavu für Umlaute in PDFs
# ffmpeg wandelt die Sprachantworten in Telegram-Sprachnachrichten (OGG/Opus) um
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg graphviz fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# eigener, eingeschränkter Benutzer: ein Fehler in der App hat keine root-Rechte im Container
RUN useradd --create-home --uid 10001 app
COPY deploy/entrypoint.sh /usr/local/bin/entrypoint.sh
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--limit-concurrency", "64", "--timeout-keep-alive", "15"]
