# 0.1.1-dev.5: the light's 1/16-step hardware duty (#55)

dev.5 = the 0.1.1 line (stock library + Story Light, 0.1.1-dev.4) with the light driver's 1 kHz dither timer
replaced by the LEDC duty register's four fraction bits (`components/hatch_led/hatch_led_output.h`): nothing runs
between writes, so core 0 is left to the card decoder (#55) without rc.7's task (#56). Test build for H1:
`hatch-rest.ledcheck.yaml` (dev.5 plus a "LED Check" button, `tests/device/ledcheck.h`). By day, nursery empty,
volume 0.05. The household Hatch goes back to 0.1.1-story.1 for the night afterwards (H8).

| Row | What | Pass | Result |
|---|---|---|---|
| H1 | `scripts/release-test/ledcheck.py` on the ledcheck build: warm white at 12 low levels, PWM high times measured | k of 16 periods one tick longer for every register value n + k/16 | |
| H2 | Update ledcheck -> dev.5 through the ESPHome OTA with the light dim (25 % teal) | Light breathes, reset reason OTA, light back as before, chime | |
| H3 | S4 again: the 94.12 s card MP3 with the light dim (`stocktest.py run LOG S4`) | Plays in real time, no run-dry at the end (dev.3's task: 94.3 s; rc.8's timer: 99.0 s) | |
| H4 | S3 again with the light dim (a 44.1 kHz stock loop through the same decoder) | One loop in its own length (93.08 s), no gap | |
| H5 | Four direct stream starts with the light dim (as rc.8 T6) | Start stalls at most ~500 ms, none over 1 s (rc.8: at most 389 ms) | |
| H6 | Story Light: a direct stream with the light on, no effect | "following the voice" / "back to the set level"; no stall over rc.8's | |
| H7 | Light by eye: warm white and teal at 1-10 %, fades | No flicker, no visible steps (the maintainer; not a blocker) | |
| H8 | Update dev.5 -> 0.1.1-story.1 with the light dim | As H2 (dev.5's `hold()` path) | |
