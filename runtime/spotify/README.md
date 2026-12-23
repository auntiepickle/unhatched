# Spotify on the Hatch

The Hatch shows up as **Nursery Hatch** in the Spotify app's device list (Spotify Connect). Pick it, play
anything, and it comes out of the Hatch. Pause or switch away and the Hatch stops.

```
phone (Spotify app) --Spotify Connect--> librespot --PCM--> spotify_bridge.py --48 kHz mono MP3--> Hatch
                                             |                                     ^
                                             +--events--> Home Assistant ----------+ play / stop, guards
                                                     or   hatch_direct.py  --------+ (no Home Assistant)
```

Two ways to run it:

- **With Home Assistant** (`HATCH_SPOTIFY_WEBHOOK` set): an HA automation starts and stops the Hatch and applies
  the household's guards (sleep mode, quiet hours, a parent's override). See "Home Assistant" below.
- **Without Home Assistant** (`HATCH_HOST` and `HATCH_API_KEY` set, no webhook): the bridge drives the Hatch itself
  over ESPHome's native API (`hatch_direct.py`). Pick "Nursery Hatch" in the Spotify app and play: the Hatch stops
  any card item, remembers its sound loop and plays the stream; the app's slider sets the Hatch volume; pausing keeps
  it on Spotify; when the album or queue ends, or you switch the app to another device, the Hatch stops and its
  sound loop comes back. `HATCH_QUIET_HOURS="19-6"` refuses to start a stream in those hours.

- `librespot` 0.8.0 is an open-source Spotify Connect receiver (an unofficial client; using it is between you and
  Spotify's terms of use, and the audio is only re-encoded live for the Hatch, never stored). It needs a **Spotify Premium** account: the
  first time someone picks the device in the app, the app hands it a login, which it keeps in `state/system`.
- `spotify_bridge.py` reads librespot's audio at real-time pace and serves `GET /spotify.mp3`: mono, high-passed at
  150 Hz like the rest of the Hatch's music, limited, resampled to **48 kHz** (44.1 kHz plays at half speed on this
  hardware), 128 kbps MP3, which is light on a weak Wi-Fi link. A new listener gets the last 6 s first, so the
  Hatch starts with a full buffer. Gaps are filled with silence, so the connection never starves. `GET /status`
  reports the track and the player state.
- **Dead sessions:** librespot 0.8.0 doesn't notice when its connection to Spotify closes (about once a day here)
  until a request fails, and that request stops playback: the next play is skipped, or a story ends early when the
  next track preloads. The bridge watches librespot's log, and when the connection has closed while nothing plays it
  restarts librespot (after 30 s, so a sign-in in progress can finish; at most once a minute, backing off), so the next
  play starts on a live session. `GET /status`
  shows `session_dead_s` until then, and `session_up_s` once librespot has signed in again.
  While something plays it is left alone. `GET /status` also reports `spirc_fault_s` (seconds since librespot's
  Connect task last shut down unexpectedly) and `position` (the play position from librespot's events), so a
  controller can tell a fault from a parent moving playback elsewhere and resume a story where it stopped (the
  household's Home Assistant automation does; it is not in this repository's export yet). `position` comes from
  the event hook's timestamps, so it can run a little ahead: resume a few seconds earlier than it says. The bridge
  sets `RUST_LOG` to librespot's default plus `librespot_core::session=debug`, because a keep-alive timeout is only
  logged at debug level; don't override `RUST_LOG` unless you keep that.
- Tests: `python3 -m unittest runtime/spotify/test_spotify_bridge.py` (log-line handling, the play position, the hook).
- `spotify_event.py` is librespot's event hook. It records the current track for the bridge and posts every
  player event to a Home Assistant webhook.
- **Kid-safe:** tracks Spotify marks explicit play as silence (`HATCH_BLOCK_EXPLICIT=1`, the default), and Home
  Assistant can tell the parent. The Spotify account's own explicit-content filter is worth turning on too.
- **Album end = story end:** librespot runs with autoplay off (`SPOTIFY_AUTOPLAY`), so playback stops when the
  album or queue ends; Home Assistant then stops the Hatch's stream and brings back the sound loop. A pause keeps
  the Hatch on Spotify.
- **Caching:** librespot keeps its own encrypted playback cache (`SPOTIFY_CACHE_LIMIT`, default 20G), so
  replays come from local disk instead of the internet. Spotify has no API for downloading tracks to other
  devices, and this project does not save Spotify audio as files or put it on the SD card. Music you own as files
  goes on the card through `scripts/prep-audio.sh` and the content pipeline, as before.

## Run

```sh
cp docker-compose.example.yml docker-compose.yml       # set TZ, SPOTIFY_ZEROCONF_INTERFACE; ports if 8097/8093 are taken
# with Home Assistant:
echo "HATCH_SPOTIFY_WEBHOOK=$(openssl rand -hex 16)" > secrets.env && chmod 600 secrets.env
# or without it (the Hatch's address and the api_encryption_key from your secrets.yaml):
printf 'HATCH_HOST=192.168.1.20\nHATCH_API_KEY=<api_encryption_key>\n' > secrets.env && chmod 600 secrets.env
mkdir -p state cache && docker compose up -d --build   # the first build compiles librespot (several minutes)
curl -s localhost:8097/status
```

Set `SPOTIFY_ZEROCONF_INTERFACE` to the host's LAN address. Without it librespot can advertise a Docker
bridge address that phones cannot reach, and the device shows up but fails to connect. Check with
`avahi-browse -rpt _spotify-connect._tcp` from another machine.

Host networking is required: the Spotify app finds the device with mDNS on the LAN, and the Hatch fetches the
stream from this host. If the host has a firewall, allow UDP 5353 (mDNS), TCP 8093 (Spotify Connect) and TCP 8097
(the stream) from the LAN.

## Home Assistant

A webhook automation (id from `secrets.env`, `local_only: true`) receives `{"event": ..., "name", "artists",
"is_explicit", "explicit_blocked", "position_ms", ...}` and does the playing:

- **`playing`:** if it is night (19:00-06:00), sleep mode is on or Grandparents Mode is on, don't start; notify
  instead (nothing streams at night). Otherwise, if the Hatch isn't already playing the stream, turn Playtime
  off, stop any card item (`Card Play` = `STOP`), remember the `Sound` loop that was on, and start the stream:
  ```yaml
  action: media_player.play_media
  target: {entity_id: media_player.nursery_hatch_speaker}
  data:
    media_content_id: http://<this host>:8097/spotify.mp3
    media_content_type: music
    extra: {bypass_proxy: true}      # the Hatch plays the MP3 itself; HA's proxy would re-encode it to FLAC
  ```
- **`track_changed`:** update the now-playing text ("Spotify: name, artists"); if `explicit_blocked`, notify.
- **`paused`, `stopped`, `end_of_track`, `session_disconnected`:** wait 20 s (an automation in `restart` mode, so
  `playing` cancels it), then stop the Hatch's media player and bring back the remembered `Sound` loop.
  librespot also sends `session_disconnected` when a request hits a dead session (#57); if the bridge's
  `spirc_fault_s` is a few seconds old at that moment, it was a fault, not a parent moving playback elsewhere, and a
  story can be resumed from `position` instead of stopped.
- **Volume:** the Spotify app's slider sets the Hatch's own volume (Home Assistant maps `volume_changed`,
  0..65535, to the Hatch's media player volume). librespot sends float samples and the bridge undoes its software
  volume (`HATCH_SYNC_VOLUME=1`), so the slider acts once, on the Hatch, without losing resolution. The bridge adds
  6 dB before its limiter, so quiet masters stay audible. Hatch buttons don't move the app's slider (one-way).
