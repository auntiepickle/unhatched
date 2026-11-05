# Development

## Setup

- ESPHome **2026.7.4** with the ESP-IDF framework. The configuration sets `min_version: 2026.7.0`, but only
  2026.7.4 has been tested, and `components/speaker/` is a patched copy of that release.
- `secrets.yaml` next to the YAML files, created from `secrets.yaml.example`. It is ignored by git.

## Files

| File | Role |
|---|---|
| `unhatched.yaml` | The device package: full firmware, no credentials (validates on its own) |
| `hatch-rest.yaml` | One unit: the package plus name, Wi-Fi, API key and OTA password from `secrets.yaml` |
| `hatch-rest-minimal.yaml` | Boot, Wi-Fi, API, OTA, light. First serial flash and a safe fallback image |
| `components/hatch_rest/hatch_sd.h` | SD mount and WAV loop player |
| `components/hatch_rest/hatch_card.h` | The `/Playtime/` library: Card Sync downloader and play-once |
| `components/hatch_rest/hatch_osd.h`, `display_art.h` | Display overlays, the talking face, clock art frames |

The four headers form the header-only `hatch_rest` component, loaded with a top-level `hatch_rest:` key; ESPHome
includes every header of a loaded component in the generated main file, so the lambdas use them directly.
| `hatch-rest-ble.yaml` | The full config plus a passive BLE proxy (experimental) |
| `components/speaker/` | Patched ESPHome `speaker` component, loaded with `external_components` |
| `components/hatch_led/` | The RGBW light output with the stock duty mapping |

`hatch-rest.yaml` and `hatch-rest-minimal.yaml` use the same node name, so either can be sent to the device over the air; `unhatched.factory.yaml` builds the release image under the name `hatch-rest` (plus a MAC suffix at runtime).

## Build, flash, logs

```sh
esphome config  hatch-rest.yaml                        # validate
esphome compile hatch-rest.yaml                        # build only
esphome run     hatch-rest.yaml --device <device-ip>   # build + OTA
esphome logs    hatch-rest.yaml --device <device-ip>   # live log over the network
```

The first serial flash is described in [flashing.md](flashing.md). Serial logs are on UART0 at 115200 baud
if the wires are still attached.

The device log is the ground truth when testing. Useful tags: `aw9110b` (expander), `hatch_sd` (card mount,
track start, read errors).

## Test helpers

`scripts/hatch-api.py` talks to the device over the ESPHome native API. It reads the API key from
`secrets.yaml` and never prints it. It needs the `aioesphomeapi` Python package.

```sh
export HATCH_HOST=<device-ip>          # the default is the address of the original unit
scripts/hatch-api.py list
scripts/hatch-api.py light <r> <g> <b> <w> <brightness 0..1>
scripts/hatch-api.py off
scripts/hatch-api.py select sound Water
scripts/hatch-api.py play http://<host>/file.flac
scripts/hatch-api.py stop
scripts/hatch-api.py volume 0.4
scripts/hatch-api.py switch clock off
```

`scripts/hatch-watch.py [seconds]` prints button and touch events. It can miss very short presses; use the
device log when it matters.

Other scripts:

| Script | Purpose |
|---|---|
| `backup-and-gate.sh` | eFuse gate and full flash backup ([flashing.md](flashing.md)) |
| `stub-baud-reset.py` | Returns the esptool stub to 115200 baud after a fast read |
| `prep-audio.sh` | Audio preparation recipe ([audio.md](audio.md#preparing-music)) |
| `backup-sd.sh`, `write-new-card.sh`, `fat32_ls.py` | Imaging the microSD card, writing a clone, listing a FAT image |
| `copy-to-smb.sh` | Copy the card image to an SMB share you own (`SMB_HOST`, `SMB_SHARE`) |
| `hatch-api.py`, `hatch-watch.py` | Native API helper (list, light, play, select...) and a state watcher |
| `hatch-show.py`, `hatch-modes.py` | The Playtime show and its `:8098` control API (see `runtime/`) |
| `show/` | Content build: `build.py` (TTS), `card_export.py`, `manifests.py`, `verify.py` |
| `conductor/` | Room-light conductor driven by the show's beat maps |
| `kidify.py`, `loudnorm.py` | Kid-safe word table; loudness normalisation used by `prep-audio.sh` |
| `ai-display-art.py` | Ask a local LLM (Ollama) for a 7-segment animation |
| `archive/` | One-off investigation scripts from the bring-up (stock-firmware swap test, image diffs, bad-sector rescue, audio analysis, radare2 pin map); kept for reference, not maintained |

Some scripts still contain addresses and names from the original bench setup.

## What to test after a change

1. Boot log: expander configured without warnings, SD mounted.
2. Light: red, green, blue, warm white.
3. Clock shows the time; `Clock Display` off blanks it.
4. Each button and the touch ring.
5. A card sound plays past its loop point; `Off` stops it and the amplifier switches off 3 seconds later.
6. Hand-over in both directions: stream, then card sound; card sound, then stream. The card sound must
   keep playing after a stream has been played earlier in the same boot. This is the case the speaker patch
   fixes.

## Rules that must not be broken

- **LED duty limits:** `max_power` 50 % red, 37.5 % green, 25 % blue, 25 % white. Never raise them.
- **Never format the SD card**, and never write outside `/Playtime/` from the firmware (`format_if_mount_failed`
  stays `false`; the stock `Rest_Sounds` folders are read-only for us).
- **Never commit** `secrets.yaml`, flash or card images, stock firmware, extracted audio or logs. Check
  `git ls-files` before publishing.
- **No `use_apll`** and no 44.1 kHz pipeline format ([audio.md](audio.md#sample-rate-bug)).
- Do not add an I2C bus on GPIO13/23 on a plain Rest.

## Tags and versions

- Releases follow semantic versioning with pre-release suffixes: `v0.1.0-alpha.1`. The version is also set
  in `esphome: project:` in `unhatched.yaml` and listed in [CHANGELOG.md](../CHANGELOG.md).
- `known-good-*` tags mark states that ran on the device during bring-up and can be used as rollback
  points: `known-good-controls`, `known-good-sd`, `known-good-sd2`, `known-good-48k`, `known-good-clock`.

## Release procedure

GitHub `main` is a snapshot branch: the local `publish` branch holds clean snapshots of `master` made by
`scripts/publish-snapshot.sh` (master's tree without the maintainer-only files, committed with the GitHub account's
identity), and `git push github publish:main` fast-forwards it. `master` is never pushed. HACS installs from GitHub
releases, not from tags alone. The maintainer pushes and publishes in person.

1. Run the [release test plan](release-test-plan.md) on the release candidate. Record every row in
   `docs/test-runs/<version>.md`. A failed blocker stops the release; a failed non-blocker becomes a known issue.
2. In `CHANGELOG.md`, replace the date placeholder of the release section with the release date and check that its
   "Known issues" list matches the test run. Leave "Unreleased" empty.
3. Set `esphome: project: version` in `unhatched.yaml` to `<version>` (drop the `-rc.N` suffix) and the version in
   `custom_components/hatch_rest/manifest.json` and the README badges. `components_source` needs no change: `unhatched.yaml`
   points at `github://auntiepickle/unhatched@main` for configs that pull the package from GitHub (ESPHome Builder
   adoption), and the checkout builds (`hatch-rest.yaml`, `unhatched.factory.yaml`) override it with `components`. Validate and compile `hatch-rest.yaml`.
4. Write `docs/release-notes-<version>.md` (the GitHub release body). It lists every known issue from the test run.
5. Commit on `master`. Run the identifier scan (test plan X1) and `git ls-files` (X2).
6. Snapshot to the publish branch and tag it there:
   ```sh
   scripts/publish-snapshot.sh 'Unhatched <version>'
   git tag -a v<version> publish -m 'Unhatched <version>'
   git push github publish:main
   git push github v<version>
   ```
7. The tag push runs `.github/workflows/release.yml`: it checks that `esphome: project: version` equals the tag,
   compiles `unhatched.factory.yaml` and creates a **draft** release titled `Unhatched <version>` with
   `docs/release-notes-<version>.md` as its body and three assets: `unhatched-<version>.factory.bin` (browser
   install), `unhatched-<version>.ota.bin` and `unhatched.manifest.json` (one manifest for ESP Web Tools and the
   devices' update entity, which fetches `releases/latest/download/unhatched.manifest.json`; its name never changes).
   Review the draft and publish it as a full release, not a pre-release, or `latest` does not move. If the build
   fails, fix on `master`, snapshot again, move the tag and re-run the workflow; it replaces the draft's assets.
8. Publishing the release runs `.github/workflows/pages.yml`, which deploys `static/` to GitHub Pages with a copy of
   the three assets (GitHub release downloads have no CORS headers, so the installer reads the manifest from its
   own origin). Open the Pages site and check that the install button shows the new version. Pages also redeploys
   on a push to `main` that touches `static/`, and by hand from the Actions tab.
9. Check that the hassfest and HACS jobs of `.github/workflows/ci.yml` are green on `main`. If one fails, fix it on
   `master`, snapshot again, move the tag and edit the release; do not leave a red release.
10. After publishing, add the repository to HACS as a custom repository (type Integration) on a test instance and
    install the release (test plan I1). Confirm the config flow picks the device and the panel appears.
11. Open the next release: an empty `## [Unreleased]` section above the release in `CHANGELOG.md`, a line in
    `docs/journal.md`, and the next pre-release string (`<next>-rc.1`) in `unhatched.yaml` with the first change.

## Upgrading ESPHome

The vendored `speaker` component must match the installed ESPHome release.

1. Check whether upstream has fixed the pipeline state bug. If so, delete the `external_components` block
   and `components/speaker/` and skip the next steps.
2. Copy `esphome/components/speaker` from the new release over `components/speaker/`, keeping
   `components/speaker/README.md`.
3. Re-apply the changes marked `HATCH PATCH` in `media_player/audio_pipeline.cpp` (compare with the
   previous version in git).
4. Update the version mentioned in `components/speaker/README.md` and in the YAML comments.
5. Compile both YAML files, flash, and run the full test list above, in particular step 6.

Other build settings to re-check after an upgrade, because they work around ESPHome defaults: the
`include_builtin_idf_components` list and the `CONFIG_FATFS_LFN_*` options (SD card), and the
`audio: codecs:` list (without it only the FLAC decoder is built).

## Background reading

- [notes/README.md](../notes/README.md): index of the reverse-engineering notes
- [journal.md](journal.md): chronological log

## Tests

- Conductor: `python3 scripts/conductor/test_conductor.py` (four tests need the local `extracted/` content and skip
  without it).
- Integration: in a virtual environment with `pip install pytest-homeassistant-custom-component`, run
  `python -m pytest` from the repository root (`pytest.ini` points at `tests/`).
- CI runs both, validates the five YAML files, builds the firmware and runs hassfest and the HACS check.

Release test rows that a laptop on the LAN can run against the device are in `scripts/release-test/` (currently
`cardtest.py`: C1, C2 and the #42 case; `devicetest.py`: every sound and display mode and the #43 cases;
`scheduletest.py`: the on-device schedule; all at low volume, restoring what they found) and the soak summary
`soak-report.py [YYYY-MM-DD]` (one night of the monitor log; exit status 1 when the night needs a look).

## Watching the device

`scripts/hatch-status.py` prints a read-only snapshot (firmware build, media state, light, `Now Playing`, `Card Ack`,
health sensors); `--idle` exits 0 only when nothing plays (use it as a gate before an OTA), `--logs 20` streams the
device log for 20 s, `--echo` times an `Echo` round trip. `scripts/hatch-monitor.py` logs every watched state change,
reboot, reconnect and warning, one line per event, and reconnects by itself. Run it as a user service:

```ini
# ~/.config/systemd/user/hatch-monitor.service
[Unit]
Description=Hatch Rest read-only monitor
After=network-online.target
[Service]
ExecStart=/usr/bin/python3 -u %h/unhatched/scripts/hatch-monitor.py
WorkingDirectory=%h/unhatched
StandardOutput=append:%h/.local/share/hatch-monitor/monitor.log
Restart=always
RestartSec=10
[Install]
WantedBy=default.target
```

`systemctl --user enable --now hatch-monitor`. Both scripts read the API key from `secrets.yaml` and never print it;
`HATCH_HOST` overrides the device address. The log is the first place to look when something happened overnight.

Both scripts take `HATCH_HOST`, which may be a comma-separated list, for example the LAN address and then the
address a VPN maps it to. They use the first address that completes the encrypted API handshake, so another
device at the same address on a different network is never mistaken for the Hatch. For the service, put the
list in a drop-in (`systemctl --user edit hatch-monitor`, `Environment=HATCH_HOST=...`).
