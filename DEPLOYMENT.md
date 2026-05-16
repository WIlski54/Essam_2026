# Deployment auf Hetzner/Coolify

Diese Version ist als eine zusammengeführte Flask-App gebaut:

- Schüler-Login mit Pseudonym und Datenschutz-/KI-Hinweis
- Arbeitsblatt-Tab mit den vorhandenen Essam-Inhalten und Assets
- Interview-Tab mit Chatfreigabe nach ausgefüllten Pflichtfragen
- Lehrer-Dashboard mit Antworten, Freigaben, Chatverläufen und Reset
- SQLite-Datenbank in `data/`

## Environment Variables

In Coolify oder auf dem Server setzen:

```env
SECRET_KEY=openssl-rand-hex-32
LEHRER_PASSWORD=dein-passwort
GEMINI_API_KEY=dein-google-api-key
GEMINI_MODEL=gemini-3-flash-preview
DAILY_TOKEN_LIMIT=50000
STUDENT_CHAT_TOKEN_LIMIT=2500
```

`GOOGLE_API_KEY` wird aus Kompatibilitätsgründen ebenfalls akzeptiert, empfohlen ist aber `GEMINI_API_KEY`.

## Persistente Daten

Für Coolify einen persistenten Storage mounten:

```text
Source:      /data/essam-chat
Destination: /app/data
```

So bleiben Antworten, Freigaben und Chatverläufe über Deployments hinweg erhalten.

## Docker

Der Container nutzt Port `5000`.

```bash
docker build -t essam-chat .
docker run --env-file .env -p 5000:5000 -v ./data:/app/data essam-chat
```

Für WebSockets ist im `Dockerfile` bewusst nur ein Gunicorn-Worker gesetzt.
