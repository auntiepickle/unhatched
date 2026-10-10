# Plan: a Home Assistant integration, distributed through HACS

Status: proposal (2026-10-10). Nothing in this document is built yet.
Reviewed: [design-review-2026-10-10.md](design-review-2026-10-10.md) (sequencing and config-flow changes to fold in).

## Why

Today the Home Assistant side of this project is about 20 YAML packages, two generator scripts that write
YAML from the content manifests, a few helper scripts, and a `panel_custom` page. It works for one house,
but another user would have to copy all of it by hand, create helpers, edit entity ids and restart Home
Assistant for every panel update ([homeassistant/NOTES.md](../homeassistant/NOTES.md) lists the steps).

The ESPHome firmware itself needs no integration: the native API already exposes every entity. What needs
distributing is the **behaviour** around the device: card-first playback with a fresh-state gate, the toot
that interrupts and resumes, the night and sleep guards, the pickers, the content sync and the Hatch Studio
panel. HACS distributes custom integrations, and an integration can do all of that in Python.

## Shape

**`custom_components/hatch_rest/`** (a HACS custom integration; the ESPHome firmware stays as it is):

| Part | Replaces today |
|---|---|
| Config flow: pick the ESPHome device (entity prefix), an optional sleep/night entity and night hours (default 19:00–06:00), an optional "disable" entity (Grandparents Mode), notify targets, the content path or URL, the show URL while the container is kept | hand-edited entity ids and helpers |
| A coordinator that owns playback as background tasks with stop and cancel: card first (`Card Play`), 15 s start window, a freshness check before any daytime stream fallback, notify instead of streaming at night; `toot_hold`, `now_playing` and the one-player-at-a-time take-over live here | `hatch_play_item`, `hatch_play_song`, `hatch_play_story`, `hatch_toot`, `hatch_stop` and their helpers |
| Services: `play_item`, `play_song`, `play_story` (with chain count), `toot` (optional name), `stop`, `card_sync` | the same scripts, called from automations and the panel |
| Entities: `select.hatch_song`, `select.hatch_story_collection`, `select.hatch_story`, `number.hatch_story_count`, `switch.hatch_song_repeat`, `sensor.hatch_now_playing` (with the attributes the panel reads), `binary_sensor.hatch_busy`, optionally `switch.hatch_playtime`. Options load from the content manifests at runtime and reload on a content sync | the generated `hatch_songs.yaml` / `hatch_stories.yaml` and 21 `input_*` helpers |
| Panel registration from Python, serving `portal/hatch-portal.js` with the version in the module URL and the config (prefix, paths, entity ids) passed in | the `panel_custom` block, the `?v=` bump and the HA restart on every panel change |
| Content sync as a service (mirror from a share or URL into `www/hatch`, verify the manifests) | the `hatch_*_sync.py` scripts and a long-lived token |

**Stays as YAML or becomes a blueprint** (household policy, not device logic): Nap Time, Lullaby and Wake Up,
Grandparents Mode, Room Theme (LIFX, Galaxy, lamp, the Adaptive Lighting hand-back, never-red) and the
Playtime auto-on rules. They call the integration's services.

**The Playtime show** keeps running in its container until the integration has proven itself. It can move
inside later, behind an option: HA has `aioesphomeapi`, but every HA restart or integration reload would
stop the show mid-item, and the conductor's light timing would share HA's event loop.

## Hard parts

- **State freshness.** The whole card-first logic exists because Home Assistant's view of the device lags
  on a weak Wi-Fi link. Inside HA, the ESPHome config entry's API client could do an ordered
  `device_info()` round trip, but that is internal API and fragile across versions. First version: HA
  entities plus the fresh-state gate used today (recent sensor report, device never unavailable in the
  window). Later: a direct, ordered round trip through a public interface if one appears.
- **Long-running playback** (a story chain runs up to 15 minutes) must be a coordinator-owned background
  task, not a blocking service call.
- **The panel's config.** Hatch Studio hard-codes the `nursery_hatch_` prefix, the helper ids and
  `/local/hatch`. Step one below removes that, and the integration passes the values in.

## Steps

1. **Repository ready to share** (this clean-up): licence, scrubbed HA export, the panel reads its config,
   no device identifiers. Publish on GitHub.
2. **Hatch Studio 2.3:** configurable prefix, base path, entity and script ids, scenes; dead code removed;
   accessibility and phone-width fixes. Still installable by hand as `panel_custom`.
3. **Integration skeleton:** `manifest.json`, `hacs.json`, config flow, the panel registered from Python,
   `sensor.hatch_now_playing`, `stop`. Run it next to the YAML (same entity ids), so nothing breaks.
4. **Coordinator and services:** `play_item`, `play_song`, `toot`, `card_sync`, with the card-first and
   fresh-state rules ported from the YAML. Switch the panel and the dashboard to the services; retire the
   matching scripts one by one.
5. **Pickers as entities, stories, content sync.** Retire the generators and the helpers.
6. **Blueprints** for the household routines. The YAML packages become examples.
7. **HACS release:** tags, a GitHub release per version, the HACS validation action (hassfest + hacs/action),
   then a request for inclusion in the HACS default list. A brands PR for the icon is optional.
8. **Later:** the show inside the integration, behind an option.

## HACS requirements, for reference

- Public GitHub repository, `hacs.json` at the root (`name`, `render_readme`, `homeassistant` minimum).
- `custom_components/<domain>/manifest.json` with `domain`, `name`, `version`, `documentation`,
  `issue_tracker`, `codeowners`, `iot_class`, `config_flow: true`.
- Releases or tags; HACS installs the latest release.
- For the default list: the repository passes HACS's validation action and hassfest, has a README and an
  issue tracker.
