# Move the Playtime show from the laptop into Home Assistant

The show (`scripts/hatch-show.py`) currently runs on cutter and streams from cutter's
`python3 -m http.server 8099`. HA's Playtime toggle calls `scripts/hatch-modes.py` on :8098. If the laptop
sleeps or leaves the LAN, Playtime silently doesn't start.

Move to HA:
- Mirror `themes/` (with `manifest.json` colour_rgb), `jokes/`, `learn/` (with `index.json`), `tags/`,
  `dubs/` and `sfx/` to `/local/hatch/`.
- Port the logic:
  - order: song → optional tag → joke → silly line or phonics;
  - looks: Beat + themed display for songs, Audio Reactive + Talk for speech, Text for phonics;
  - gestures: double_tap skips, hold pauses/resumes, toot slots in a toot;
  - shuffle without repeats, restoring display/effect at the end.
- Keep the guards: blocked in sleep mode or Grandparents Mode.

Then retire hatch-modes.py and the :8099 server (and the old ufw rule for 8099).
