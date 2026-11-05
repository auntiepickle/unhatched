# Playtime show runtime (container next to Home Assistant)

The Playtime show is three Python files from `scripts/`: `hatch-modes.py` (a small HTTP control API on
port 8098 that Home Assistant's `rest_command`s call), `hatch-show.py` (the show itself: songs with a joke,
fact, phonics bit or silly line between them, card-first on the Hatch) and `conductor/conductor.py` (room
lights that follow the song's beat map). They used to run on a laptop; since 2026-10-09 they run in this
container on the Home Assistant host, so the Playtime buttons work whenever Home Assistant does.

Nothing here serves audio. The show plays files from the Hatch's SD card and, as a daytime fallback, streams
from Home Assistant's `www/hatch/`.

## Files

| File | Purpose |
|---|---|
| `Dockerfile` | `python:3.14-slim` + `procps`, installs `requirements.lock` |
| `docker-compose.example.yml` | Copy to `docker-compose.yml` and set the two host paths and your time zone |
| `requirements.txt` / `requirements.lock` | `aioesphomeapi` pinned; the lock is the resolved set that is known to work |

## Layout the container expects

```
runtime/
  docker-compose.yml        # your copy of the example
  secrets.yaml              # api_encryption_key (the Hatch's noise key), ha_conductor_webhook_id, ha_url; mode 600
  src/scripts/              # a copy of ../scripts (hatch-show.py, hatch-modes.py, conductor/ with your config.json)
  src/data/beatmaps/        # the beat maps the conductor plays (built on a workstation with scripts/conductor/beatmap.py)
  state/                    # flag, NOW, RESUME and HISTORY files plus hatch-show.log
```

Environment variables read by the scripts (set in the Dockerfile; unset, the scripts fall back to the
repository layout so they also run from a checkout):

| Variable | Container value | Meaning |
|---|---|---|
| `HATCH_WWW` | `/www` | Home Assistant's `www/hatch` tree: `themes/`, `sfx/`, `card/` at the top, the rest under `show/` |
| `HATCH_STATE` | `/state` | where the control files and the log live |
| `HATCH_HOST` | unset = `192.168.1.4`... set it | the Hatch's IP or host name |
| `HATCH_HA_URL` | set it, e.g. `http://homeassistant.local:8123` | base URL for stream fallbacks and `overrides.json` (or `ha_url` in `secrets.yaml`) |
| `CONDUCTOR_BEATMAPS` | `/beatmaps` | beat maps directory |
| `CONDUCTOR_MANIFEST` | `/www/themes/manifest.json` | the songs' manifest |

## Run

```sh
cp docker-compose.example.yml docker-compose.yml   # edit the volume paths and TZ
mkdir -p src state && cp -r ../scripts src/        # and your conductor/config.json
docker compose up -d --build
curl -s localhost:8098/status                       # {"playtime": false, ...}
```

Updating the show code: copy the new `scripts/` into `src/scripts/` and `POST /playtime/reload`; the show
re-executes itself between two items, so nothing gets cut. Home Assistant's `rest_command`s point at
`http://127.0.0.1:8098/...` (see `homeassistant/config/packages/core/playtime_mode.yaml`).

Access: `GET /status` is open to the LAN (read-only). Every `POST` (Playtime on/off, toot, scenes, skip) answers
only loopback callers, so Home Assistant must run on the same host with host networking. To control the show from
another machine, list its address in `HATCH_CONTROL_ALLOW` (comma-separated); anything else gets 403.
