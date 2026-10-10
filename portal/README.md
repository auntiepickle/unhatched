# Hatch Studio (Home Assistant panel)

A sidebar page in Home Assistant for managing the nursery Hatch: the Hatch Rest 2nd gen running ESPHome,
node name `nursery-hatch`. It's a single file, `hatch-portal.js`. There is no build step and nothing is loaded
from the internet. It is a plain Web Component (`<hatch-portal>`) that uses HA's `panel_custom` interface
(`hass`, `narrow`, `route`, `panel`) and your HA theme colours, so it works in light and dark themes. It's
designed for a phone (360 px and up).

## What it does

- **Now**
  - Shows what's playing: an HA stream, a night sound looping from the card, or a library file played
    from the card.
  - A big **Stop** button (`script.hatch_stop`).
  - Volume, the card night sound, and Toot! (`script.hatch_toot`).
  - Light: on/off, brightness, colours from the nursery palette (pink, lavender, blue, teal, mint and warm
    white), and the effect (None / Audio Reactive / Beat).
  - Display mode and "Say on display" (Display Message), with a live 7-segment preview.
  - Mode toggles: Playtime, Room Theme and Grandparents. Sleep mode is shown but can't be changed here.
- **Scenes** (on the Now tab): two big buttons, **Clean Up** (`script.hatch_scene_cleanup`) and **Get
  Dressed** (`script.hatch_scene_dressed`). They only appear when the scripts exist. They are disabled in night
  mode, and HA guards them too.
- **Library**
  - Songs (with colour swatch, effect badge and duration), jokes (knock-knock with two voices or call &
    answer, princess, riddles), animal facts, phonics (letters, words, rhymes), Pip & Dot chipmunk skits,
    silly lines, song tags, dubs and toots.
  - Category chips and a search box.
  - ▶ (big) plays it on the Hatch, card-first (v2.2.2; nothing in the panel streams): songs → `script.hatch_play_song`
    (a running song or Play-all is ended first), toots → `script.hatch_toot` (`name`), everything else →
    `script.hatch_play_item` {path, file}. HA owns the guards, the take-over and the daytime-only stream fallback.
    While that item plays on the Hatch the button shows ■ and a tap runs `script.hatch_stop` (also at night).
    Disabled with "Hatch offline" when the speaker or Sound select is unavailable.
  - 🎧 (small) previews the file on this phone (HTML audio from `/local`).
  - Playing a song with the light on also sets the light to the song's colour and effect.
- **Editing (v2)**: tap ✎ on a library item to open its editor. Changes are saved through HA, which owns
  `overrides.json`.
  - Songs: "In the show" toggle, colour (pink, lavender, blue, teal, mint), effect (Beat / Audio Reactive /
    None) and "Reset to default". There's no warm white: the backend stores RGB colours only.
  - Jokes, facts, chipmunks, phonics, silly lines and song tags: "In the show" toggle and reset. Toots, dubs
    and scene clips can't be edited.
  - In the list, items that are off are greyed out with an OFF badge. Edited items show their override colour
    and effect, marked "• edited".
  - Editing is allowed in night mode (it plays nothing).
- **Display**
  - All display modes and the Display on/off switch.
  - Display Text, with a 7-segment preview in both Text (still) and Ticker (scrolling) styles. It uses the
    firmware's own font table, so the preview matches the real display.
  - Talk face.
  - Sliders for beat sensitivity and decay, reactive depth and smoothing, and ticker speed.
  - A preview and editor for the Custom animation (Display Art).
- **Card**: sync status, with progress while syncing and "N of M on card" when done. Also Sync / Stop sync
  buttons and the per-folder counts from `card/index.txt`.
- **Health strip** (always visible): Wi-Fi, free heap, loop time, uptime and reset reason. A value turns
  amber when Wi-Fi is below -75 dBm, heap is below 120 KB, or loop time is above 30 ms.

**Night mode.** When `input_boolean.grandparents_mode` or `input_boolean.nursery_sleep_mode` is on, a banner
appears. Everything that plays audio or changes the light or display is then disabled (Play on Hatch, SD,
Toot, night sound, colours, effect, brightness, display mode and message, Card Sync). Some things still
work:

- **Stop** and volume.
- Switching the light, the display or Playtime / Room Theme **off** (not on).
- Toggling Grandparents mode.
- Previews on the phone.

Entities are found automatically: anything whose entity_id starts with `<domain>.nursery_hatch_`. HA's `_2`
duplicate suffix is tolerated. A control is hidden when its entity doesn't exist. The page updates only the
parts whose entity state changed.

## Install

1. Copy `hatch-portal.js` to `/config/www/hatch/portal/hatch-portal.js`. It is served as
   `/local/hatch/portal/hatch-portal.js`.
2. Add this to `configuration.yaml` and restart HA:

```yaml
panel_custom:
  - name: hatch-portal
    sidebar_title: Hatch
    sidebar_icon: mdi:weather-night
    url_path: hatch
    module_url: /local/hatch/portal/hatch-portal.js
```

Optional: if the URL that the Hatch should fetch media from isn't the one you open HA with, set it
explicitly:

```yaml
    config:
      media_base_url: http://192.168.1.41:8123
```

How the media URL is chosen without that setting:

- If HA is opened over plain `http://` on a LAN address (a private IP, `.local`, or a bare hostname), the page
  uses `window.location.origin`.
- Otherwise it uses `http://192.168.1.41:8123`. This covers remote or HTTPS access: the Hatch needs a LAN
  `http` URL.

### Cache-busting

Browsers and the companion app cache `/local` files hard. After every update to `hatch-portal.js`, bump a
version query on `module_url` and restart HA (or reload the panel config):

```yaml
    module_url: /local/hatch/portal/hatch-portal.js?v=2.2.2   # bump on every update; panel_custom needs an HA restart
```

On a phone, you may also need to pull to refresh, or clear the companion app's frontend cache.

## Data it reads (same origin, under `/config/www/hatch/`)

| URL | Needed for |
|---|---|
| `/local/hatch/themes/manifest.json` + `themes/<file>` | Songs |
| `/local/hatch/show/show_manifest.json` + `show/<path>` | Jokes, facts, chipmunks, silly lines, tags, dubs (falls back to `card/index.txt` if missing) |
| `/local/hatch/show/learn/index.json` | Phonics titles and scripts |
| `/local/hatch/show/jokes.json` (optional, a copy of `scripts/show/content/jokes.json`) | Joke text as titles ("Knock knock: Hurry up who?"); without it they show as "Knock-knock 1" |
| `/local/hatch/show/cues.json` (optional) | Not used yet |
| `/local/hatch/card/index.txt` | Card paths for ▶ and the Card tab file counts |
| `/local/hatch/sfx/toot_*.flac` | Toots (fixed list of 13 names, plus any `sfx/toot_*` in the card index) |

## Editing backend (HA)

These names are constants at the top of `hatch-portal.js` (`SVC_SET`, `SVC_RESET`, `SCENES`, `OVERRIDES_URL`).

- `script.hatch_portal_set` takes `{path, field, value}`.
  - `path` is `themes/<file>` for songs and `show/<path>` for speech.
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
  - Otherwise `/local/hatch/overrides.json?t=<now>`, re-fetched after each write.
  - A missing file means no overrides.

## HA helpers it uses when present

- `script.hatch_stop` and `script.hatch_toot`.
- `script.hatch_play_song` (songs, started with `script.turn_on`), `script.hatch_play_item` (other items) and
  `script.hatch_toot`; without play_item the panel plays straight from the card (`text.card_play`), never a stream.
- `script.hatch_set_effect`: used if it declares an `effect` field. Otherwise the page turns the light on,
  waits 1 s, then sets the effect.
- `input_boolean.playtime_mode`, `input_boolean.room_theme`, `input_boolean.grandparents_mode` and
  `input_boolean.nursery_sleep_mode`.

If `script.hatch_stop` is missing, Stop falls back to three calls: `media_player.media_stop`, Sound = Off and
Card Play = `STOP`.
