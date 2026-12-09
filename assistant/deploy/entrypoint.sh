#!/bin/sh
# Startet die App als eingeschränkter Benutzer "app" statt als root.
# Vorher bekommen die Daten- und Schlüsselordner einmal den richtigen Besitzer (sonst könnte "app" sie nicht lesen).
set -e
if [ "$(id -u)" = "0" ] && command -v setpriv >/dev/null 2>&1; then
  chown -R app:app /data 2>/dev/null || true
  if [ -d /keys ]; then chown -R app:app /keys 2>/dev/null || true; fi
  exec setpriv --reuid=app --regid=app --init-groups --no-new-privs "$@"
fi
exec "$@"
