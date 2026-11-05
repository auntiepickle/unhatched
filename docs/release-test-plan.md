# Release test plan

Every feature is checked on the real device before a public release, and the maintainer signs off on the
results. Nothing is published as a release until every **blocker** row passes; a failed non-blocker either gets
fixed or goes into the release notes as a known issue.

## How to run it

- Run it against the exact release candidate: record the git tag, the ESPHome version and the image sizes.
- Copy the tables into `docs/test-runs/<version>.md` and fill in a result and a note for every row.
- Daytime only, at low volume (0.15 or less), except the listening tests, which need someone at the device.
- Flash by day, and never while audio plays. The Home Assistant side runs its own tests and reports results.
- A failure becomes an issue in [ISSUES.md](ISSUES.md) with the row ID.

Columns: **B** = blocker (must pass), **L** = needs someone listening or watching at the device.

## 1. Build, install and update

| ID | B | L | Check | Pass when |
|---|---|---|---|---|
| BI1 | B | | `esphome config` on `unhatched.yaml` and `unhatched.factory.yaml` (no secrets), and on `hatch-rest.yaml`, `hatch-rest-minimal.yaml` and `hatch-rest-ble.yaml` with `secrets.yaml.example` | All five validate |
| BI2 | B | | Clean checkout, release build | Compiles; image sizes recorded |
| BI3 | B | | OTA to the release candidate | Reconnects within 2 min; the version is reported; the light, `Clock Display` and the loop sound that was playing come back (the flash procedure stops the sound first, so normally none) |
| BI4 | B | | OTA back to the previous release, then forward again | Both directions work |
| BI5 | B | | Install page (<https://auntiepickle.github.io/unhatched/>) with the release image (`unhatched.factory.yaml`) from Chrome or Edge, on a spare ESP32 board first and then on the device | Flashes from the browser; Wi-Fi set from the `Hatch-Rest Fallback` hotspot's captive portal; the device comes up as `hatch-rest-<MAC suffix>`; Home Assistant discovers it; an API encryption key set from Home Assistant survives a reboot |
| BI6 | | | Update entity on the release image | `Firmware` reads the manifest at `releases/latest/download/unhatched.manifest.json` and reports the latest release; a build from `hatch-rest.yaml` has no update entity |
| BI7 | B | | Follow the README from a fresh checkout up to the flashing step | Every command works as written; no step relies on knowledge outside the docs |
| BI8 | B | | Backup and eFuse gate script on the bench (read only) | Reads the eFuses, stops on a bad gate, verifies two reads of the flash |
| BI9 | B | | A config outside the checkout that pulls `unhatched.yaml` from the release tag (`packages:` with `github://`) | Validates and builds; the components come from the same tag (`components_source`) |
| BI10 | B | | Opening the case is documented in [flashing.md](flashing.md): fasteners, clips, which cable to unplug, where the module sits | A reader can open the unit from the text alone (written by the maintainer, who opened it) |
| BI11 | | | Update from the previous release to the new one through the `Firmware` entity on the release image | Home Assistant shows "Update available" with the release notes; Install downloads and flashes the image over the air; the device comes back on the new version with its Wi-Fi and API key. First possible with the second release; the first release records "manifest read, version compared" |

## 2. The device on its own

| ID | B | L | Check | Pass when |
|---|---|---|---|---|
| D1 | B | L | Unplug while a `Sound` loops and the light is on; plug back in | The light, `Clock Display` and the loop sound come back by themselves (settings changed more than 10 s before the cut); the loop plays without a gap over two cycles |
| D2 | B | L | Every stock Sound from the `Sound` select | Each plays at the right speed and pitch |
| D3 | B | L | Volume up/down, brightness up/down, nightlight buttons | Each acts on the device and shows an overlay |
| D4 | | L | Touch ring tap, double, triple and hold; connect button toot ([gestures.md](gestures.md)) | Each does what the doc says |
| D5 | B | L | Light colours, warm white, full brightness range | Smooth at low brightness; maximum within the stock LED duty ceilings |
| D6 | B | L | Night presets | No red or orange at night |
| D7 | | L | Audio Reactive and Beat effects | Follow the sound by day; hold still with the clock display off |
| D8 | | L | Clock, display modes, text, face, overlays | Correct time; each mode shows; overlays return to the mode |
| D9 | B | | Power cut during card playback, and during a stream | Clean boot; card intact; `Card Sync Status` not in error |
| D10 | B | | Health over 24 hours (monitor log) | No reboots; free heap stable; no repeated loop stalls |
| W1 | B | | The device's web page at `http://<device-ip>/`, on a build with `web_server: auth:` set and on the release image | Reachable; every control listed in the README acts on the device; with auth set the page asks for the user name and password from secrets and refuses without them; the release image opens without a password |
| W2 | B | L | The on-device schedule: set `Bedtime` and `Wake Time` two minutes ahead, pick a `Bedtime Sound`, switch `Schedule` on, with Home Assistant disconnected | At Bedtime the chosen sound starts, the light goes dim pink and the clock display turns off; at Wake Time the clock display turns on, the sound stops and the light goes off; the four settings are still there after a reboot |

## 3. Card library

| ID | B | L | Check | Pass when |
|---|---|---|---|---|
| C1 | B | | `Card Play` a song, a story, a joke and a toot, each with a tag | `Card Ack` goes `playing:` then `done:` with the tag; `Now Playing` matches |
| C2 | B | | Offset (`@sec`), `STOP`, a missing file, a bad path | Starts at the offset; `stopped:`; `error:not-found`; `error:bad-request` |
| C3 | B | | `Card Sync` with a few changed files | Completes, CRC-checked; pauses for a stream; resumes after a reboot |
| C4 | B | | Card listing before and after C1 to C3 | Only `/Playtime/` changed; stock folders untouched |

## 4. Streaming

| ID | B | L | Check | Pass when |
|---|---|---|---|---|
| S1 | B | L | A song URL and a TTS message from Home Assistant | Play, end, return to idle; the card loop is restored where the routine expects it |
| S2 | B | L | Drop the stream source mid-play (restart the server that serves it) | The Hatch either reconnects **audibly** or goes idle within 30 s; never PLAYING and silent (#38) |
| S3 | | | `Sound = Off` during a stream | Matches the #10 decision |
| S4 | | | A 44.1 kHz file | Documented as a known limitation, or fixed (#4) |

## 5. Home Assistant behaviour

| ID | B | L | Check | Pass when |
|---|---|---|---|---|
| H1 | B | L | Bedtime routine, end to end, at night | Lights, clock off, the card loop, sleep mode; no red; nothing streams that shouldn't |
| H2 | B | | Nap, Lullaby and Wake Up routines | Each runs as configured; Wake Up clears sleep mode |
| H3 | B | L | Story picker: pick, count 3, Shuffle on and off, Next, Prev, Stop | The picked story plays first; Shuffle only picks what follows; Stop ends the chain |
| H4 | | | Song picker and repeat | Plays the pick; repeat behaves |
| H5 | B | L | Toot during a card song, a card story and the show | Toot, then resume at the position; blocked in sleep mode |
| H6 | B | | Sleep guard | Blocks scenes, toots, effects and new playback, except songs and stories marked fine for night (a story when the child wakes, by design); night paths win |
| H7 | | | Grandparents Mode on and off; the 06:00 reset | As configured |
| H8 | | L | Room Theme by day; the evening cutoff | Follows the song; exits cleanly; stops at the #36 cutoff |
| H9 | B | | Every Nursery dashboard button | Each does what its label says, with and without the show running |
| H10 | B | | Hatch Studio on a desktop and a phone | Opens; Now follows the device; Library play and preview; the Spotify tab |
| H11 | B | | Restart Home Assistant mid-day | Entities, show control and the Spotify webhook recover without help |

## 6. Playtime show

| ID | B | L | Check | Pass when |
|---|---|---|---|---|
| P1 | B | L | Playtime on, Next, Prev, Toot, Stop; Playtime off | First item within 3 s; each control works; off stops the current item |
| P2 | | L | Princess music, Clean Up and Get Dressed scenes | Each runs and ends cleanly |
| P3 | B | | The Hatch's API drops for a few seconds mid-item | The show reconnects and carries on |
| P4 | | | `/status` from the LAN; a control POST from the LAN | Status answers; control is refused unless allowed |

## 7. Spotify

| ID | B | L | Check | Pass when |
|---|---|---|---|---|
| SP1 | B | L | Play to "Nursery Hatch" from a phone; pause; resume | Plays; a pause keeps the Hatch on Spotify; resume continues |
| SP2 | B | L | Volume from the app and from the Hatch | Syncs both ways; the Hatch keeps its volume at session start |
| SP3 | B | L | Let an album end | Story time ends; the card loop comes back |
| SP4 | B | L | A playlist story collection from Home Assistant | The picked story first; the count; the Shuffle rule |
| SP5 | B | | At night with and without the night switch; a bedtime story run | Blocked at night unless the switch is on; a story run is allowed |
| SP6 | | L | Toot during a Spotify story | Matches the #40 decision |
| SP7 | B | L | Restart the bridge container mid-story | As S2: audible reconnect or a clean stop, and the story run notices |
| SP8 | | | Direct mode with Home Assistant out of the loop (#41) | Works, or the release notes mark it untested |

## 8. Home Assistant integration (once it exists)

| ID | B | L | Check | Pass when |
|---|---|---|---|---|
| I1 | B | | Install from the repository through HACS (or the Marketplace) on a test instance | Installs; the config flow picks the device; the panel appears |
| I2 | B | | `hassfest` and the HACS action | Both pass with no ignores |
| I3 | | | Upgrade from the previous release | Settings and entities survive |

## 9. Soak

| ID | B | L | Check | Pass when |
|---|---|---|---|---|
| K1 | B | | Seven nights in a row on the release candidate | No unexplained silence, no reboot lines in the monitor log, no stuck stream; each morning `scripts/release-test/soak-report.py` (one night from the monitor log: reboots, stalls, errors, stream refills) and the Home Assistant traces are read |

## 10. Before publishing

| ID | B | L | Check | Pass when |
|---|---|---|---|---|
| X1 | B | | Identifier scan of the publish branch | No names, addresses, MACs, serials, host or share names beyond the documented examples |
| X2 | B | | `git ls-files` | No images, backups, logs, secrets or audio |
| X3 | | | Links in the README and docs | All resolve |
| X4 | B | | Licence, `CHANGELOG.md` version, release notes | Present; the notes list every known issue from this run |
| X5 | B | | Maintainer sign-off | The maintainer has read the results and approves the public release |
