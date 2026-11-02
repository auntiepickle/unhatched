# Home Assistant configuration (start here)

This folder is one household's Home Assistant configuration for the Hatch, exported and scrubbed. It is not a
drop-in package: entity ids assume the ESPHome device is named `nursery-hatch` (entities `*.nursery_hatch_*`), and
some files drive lights and services that only that house has. Take what you need. The supported, installable part
is the **Unhatched integration** (`custom_components/hatch_rest/`, see the README's Quick start); over time it
replaces these packages ([docs/hacs-plan.md](../docs/hacs-plan.md)).

You do not need any of this to use the Hatch: the device works on its own (buttons, touch ring, its web page and
its schedule), and the ESPHome integration alone gives you every entity.

## Before you copy anything

1. Enable packages in `configuration.yaml`:
   ```yaml
   homeassistant:
     packages: !include_dir_named packages
   ```
2. Create the helper the packages share: **`input_boolean.nursery_sleep_mode`** (Settings > Devices & services >
   Helpers > Toggle, name it "Nursery sleep mode"). Most packages read it as the "night, keep quiet" switch; it is
   created in the UI, so it is not in any file here.
3. If your device has another name, replace `nursery_hatch_` in the files you copy.

## The minimum set

| File | What it does | Needs |
|---|---|---|
| `packages/hatch_sleep_guard.yaml` | A stream switches the card sound off; when it ends during sleep mode, Water comes back at bedtime volume | the helper above |
| `packages/hatch_clock.yaml` | Clock display back on at 06:00 (the night routines turn it off) | none |
| `packages/hatch_light.yaml` | Effect buttons that work when the light is off (turn on, then set the effect) | none |
| `packages/hatch_toot.yaml` | The toot button: stop what plays, toot from the card, resume | the card library (`Card Sync`, `sfx/`); the Playtime branch only if you run the show |

## Library and Hatch Studio

| File | What it does | Needs |
|---|---|---|
| `packages/hatch_songs.yaml`, `packages/hatch_stories.yaml` | Song and story pickers, Shuffle, story count, the chains that play them from the card | **Generated** from your own library by `scripts/hatch_songs.py` and `scripts/hatch_stories.py`; the files here show one household's output (public-domain LibriVox stories) |
| `packages/hatch_portal.yaml`, `tools/hatch/portal_set.py` | Hatch Studio's write-back: per-item overrides saved to `www/hatch/overrides.json` | Hatch Studio (the integration serves it; or `configuration_panel_custom.yaml` by hand) |
| `scripts/hatch_card_sync.py`, `hatch_sfx_sync.py`, `hatch_show_sync.py`, `hatch_themes_sync.py` | Copy content into `www/hatch/` for the device's `Card Sync` | a share or folder you fill from the content build |
| `scripts_hatch.yaml`, `automations_hatch.yaml` | The bedtime, nap, lullaby and wake-up routines and the scripts the dashboard calls | merge into your own `scripts.yaml` / `automations.yaml` |

## Optional, needs something else running

| File | Needs |
|---|---|
| `packages/playtime_mode.yaml`, `packages/hatch_scenes.yaml`, `packages/hatch_previous.yaml` | The Playtime show container ([runtime/](../runtime/)) on the Home Assistant host |
| `packages/hatch_tts_webhook.yaml`, `tools/hatch/tts_render.py` | Piper (Wyoming) for spoken jokes and phonics |
| `packages/hatch_youtube.yaml` | Home Assistant's `media_extractor` integration |
| Spotify | Not in this export yet: the receiver, the bridge and the Home Assistant automation they call are described in [runtime/spotify/README.md](../runtime/spotify/README.md) |

## One household's extras

| File | Why it is probably not for you |
|---|---|
| `packages/grandparents_mode.yaml` | A "babysitter evening" switch. Other packages check `input_boolean.grandparents_mode`; without this file that check is simply never true |
| `packages/room_theme.yaml`, `room_theme_auto.yaml`, `room_theme_conductor.yaml`, `tools/room_theme/` | Drives that room's own lamps, LIFX floods and a projector in time with the songs |
| `dashboard_nursery_views.yaml` | That family's dashboard (Mushroom cards), including buttons for things outside the Hatch |

More detail on each file and the history behind it: [NOTES.md](NOTES.md). Entities and example automations:
[docs/home-assistant.md](../docs/home-assistant.md).
