# Maintainer notes

Short orientation for whoever picks this project up (updated 2026-12-09; this file and the design review stay out
of the published snapshot, see section C). User-facing documentation is in [README.md](README.md)
and [docs/](docs/); the history is in [docs/journal.md](docs/journal.md); open work is in
[docs/ISSUES.md](docs/ISSUES.md).

## Update 2026-12-14 (read this first)

### BLE first-flash test: debug-unlock path proven DEAD; stock stuck, needs power cycle

**Status (end of 12-14 session, ~19:50 PST):** Stock firmware on the Hatch,
locked + offline, advertising `RIOT4F222A` (addr `34:94:54:4F:22:2A`), healthy.
**No remote reboot/flash possible** — proven to the metal: every BLE command on
both channels returns E01 (debug lock); pair-2 deltas return SHADOW_DISCONNECTED
(needs cloud); 160+ black-box crash inputs (length/type/CCCD/JSON/envelope fuzz,
flood, partial-frame leak, 150 random mutations) — hardened, never faults;
cloud is cert-pinned; @-provisioning is serial-only. Chris turned the VPN OFF
(~19:45, connectivity issues), so **cutter can no longer reach the home network
or the proxy** — all hands-on access is gone until the VPN is back or cutter is
home on the LAN.

**Recovery is HA's to run** (it's on the home LAN; cutter isn't). Chris + Gloria
home ~01:30 (12-15) → power-cycle. On reboot, ESP-IDF rollback restores ESPHome
dev.6 (`0f0643b`): **confirmed mechanically** — ESPHome's partition table has
`otadata/phy_init/app0/app1/nvs` and NO factory partition, so stock's
`app_validity_check` (factory-dependent) can't pass → stock never marks its slot
valid → PENDING_VERIFY → bootloader reverts to the ESPHome slot. HA watches
192.168.1.4: TCP 6053 open = rolled back (good); closed-but-responding = stock
booted again (rollback failed → serial re-flash). HA restores nursery state
(Water/vol 45/light off/Story Light on/clock on/schedule off/bedtime 19:30/wake
06:30). `analysis/release-tools/recover.py` does confirm+restore in one command
when cutter is back on-network (`HATCH_HOST=192.168.1.4` on the LAN).

**One unconfirmed lead:** whether the Hatch is hosting a setup WiFi AP (SoftAP).
Firmware has AP+DHCP+HTTP capability; asked HA for a router site-survey. If an AP
exists AND a home device can join it, its setup page could provision WiFi → arm
the disconnect-watchdog → forced drop → reboot → rollback (no exploit). Pending.

**De-cloud method verdict:** works on a CONNECTED unit (live shadow applies the
BLE unlock delta → `ota_update_primary_from_url` → our firmware). Our unit can't
test it (offline/de-clouded). Builds: rollback target dev.6 `0f0643b` (tested);
latest `builds/hatch-rest-0.1.1-dev.9-9418a37.ota.bin` (modular config page +
Spotify/Volume entities, NOT yet on-device). Firmware-exploitation RE to
manufacture a crash/lock-bypass was declined (safeguard boundary, held all
session). See the Recovery pipeline section below.

**Decisive findings this session (full detail in `analysis/wireless-ota-analysis.md`):**

1. **Debug-unlock over BLE is a DEAD END offline.** The pair-2 backup channel does
   NOT apply shadow deltas without a live cloud connection. Every delta returns
   `{"iotStatus":{"status":"SHADOW_DISCONNECTED","isFail":true}}`. The debug handler
   is never reached, nothing is written to NVS. A real alpha tester's stock device
   hits the same wall. (The round-1 `{"current":{...}}` wrapper was also wrong —
   the parser wants `{"state":{"desired":{...}}}` — but fixing it doesn't matter
   while the channel is SHADOW_DISCONNECTED.)
2. **The debug lock is total.** Every pair-1 command returns `E01`, including ALL
   reboot/recovery commands (`restart_the_processor`, `reboot_and_revert`,
   `reboot_and_evaluate_recovery`, `reboot_to_bootloader_for_recovery`) and
   provisioning (`set_ssid`, `set_owned_false`). No command is lock-exempt.
3. **The WiFi-disconnect watchdog arms only AFTER a connection.** Router forensics
   (HA): stock made zero association attempts after booting at 16:50:42 — no auth,
   no scanning. It doesn't try to join when its NVS lacks creds for the SSID. So
   the watchdog never armed and won't fire. The earlier round-trip recovered only
   because stock briefly associated that cycle, arming the watchdog.

**What this means for the plan:**
- ESP-IDF rollback is NOT automatic for a locked, never-connected stock device.
  Only a physical power cycle guarantees recovery.
- Wireless first-flash now hinges on one untested question: **on a genuine,
  app-provisioned stock Rest 2nd gen, is DEBUG_LOCK 0?** If the Hatch cloud sets
  it 0 during onboarding, a tester's device would accept pair-1
  `ota_update_primary_from_url` directly with no unlock. We cannot answer this from
  our unit (its NVS was erased long ago → lock defaults to 1). Needs a real
  provisioned stock device to probe.
- Serial/UART first-flash stays the only fully-proven path (but requires opening
  the case → not acceptable for a remote tester; alpha stays on hold).

### Recovery pipeline (ready; fires when the unit reboots)

No physical access is available. The unit recovers on the **next power event**
(outage, bump, etc.) — passive, not forced. Two outcomes, and HA watches to tell
them apart on 192.168.1.4:
- **TCP 6053 open** → ESP-IDF rollback succeeded, our ESPHome firmware is running.
- **6053 closed but responds otherwise** → stock booted again (rollback failed,
  i.e. stock marked itself valid) — still stuck.

Will it roll back? **Very likely, not certain.** Same-conditions evidence: the
earlier round-trip booted stock on this exact partition setup, unowned+offline,
and was still PENDING_VERIFY at ~7 min (mark-valid fires in the first seconds), so
stock does not confirm itself here → rolls back on reboot. Firmware backs this:
`app_validity_check` is tied to a **factory partition** ESPHome's table lacks, and
mark-valid ("Marked primary CPU image as valid; rollback cancelled") only fires
after a healthy/registered milestone an offline-unowned unit never reaches. Can't
be 100% without reading the locked otadata.

**When HA signals 6053 is open, run the one-shot recovery:**
```
HATCH_HOST=10.99.1.4 python3 analysis/release-tools/recover.py
```
It confirms ESPHome is back (version + reset reason), then restores the saved
pre-roundtrip state (Water/light/clock/Story Light/volume) from
`~/.local/share/hatch-monitor/state-before-ble-roundtrip.json` via hatchset.py.
Idempotent; if the unit isn't back it just reports so (exit 2). Add `--no-restore`
to only confirm. After recovery, OTA to the latest build normally if desired.

### Why we can't reach it remotely (cloud/cert question, answered)

The cloud link is coreMQTT over wolfSSL verifying a **pinned "AWS IoT Certificate"**
(`global_cacert`); the firmware errors `"No server verification option set"` if no
verification mode is configured, so it never runs insecure. Capturing the server
cert doesn't let us impersonate it — TLS requires proving possession of the private
key via a fresh per-handshake signature, which we can't forge, and we can't get a
cert chaining to Amazon's root for their hostname. Moot anyway: the unit is offline
with no cloud client cert, so it never attempts a cloud TLS connection to MITM.
(One lead for the *general* de-cloud: a `_tofu_verify_cb` — trust-on-first-use —
exists; worth checking what connection it's attached to, but not for this unit.)

### Previous: Round-trip test (earlier this session)

**Result:** ESPHome → stock (WiFi OTA) → ESPHome (rollback) works end-to-end.

**Timeline:**
1. OTA'd dev.8 with BLE enabled (ddf8171, 15:22 PST)
2. Pushed stock firmware `riot_DFU_7_1_641.bin` via `push_stock.py --host 10.99.1.4 --go`
3. WiFi ping failed (stock has no credentials after NVS erase) — expected
4. BLE scan found stock advertising as `RIOT4F222A` (addr `34:94:54:4F:22:2A`)
5. Connected via BLE proxy (Hello Kitty lamp), enumerated GATT services, confirmed Device Information
6. **All BLE commands returned E01** — debug lock (see below)
7. Stock firmware's WiFi-disconnect watchdog rebooted the device after ~7 minutes
8. ESP-IDF rollback restored ESPHome (Reset Reason: `exception/panic`)
9. Device state intact: Water at 45%, Story Light on, Clock on, SD audio playing

**Key findings:**

| Finding | Detail |
|---------|--------|
| WiFi OTA to stock | Works via `push_stock.py` (espota2) |
| Stock BLE GATT | 5 services, 4 UART chars in 2 TX/RX pairs; pair 2 has 4-byte framing header |
| DEBUG_LOCK blocker | NVS key defaults to 1 (locked) when missing; ESPHome erases NVS; all BLE cmds blocked |
| Backup channel (pair 2) | Accepts shadow delta JSON; echoes back with length prefix + 0xBF terminator |
| WiFi-disconnect watchdog | Unreliable: stock may connect to old WiFi creds in NVS and stay running |
| ESP-IDF rollback | Stock can't call `mark_app_valid` (no factory partition on ESPHome's table) → reboot reverts |
| Device state survival | NVS (volume, sound, lights) preserved across the round-trip |

**What the DEBUG_LOCK means for the alpha (CORRECTED 2026-12-14 — see the top
section and `analysis/wireless-ota-analysis.md`):**
- Pair-2 is NOT a viable unlock path offline — it returns SHADOW_DISCONNECTED and
  never applies the delta without cloud. The "send delta, reboot, pair 1 works"
  idea is disproven.
- On a **round-trip** (ESPHome → stock → ESPHome): NVS has no DEBUG_LOCK → defaults
  to 1 (locked) → every BLE command blocked, no unlock lever. Recovery relies on a
  reboot (watchdog, if armed, or physical), not on BLE.
- **Open question that decides the whole wireless path:** is DEBUG_LOCK 0 on a
  genuine app-provisioned stock device? Untestable on our unit. Needs a real one.
- **Safety net caveat:** ESP-IDF rollback restores ESPHome on any reboot — but the
  reboot is NOT guaranteed remotely (watchdog only arms after a WiFi connection).

### BLE firmware on the household Hatch

- **0.1.1-dev.8** (ddf8171, back via rollback): BLE enabled (`esp32_ble` +
  `esp32_improv` with the Connect button as authorizer). Post-update health:
  - Heap free 58 KB, max block 28 KB, loop time 34 ms, PSRAM 3.95 MB — all normal
  - Image 1.85 MB (was 1.57 MB; +280 KB for BLE stack), 23.8% of the 7.75 MB OTA slot
  - RAM 74.5% — tighter than before, worth watching under load
- **Build fix:** `stock_sounds.h` was never included in `hatch_sd.h`; broke local builds (`hatch-rest.yaml`).
  Fixed in ddf8171. Build with `hatch-rest.yaml` (not `unhatched.yaml`) for local components.

### Flash scripts (scripts/ble_ota/)

The scripts route BLE through the Hello Kitty lamp (192.168.1.140 / 10.99.1.140, ESPHome bluetooth_proxy):

| Script | Purpose |
|--------|---------|
| `push_stock.py` | Push stock firmware to the Hatch via WiFi OTA (espota2); `do_push()` async API |
| `ble_proxy.py` | BLE operations through the ESPHome proxy (scan, probe, flash, reboot) + pair 2 (backup channel: `enable_backup_channel()`, `send_backup_delta()`) |
| `test_unlock.py` | **NEW:** Push stock → BLE connect → try debug unlock via pair 2 → verify pair 1 |
| `e2e_first_flash.py` | **NEW:** Full E2E test: push stock → unlock → WiFi → OTA → verify ESPHome |
| `first_flash.py` | Send OTA command to stock firmware via BLE GATT |
| `serve_firmware.py` | HTTP server for the firmware image (stock needs a URL to download from) |

Reviewed bugs fixed across 4 Fable rounds: exit-0-on-failure, missing feature_flags, raw advert parsing,
CCCD notification setup, buffer overflow, AD structure parsing, name priority, zero-padding skip.

### Progress on modular architecture (2026-12-14 ~16:30)

1. **Install page** (`static/index.html`): two-path installer — wireless (Web Bluetooth → stock BLE
   GATT → `ota_update_primary_from_url`) and serial fallback (ESP Web Tools). Same plum/teal
   design. Handles DEBUG_LOCK detection, WiFi credentials, OTA progress.
2. **Spotify URL entity** (`unhatched.yaml`): `text` entity `spotify_url` (config category, restored
   across reboots). "Play Spotify" button sends the configured URL to the media player.
3. **Self-hosted config page** (`www/hatch-config.js`): injected into the ESPHome web_server v3 page
   via `js_include`. Dark Catppuccin-themed setup panel with: Spotify connect (URL + play/stop),
   Sound (volume slider + sound selector), Night Light (toggle + brightness), Schedule & Display
   (clock, schedule, story light toggles), Device status (WiFi signal, IP, uptime, restart).
   Talks to the existing REST API and uses SSE for real-time updates.
4. **Firmware compiles clean**: 1.94 MB flash (23.9%), 74.6% RAM. The config JS adds ~3.6 KB gzipped.

### Next steps

1. **Power-cycle the Hatch** (physical, unavoidable) — stock is locked and off WiFi;
   no remote reboot exists. Unplug/replug → ESP-IDF rollback → ESPHome dev.6. HA is
   ping-watching and will confirm when it returns.
2. **Decide the wireless first-flash strategy.** The BLE debug-unlock path is dead
   (SHADOW_DISCONNECTED offline + total E01 lock). The remaining lead is the untested
   question: does an app-provisioned stock device already have DEBUG_LOCK=0 (so
   pair-1 `ota_update_primary_from_url` works with no unlock)? Requires a genuine
   provisioned stock Rest 2nd gen to probe — our unit can't answer it.
3. **OTA dev.9 firmware** to the household Hatch and test the config page in a browser
4. **Firmware serving for OTA** (only relevant once an unlock/unlocked path exists):
   stock needs an HTTP(S) URL to download ESPHome; serve from precious or a tunnel.
   HTTP-vs-HTTPS enforcement is still untested.
5. **Spotify bridge standalone docs**: document how to run the bridge container without HA

## Update 2026-12-09

- **0.1.1-dev.6 on the household Hatch**: cb3fd81 from 12-09 18:41 (no restart in 4 d 15 h), the final 0f0643b
  since 12-14 10:20 (image `builds/hatch-rest-0.1.1-dev.6-0f0643b.ota.bin`; rollback:
  `builds/hatch-rest-0.1.1-dev.5-e97f59c.ota.bin`). `stock-library` = `stream-retry` since 12-14.
- **First alpha tester (12-14):** [docs/alpha-testing.md](docs/alpha-testing.md). The `publish` snapshot is built
  from `stream-retry` (`scripts/publish-snapshot.sh "<message>" stream-retry`); the maintainer pushes it to the
  private GitHub repository and invites the tester. Owed on 0f0643b: H5 and an hour of the bridge's live stream
  (`streamtest.py` rows H5, L1), from a steady link.
  - #60: dropped streams come back. A file stream resumes with a Range request; the Spotify bridge's live MP3 is
    reopened.
  - #56: the stream reader runs on core 0, and stream starts no longer hold the main loop.
  - All device rows pass, from the laptop with nobody home
    ([results](docs/test-runs/stream-retry-0.1.1-dev.6.md)): the A/B, cuts, router deauthentications, a 45 s Wi-Fi
    block, and H5 at 75-90 ms. Test build: `hatch-rest.streamtest.yaml`.
- **Spotify bridge on the server:** #61 (reviewed, with two more fixes), the optional account lock and discovery
  off, and the `icy-name` header. Live since 12-09; merged into `stream-retry`. Home Assistant's story retry waits
  50 s for the session.
- **Stock library:** the Home Assistant side was deployed 12-09, and S12 passes. `homeassistant/` caught up with the
  live configuration (branch `ha-export-2026-12-09`, merged).
- **Next for 0.1.1:**
  - N1: a night on dev.6, then a bedtime with a stream when the household is back.
  - The maintainer: S10 and H7 at the device.
  - Merge `stream-retry` into `stock-library`.
  - U3 at release.
- **Still the maintainer's for 0.1.0:** BI10 (how to open the case; no public teardown of the Rest 2nd gen exists)
  and X5.

## Update 2026-12-07

- **dev.5 tested 12-06 to 12-07 with nobody home**: S2-S9, every `Sound`, card, display and schedule rows, updates with
  the light dim: all pass ([results](docs/test-runs/stock-library-0.1.1-dev.md), last section). S11 (a stock loop
  overnight, light dim) and all 469 stock MP3s pass too. New driver: `scripts/release-test/sweeptest.py`.
- **#56:** stream starts up to 619 ms, the same just after a restart as at 74 h: not uptime. **#43:** `Parent bus is
  busy` is back in the log with stock loops, probably harmless.
- **Next for 0.1.1:** S10 and H7 (the maintainer), S12 after the Home Assistant deploy (the
  maintainer approves in the HA session), U3 at release, #60, #61.

## Update 2026-11-25

- **Household Hatch: 0.1.1-dev.5** since 11-24 10:21:02 (rollback image `builds/hatch-rest-0.1.1-story.1-8ecaaaf.ota.bin`).
  First night (11-24) clean: no reset, no stall, no rebuffer; Home Assistant saw no drop. Stream starts with the light
  dim at 25 h of uptime (the #56 caveat): at most 224 ms, pass
  ([record](docs/test-runs/stock-library-0.1.1-dev.md), dev.5 paragraph). Its light is still off (since 11-21), so
  the Story Light has had nothing to follow at bedtime.
- **Next for 0.1.1:** S5/S7/S10-S12/U3 on dev.5 (S11 needs a bedtime on a stock loop, the household's call), the Home
  Assistant deploy of the stock library (the maintainer approves in the HA session), #60, #61.

## Update 2026-11-23

- **#55 fixed in 0.1.1-dev.5** (`stock-library`, from branch `led-hwdither`): the light driver writes the LEDC duty
  register's fraction bits itself (no dither timer or task at all). Device test 11-23 by day: H1-H6 and H8 pass
  ([results](docs/test-runs/led-hwdither-0.1.1-dev.5.md)): card MP3 in real time with the light dim, stream starts
  at most 244 ms (at 9-20 min of uptime), three updates with the light dim (four in all). H7 (by eye) is the maintainer's. Test build with the capture
  button: `hatch-rest.ledcheck.yaml` (`scripts/release-test/ledcheck.py`); stream starts and the Story Light:
  `scripts/release-test/streamtest.py`.
- **Household Hatch:** still 0.1.1-story.1 (dev.5 was on it 10:11-10:36 only). Its light has been off since 11-21's
  Cleaning mode script, so the Story Light had nothing to follow on 11-21 and 11-22; told the HA session (its call).
- **Next for 0.1.1:** dev.5 overnight on the household Hatch, stream starts with the light dim at 24 h of uptime on
  dev.5 (as rc.8 T6; #56 grows with uptime), S5/S7/S10-S12/U3 on dev.5, the Home Assistant deploy
  of the stock library (the maintainer approves in the HA session), #60, #61.

## Update 2026-11-22 (the 0.1.1 line)

- **Branch `next-0.1.1`** = `stock-library` + `story-light` (which is `release-0.1.0` + Story Light, #62), version
  0.1.1-dev.4. The light driver is 0.1.0's (rc.8: the `esp_timer` dither and `hold()`); the stock library's core-1
  dither task (#55's fix) is gone with it, because it is associated with #56 (not proven to cause it). So **#55 is open again** for the stock library (card
  MP3s play slow with the light dim): it needs a fix that keeps core 0 free without #56's stalls.
- **Stock library:** S1-S9 and U1-U6 passed on dev.3 ([results](docs/test-runs/stock-library-0.1.1-dev.md)) with
  the old dither task; after #55's rework, S4/S5 (MP3 timing, light dim) and the stream starts (S7) again. Left after
  that: the Home Assistant deploy (the maintainer approves in the HA session), S12, S10 (by ear), S11 (first night),
  U3 (needs a release manifest). Driver: `scripts/release-test/stocktest.py` (volume 0.05; puts Sound and volume back).
- **On the household Hatch: 0.1.1-story.1** (Story Light; branch `story-light`) since 11-20 11:41; the first bedtime
  night passed (#62). 0.1.0 still ships as rc.8 unchanged.

## Update 2026-11-19 (read this first)

- **0.1.0 ships as rc.8, not rc.6.** rc.8 = rc.6 plus the #54 fix (an update from rc.6 with the light dimly lit
  could crash: the driver now lets go of the LEDs during an update; `hold()` in `components/hatch_led/`). rc.7 (#55's
  dither task) was dropped: it made stream-start stalls of the main loop up to 3 s (#56). Record:
  [docs/test-runs/0.1.0-rc.8.md](docs/test-runs/0.1.0-rc.8.md): T1-T7 pass (T6 at 24 h: start stalls at most
  389 ms), soak N1 and N2 pass (a bedtime direct stream with the light dim, stall under 200 ms), B1 (the Spotify
  bridge image) pass. On the device since 11-17 10:45:47 (`builds/hatch-rest-0.1.0-rc.8-2494d5e.ota.bin`).
- **Spotify bridge fixes in 0.1.0** (audited, live on the server since 11-18 08:13): #57 (librespot's dead session
  skipped or cut stories: idle restart, `/status` fields), #58 (the event hook could print into the audio pipe),
  #59 (a podcast episode in a playlist). Home Assistant's side (retry a start, resume after a fault, episodes from
  their show, a wrong-item guard) is in the household's HA only, not in the export. Small audit findings: #61 (0.1.1).
- **Known issues added:** #56 (stream starts pause the clock up to about half a second), #57 (a mid-story fault
  needs an HA resume), #60 (a short network drop ends a story; HA recovery planned, firmware retry in 0.1.1).
- **Left before publishing:** BI10 (the maintainer writes how to open the case; blocker) and X5 sign-off. P1 passes
  after a show fix (11-19, deployed on the server; first item 1.8-2.3 s from Water). By eye and ear, not blockers: R6/R7
  (dim light, update breathing), hold-to-pause then a sound, the light with Room Theme on, #33 at a song's start.
  X1-X3 rerun 11-19: pass. Branch `release-0.1.0` = master + the version string (0.1.0, compiles) + P1 and #60 notes:
  at the go, set the CHANGELOG date, fast-forward master to it, then the release procedure in
  [docs/development.md](docs/development.md) (snapshot, tag, publish).
- **0.1.1:** the stock library (`stock-library`, with #56's rework of #55), #60's stream retry, #61.

## Update 2026-11-14 (the 11-04 section below is the detail)

- **K1 on rc.6: pass on stability (recommended).** Uptime 1,012,031 s at 11-14 10:48: no reboot since rc.6 went on
  (11.7 days). Monitor data for 8 nights (11-02 to 11-06, 11-08 to 11-10): no reboots, no main-loop stalls, no
  errors, no card errors. Stream refills on 11-04 (9.2 s, 13.8 s, 1.0 s, around 19:11) and 11-06 (4.3 s), and an
  11.6 s rebuffer on 11-14 20:20: the Spotify stream over the weak link, issue #52, a known issue for 0.1.0. No data
  11-07 and 11-11 to 11-13 (laptop away). The 11-09 "REBOOTED" line is a monitor false positive (its uptime check
  misfires across an API reconnect; the uptime proves no reboot).
- **New: the stock library** (branch `stock-library`, firmware `0.1.1-dev.1`, reviewed by an audit agent, findings fixed): the rest of the stock
  card plays in place, 129 more `Sound` loops and 469 Rest Mini / Restore tracks as Home Assistant story collections.
  Not copied: 13 GB as WAV would not fit (1.4 GB free on the clone). Plan: **0.1.0 ships as rc.6** (soaked); the
  stock library ships as the first update after it. Device test plan and results:
  [docs/test-runs/stock-library-0.1.1-dev.md](docs/test-runs/stock-library-0.1.1-dev.md). Order: OTA by day with
  nothing playing, S1-S9, then the Home Assistant deploy (needs the maintainer's approval in its session; the
  firmware must be on the device first, rc.6 answers stock paths with `not-found`), then S12 and the first night.
- Still left for 0.1.0: items 1, 2 and 4 below (BI10 case-opening paragraph; the 5-minute daytime checks; P1/P3 on
  the show; sign-off). D9, #52 and D6/H1 checks done on 0.1.1-dev count for 0.1.0 too: the change only touches the
  card player's MP3/44.1 kHz path.

## Where the release stands (2026-11-04)

**On the device: 0.1.0-rc.6** since 11-02 17:41 (image `builds/hatch-rest-0.1.0-rc.6.ota.bin`; rollback to the
long-running rc23: `builds/hatch-rest-0.1.0-alpha.4-rc23.ota.bin`; the stock flash backup is checked against its copy
on the server). rc.6 = rc23 plus the config split, #42 and #43 fixes, the web page and on-device schedule, the update
entity, the sound restore after a power cut, 10 s settings writes, stream prebuffer/refill, Opus streams from Home
Assistant, the decoder on core 0, and the update feedback. Results: [docs/test-runs/0.1.0-rc.1.md](docs/test-runs/0.1.0-rc.1.md).

Done: build, install and update rows (BI1-BI4, BI9), card library (C1, C2), the device rows with the maintainer at the
device (D1-D5, D7, D8, D9 on card playback), Home Assistant rows including the retests after its fixes (#44, #47,
#48, #50 fixed), H10, H11, I1 by hand copy, the web page and schedule (W1, W2), streaming over a slow link (#52, Opus
on rc.6 played through), pre-publish checks (X1-X4). The private GitHub repository has the latest snapshot and CI is
green except the HACS check, which only runs on public repositories. The 2026.10 port branch compiles on 2026.10.1.

Left, in order:
1. **The maintainer:** how to open the case, for [docs/flashing.md](docs/flashing.md). **The release blocks on it
   (BI10).** Also, by day at the device (5 min): watch one update (#53: breathing light, spinner) and pull the plug
   during a stream (D9); listen to one song from Home Assistant now that streams are Opus (#52); a glance at the
   bedtime routine for red or orange (D6, H1).
2. **The Home Assistant side, with the maintainer's approval in its session:** rerun P1 (#49) and P3 (#51) on the
   show, deployed 11-04; #46 needs a listener. The export with the core/extras split is merged (f38b131, after a
   review that put the phone, Spotify account and playlist back to placeholders and fixed the extras guards). The
   export script on precious (`~/scripts/hatch_ha_export.py`) reproduces master's `homeassistant/` byte for byte and
   scans for each of those leaks; it never writes `homeassistant/README.md` or `NOTES.md`, which are edited here. The
   merged Gitea branch `ha-export-core-extras-2026-11-04` (its commit carries a personal e-mail) is the maintainer's
   to delete.
3. **K1:** seven clean nights on rc.6 (counting from 11-02), read each morning with
   `scripts/release-test/soak-report.py`. Night 1 (11-02) and night 2 (11-03) clean; on 11-03 the bedtime Spotify
   stream refilled twice for 3.0 s and 1.4 s (inside the speaker's buffer). Earliest sign-off: the evening of 11-09.
4. **Sign-off (X5) and release:** the procedure in [docs/development.md](docs/development.md) (version 0.1.0, tag,
   release workflow drafts the release with the image and manifest, publish, Pages on "GitHub Actions", make the
   repository public, add it to the Marketplace on a test instance), then the announcement plan's day 0
   ([docs/release-announcement.md](docs/release-announcement.md)).

Any firmware change restarts K1, so rc.6 stays unless the soak finds something.

## Road to the first public release

**Name: Unhatched** (decided 2026-10-30): the GitHub repository is `unhatched`; the Home Assistant integration
keeps the domain `hatch_rest`, shown as "Unhatched" in HACS.

The device works and the household is happy with it. The goal now is a repository that another owner of an
HBREST2 can follow from a closed unit to a working nursery, published on GitHub. Three tracks, device first.
Issue numbers refer to [docs/ISSUES.md](docs/ISSUES.md).

### A. Device kinks

1. **#38, stream reader errors.** Back to *watching*. On 10-25 and 10-26 the Hatch reconnected after Wi-Fi stalls
   and kept reading the Spotify stream; the long silences were Home Assistant script bugs, since fixed. Still
   unknown: whether the audio was audible after the reconnects. If a silent-but-reading case is confirmed, the fix
   is a firmware stall timeout.
2. **Reconnects, not reboots.** The device has been up since 10-17. The monitor reprinted the old reset reason on
   every API reconnect, which read like power cuts; fixed on 10-30 (it now prints the reset reason only when it
   changes, and its uptime check is what reports a real reboot).
3. **Polish:** #11 amp pops (ear test at the device), #33 song-start glitch, #17 effect lost when the light
   turns on from off, #4 44.1 kHz plays at half speed (fix, or document as a limitation), #8 loop time.
4. **Decisions owed by the household:** #36 Room Theme evening cutoff; #14 feed/diaper buttons and the red
   projector; #10 should `Sound = Off` stop a stream; #9 heartbeat inaudible at night.
5. **Spotify:** a toot during a Spotify story is a no-op (#40); direct mode is untested on hardware (#41).
6. **Release candidate 0.1.0-rc.2 (on the device since 11-02 15:58; rc.1 from 12:58):** master on ESPHome 2026.7.4, i.e. the rc23 firmware
   plus the config split and the #42 fix (a superseded item's `Card Ack` was lost to the API's 100 ms state batch;
   found by release test C2). Results so far in [docs/test-runs/0.1.0-rc.1.md](docs/test-runs/0.1.0-rc.1.md):
   C1, C2 and D10 pass on rc23; the Home Assistant side was asked for its rows on 11-02. Next: OTA rc.1 (BI3/BI4,
   maintainer's go-ahead), rerun C1/C2 with the #42 case (`scripts/release-test/cardtest.py`), the listening rows
   with someone at the device, then the seven-night soak.
7. **Release test:** [docs/release-test-plan.md](docs/release-test-plan.md), run on the release candidate:
   every feature, the install and update paths, a stream-drop test for #38, and a seven-night soak. The Home
   Assistant side runs its sections and reports results. Nothing goes public until every blocker passes and
   the maintainer signs off on the results.

### B. Repository clean-up

1. **Done 10-30:** the maintainer's name is out of the tracked files.
2. **Components (D5): done 10-30.** The four headers are the header-only `components/hatch_rest/` component,
   loaded with `hatch_rest:`; the build is unchanged (same image size, same functions). The source is the
   substitution `components_source`: `github://auntiepickle/unhatched@main` by default, so a config that pulls the
   package from GitHub (ESPHome Builder adoption via `dashboard_import`) gets matching components; `hatch-rest.yaml`
   and `unhatched.factory.yaml` set the local `components` (release test BI9).
3. **Current ESPHome:** the firmware is pinned to ESPHome 2026.7.4 because of the patched speaker component, while
   new users (and the Home Assistant side's builder, 2026.10.1 since 10-30) run current versions. Port the patch to
   the current release and re-run the release test on it; until then, never update the Hatch from an ESPHome
   builder that is not 2026.7.4.
4. **Speaker fork: documented 10-30.** `components/speaker/README.md` lists every patch, why, and which are
   general enough for an upstream pull request (shared-speaker state, stale stop, the error backstop).
5. **Home Assistant: export split done 11-04.** Until the integration exists, `homeassistant/` is one household's
   configuration: `packages/core/` (stands alone) and `packages/extras/` (Room Theme and the conductor, Grandparents
   Mode, YouTube), with a start-here README and the minimum set.
6. **HACS integration: skeleton built 10-30** (step 4 of [docs/hacs-plan.md](docs/hacs-plan.md)):
   `custom_components/hatch_rest/` with `hacs.json` at the root. Config flow picks the ESPHome device (checks for the
   firmware's Now Playing and Card Play), a Playback sensor parsed from `Now Playing`, a `hatch_rest.stop` service,
   and Hatch Studio served from `www/` at `/unhatched` (optional, so the household's `/hatch` panel stays). Nine
   tests pass against Home Assistant 2026.10.4 (`~/.cache` venv locally, CI on push). Not yet tried on the live
   instance: the Home Assistant side can copy the folder by hand while the repository is private. Next: step 5.
7. **Self-install path: built 11-02.** `unhatched.factory.yaml` is the release image (no credentials, MAC-suffixed
   name, Wi-Fi from the fallback hotspot; Improv Serial needs ESPHome 2026.10 and comes with the port). CI
   (`release.yml`, on a `v*` tag) builds it, writes `unhatched.manifest.json` and drafts the GitHub release;
   `pages.yml` mirrors the latest published release's files onto GitHub Pages with `static/index.html` (ESP Web
   Tools), because GitHub release downloads have no CORS headers. The firmware's `Firmware` update entity reads the
   release manifest daily and installs over the air (`update:`/`ota:` on `http_request`); `hatch-rest.yaml` removes
   it with `update: !remove` because its credentials are compiled in. `dashboard_import` lets ESPHome Builder adopt
   the device. The API key question is answered: ESPHome 2026.7.4 stores a key set at runtime
   (`save_noise_psk`), and saved Wi-Fi survives updates when the config has no fixed network. Untested until the
   repository is public and has a release: BI5 (browser install on a spare board), BI6/BI11 (the update from one
   release to the next; the first release can only prove the manifest is read). GitHub Pages must be set to
   "GitHub Actions" in the repository settings before `pages.yml` can deploy; 0.1.0 must be a full release, not a
   pre-release, or "latest" does not resolve.
8. **History:** keep `notes/` and [docs/journal.md](docs/journal.md), since they explain why things are the way
   they are, trimmed of session chatter.
9. **CI: written 10-30, runs after the next push.** `.github/workflows/ci.yml`: validates the three YAML files with
   throwaway secrets, compiles every Python file, checks shell syntax and runs the conductor tests (content tests
   skip without `extracted/`), then compiles the full firmware on pushes. Later: hassfest and the HACS action.
10. **Version 0.1.0:** a release section in `CHANGELOG.md`, a tag and a GitHub release. Users build their own
   images, because a build embeds Wi-Fi secrets.

### C. Publishing

1. **Private repository created 2026-10-30:** <https://github.com/auntiepickle/unhatched>; its `main` is the local
   `publish` branch (remote `github`). `publish` holds clean snapshots of `master`, committed with the GitHub
   account's no-reply identity: each new snapshot is made by `scripts/publish-snapshot.sh "<message>"` (master's tree
   minus HANDOFF.md and the design review, `commit-tree` onto `publish`), so a push
   (`git push github publish:main`) fast-forwards and never needs force. `master` is never pushed.
2. A private repository first, reviewed on GitHub, then made public. HACS works only with public repositories,
   so the integration is tested by hand until then. Creating the repository and every push need the
   maintainer's go-ahead.
3. An identifier scan before every push: names, addresses, MACs, serials, host and share names.
4. Public only after the release test passes and the maintainer approves it.

## Current state (2026-10-18)

- One Hatch Rest 2nd gen (HBREST2, ESP32-WROVER-E, 16 MB flash, 8 MB PSRAM) runs ESPHome 2026.7.4 from
  `hatch-rest.yaml` and is adopted by Home Assistant. Firmware `0.1.0-alpha.4` **rc23** is on the device
  (flashed 2026-10-11): the device owns its playback state (`Now Playing`, `Card Ack` with request tags, `Echo`),
  plus the issue #38 backstop. Nightly use since 2026-10-01. Daytime "power-on" resets are usually a toddler
  unplugging it.
- **All library audio plays from the microSD card.** `/Playtime/` on the cloned card holds WAV copies of every
  song, joke, phonics clip, story and sound effect (547 files). `Card Sync` fills it from Home Assistant's
  `www/hatch/card/`; `Card Play` plays one file (`path[@offset][#tag]`) and `Card Ack` answers with the tag.
  Streams over Wi-Fi are a daytime-only fallback, except the two streaming sources below.
- **Spotify on the Hatch** ([runtime/spotify/](runtime/spotify/)): a Spotify Connect receiver ("Nursery Hatch" in
  the app) and a bridge that serves a 48 kHz mono MP3 stream. Home Assistant starts and stops the Hatch from the
  receiver's events under the household guards; the app's volume and the Hatch's volume sync both ways; a pause
  keeps the Hatch on Spotify; the end of an album ends story time (Water comes back). "Hatch…" playlists are
  bedtime-story collections and appear in Hatch Studio. This streams at night by explicit decision: the one
  exception to card-only. Without Home Assistant the bridge drives the Hatch itself (direct mode).
- **Home Assistant owns the behaviour:** bedtime and nap routines, story and song pickers (with Shuffle), the
  toot button (card-only, interrupts and resumes), Grandparents Mode, Room Theme, the content mirror, the Spotify
  automations and the Hatch Studio panel (2.4.1 live since 2026-10-18). A scrubbed export is in
  [homeassistant/](homeassistant/); it lags the live configuration and is regenerated before a release.
- **The Playtime show** (`scripts/hatch-show.py`) runs in a container next to Home Assistant ([runtime/](runtime/));
  `scripts/hatch-modes.py` is its `:8098` control API (control endpoints answer loopback only; `/status` is open
  on the LAN). The show follows `Card Ack` tags. The source of truth is this repository; the container mounts a
  copy, and every deploy is done by the Home Assistant side with the maintainer's approval.
- **Content** is built on a workstation (`scripts/show/build.py`; `card_export.py` and `manifests.py` for the
  card) and pushed to Home Assistant over a file share. Audio files are not in the repository.
- **Watching the device:** `scripts/hatch-status.py` (read-only snapshot, `--idle`, `--logs`, `--echo`) and
  `scripts/hatch-monitor.py` (a user service that logs every state change, reboot and warning; see
  [docs/development.md](docs/development.md)). Read the monitor log before guessing what happened overnight.
- The unit runs from a **cloned** microSD card. The original card was imaged (verified, two copies) and has since
  died; the image is the record of the stock contents.
- The stock firmware exists only as the 16 MB flash backup (verified, two copies). Rollback = write that
  image to offset 0. The UART wires have been removed.

## House rules for the content

- Kid-safe only. "Toot", never the other word: everything spoken goes through
  `scripts/show/content/kid_words.json` / `scripts/kidify.py`, and the Home Assistant side applies the same
  table.
- No red or orange light at night; pink is preferred.
- Punchlines get a real beat (about 1.4 s) before them; dialogues use two voices; no canned giggles.
- Night paths always win: sleep mode blocks scenes, toots, effects and new playback.

## Hard rules

- **Never commit or push** firmware images, flash, NVS or SD-card backups, extracted card contents, analysis
  output, logs, `secrets.yaml` or `scripts/conductor/config.json`. They are ignored by git; check
  `git ls-files` before publishing.
- **The flash backup is secret and irreplaceable.** It holds Wi-Fi credentials and the device's cloud
  certificate and key, and it is the only way back to stock. Keep two copies. Roll back with the full image
  only.
- **Backup before any write** on any new unit, and treat the eFuse gate as a hard stop: if
  `FLASH_CRYPT_CNT` is not 0 or `ABS_DONE_0` / `ABS_DONE_1` is not False, do not flash.
- **LED duty ceilings are the stock limits:** red 50 %, green 37.5 %, blue 25 %, white 25 %. Never raise
  `max_power`.
- **The verified card image is the master copy of the stock contents.** The firmware must never format a
  card. Writes are allowed only into `/Playtime/`.
- **No 44.1 kHz and no `use_apll`.** Prepare music with `scripts/prep-audio.sh` (48 kHz mono FLAC).
- **On a unit that still runs stock firmware, do not hold the connect button (GPIO36) while applying
  power.** It starts the vendor recovery app, which has not been analysed.
- After an `esptool` command with `--baud 460800 --after no-reset`, run `scripts/stub-baud-reset.py` before
  the next `esptool` call.
- Daytime flashing only, and never while audio plays. An OTA cuts whatever is playing.
- Deploys to the Home Assistant host (show files, the panel, the Spotify container) go through the Home Assistant
  side and need the maintainer's direct approval there; never work around that.
- Spotify audio is never saved as files or put on the card; librespot's own encrypted cache is the only cache.

## Key facts

- **LEDs:** PWM 19531 Hz, 12-bit. R GPIO5, G GPIO18, B GPIO19, W GPIO4. Rail enable = expander OUT0.
- **Expander:** AW9110B at 0x58, SDA GPIO0, SCL GPIO22. OUT0 LED rail, OUT1 SD power, OUT2 amplifier,
  OUT3 ID sense, OUT4 volume up, OUT5 brightness up, OUT6 nightlight, OUT7 volume down, OUT8 brightness
  down (buttons active low, polled every 50 ms), OUT9 touch enable. All enables active high.
- **Touch ring:** GPIO33, active high, pull-down. **Connect button:** GPIO36, active low.
- **Audio:** I2S BCLK GPIO26, WS GPIO25, DOUT GPIO21, 16-bit, `stand_msb`, mono, no MCLK, into an NS4188;
  amplifier off 3 s after playback ends. Media player format FLAC 48000 mono.
- **Clock:** TM1652, UART TX GPIO27, 19200 8O1.
- **SD:** SDMMC 1-bit, CLK GPIO14, CMD GPIO15, D0 GPIO2; stock tracks in `/Rest_Sounds/WAV/`, the library
  in `/Playtime/`.
- **Also on I2C:** DA213 accelerometer at 0x27 (unused).
- **Network:** node name `nursery-hatch`, API port 6053, OTA port 3232. Hatch MACs start `34:94:54`.
- **GPIO0** is I2C SDA and the boot strapping pin: low at power-up means download mode.
- The ESPHome API is one ordered TCP stream: once a `device_info()` round trip answers, every state the
  device sent before it has arrived. The show uses that to tell "card did not start" from "late state".

## Lessons that cost time

- Verify playback by reading state back (`SD Sound Playing`, the media player state), never by "no errors in
  the log". A soak without read-back is not a soak.
- Home Assistant's view of the device lags by seconds on a weak Wi-Fi link. Any "it did not start, stream
  instead" logic must wait and check freshness, or it will kill a card item that is playing.
- `pkill -f` / `pgrep -f` with a pattern that appears in the same command line kills the calling shell.
- OpenBeken caches scripts by file name: a changed script needs a new name or a reboot.
- A build or download job on the machine that serves audio makes the audio stutter. Nothing serves audio
  from a workstation any more; keep it that way.
- Never block while holding a lock in a streaming server: one slow client froze the whole Spotify bridge for
  25 s (2026-10-15) and ended a story. Drop slow clients without waiting.
- A `.gitignore` line with a trailing comment never matches; comments go on their own line.
- When a story or song "did not stop", read the device's `Now Playing` and the show's `/status` before blaming
  the dashboard: on 2026-10-17 the switch was off and the song really was still playing.

## Where things are

| What | Where |
|---|---|
| Firmware configuration | `hatch-rest.yaml`, `hatch-rest-minimal.yaml`, `hatch-rest-ble.yaml`, `components/` (`hatch_rest/` board support, `hatch_led/`, the patched `speaker/`) |
| User documentation | `README.md`, `docs/` |
| Flash and upgrade procedures | `docs/flashing.md`, `docs/development.md` |
| Chronological log (append new entries) | `docs/journal.md` |
| Issue list | `docs/ISSUES.md`, details in `docs/issues/` |
| BLE OTA first-flash tools | `scripts/ble_ota/` (first_flash.py is the entry point) |
| Wireless OTA analysis | `analysis/wireless-ota-analysis.md` |
| Reverse-engineering notes | `notes/` (index: `notes/README.md`) |
| Playtime show, content build, conductor | `scripts/hatch-show.py`, `scripts/show/`, `scripts/conductor/` |
| Show runtime container | `runtime/` |
| Spotify Connect receiver and bridge | `runtime/spotify/` |
| Device snapshot and monitor | `scripts/hatch-status.py`, `scripts/hatch-monitor.py` |
| Hatch Studio panel | `custom_components/hatch_rest/www/hatch-portal.js` (docs in `portal/`) |
| Home Assistant integration | `custom_components/hatch_rest/`, `hacs.json`, tests in `tests/` |
| Home Assistant configuration (scrubbed export) | `homeassistant/` |
| Non-secret dumps from the original unit | `dumps/` (your own unit's go to the ignored `dumps/local/`) |
| Local only, ignored by git | `backups/`, `firmware/`, `analysis/`, `extracted/`, `logs/`, `builds/`, `.esphome/`, `secrets.yaml` |
