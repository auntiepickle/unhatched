# Move the Playtime show off the laptop (resolved 2026-10-09)

The show (`scripts/hatch-show.py`, started by `scripts/hatch-modes.py` on port 8098) used to run on the
development laptop. If the laptop slept or left the LAN, the Playtime buttons in Home Assistant did nothing.

**Now:** the same code runs in a small container next to Home Assistant (see [runtime/](../../runtime/)):
`hatch-modes.py` serves the :8098 control API, starts `hatch-show.py`, and the conductor drives the room
lights. Paths come from environment variables (`HATCH_WWW`, `HATCH_STATE`, `HATCH_HOST`,
`CONDUCTOR_BEATMAPS`, `CONDUCTOR_MANIFEST`); unset, they fall back to the repository layout, so the scripts
still run from a checkout for development. Home Assistant's `rest_command`s point at the container's host.

Audio never comes from the laptop: all content is on the Hatch's SD card (card-first playback) and mirrored
in Home Assistant's `www/hatch/` for the stream fallback. The laptop is only used to build content.

**Next step:** fold the show into a Home Assistant custom integration (see the HACS plan in the README roadmap)
so the container and the :8098 API disappear too.
