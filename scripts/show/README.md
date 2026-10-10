# Show audio pipeline (jokes, phonics, song tags)

Everything the nursery Hatch *says* is built from the JSON in `content/` by `build.py`:

| content | output (under `extracted/sounds/`, pushed to Home Assistant's `www/hatch/show/` and to the card) |
|---|---|
| `content/jokes.json` → `knock_knock` | `jokes/call/<id>.flac` (gaps for the child to answer) and `jokes/duet/<id>.flac` (both parts voiced) |
| `content/jokes.json` → `qa` (princess jokes, riddles) | `jokes/qa/<id>.flac` (question, 2.5 s to guess, answer) |
| `content/phonics.json` | `learn/<id>.flac` + `learn/index.json` (type, letter/word, `display` for the 4-digit display) |
| `content/tags.json` | `tags/moana_N.flac`, `tags/zoboomafoo_N.flac` (play one at random after the song) |

All outputs are FLAC, 48000 Hz, mono, 16-bit, -16 LUFS integrated, true peak <= -1.5 dBTP. The pipeline never
writes 44.1/22.05 kHz, which plays at half speed on this unit. Nothing is played on any device.

```sh
scripts/show/build.py                    # build everything; only changed pieces are rebuilt
scripts/show/build.py --only jokes       # or phonics / tags (repeatable)
scripts/show/build.py --dry-run          # list which lines would be rendered
scripts/show/verify.py [--gaps]          # format + loudness check of every output (and silent gaps)
```

## How it works
- Each segment has a **role** (`teller`, `responder`, `teacher`, `singer`). `config.json` maps role → voice.
  The defaults are Kokoro voices: `teller`/`teacher` = `af_heart`, `responder` = `am_puck`, `singer` = `af_sky`.
- Lines are rendered by the Home Assistant TTS webhook (owned by the HA session). Renders are cached by (voice, text) in
  `extracted/show_cache/` (raw WAVs plus processed 48k clips). The remote id is a hash of (voice, text), so a re-run only
  renders new or changed lines, and finished pieces are only re-assembled when their recipe changes.
- Clip processing: highpass 150 Hz, two-pass loudnorm (-16 LUFS, TP -1.5), 48 kHz mono s16, silence trimmed. Pieces are
  assembled with the content's pauses, then levelled to -16 LUFS (written as WAV first, then FLAC).
- Timing (in each file's `timing`): `beat` = pause before a segment with `"cue": "punch"`; `turn` = gap between speakers;
  `same_speaker`; `lead`/`tail` silence. `{"pause": s}` overrides the gap before the next segment.
  In `call/`, every `responder` line becomes `call_gap` seconds of silence (2.6 s for "Who's there?", 3.2 s for "X who?").
- `{"sfx": "toot_short"}` plays `extracted/sounds/sfx/toot_short.flac`. Say "toot", never the other word.
- Pronunciation: Kokoro (misaki) accepts `[text](/ipa/)`, e.g. `[buh](/bˈʌ/)`, `[PEE](/pˈi/)` (plain "pee" would become
  "pee-pee" in the server's kid-word filter), `[A](/ˈA/)` (a bare "A" is read as the article). For the Piper voice,
  only `text` is sent. Avoid ALL-CAPS words: misaki spells unknown ones out (POO → "P-O-O"). Write "Eew!", not "Eww!".

## Add a joke
Append to `knock_knock` (copy an existing entry; give it a new `id` such as `kk_43`) or to `qa`, then run
`scripts/show/build.py --only jokes`. Only the new lines are rendered.

## Re-render with different voices
```sh
scripts/show/build.py --voices '{"teller": "af_bella", "responder": "am_adam", "teacher": "af_heart", "singer": "bf_emma"}'
# or put the map in a file:  scripts/show/build.py --voices my_voices.json
# to make it permanent, edit "voices" in scripts/show/config.json and just run scripts/show/build.py
```
Fallback without Kokoro: `--voices '{"teller": "lessac", "responder": "lessac@1.4", "teacher": "lessac", "singer": "lessac@1.4"}'`
(`@1.4` = rubberband pitch shift for a kid voice). `--force` re-renders every line on the server, for example after a TTS engine upgrade.
An unknown voice name renders nothing; the build then stops with a clear error listing the missing lines.

Giggles at the end of jokes are off (`"giggle": null` in `config.json`). To try one, set
`"giggle": {"role": "teller", "text": "Ha ha ha!"}`.

## Adding content: card + stream (2026-10-03)
Playtime plays from the Hatch's SD card when the card has the whole library, otherwise it streams from HA.
After adding or changing content:
1. `scripts/show/build.py` (speech) and/or prepare songs into `extracted/sounds/themes/` (manifest.json).
2. Ask HA: "sync themes" / "sync show" (streaming copies).
3. `scripts/show/card_export.py` (WAV copies + `card/index.txt`), then `scripts/show/manifests.py` (rebuilds
   `show_manifest.json` and `card_manifest.json` from disk, index.txt included; never hand-edit them).
   Push the tree (same relative paths, manifests LAST) to the SMB share `smb://<ha-host>/<share>/hatch-card`
   (`gio mount smb://<user>@<ha-host>/<share>`; you type the password) and ask HA "sync card" / "sync show" / "sync themes".
   The laptop no longer serves content (:8099 is off since 10-05; project rule: nothing streams from a workstation).
4. Press **Card Sync** on the Hatch (HA dashboard or API) while nothing plays. It fetches only new or changed files (CRC),
   and its status ends with `done: N/N on card`. Until then the show streams.
