# Spotify Connect receiver for the Hatch: librespot (shows up as "Nursery Hatch" in the Spotify app) plus a small
# bridge that turns its audio into a 48 kHz mono MP3 stream the Hatch can play. Runs next to Home Assistant.
FROM rust:1.88-slim-bookworm AS build
RUN apt-get update && apt-get install -y --no-install-recommends pkg-config cmake clang make \
    && rm -rf /var/lib/apt/lists/*
# No audio backend features: the pipe backend is built in. Pure-Rust mDNS and TLS, so no system libraries needed.
RUN cargo install librespot --version 0.8.0 --locked --no-default-features \
      --features "rustls-tls-webpki-roots with-libmdns"

FROM python:3.14-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*
# aioesphomeapi: direct mode (driving the Hatch without Home Assistant); same pin as the show container
RUN pip install --no-cache-dir aioesphomeapi==45.7.0
COPY --from=build /usr/local/cargo/bin/librespot /usr/local/bin/librespot
COPY --chmod=755 spotify_bridge.py spotify_event.py hatch_direct.py /app/
USER 1000:1000
ENTRYPOINT ["python", "-u", "/app/spotify_bridge.py"]
