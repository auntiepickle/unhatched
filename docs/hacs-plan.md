# Plan: a Home Assistant integration, distributed through HACS

Status: steps 1 to 4 done (2026-10-30); plan written 2026-10-10 and revised 2026-10-11 after a design review
(decisions D3 and D4 accepted: the firmware's own playback state comes first, and the config flow picks a device).
Step 4, the integration skeleton, was built on 2026-10-30 (`custom_components/hatch_rest/`, tests in `tests/`).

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
| Config flow: pick the ESPHome **device** from the device registry (entity ids are derived from the registry, so renames survive and nobody types a prefix), an optional sleep/night entity and night hours (default 19:00–06:00), an optional "disable" entity (Grandparents Mode), notify targets, the content path or URL, the show URL while the container is kept | hand-edited entity ids and helpers |
| A coordinator that owns playback as background tasks with stop and cancel: card first (`Card Play`), 15 s start window, a freshness check before any daytime stream fallback, notify instead of streaming at night; `toot_hold`, `now_playing` and the one-player-at-a-time take-over live here | `hatch_play_item`, `hatch_play_song`, `hatch_play_story`, `hatch_toot`, `hatch_stop` and their helpers |
| Services: `play_item`, `play_song`, `play_story` (with chain count), `toot` (optional name), `stop`, `card_sync` | the same scripts, called from automations and the panel |
| Entities: `select.hatch_song`, `select.hatch_story_collection`, `select.hatch_story`, `number.hatch_story_count`, `switch.hatch_song_repeat`, `sensor.hatch_now_playing` (with the attributes the panel reads), `binary_sensor.hatch_busy`, optionally `switch.hatch_playtime`. Options load from the content manifests at runtime and reload on a content sync | the generated `hatch_songs.yaml` / `hatch_stories.yaml` and 21 `input_*` helpers |
| Panel registration from Python (`async_register_built_in_panel`, custom panel type; files via `async_register_static_paths`), serving `portal/hatch-portal.js` with the version from `manifest.json` in the module URL and the resolved entity ids and paths passed in as its config | the `panel_custom` block, the `?v=` bump and the HA restart on every panel change |
| Content sync as a service (mirror from a share or URL into `www/hatch`, verify the manifests) | the `hatch_*_sync.py` scripts and a long-lived token |

**Stays as YAML or becomes a blueprint** (household policy, not device logic): Nap Time, Lullaby and Wake Up,
Grandparents Mode, Room Theme (LIFX, Galaxy, lamp, the Adaptive Lighting hand-back, never-red) and the
Playtime auto-on rules. They call the integration's services.

**The Playtime show** keeps running in its container until the integration has proven itself. It can move
inside later, behind an option: HA has `aioesphomeapi`, but every HA restart or integration reload would
stop the show mid-item, and the conductor's light timing would share HA's event loop.

## Hard parts

- **State freshness.** The whole card-first logic exists because Home Assistant's view of the device lags
  on a weak Wi-Fi link. Firmware 0.1.0-alpha.4 rc23 answers this on the device side (design review F1):
  `Card Play` takes a request tag (`path@offset#tag`) and the `Card Ack` sensor answers with it
  (`playing:`, `done:`, `stopped:`, `error:<reason>:`); `Now Playing` is the device's own account of what plays;
  and the `Echo` text is an ordered round trip through public entities (write `ping:<tag>`, wait for it to come
  back: every earlier state has then arrived). The coordinator waits for its own ack, or for an echo with no
  ack, instead of fixed delays. The old fresh-state gate stays as the fallback, because the ack travels over the
  same link: a late ack is "not yet", not "failed".
- **Long-running playback** (a story chain runs up to 15 minutes) must be a coordinator-owned background
  task, not a blocking service call.
- **The panel's config.** Hatch Studio hard-codes the `nursery_hatch_` prefix, the helper ids and
  `/local/hatch`. Step one below removes that, and the integration passes the values in.

## Steps

1. **Repository ready to share** (this clean-up): licence, scrubbed HA export, the panel reads its config,
   no device identifiers. Publish on GitHub.
2. **Hatch Studio 2.3:** configurable prefix, base path, entity and script ids, scenes; dead code removed;
   accessibility and phone-width fixes. Still installable by hand as `panel_custom`.
3. **Firmware playback state first** (D3): `Now Playing`, `Card Ack` with request tags and `Echo` on the
   device, and the show and the Home Assistant scripts switched to them, so the coordinator ports a clean
   contract instead of the 15-second inference. Built as rc23.
4. **Integration skeleton:** `manifest.json`, `hacs.json`, config flow, the panel registered from Python,
   `sensor.hatch_now_playing` (a cache of the firmware's `Now Playing`), `stop`. Run it next to the YAML (same
   entity ids), so nothing breaks.
5. **Coordinator and services:** `play_item`, `play_song`, `toot`, `card_sync`, with the card-first and
   fresh-state rules ported from the YAML. Switch the panel and the dashboard to the services; retire the
   matching scripts one by one.
6. **Pickers as entities, stories, content sync.** Retire the generators and the helpers.
7. **Blueprints** for the household routines. The YAML packages become examples.
8. **HACS release:** tags, a GitHub release per version, the HACS validation action (hassfest + hacs/action),
   then a request for inclusion in the HACS default list. A brands PR for the icon is optional.
9. **Later:** the show inside the integration, behind an option.

## HACS requirements (checked against the HACS and Home Assistant docs, 2026-10-30)

- **HACS becomes the Marketplace.** From Home Assistant 2026.11, HACS ships inside Home Assistant as the
  Marketplace integration (Settings > Marketplace), with "the same catalog, the same repositories, and the same
  hacs.json". Existing custom repositories carry over. The docs read so far do not say how a user adds a new
  custom repository in the Marketplace; check before writing the install instructions.
- **Public GitHub only.** "Only public repositories on GitHub will work with HACS." A private review phase
  cannot be tested through HACS; test by copying `custom_components/hatch_rest/` by hand until the repository
  is public.
- **Layout.** Everything the integration needs lives in `custom_components/hatch_rest/` at the repository root.
  Only one integration per repository. Other folders (firmware, docs, scripts) are not restricted, so this
  repository can carry the integration next to the firmware.
- **`hacs.json`** at the root. Only `name` is required (ours: "Unhatched"). Useful optional keys: `homeassistant` (minimum version),
  `hacs`, `hide_default_branch`, `zip_release` with `filename`, `persistent_directory` (kept across upgrades,
  integrations only), `country`. `render_readme` is no longer documented.
- **`manifest.json`** must have at least `domain`, `documentation`, `issue_tracker`, `codeowners`, `name` and
  `version` (plus `config_flow`, `iot_class` and `requirements` as Home Assistant needs). New and optional for
  custom integrations: `categories`; the HACS action warns when it is missing and fails on an unknown one.
- **Brand images** go in `custom_components/hatch_rest/brand/` (`icon.png`, `logo.png`, with `dark_` and `@2x`
  variants), supported since Home Assistant 2026.3; no brands-repository PR. HACS requires at least `icon.png`.
- **Versions.** HACS uses the tag of the latest GitHub **release**; tags alone are not enough. Without releases
  it installs the default branch. It offers the five latest releases plus the default branch.
- **Default list** (optional, takes months): public, not archived, description, topics, issues enabled, an
  OSI licence GitHub can identify, at least one full release, the HACS action and hassfest passing with no
  ignores, a PR to `hacs/default` from a personal account.
- To confirm: the exact "open in HACS / Marketplace" My Home Assistant link format.

Checked again 2026-11-02 against hacs.xyz/docs/publish (action, include, integration, marketplace pages):
- `hacs/action` inputs: `category: "integration"` and `ignore:` (a space-separated list; ignorable checks are
  archived, brands, description, hacsjson, images, information, issues, license, topics). No token, and nothing
  says the repository must be public for the action itself; the public requirement is for the default list.
- The repository checks: a description, topics, issues enabled, not archived, a licence GitHub recognises (OSI
  approved), `hacs.json` with at least `name`, `manifest.json` with domain, documentation, issue_tracker,
  codeowners, name and version, one integration under `custom_components/`.
- Brands: passes with a `brand` directory holding at least `icon.png` in the repository (ours is
  `custom_components/hatch_rest/brand/`); otherwise it looks the domain up in home-assistant/brands.
- Releases: optional for a custom repository ("the latest release is checked if you use releases, else the default
  branch"); required for the default list, which also wants a full GitHub release, not a tag.
- Home Assistant 2026.11 ships HACS as the Marketplace; the action and the checks are unchanged, and the catalog
  path is still a pull request to hacs/default.
- Adding a custom repository on 2026.11 (released 2026-11-04, confirmed against the release): Settings > Marketplace >
  *Add from link* with the repository URL. It needs a GitHub connection (device sign-in; read-only, public data), reads
  public repositories only, and requires `hacs.json` at the root. A HACS installation is migrated on the first start
  (installed and custom repositories carry over). Sources: <https://www.home-assistant.io/blog/2026/11/04/release-202611/>,
  <https://contributors.home-assistant.io/marketplace/how-it-works/>. This answers the open question above.
