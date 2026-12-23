# Changelog

All notable changes to this project are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **`Start Bedtime`** (button): the schedule's bedtime, now: its light, volume, playlist or sound, and the clock goes dark. The
  page's scene Bedtime and Siri start the same one, so there is only one bedtime.
- **`Child Lock`** (switch, off at first): the ring and every button do nothing, and the clock says LOC while it is on. The page, the schedule and
  Home Assistant work on. Without a phone: hold Volume - and Brightness - together for five seconds.
- **The setup page is the Hatch's own** (`components/hatch_rest/setup.html`, `hatch_setup.h`), in place of ESPHome's: it lists each
  Wi-Fi once, shows the password on request, and says how to see that it worked and which address to open. It also answers when a
  Hatch has lost its Wi-Fi. **Its network is named like the Hatch** (`hatch-rest-1a2b3c`, no longer `Hatch-Rest Fallback`), and
  that name is its address, too. [The first start](docs/first-start.md) goes through it.
- **What the ring and two of the buttons do can be chosen**, on the page (Settings or More, "Buttons") and in Home Assistant:
  `Ring Tap Action`, `Ring Double Tap Action`, `Ring Triple Tap Action`, `Ring Hold Action`, `Nightlight Button Action`,
  `Connect Button Action` (selects). Besides what they did before: the bedtime sound on or off, start bedtime, wake up,
  everything off, clock on or off, nothing. They start as they were; only the release image's "two arrows" button starts with
  nothing, because the toot needs Home Assistant. **`Ring At Night`** (switch, off): double tap, triple tap and hold also while
  the clock is dark ([gestures](docs/gestures.md)).
- **The clock has its own quick controls**: a tap on the lamp's clock opens them (on and off, brightness, faces). Until now a
  tap there did the same as one on the light. On a short screen the lamp moves up, so that the clock stays in view.
- **`Sleep Timer`** (number, minutes, 0 = none; counts down by itself): then the sound goes off, and the light with
  **`Sleep Timer Light`** (switch, on at first). It runs on the device. It ends early at bedtime and wake-up time, when
  a scene or Home Assistant starts a night or a nap (the clock goes dark and a sound begins, within a minute) unless it was set in
  the ten minutes before, and two minutes after everything was turned off by hand; after a power cut it starts over
  (`components/hatch_rest/hatch_evening.h`).
- **The schedule's lights can be chosen: `Bedtime Light` and `Wake Light`** (texts: `15 ff4d8c`, `30 white`, `off 15 ff4d8c`).
  They start as they were: dim pink, and soft white where `Morning Light` is on. On the page each has a screen with colors,
  brightness and "Show it for a moment".
- **`Clock Brightness`** (number, 50 % = as it was): the 21 steps of the clock's chip.
- **Plus and minus beside the page's sliders** for volume and brightness: a tap is one step, holding goes on.
- **Spotify playlists on the device's own page**, started by the device itself (`components/hatch_rest/hatch_shelf.h`,
  `/playlists`): beside the sounds, in the quick controls, in scenes and at bedtime (then the bedtime sound takes over). Add
  them by link or from the account; playlists whose name starts with "Hatch" show up by themselves. The device keeps the
  Spotify login for this (docs/spotify.md says how, and how to forget it). An announcement during the bedtime playlist ends it,
  and the bedtime sound follows. Not tried on a device yet.
- **At night an announcement no longer ends the sound**: while the clock is dark, a card sound that a stream interrupts comes
  back three seconds after it, when the stream was shorter than a minute and nobody chose something else.
- **The device's own page** (`www/hatch-config.js`) replaces ESPHome's built-in one: the lamp as the light switch, in the
  colour and brightness of the real one; sounds, scenes, volume; a schedule with a picture of the day; updates; Wi-Fi and
  Spotify status. It is laid out for every phone from 320 px wide to an iPhone Duo, folded, open and sideways, with nothing
  on the fold. Every tap shows at once and is taken back when the device does not get it; scrolling over a slider does not
  change it; a connection that has gone silent is noticed after 25 seconds. `tests/webui` tests it against a stand-in and on
  a device, and measures every screen at 22 sizes.
- **The lamp on the page is a 3D render that turns**: drag it, or use the arrow keys; the clock goes round with it, and the
  buttons and the cable's port are on the back. The page puts it together from layers in the light's colour and brightness.
  The device serves them itself at `/lamp` (141 KB, kept by the browser after the first visit).
- **`Stop Sound`** (button): stops whatever plays, Spotify and streams included. Holding the ring pauses Spotify, too.
- **`Bedtime Volume`** (number, 25 % at first): what the on-device schedule sets the volume to at bedtime. Until now the
  night was as loud as the afternoon had been.
- **`Morning Light`** (switch, off at first): at the schedule's wake-up time a soft white light comes up over a minute, instead
  of the light going off.
- **Full screen lamp, quick controls over it**: the first screen is the lamp, what plays, Stop, and "Controls". That button or a
  tap on the lamp opens a small sheet with Light, Sound, Scenes and More; "Full screen" on the same spot, another tap on the
  lamp or a swipe down puts it away. A tap on the lamp no longer switches the light: the light has its own on/off button.
  Left alone for twenty seconds the sheet goes by itself (Settings, "Full screen after 20 seconds"). Sideways the controls stand
  beside the lamp.
- **The clock's faces move on the page, too**: the lamp in the page plays the same pictures as the Hatch (`tests/webui/faces.py`
  takes them from `display_art.h` and checks that they stay the same).
- **`/card-file` answers `Range` requests** and `/sound-path` knows the twelve Rest sounds, so a phone can play a few seconds
  of any of them.
- **`Time Zone`** (text, a POSIX rule kept in flash), which the page can set from the phone, and **`Firmware Version`**.
- **Spotify on the device itself (alpha):** the Hatch is a Spotify Connect speaker with no server and no Home
  Assistant. An app on the same network sees it in its device list (the device's name; `spotify_name` sets
  another), logs it in when it is picked (Premium account), and the Hatch fetches and decodes the music itself:
  Vorbis 160 kbit/s, converted to the speaker's 48 kHz mono. Play, pause, skip, seek and volume work from the
  app; the Hatch's `Volume` and the app's slider follow each other; whatever starts last has the speaker (Spotify
  stops the sound loop, a sound pauses Spotify); a session handed over paused stays paused. `Now Playing` shows
  `spotify|Title - Artist`; the new diagnostic sensor `Spotify Connect` shows `starting`, `ready`, `connected`,
  `playing` or `off-after-crash`. The receiver announces its client id, which the Spotify apps of December 2026
  need before Spotify lets a speaker fetch music. Tested on one unit with a desktop app, not yet by ear; see
  [docs/spotify.md](docs/spotify.md). The receiver is [cspot](https://github.com/feelfreelinux/cspot) (a git
  submodule: clone with `--recurse-submodules`), with fixes of ours in `components/cspot_lib/cspot_patched`.
- **Story Light** (#62): while a story plays (any stream, such as a Spotify story: the Hatch can't tell a story
  stream from a song; a card file under `Playtime/stories/`; or a stock-library track played with `Card Play`) and the light is on with no effect, the light swells gently with the voice: it rests below its
  set level in the quiet and rises to it, never above, when someone speaks. Unlike `Audio Reactive` and `Beat` it
  also runs at night (clock display off), because it only dims and moves slowly. It scales the LEDs only, so the
  light's state in Home Assistant never changes; a light that is off stays off (switched off mid-story it fades out
  from where it is), and a real effect wins. New entities: `Story Light` (switch, on by default) and `Story Light
  Depth` (number, 40 %, at most 60 %).
- **Everything on the stock card plays** (0.1.1-dev.1): the card also carries the audio of Hatch's other products,
  about 117 hours that the firmware could not play (44.1 kHz WAV plays at half speed; the rest is MP3). The card
  player now decodes MP3 and converts 44.1 kHz to 48 kHz on a decoder task on the second core, so the files play from
  the card where they are, with no copy and no stream. `Sound` lists the 129 other sleep sounds after the twelve
  Rest sounds (`scripts/stock_sounds.py` generates the list from the card listing); `Card Play` takes paths in the
  stock folders; Home Assistant gets them as story collections, with toot and
  resume. Plain WAVs (the Rest sounds, the `/Playtime` library) still play exactly as before. Card MP3s and 44.1 kHz
  files now also play in real time with the light dimly lit (#55, fixed in 0.1.1-dev.5; see Changed).
- `tests/host/run.sh`: the decoder built on a PC against the firmware's own MP3 and resampler sources, checked for
  pitch, length, offsets, seamless loops and clicks.
- **`Volume`** (0.1.1-dev.7): the speaker's volume as a number entity. The device's own web page shows no media
  player, so without Home Assistant the volume could only be set with the buttons; now the page has a slider and the
  REST API takes `POST /number/Volume/set?value=45`. It follows the speaker whoever changes the volume.
- **A first-run page** (`static/index.html`, the browser installer): five steps from an open Hatch to a working one
  with no Home Assistant, the install button in its place, the version it installs, and a plain statement when no
  release is published yet. `scripts/preview-install-page.sh` serves it locally with a locally built image.

### Changed
- **Bluetooth is only up while there is no Wi-Fi.** It is used for Wi-Fi setup alone and held about 40 KB of the
  ESP32's internal RAM. It now starts when no network is stored, or when the stored one has been out of reach for
  three minutes, and stops two minutes after Wi-Fi is back. A config that uses Bluetooth for something else sets
  `bluetooth_for_setup_only: "false"` and `esp32_ble: enable_on_boot: true`, as `hatch-rest-ble.yaml` does.
- **The light's fine dimming steps come from the LED hardware** (#55, 0.1.1-dev.5): the light driver writes the
  four fraction bits of each LED channel's duty register itself (1/16 of a step; the hardware lengthens that share
  of 16 PWM periods by one step) instead of alternating whole steps from a 1 kHz timer on the first core. Nothing
  runs between light changes any more, so the card decoder keeps its core: with the light dim a 94.12 s card MP3
  plays in 94.3 s (before: 99.0 s, running dry at the end), and stream starts with the light dim stay in 0.1.0's
  range. The brightness levels are the same as before. The configuration check now also requires the four light
  outputs to be LEDC channels 0-3 in colour order, not inverted, with no `min_power` or `power_supply`, `max_power`
  set and at most its limit, and a frequency that gives 12-bit duty (9766-19531 Hz; a configuration with
  another frequency built before and is now refused). `unhatched.yaml` sets all of this.
- `hatch_rest` refuses a configuration without a `hatch_led` light, with a clear message: updates take over that
  light's LEDs (#54). Configuration check only; the firmware is unchanged.
- **The stream reader runs on the first core** (#56, 0.1.1-dev.6), one priority step below the decoder. It was free
  to run on the main loop's core and, while a stream filled its buffer, could hold the clock, buttons and light for
  up to about half a second at a stream start.
- Spotify bridge: optional `SPOTIFY_LOCK_USER` (the only account the bridge may run as; another account's sign-in is
  undone) and `SPOTIFY_DISCOVERY=off` (no Spotify Connect discovery on the local network: only the stored account can
  use the Hatch). Both off by default. The audio stream carries an `icy-name` header, which marks it as live.

### Fixed
- **Next Sound never lands on an alarm.** The card's sounds are in order of the alphabet, and after Airplane Cabin came three alarms.
- **While the clock is off the ring and the night light button come on softly** (at most 15 %, the night light 5 %), and the bedtime
  sound starts at the bedtime volume. A new Hatch starts at 30 % instead of full white.
- **The page:** minus never switches the light on; full screen shows only the lamp; Stop, then Play brings back what played;
  playlists are there on the first opening; no white flash when it opens in the dark.
- **Updates from GitHub:** the HTTP client's send buffer (512 bytes) was too small for the address GitHub redirects a
  release download to, so the `Firmware` entity could not check or install. Now 2048; proven on a device.
- Spotify: quick repeated skips, requests lost while the connection is rebuilt, a seek before the first track has opened,
  and the next track's request competing with the start of the one just picked.
- **A short network drop no longer ends a story** (#60, 0.1.1-dev.6): a stream from a file (with a length, such as a
  story from Home Assistant's `/local`) that drops picks up at the same byte with an HTTP Range request, and a live
  MP3 stream (the Spotify bridge, internet radio) is opened again. The device tries for a minute; meanwhile the audio
  pauses and the speaker stays "playing", so Home Assistant doesn't take the drop for the end of the story. Streams
  through Home Assistant's proxy end as before (opening one again would start it over).
- Spotify bridge (#61): librespot exiting by itself froze the play position as "playing"; the idle heal could kill a
  sign-in in progress (it now waits 30 s); the event hook did nothing when started without stderr; a malformed event
  time could break `/status` or the thread that restarts librespot; a track title could fake a sign-in in the log
  matching. With `runtime/spotify/test_spotify_bridge.py`.

### Upgrading
- From 0.1.0 or later: nothing to do.
- From 0.1.0-rc.6 (testers): turn the light off before updating. With the light dimly lit, rc.6's update feedback
  can crash the update; the Hatch then restarts on rc.6, unharmed (#54). Earlier builds had no update feedback.

## [0.1.0] - 2026-11-XX

First public release. ESPHome 2026.7.4 (ESP-IDF) on a Hatch Rest 2nd gen (HBREST2). Everything below has been on
the device as release candidates rc5 to rc23 of `0.1.0-alpha.4` (2026-10-03 to 2026-10-11); 0.1.0 is that firmware
plus the configuration split, the #42 fix, the release image with its install page and update entity, and the web
page and schedule for use without Home Assistant. Tested on one unit; the Rest+ 2nd gen is untested. 

### Added
- **Sound comes back after a power cut** (rc.3): the loop sound that was playing starts again by itself, before the
  clock has the time; settings are written to flash every 10 s instead of 60 s.
- **Streams ride out a slow link** (rc.4 to rc.6): Home Assistant sends streams as Opus (about a sixth of FLAC's
  data), the Hatch buffers about 6 s before a stream starts and pauses to refill instead of stuttering (logged), and
  the decoder runs on the second CPU core so the clock, buttons and light never wait for it.
- **Update feedback** (rc.6, reworked in rc.8): while an update installs, the light breathes blue and the clock shows a spinner beside
  the percentage; after the update reboot a short chime plays in the daytime.
- **Install from the browser** (`unhatched.factory.yaml`): a release image with no Wi-Fi password, API key or OTA
  password inside. CI builds it and attaches it to each GitHub release; the install page at
  <https://auntiepickle.github.io/unhatched/> (ESP Web Tools) flashes it from Chrome or Edge over the same four UART
  wires. The device then opens the `Hatch-Rest Fallback` hotspot with a captive portal to take your Wi-Fi, and Home
  Assistant discovers it. The name is `hatch-rest-` plus the last
  six digits of the MAC address. Wi-Fi and an API encryption key set later from Home Assistant are stored in flash
  and survive updates. Until a key is set the API is unencrypted and there is no OTA password, like every ready-made
  ESPHome image. `hatch-rest.yaml` still builds a copy with credentials compiled in. The backup and eFuse gate stay
  mandatory before either path.
- **Updates from the device**: a `Firmware` update entity reads the release manifest
  (`https://github.com/auntiepickle/unhatched/releases/latest/download/unhatched.manifest.json`) once a day; Home
  Assistant shows "Update available" with the release notes and an Install button that flashes the release image
  over the air (ESPHome's `http_request` OTA). Release image only: a build with compiled-in credentials removes the
  entity (`update: !remove`) and is updated by rebuilding from the new tag with `esphome run`. `dashboard_import`
  lets ESPHome Builder adopt the device and rebuild it. Installing from one release to the next is first possible
  with the second release.
- **Use without Home Assistant**: the device's own web page at `http://<device-ip>/` (ESPHome `web_server`, every
  control and a REST API), password-protected when `web_server: auth:` is set (`hatch-rest.yaml` takes
  `web_username` and `web_password` from secrets; the release image has no password). An on-device schedule:
  `Schedule` switch, `Bedtime` and `Wake Time` times, `Bedtime Sound` select. At Bedtime the device starts the
  chosen sound, sets the light to a dim pink and turns the clock display off; at Wake Time it turns the clock display
  on, stops the sound and turns the light off. Kept across reboots; changeable from the web page or Home Assistant.
- **Unhatched Home Assistant integration (preview)** (`custom_components/hatch_rest/`, `hacs.json`): pick the
  ESPHome device in a config flow, a Playback sensor from the firmware's own `Now Playing`, a `stop` service,
  and Hatch Studio served and registered by the integration. Tests in `tests/`.
- CI (`.github/workflows/ci.yml`): configuration validation, Python and shell checks, conductor and integration
  tests, a firmware build, hassfest and the HACS check.
- **Playback state owned by the device** (rc23, design review F1/D1): `Card Play` accepts a request tag
  (`path@offset#tag`); the `Card Ack` sensor answers with it (`playing:`, `done:`, `stopped:`,
  `error:<reason>:`); `Now Playing` reports card, loop, stream or idle; the `Echo` text is an ordered round trip
  for Home Assistant. Callers can wait for their own answer instead of inferring a start from
  `SD Sound Playing` after fixed delays.
- **SD-card library** (`hatch_card.h`): `Card Sync` downloads WAV copies of all show content from Home
  Assistant into `/Playtime/` on the card (CRC-checked, resumable, PSRAM buffers, keeps going during card
  playback, pauses only for streams); `Card Play` plays one file once, with an optional `@offset`.
  `Card Sync Status`, `Card Sync Stop`. Every song, joke, phonics clip, story and toot now plays from the
  card; streams are a daytime fallback.
- **Display overlays** (`hatch_osd.h`): every change shows briefly on the clock (mode names, volume,
  brightness), then the display returns to its mode. `Face` select (Talk, Surprised, Happy, Wink) for
  punchlines.
- Health sensors: `Heap Free`, `PSRAM Free`, `Loop Time`, `WiFi Signal`, `Uptime`, `Reset Reason`.
- `hatch-rest-ble.yaml`: experimental passive Bluetooth proxy variant (compiles; not soaked).
- Playtime show: previous/next track, princess playlist, resume after a power cut or move, reload between
  items, card-first with a round-trip freshness check before any stream fallback (never at night).
- Hatch Studio 2.2.2 (`portal/`): card-first play on the Hatch, phone preview, overrides editor.
- **Spotify on the Hatch** (`runtime/spotify/`): a Spotify Connect receiver ("Nursery Hatch" in the Spotify app)
  and a bridge that serves it to the Hatch as a 48 kHz mono stream. With Home Assistant, an automation starts and
  stops the Hatch under the household guards, the app's volume and the Hatch's volume stay in sync both ways, a
  pause keeps the Hatch on Spotify and the end of an album ends story time; without Home Assistant, the bridge drives
  the Hatch itself over ESPHome's API. Explicit tracks play as silence.
- Hatch Studio 2.4.0: a Spotify category in the library lists the "Hatch…" playlists Home Assistant finds and plays
  them on the Hatch.
- Hatch Studio 2.4.1: now-playing and the library's playing state come from the device's own `Now Playing` sensor
  (rc23+); `card_play` values with a `#tag` are recognised.
- Spotify bridge: direct mode (`HATCH_HOST` + `HATCH_API_KEY`) drives the Hatch over ESPHome's API without Home
  Assistant; `/status` reports `lag_s` so a controller can let the last seconds of a story play out.
- `scripts/hatch-status.py` (read-only snapshot, `--idle`, `--logs`, `--echo`) and `scripts/hatch-monitor.py`
  (a user service logging every state change, reboot and warning).
- Hatch Studio 2.3.0: configurable through the panel `config` (entity prefix, content path, helper and script
  ids, scenes, night entities, scene hours, toots), so it installs on another Home Assistant without editing
  the file; slimmer Now tab (display controls live on the Display tab); dead code removed; keyboard focus,
  tab and pressed-state semantics for assistive tech; fits a 360 px phone; a Reload button when the library
  fails to load. Behaviour without `config` is unchanged.
- `runtime/`: container for the show next to Home Assistant. `homeassistant/`: scrubbed HA configuration.
- `scripts/show/manifests.py`: rebuilds the content manifests from disk.
- LICENSE: GPL-3.0-or-later.

### Changed
- The project is named **Unhatched**.
- The root headers are now the header-only `components/hatch_rest/` component, loaded with `hatch_rest:`
  (design review D5). The build is unchanged.
- The firmware config is split into `unhatched.yaml` (the device package, no credentials) and `hatch-rest.yaml`
  (one unit's name and secrets). Where the components come from is the `components_source` substitution.
- Hatch Studio's file moved to `custom_components/hatch_rest/www/hatch-portal.js`.
- `hatch-status.py` and `hatch-monitor.py` accept a list of addresses in `HATCH_HOST`; the monitor prints the reset
  reason only when it changes.
- Night guard (rc15): with `Clock Display` off, Beat and Audio Reactive hold the light steady.
- Speaker media player buffer 2.5 MB; I2S speaker buffer 3 s (rc17).
- Serial logging off (`baud_rate: 0`, rc18): UART logging during connection errors tripped the task watchdog.
- `audio_busy` counts streams only (rc20), so Card Sync continues while the card plays.
- Stories are exported at 24 kHz so the whole library fits the card's 16 GB partition.
- Home Assistant URLs in the firmware come from the `ha_url` secret instead of being hard-coded.
- Playtime show voices: Chatterbox for the storyteller and the kid, Kokoro for phonics.

### Fixed
- An update no longer crashes when the light is dimly lit (rc.8, #54): the update feedback's LEDC hardware fade raced the light's dither on the other core. The light driver now lets go of the LEDs while an update installs, and the breathing runs on its own timer.
- Selecting `Sound = Off` within a few seconds of picking another sound no longer leaves the new sound looping; a
  switch no longer fails with `Parent bus is busy` and a one-second gap (#43).
- A `Card Ack` for an item that another `Card Play` or `STOP` replaced is no longer lost to the API's 100 ms state batch (#42).
- Playtime show: switching Playtime off now stops the card item it had started (it played on before);
  `/status` reports the current item for as long as the show runs, and null once it exits.
- Spotify bridge: dropping a stalled listener no longer blocks under the lock (the whole bridge froze ~25 s and ended
  a story); listeners may lag up to 60 s and catch up. The receiver advertises only the LAN address; the event hook
  runs from an executable copy; volume is linear at 100 % with librespot's softvol undone (was ~-24 dB).
- Spotify bridge: when librespot's connection to Spotify closes while nothing plays, the bridge restarts librespot,
  so the next play doesn't hit the dead session (librespot 0.8.0 only finds out when a request fails, and that request
  stops playback: a story was skipped, another cut short; #57). `GET /status` adds `session_dead_s`, `session_up_s`,
  `spirc_fault_s` and the play `position`, so a controller can retry a start or resume a story after such a fault.
- Spotify event hook: a failed webhook printed its error into librespot's stdout, which is the audio pipe, and the
  rest of the stream played as noise; the hook now writes nothing there (#58).
- Playtime show: started while a loop sound (Water) was playing, it quit a few seconds in, taking the loop that was on
  before for a sound someone chose; and its first item now starts within about 2 s (it waited 1.6 s for the light
  effect, which now follows while the item plays). Release test P1.
- Story lists: a podcast episode in a "Hatch…" Spotify playlist keeps its kind (`:episode`), so it is no longer
  asked for as a track that doesn't exist (#59).
- OOM abort after Card Sync (rc16), "Parent bus is busy" on card start (rc17), task watchdog from UART
  logging (rc18), card full at 8.2 GB (rc19).
- A streamed item that stays PLAYING after a reader error now stops itself after 10 s (rc21, backstop; #38).
- The Playtime control API answers `POST` (on/off, toot, scenes, skip) only from loopback or the hosts in
  `HATCH_CONTROL_ALLOW`; `GET /status` stays open on the LAN (design review D2). Its process check no longer
  counts a shell whose command line merely mentions the show.
- `.gitignore` lines with a trailing comment never matched (git has no inline comments), so
  `scripts/conductor/config.json` was tracked; the comments are on their own lines now and the file is untracked.

### Known issues

Open issues a user can meet.

- Tested on a single unit (HBREST2) in one nursery; the Rest+ 2nd gen is untested and its battery hardware is not
  supported.
- The firmware needs the patched copy of ESPHome's `speaker` component in `components/speaker/`, so it builds only
  with ESPHome 2026.7.4; a mixer-based design would remove the patch (#5).
- 44.1 kHz audio plays at half speed; 32 kHz and 48 kHz are correct. Prepare audio at 48 kHz (#4).
- After a Wi-Fi stall a stream reconnects and keeps reading as far as the logs show; whether it is always audible
  afterwards is not confirmed (#38).
- `Sound = Off` does not stop a stream; it only stops the card loop (#10).
- Turning the light on from off drops the effect; set the effect after the light is on (#17).
- Small clicks and pops on some audio transitions (#11), and an occasional glitch at the start of a card song while
  the light and the display change at the same moment (#33).
- The Beat effect does not follow every song well; the show uses a smooth swell for ballads instead (#18).
- Some scrolled names read oddly: the 7-segment display cannot draw K, M, W or X (#34).
- The heartbeat sound is barely audible at night volumes (#9).
- Loop Time is about 20 ms idle and 50 ms or more while streaming (#8).
- No sound-level calibration at the pillow has been done; set the volume by ear and start low (#3).
- Spotify: a toot during a Spotify story does nothing (#40); direct mode (the bridge without Home Assistant) has
  only been tested against a simulated device (#41).
- Spotify: a story can still end early when librespot's connection dies while it plays; the bridge reports it
  (`spirc_fault_s`, `position`), but the automation that resumes the story is in the maintainer's Home Assistant,
  not in this release's export (#57).
- A short network drop ends a stream: a story stops and the sound loop comes back (#60).
- When a stream starts, the clock, buttons and light can pause for a fraction of a second (up to about half a
  second in testing) while the Hatch fills its buffer; the sound is not affected (#56).
- `Custom` display animations generated by `scripts/ai-display-art.py` with a local language model are hit and
  miss (#6).
- The Bluetooth proxy variant (`hatch-rest-ble.yaml`) compiles but has not been soaked (#2).
- The status indicator LEDs and the accelerometer are not used (#1).

## [0.1.0-alpha.4] - 2026-10-02

### Added
- **Beat** light effect. The light rests dimmed and flashes up on transients such as drum hits and claps. A hit
  is spectral flux well above its own running average. Live settings: `Beat Sensitivity`, `Beat Decay`, and the
  base level from `Reactive Depth`.
- **Display** select, so the 4-digit display can show more than the time:
  - `Clock`
  - `Bunny`: a hopping bunny, one hop per beat
  - `Ticker`: scrolls `Display Text`, with `Ticker Speed`
  - `Text`: up to 4 still characters
  - `Talk`: a face whose mouth moves with speech
  - `Custom`: an AI-generated animation sent as text in `Display Art` (`scripts/ai-display-art.py`)
  - 14 clock-art animations (`display_art.h`, previews in `docs/display-art.md`)

  Animations obey `Clock Display`: off means blank.
- Touch-ring gestures: double tap = skip, triple tap = next colour, hold = pause/resume. There is also a
  `Gesture` event entity for playlists (`docs/gestures.md`).
- The connect button plays a toot (daytime only).
- Update progress on the clock during an OTA: `P 42`, then `donE` or `Err`.

### Changed
- Level tap: 10 ms blocks, and a flux (first-difference) measure next to the level.
- Audio Reactive auto-gain start and floor halved, to match the quieter alpha.3 levels.
- Card-sound themes follow the nursery colour rule: Heartbeat pink instead of amber, Twinkle pale blue instead
  of gold.

### Known issues
- Loop Time reaches 50-70 ms while streaming with API clients attached. It is about 20 ms when idle.
- `Custom` animations from the local 8B model are hit and miss.

## [0.1.0-alpha.3] - 2026-10-02 (never tagged; superseded by alpha.4)

### Changed
- Card sounds play with the stock per-track gain: mono 50 %, stereo 64 %, and extra cuts for pink noise, dryer
  and heartbeat.
- Streams play at half scale, so volume 100 % is the same ceiling for every source.

### Added
- Health sensors: `Heap Free`, `Heap Max Block`, `Loop Time`, `WiFi Signal`.

### Fixed
- The amp dropped 3 s into a stream.

### Verified on the unit (2026-10-02 desk test)
- Fade to Off, track-to-track switching, rapid switching, and Off during a fade-in.
- Card ↔ stream hand-overs.
- HA's Wake routine.
- Clean at full volume.
- Heartbeat (8 kHz) and Birds (16 kHz) play at the right speed.
- All six buttons and the touch ring.

## [0.1.0-alpha.2] - 2026-10-01

### Added
- `hatch_led` light driver: its own brightness mapping (curve on intensity only, linear colour,
  per-channel floors). Low brightness levels are now visible and mixed colours keep their hue.
- **Audio Reactive** light effect, themed per card sound, with live `Reactive Smoothing` / `Reactive Depth`.
- Fades in the card player: sounds ramp in, and ramp out on Off or when switching tracks.
- `Clock Display` switch.

### Fixed
- Amp switched off 3 s after any volume change or pause during card playback.
- Reboot (and silence) after 15 min without a Home Assistant connection.
- Media format declared as 48 kHz (44.1 kHz plays at half speed; still open).

### Known issues
- Fade-out to Off and track-to-track switching are untested on the unit.
- Card tracks play 6-12 dB louder than with the original firmware (no per-file gain table yet).
- Heartbeat (8 kHz) and Birds (16 kHz) are untested sample rates.

## [0.1.0-alpha.1] - 2026-10-01

First alpha. ESPHome 2026.7.4 (ESP-IDF) on a Hatch Rest 2nd gen, flashed over UART after an eFuse check
and a verified full flash backup. Tested on one unit.

### Added

- RGBW light on four PWM channels, limited to the stock LED duty ceilings (50 / 37.5 / 25 / 25 %).
- Clock on the TM1652 display (12-hour, SNTP) with a `Clock Display` switch.
- Five buttons through the AW9110B expander, the connect button and the touch ring as binary sensors, with
  on-device actions: volume up/down, brightness up/down, nightlight toggle, touch toggles the light.
- I2S audio through the NS4188 amplifier, with automatic amplifier enable.
- Looped playback of the stock WAV tracks from the microSD card (`hatch_sd.h`), selected with the `Sound`
  select, and an `SD Sound Playing` binary sensor.
- Streaming through the speaker media player (declared format FLAC, 48 kHz, mono; FLAC, MP3 and WAV
  decoders), with hand-over between stream and card playback.
- OTA updates, encrypted native API, fallback access point.
- `hatch-rest-minimal.yaml` for the first serial flash.
- `scripts/backup-and-gate.sh` (eFuse gate and verified 16 MB backup) and `scripts/prep-audio.sh` (audio
  preparation).
- Documentation: hardware, flashing, audio, Home Assistant, development.

### Known issues

- 44.1 kHz audio plays at half speed; 32 kHz and 48 kHz are correct.
- `use_apll: true` makes audio scratchy and must not be used.
- Requires a locally patched copy of ESPHome's `speaker` component (`components/speaker/`); without it card
  loops are switched off after any stream.
- Tested on a single unit only; Rest+ 2nd gen untested.
- Status indicator LEDs, accelerometer and Bluetooth are not used.
