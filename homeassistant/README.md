# Home Assistant configuration (start here)

This folder is one household's Home Assistant configuration for the Hatch, exported and scrubbed. It is not a
drop-in package: entity ids assume the ESPHome device is named `nursery-hatch` (entities `*.nursery_hatch_*`), and
some files drive lights and services that only that house has. Take what you need. The supported, installable part
is the **Unhatched integration** (`custom_components/hatch_rest/`, see the README's Quick start); over time it
replaces these packages ([docs/hacs-plan.md](../docs/hacs-plan.md)).

You do not need any of this to use the Hatch: the device works on its own (buttons, touch ring, its web page and
its schedule), and the ESPHome integration alone gives you every entity.

## Layout

```
config/packages/core/     the Hatch itself: copy the whole folder; it stands on its own
config/packages/extras/   one household's additions; each file is optional and needs core
config/tools/             helpers that core and extras call through shell_command (copy to /config/tools/)
config/automations_hatch.yaml, config/scripts_hatch.yaml   routines and dashboard scripts (merge into yours)
scripts/                  content generators and card-sync tools (run outside Home Assistant)
```

Core does not depend on anything in extras. Both sets pass Home Assistant's `check_config` (2026.10), core alone and
core plus extras.

## Before you copy anything

1. Enable packages in `configuration.yaml`. Every file starts with its own package name, so use the *merge* form:
   ```yaml
   homeassistant:
     packages: !include_dir_merge_named packages
   ```
   It reads sub-folders too, so `packages/core/` and `packages/extras/` can sit in your `packages/` folder as they are.
   If you already use `!include_dir_named` with one package per file (no package key inside), those files need a
   top-level package key before you switch.
2. If your device has another name, replace `nursery_hatch_` in the files you copy.

The two switches every package reads, `input_boolean.nursery_sleep_mode` ("night, keep quiet") and
`input_boolean.grandparents_mode`, are defined in `core/hatch_helpers.yaml`. If you already have helpers with these
entity ids (created in the UI), delete them or remove them from that file, because Home Assistant won't load a
duplicate.

## The minimum set (all in `core/`)

Copying all of `core/` is simplest. If you take single files, take these six plus `playtime_mode.yaml`, which defines
the `rest_command`s that Stop and the toot call. Without the Playtime show running, its status sensor reads
`unreachable` and nothing else happens.

| File | What it does | Needs |
|---|---|---|
| `hatch_helpers.yaml` | The two switches above | none |
| `hatch_stop.yaml` | One "Stop" for everything the Hatch plays (card, stream, Playtime) | `playtime_mode.yaml` for its `rest_command`s (the show itself is optional) |
| `hatch_sleep_guard.yaml` | A stream switches the card sound off; when it ends during sleep mode, Water comes back at bedtime volume | none |
| `hatch_clock.yaml` | Clock display back on at 06:00 (the night routines turn it off) | none |
| `hatch_light.yaml` | Effect buttons that work when the light is off; no effect at night | none |
| `hatch_toot.yaml` | The toot button: stop what plays, toot from the card, resume | the card library (`Card Sync`, `sfx/`); `playtime_mode.yaml` for its `rest_command`s |

## The rest of core

| File | What it does | Needs |
|---|---|---|
| `hatch_songs.yaml`, `hatch_stories.yaml` | Song and story pickers, Shuffle, story count, the chains that play them from the card | **Generated** from your own library by `scripts/hatch_songs.py` and `scripts/hatch_stories.py`; the files here show one household's output (public-domain LibriVox stories). The generators write to `packages/core/`; Spotify playlists become story collections only when that household's Spotify tool is installed |
| `hatch_portal.yaml` (+ `tools/hatch/portal_set.py`) | Hatch Studio's write-back: per-item overrides saved to `www/hatch/overrides.json` | Hatch Studio (the integration serves it; or `configuration_panel_custom.yaml` by hand) |
| `playtime_mode.yaml`, `hatch_previous.yaml`, `hatch_scenes.yaml` | The Playtime show switch and its status sensor (`sensor.playtime_status`), Previous/Next, the Clean Up and Get Dressed scenes | The Playtime show container ([runtime/](../runtime/)) on the Home Assistant host |
| `hatch_tts_webhook.yaml` (+ `tools/hatch/tts_render.py`) | Spoken jokes and phonics | Piper (Wyoming) |

`scripts_hatch.yaml` and `automations_hatch.yaml` hold the bedtime, nap, lullaby and wake-up routines and the scripts
the dashboard calls. The routines' Room Theme step runs only when `extras/room_theme.yaml` is installed, and the projector step
(`script.nursery_galaxy_sleepy_glow`, not in this export) only when you have a script of that name. The nap routine
is triggered by two Zigbee buttons: replace `<DEVICE_ID>` and `<DEVICE_ID_2>` with yours, or delete those triggers.

## Extras (`extras/`)

| File | What it is | Why it is probably not for you |
|---|---|---|
| `grandparents_mode.yaml` | The "babysitter evening" setup that runs when the Grandparents switch goes on, and its 06:00 reset | The switch itself is in core. Without this file, turning it on runs nothing but still blocks songs, stories and toots until you turn it off again |
| `hatch_youtube.yaml` | Play a YouTube video's audio on the Hatch | Needs Home Assistant's `media_extractor` integration |
| `room_theme.yaml`, `room_theme_auto.yaml`, `room_theme_conductor.yaml` (+ `tools/room_theme/`) | That room's own lamps, LIFX floods and a projector, in time with the songs | Built around one room's lights |

Also household-specific: `dashboard_nursery_views.yaml` (that family's dashboard, Mushroom cards, including buttons
for things outside the Hatch).

Spotify is not in this export yet. The receiver, the bridge and the Home Assistant automation they call are described
in [runtime/spotify/README.md](../runtime/spotify/README.md); `scripts/hatch_spotify_sync.py` keeps the story pickers in
step with the playlists.

More detail on each file and the history behind it: [NOTES.md](NOTES.md). Entities and example automations:
[docs/home-assistant.md](../docs/home-assistant.md).
