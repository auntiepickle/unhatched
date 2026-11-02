# Hatch Studio (Home Assistant panel)

A sidebar page in Home Assistant for managing a Hatch Rest 2nd gen running ESPHome (by default the node
`nursery-hatch`). It's a single file, `hatch-portal.js` (in `custom_components/hatch_rest/www/`), version **2.4.1**. There is no build step and nothing is
loaded from the internet. It is a plain Web Component (`<hatch-portal>`) that uses HA's `panel_custom` interface
(`hass`, `narrow`, `route`, `panel`) and your HA theme colours, so it works in light and dark themes. It's
designed for a phone (360 px and up).

## What it does

- **Now**
  - Shows what's playing: an HA stream, a night sound looping from the card, or a library file played
    from the card (falling back to HA's `now_playing` helper when the card request says STOP).
  - A big **Stop** button (`script.hatch_stop`).
  - Volume, the card night sound, Previous / Next (`script.hatch_previous`, `script.hatch_next`) and Toot!
    (`script.hatch_toot`).
  - Light: on/off, brightness, colours from the nursery palette (pink, lavender, blue, teal, mint and warm
    white), and the effect (None / Audio Reactive / Beat).
  - A one-line Display summary with a "Display →" link to the Display tab.
  - Mode toggles: Playtime, Room Theme and Grandparents. (Sleep mode is read-only; when it's on, the night
    banner says so.)
- **Scenes** (on the Now tab): big buttons, by default **Clean Up** (`script.hatch_scene_cleanup`) and **Get
  Dressed** (`script.hatch_scene_dressed`). They only appear when the scripts exist, run only inside
  `scene_hours`, and are disabled in night mode; HA guards them too.
- **Library**
  - Songs (with colour swatch, effect badge and duration), jokes (knock-knock with two voices or call &
    answer, princess, riddles), animal facts, phonics (letters, words, rhymes), Pip & Dot chipmunk skits,
    silly lines, song tags, dubs and toots.
  - Category chips and a search box. If the index files can't be fetched, a note names them and offers **Reload**.
  - ▶ (big) plays it on the Hatch, card-first (nothing in the panel streams): songs → `script.hatch_play_song`
    (a running song or Play-all is ended first), toots → `script.hatch_toot`, everything else →
    `script.hatch_play_item`. HA owns the guards, the take-over, the song's light colour and the daytime-only
    stream fallback. While that item plays on the Hatch the button shows ■ and a tap runs `script.hatch_stop`
    (also at night). Disabled with "Hatch offline" when the speaker or Sound select is unavailable.
  - 🎧 (small) previews the file on this phone (HTML audio from `<base>`).
- **Editing (v2)**: tap ✎ on a library item to open its editor. Changes are saved through HA, which owns
  `overrides.json`.
  - Songs: "In the show" toggle, colour (pink, lavender, blue, teal, mint), effect (Beat / Audio Reactive /
    None) and "Reset to default". Warm white isn't offered (the backend stores RGB colours only), but a
    stored white override is shown as selected.
  - Jokes, facts, chipmunks, phonics, silly lines and song tags: "In the show" toggle and reset. Toots, dubs
    and scene clips can't be edited.
  - In the list, items that are off are greyed out with an OFF badge. Edited items show their override colour
    and effect, marked "• edited".
  - Editing is allowed in night mode (it plays nothing).
- **Display**
  - All display modes, "Say on display" (Display Message) with a live 7-segment preview, and the Display on/off
    switch.
  - Display Text, with a 7-segment preview in both Text (still) and Ticker (scrolling) styles. It uses the
    firmware's own font table, so the preview matches the real display.
  - Talk face.
  - Sliders for beat sensitivity and decay, reactive depth and smoothing, and ticker speed.
  - A preview and editor for the Custom animation (Display Art).
- **Card**: sync status, with progress while syncing and "N of M on card" when done. Also Sync / Stop sync
  buttons and the per-folder counts from `card/index.txt`.
- **Health strip** (always visible): Wi-Fi, free heap, loop time, uptime and reset reason. A value turns
  amber when Wi-Fi is below -75 dBm, heap is below 120 KB, or loop time is above 30 ms.

**Night mode.** When any `night_entities` helper is on (by default `input_boolean.grandparents_mode` or
`input_boolean.nursery_sleep_mode`), a banner appears. Everything that plays audio or changes the light or
display is then disabled (Play on Hatch, Previous / Next, Toot, scenes, night sound, colours, effect,
brightness, display mode and message, Card Sync). Some things still work:

- **Stop** and volume.
- Switching the light, the display or Playtime / Room Theme **off** (not on).
- Toggling Grandparents mode.
- Previews on the phone, and library edits.

Entities are found automatically: `<domain>.<prefix><suffix>` for each suffix in the table below (default prefix
`nursery_hatch_`). HA's `_2` duplicate suffix is tolerated. A control is hidden when its entity doesn't exist. The
page updates only the parts whose entity state changed.

## Install

**With the Unhatched integration (preview):** nothing to copy. The integration serves the panel from
`custom_components/hatch_rest/www/hatch-portal.js`, registers it as "Hatch Studio" at `/unhatched`, derives the
entity prefix from the device you picked, and changes the cache-busting tag whenever the file changes.

**By hand** (`panel_custom`):

1. Copy `custom_components/hatch_rest/www/hatch-portal.js` to `/config/www/hatch/portal/hatch-portal.js`. It is served as
   `/local/hatch/portal/hatch-portal.js`.
2. Add this to `configuration.yaml` and **restart HA** (`panel_custom` is only read at startup):

```yaml
panel_custom:
  - name: hatch-portal
    sidebar_title: Hatch
    sidebar_icon: mdi:weather-night
    url_path: hatch
    module_url: /local/hatch/portal/hatch-portal.js?v=2.4.1
```

### Cache-busting

Browsers and the companion app cache `/local` files hard. After every update to `hatch-portal.js`, bump the
`?v=` query on `module_url` to the new `VERSION` and restart HA (a `?v=` bump without a restart does nothing;
`panel_custom` needs the restart to pick it up). On a phone, you may also need to pull to refresh, or clear the
companion app's frontend cache.

## Configuration

Everything house-specific has a default in `DEFAULTS` at the top of `hatch-portal.js` and can be overridden
from the `config:` block of the `panel_custom` entry. Without a `config:` block the panel behaves exactly as
the defaults say. Unknown keys are ignored; malformed values fall back to the default.

```yaml
panel_custom:
  - name: hatch-portal
    sidebar_title: Hatch
    sidebar_icon: mdi:weather-night
    url_path: hatch
    module_url: /local/hatch/portal/hatch-portal.js?v=2.4.1
    config:
      prefix: nursery_hatch_          # ESPHome object_id prefix (see the entity table)
      base: /local/hatch              # same-origin root of themes/, show/, sfx/, card/, overrides.json
      helpers:                        # override any key; the others keep their defaults
        stop: script.my_hatch_stop
        sleep: input_boolean.kids_asleep
      scenes:                         # replaces the default two; icon: sparkle | shirt | moon | bulb | cloud | ...
        - entity: script.hatch_scene_cleanup
          label: Clean Up
          icon: sparkle
        - entity: script.hatch_scene_dressed
          label: Get Dressed
          icon: shirt
      night_entities: [grandparents, sleep]   # helper keys; any one "on" = night mode
      scene_hours: [7, 19]                    # scenes run from 07:00 up to 19:00
      toots: [braap, deflate, flutter, rising, rumble, squeaky, squeaky_long, tiny, trumpet_long, short, pffff, squeak, long]
```

| Key | Default | What it does |
|---|---|---|
| `prefix` | `nursery_hatch_` | Entity id prefix: the panel looks for `<domain>.<prefix><suffix>`. Also suffixes the browser-storage key that remembers the open tab, and appears in the "no … entities found" footer. |
| `base` | `/local/hatch` | URL root for every fetch: `themes/manifest.json`, `show/show_manifest.json`, `show/learn/index.json`, `show/jokes.json`, `card/index.txt`, `overrides.json`, and the preview audio. |
| `helpers` | see the helper table | Map of logical key → entity id. Merged key by key over the defaults, so you can replace just one. Extra keys are resolved too (useful with `night_entities`). |
| `scenes` | Clean Up + Get Dressed | List of `{entity, label, icon}`. `label` defaults to the script's object id; an unknown `icon` becomes `sparkle`. Only scenes whose script exists are shown. |
| `night_entities` | `[grandparents, sleep]` | Helper keys (from `helpers`) whose `on` state puts the panel in night mode. |
| `scene_hours` | `[7, 19]` | `[start, end]` hours; scene buttons refuse outside `start <= hour < end`. |
| `toots` | 13 names | Toot names, shown as `sfx/toot_<name>.flac` (plus any `sfx/toot_*.wav` found in `card/index.txt`). |

Not configurable: the library categories, sub-labels and the path patterns that sort show content into them
(they follow the content layout under `<base>/show/`), the colour palette and the effect names.

### ESPHome entities (resolved from `ENTITIES`)

Each is looked up as `<domain>.<prefix><suffix>`; where several domains are listed the first one found wins.
Everything is optional: a missing entity hides its control.

| Suffix | Domain(s) | Used for |
|---|---|---|
| `speaker` | `media_player` | Now playing (streaming state, title), volume, online pill |
| `light` | `light` | Light card: on/off, brightness, colour, effect |
| `display` | `select` | Display mode chips; Now tab summary |
| `sound` | `select` | Night sound (card loop) |
| `face` | `select` | Talk face chips |
| `display_text` | `text` | Display text editor and preview |
| `display_message` | `text` | "Say on display" |
| `display_art` | `text` | Custom animation editor and preview |
| `card_play` | `text` | Last card request (for "now playing" and the ■ state); fallback play/STOP when scripts are missing |
| `beat_sensitivity`, `beat_decay`, `reactive_depth`, `reactive_smoothing`, `ticker_speed` | `number` | Light-effect and ticker sliders |
| `clock_display` | `switch` | Display on/off |
| `card_sync`, `card_sync_stop` | `button` | Card tab buttons |
| `card_sync_status` | `sensor`, `text_sensor`, `text` | Card tab status and progress |
| `sd_sound_playing` | `binary_sensor` | "Playing from the card" |
| `wifi_signal`, `heap_free`, `loop_time`, `uptime`, `reset_reason` | `sensor` (`text_sensor` for reset) | Health strip |
| `gesture` | `event` | "Last gesture" note |

### HA scripts and helpers (`DEFAULTS.helpers`)

The panel calls these only when the entity exists. Scripts marked *turn_on* are started with
`script.turn_on` + `variables` (so the call returns at once); the others are called directly and the panel
waits for them.

| Key | Default id | Called with | When |
|---|---|---|---|
| `stop` | `script.hatch_stop` | `{}` | Stop button, ■ on a playing library item |
| `toot` | `script.hatch_toot` | Now tab: `{}`; library toot: `{source: "button", name: "toot_<x>"}` (`name` only if the script declares that field) | Toot! |
| `prev` | `script.hatch_previous` | `{}` | Previous |
| `next` | `script.hatch_next` | `{}` | Next |
| `playSong` | `script.hatch_play_song` | *turn_on* `{file: "<song>.flac"}`; uses the first of `file`, `song`, `title`, `name`, `track` that the script declares (`title`-style fields get the song title instead) | ▶ on a song; a running `playSong`/`playSongs` is `script.turn_off`'d first |
| `playSongs` | `script.hatch_play_songs` | never called; only checked (and turned off) before a new song | |
| `playItem` | `script.hatch_play_item` | *turn_on* `{path: "<card path .wav>", file: "show/<path>.flac"}` | ▶ on jokes, facts, phonics, chipmunks, extras. Without it the panel writes the card path to `text.card_play` (card only, never a stream) |
| `setEffect` | `script.hatch_set_effect` | `{effect}` only if the script declares an `effect` field; otherwise the panel turns the light on, waits 1 s, then sets the effect | Effect chips |
| `portalSet` | `script.hatch_portal_set` | `{path, field, value}` with `return_response` | Library editor writes (see below) |
| `portalReset` | `script.hatch_portal_reset` | `{path}` with `return_response` | "Reset to default" |
| `playtime`, `roomTheme`, `grandparents` | `input_boolean.playtime_mode`, `input_boolean.room_theme`, `input_boolean.grandparents_mode` | `input_boolean.turn_on/turn_off` | Modes card |
| `sleep` | `input_boolean.nursery_sleep_mode` | read only | Night mode (via `night_entities`) |
| `nowPlaying` | `input_text.nursery_hatch_now_playing` | read only: `"<file>|<start ts>"` | Which library item shows ■; Now title fallback |
| `overridesSensor` | `sensor.hatch_overrides` | read only: attribute `items` | Overrides source when present |
| `spotifyPlaylists` | `sensor.hatch_spotify_playlists` | read only: attribute `playlists` = `[{name, uri, tracks}]` | Library → Spotify (2.4) |
| `spotifyPick` | `input_select.nursery_hatch_spotify_pick` | `input_select.select_option` with a playlist name | ▶ on a Spotify playlist (2.4); HA applies the guards |
| scenes | `script.hatch_scene_cleanup`, `script.hatch_scene_dressed` | `{}` | Scene buttons |

If `script.hatch_stop` is missing, Stop falls back to three calls: `media_player.media_stop`, Sound = Off and
Card Play = `STOP`.

## Data it reads (same origin, under `<base>`, by default `/config/www/hatch/`)

| URL | Needed for |
|---|---|
| `<base>/themes/manifest.json` + `themes/<file>` | Songs |
| `<base>/show/show_manifest.json` + `show/<path>` | Jokes, facts, chipmunks, silly lines, tags, dubs (falls back to `card/index.txt` if missing) |
| `<base>/show/learn/index.json` | Phonics titles and scripts |
| `<base>/show/jokes.json` (optional, a copy of `scripts/show/content/jokes.json`) | Joke text as titles ("Knock knock: Hurry up who?"); without it they show as "Knock-knock 1" |
| `<base>/card/index.txt` | Card paths for ▶ and the Card tab file counts |
| `<base>/sfx/toot_*.flac` | Toots (the `toots` list, plus any `sfx/toot_*` in the card index) |
| `<base>/overrides.json` | Library overrides when `sensor.hatch_overrides` doesn't exist |

`show/cues.json` is no longer fetched (2.3.0).

## Editing backend (HA)

- `script.hatch_portal_set` takes `{path, field, value}`.
  - `path` is `themes/<file>` for songs and `show/<path>` for speech (the item's path relative to `<base>`).
  - `field` is `enabled`, `colour_rgb` or `effect`. `value` is a bool, `[r,g,b]` with values 0..1, or
    `"Beat" | "Audio Reactive" | "None"`.
  - The response is `{ok, message}`.
- `script.hatch_portal_reset` takes `{path}` and gives the same response.
- How the page calls them: `call_service` over the websocket with `return_response: true`. If
  `callWS` isn't available, it uses `callService(..., returnResponse)`.
  - `ok: false` undoes the change in the page and shows HA's message.
  - A successful change shows immediately. It is then replaced by whatever HA actually stored (HA may swap
    red or orange for pink).
- Where the stored values come from:
  - `sensor.hatch_overrides` (attribute `items`) when it exists. Its state changes trigger the re-render.
  - Otherwise `<base>/overrides.json?t=<now>`, re-fetched a few times after each write (an older response
    never overwrites a newer one).
  - A missing file means no overrides.
