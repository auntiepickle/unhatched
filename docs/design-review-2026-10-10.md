# Design review, 2026-10-10

**Scope:** the system as deployed after the publication clean-up (firmware rc22, the `/Playtime/` card
library, the Home Assistant packages, the show container, the room-light conductor, Hatch Studio 2.3.0, the
content pipeline) and the forward design in [hacs-plan.md](hacs-plan.md).
**Constraints that shape the verdicts:** one nursery device in nightly use; a weak 2.4 GHz link that is not
going to change as part of this project; kid-safe content rules; two maintainers (the firmware side and the
Home Assistant side) who sync through this repository; nothing may run on a workstation at runtime.

## 1. The architecture in one paragraph

The ESPHome firmware owns everything that must work without a network: light, clock, buttons, gestures,
the stock sound loops and, since 10-03, a library of every song, joke and story on the SD card with a
`Card Play` entity to play one file. Home Assistant owns behaviour: routines, pickers, guards, the toot,
the content mirror, the Hatch Studio panel. The Playtime show is a Python sequencer in a container next to
Home Assistant, driving the device over the native API and the room lights over UDP/HTTP, controlled by
Home Assistant through a small HTTP API on port 8098. Content is built on a workstation and travels
workstation → SMB share → Home Assistant `www/hatch` → SD card (`Card Sync`).

## 2. What is right

- **Card-first with the firmware as the player.** Audio no longer depends on Wi-Fi once it starts, and
  the device, not the network, decides timing. This is the single decision that made the project usable
  in the nursery, and every later fix built on it.
- **The firmware keeps policy out.** It exposes primitives (`Card Play`, `Sound`, effects, `Display`) and
  leaves routines to Home Assistant. Firmware changes are rare and testable; behaviour changes are
  reloadable YAML.
- **Fail-closed night rules.** Sleep mode blocks new playback, scenes and effects in every path; the
  firmware's night guard holds effects still regardless of what sets them. Two layers, both checked.
- **Observability.** Health sensors, reset reason, uptime, an independent read-only monitor, and logs that
  made the 10-06 crashes and the 10-09 incident diagnosable from records rather than guesses.
- **Hard safety rules written down and followed** (LED duty ceilings, no formatting, writes only under
  `/Playtime/`, backup before flashing). The clean-up found no violation.
- **Source of truth is the repository** for the show code, the panel and the firmware, with the running
  copies deployed from it.

## 3. Findings, most important first

### F1. "What is playing" has three owners (high)

The device knows (`SD Sound Playing`, the media player state, `Card Play`), Home Assistant keeps
`input_text.nursery_hatch_now_playing`, and the show keeps its `NOW` file. Toot, stop, take-over and the
story chain all reconcile these, and the 10-09 incident was exactly a reconciliation failure: Home
Assistant's copy was seconds behind the device, so a routine streamed over a card loop that was playing.

**Recommendation:** make the device the only owner. Add a firmware `Now Playing` text sensor with
`source|path|offset|started_ms` (the card player and the media player both know this), and make
`Card Play` echo an explicit acknowledgement (`playing:<path>`, `error:not-found`, `done`) instead of
leaving Home Assistant to infer a start from `SD Sound Playing`. Home Assistant's helper and the show's
file then become caches of one authoritative value. This is a small firmware change and it removes the
root cause behind the 15-second waits rather than working around it. Do it before the HACS coordinator,
which would otherwise port the workaround.

Two refinements from the Home Assistant side (agreed):
- **Match acks to requests.** `Card Play` accepts an optional nonce (`path.wav@12.5#n42`) and echoes it
  (`playing:path#n42`, `error:not-found#n42`, `done:path#n42`), so a resume, a replay or the show playing the
  same file can never be mistaken for the caller's own acknowledgement.
- **An ordered round trip for Home Assistant.** A tiny `Echo` text entity whose value the firmware republishes
  on a text sensor: write `ping:<nonce>`, and when it comes back every state the device sent before it has
  already arrived, because the native API is one ordered stream (the property the show relies on with
  `device_info()`). "State not fresh" stops being a 90-second heuristic on the Wi-Fi sensor's age and becomes
  exact: *an ack, or a completed echo with no ack, means it really did not start.*

### F2. The freshness workaround is duplicated (medium)

The same "wait 4+11 s, check SD, only stream by day on fresh state" logic exists in the song generator,
the story generator, `hatch_play_item`, `hatch_toot` and the show. They already differ in detail (the show
uses a `device_info()` round trip; Home Assistant uses the Wi-Fi sensor's age). Any future change has to be
made five times.

**Recommendation:** one implementation, in the HACS coordinator (the plan already says so). Until then,
treat the five copies as a known debt and change them together.

### F3. The show's control plane is an open, polled HTTP API (medium)

Port 8098 accepts `POST /playtime/on`, `/toot`, `/scene/*` from any device on the LAN with no
authentication, and Home Assistant learns the show's state by polling `/status` every 30 s (so the Playtime
switch lags up to 30 s, and a crash is noticed late). Requests reach the show as flag files polled every
0.2 s. It works, and it is LAN-only, but it is the loosest joint in the system and it sits on a child's
device.

**Recommendation now:** the container and Home Assistant share a host (verified: Home Assistant reaches
`http://127.0.0.1:8098/status`), so bind the **control** endpoints (`POST`) to `127.0.0.1` and keep
`GET /status` reachable on the LAN: status is harmless and the firmware install gate reads it; control is what
must not be open. Home Assistant repoints its 14 `rest_command`/sensor URLs to loopback. **Later:** the HACS
services replace the port entirely; keep the file-flag protocol inside the container only. Rename
`sensor.<laptop>_playtime_status` to `sensor.playtime_status` during the HACS move.

### F4. The content pipeline has four hops and two manifest formats (medium)

Workstation build → SMB share → Home Assistant mirror → card. The device verifies `index.txt`
(path, bytes, CRC32); Home Assistant verifies `show_manifest.json` / `card_manifest.json` (sha256). Until
today the JSON manifests were edited by hand, and one stale hash made Home Assistant keep an old index.
`manifests.py` fixes the hand edit; the duplication stays.

**Recommendation:** one generator writes one manifest carrying both hashes, and the HACS content-sync
service reads it from a URL or share directly, removing the SMB-then-mirror step. Keep CRC32 on the device
(cheap) and sha256 for the mirror.

### F5. Firmware structure: root headers and a pinned vendored component (medium, pre-1.0)

`hatch_sd.h`, `hatch_card.h`, `hatch_osd.h` and `display_art.h` are includes at the repository root, pulled
into a 1,250-line YAML; the patched `speaker` component is a copy of ESPHome 2026.7.4 that has to be
re-applied on every ESPHome upgrade.

**Recommendation:** promote the headers to external components under `components/` (as `hatch_led`
already is), each with a README and its configuration surface, and file the speaker patch upstream as an
issue with the minimal diff so the fork can die. Not urgent; do it before anyone else is expected to build
the firmware.

### F6. Timing-based light sync (low, accepted)

The conductor estimates when a song is "heard" (card +0.3 s, stream +1.0 s) and schedules room lights
from the host clock; the Hatch's own light reacts to the audio it plays. Drift of a few hundred
milliseconds is possible and acceptable for a nursery. No change recommended; document the two offsets as
tuning values (they are).

### F7. Tests cover the parts that failed least (low)

The conductor has 49 unit tests and the panel had a headless-browser run; the show's state machine
(skip, prev, toot-resume, late start, reconnect), the Home Assistant gates and the firmware have none
beyond `esphome config`. Every incident this week was in the untested parts.

**Recommendation:** pull the show's decisions into pure functions and test them (an afternoon); when the
coordinator is built, test it with `pytest-homeassistant-custom-component` against recorded state
sequences, including the 10-09 "late state" trace.

### F8. The Home Assistant export will drift (low)

`homeassistant/` is a scrubbed snapshot. The live configuration changes several times a week, so the
snapshot is stale within days unless re-exported.

**Recommendation:** the Home Assistant side keeps the scrub-and-export script it used for the first export
(`hatch_ha_export.py`, with the `<DEVICE_ID>` rule added) and runs it before each release, so the folder is
reproducible; once the integration exists, keep only the blueprints and the panel config in the repository
and let the integration define the rest.

## 4. The HACS plan, assessed

**Agree with the shape:** a custom integration owning device logic (coordinator, services, native select
entities, the panel registered from Python), household routines as blueprints, the show kept in its
container until proven. The split between "device logic" and "household policy" is the right line and
matches what already works.

**Change the sequencing:** put F1 (device-owned `Now Playing` and `Card Play` acknowledgements) before
step 3. The coordinator becomes a thin consumer of one authoritative state instead of inheriting the
15-second inference.

**Config flow:** select the ESPHome **device** from the device registry and derive entity ids from the
registry, instead of a prefix string. It survives renames and removes the panel's `prefix` as a thing
users have to know; pass the resolved ids to the panel as its config.

**Panel registration:** use the current frontend APIs (`async_register_built_in_panel` with the
`custom` panel type and `async_register_static_paths`); the older `register_static_path` is deprecated and
will be removed. Version the module URL from `manifest.json`.

**Repository layout:** one repository is fine. HACS reads `custom_components/` and ignores the rest;
`hacs.json` needs `"content_in_root": false` (the default). Tag the integration separately from the
firmware (`integration-v0.1.0` vs `v0.1.0-alpha.x`) so a firmware release does not look like an integration
release to HACS.

**Keep in the plan's "hard parts":** HA-side freshness stays the fallback gate even after F1, because the
acknowledgement itself travels over the same laggy link; the difference is that a late ack is now an
explicit "not yet" rather than an inferred "failed".

## 5. Decisions

| # | Decision | Recommendation | Why now |
|---|---|---|---|
| D1 | Firmware `Now Playing` sensor, `Card Play` acks with a request nonce, `Echo` round trip (F1) | **Accepted 2026-10-11**: rc23 | Removes the class of bug behind the 10-09 incident; small change |
| D2 | :8098 control on loopback, status stays on the LAN (F3) | **Accepted 2026-10-11** | One line; closes the open control port |
| D3 | HACS step order: F1 before the coordinator | **Accepted 2026-10-11**, in hacs-plan.md | Avoids porting a workaround into the new core |
| D4 | Device-registry config flow instead of a prefix (plan change) | **Accepted 2026-10-11**, in hacs-plan.md | Robust ids; simpler for users |
| D5 | Promote root headers to components, upstream the speaker patch (F5) | Before 1.0, not now | Maintainability, no user-visible change |
| D6 | One manifest, one generator (F4) | With the content-sync service | Removes a failure mode seen this week |
| D7 | Scripted HA export (F8) | Done 2026-10-10 on the Home Assistant side (`hatch_ha_export.py`, self-checking scrub); run before each release | Keeps `homeassistant/` honest |

## 6. Action items

1. [ ] Firmware: `Now Playing` text sensor, `Card Play` acks with a nonce, `Echo` entity (D1); the show and the
       Home Assistant gates wait for the ack or the echo instead of fixed delays.
2. [ ] Container: `hatch-modes.py` control endpoints on 127.0.0.1, `/status` on the LAN (D2); Home Assistant's
       14 URLs move to loopback.
3. [ ] Tests for the show's decision functions (F7).
4. [x] hacs-plan.md: sequencing and config-flow changes from section 4 (D3, D4), 2026-10-11.
5. [x] Scripted, scrubbed HA export (D7): `hatch_ha_export.py` on the Home Assistant host, exits non-zero if
       anything identifying survives the scrub.
6. [ ] Pre-1.0: components promotion and the upstream speaker issue (D5).
