# Junior Pentester Web Challenge

This repository contains a **single-page, intentionally vulnerable web application**
used to assess **junior pentester candidates** (fresh graduates or minimal experience).
The goal is to evaluate:
- Web security fundamentals
- Enumeration and reasoning skills
- Ability to explain impact and remediation
- Communication via short write-ups

This is **not** a speed challenge and **not** a trick puzzle.

---

## Overview

- **Frontend:** One HTML page (no navigation)
- **Backend:** Flask + SQLite
- **Deployment:** Docker
- **Duration:** ~90 minutes recommended
- **Progress tracking:** Server-side session + SQLite
- **Flags/secrets:** Stored server-side only (never in HTML/JS)

Each tier unlocks the next one.

---

## Quick Start (Docker)

### Requirements
- Docker
- Docker Compose (v2)

### Build and run

```bash
docker compose up --build
```

Open the app locally:

- http://localhost:5000

Stop the stack:

```bash
docker compose down
```

---

## External Access (Short-Term)

If you need a candidate to access the app over the internet from your local machine:

1) **Docker port mapping**: the compose file maps `5000:5000` so host port 5000 is exposed.
2) **Router port forward**: forward external TCP `5000` to your PC's LAN IP on port `5000`.
3) **Windows Firewall**: allow inbound TCP `5000`.
4) **Share URL**: `http://<your_public_ip>:5000`

Notes:
- If it fails from a cellular test, your ISP may block inbound ports or use CGNAT.
- Disable the port forward when done, since this is an intentionally vulnerable app.
