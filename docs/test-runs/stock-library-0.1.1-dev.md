# Stock library, 0.1.1-dev.1 (branch `stock-library`)

Plays the rest of the stock card in place: 129 more `Sound` loops (44.1 kHz WAV, resampled) and the Rest Mini /
Restore MP3s through `Card Play` (decoded on the device). Not a release candidate: 0.1.0 is rc.6 as soaked
(11-02 to 11-14 on the device); this is meant to ship as the first update after it.

**Before the device:** `tests/host/run.sh` passes 10 of 10 (pitch, length, offset, seamless loop, no clicks; WAV and
MP3, 44.1/48 kHz, mono/stereo, ID3). A stock song decoded there matches ffmpeg to 62 dB. The firmware compiles
on ESPHome 2026.7.4 with both decoder paths built in (`builds/hatch-rest-0.1.1-dev.1-c54e398.ota.bin`, after the
audit's fixes); `hatch-rest-minimal.yaml` compiles, the factory and BLE configs validate.

**Every stock file through the host build (11-15 00:30):** 605 files in the four folders; 600 decode (114.8 h of
audio), each to its expected length (within 0.2 %, against ffprobe). The 5 that do not are the ones left out on
purpose: `Downloaded/noSound.wav` (empty) and the four AAC files named .mp3. `Restore_Sounds/A_Zen_Flight_20200211.mp3`
is damaged on the reference card (ffmpeg reports the same); the decoder skips 18 frames (about 0.5 s) and plays on.

**Rules for the run:** by day only, never during a nap or the bedtime routine, nothing playing when flashing, volume
at 0.05 for the tests unless someone is listening on purpose, the previous volume put back afterwards. Rollback:
`builds/hatch-rest-0.1.0-rc.6.ota.bin` over the air (the stock flash backup is the last resort).

| ID | Check | How (objective unless marked) | Result |
|---|---|---|---|
| S1 | Update from rc.6 | OTA by day; boot log clean; `Heap Free`/`PSRAM Free` against rc.6; the daytime chime plays | |
| S2 | Nothing changed for plain WAVs | `Sound = Water`: the log shows the plain path (32000 Hz, looping), no decoder line; `Card Play` a `/Playtime` song: `done:` after its length | |
| S3 | A stock loop | `Sound = Rain Roof`: `WAV 44100 Hz, 2 ch -> 48 kHz mono, looping`; three loops (93 s each) with no `card decode failed`, no refill or stall in the monitor log | |
| S4 | Right speed | `Card Play` a stock MP3 of known length with a tag: `playing:` to `done:` within 1 s of its length (half speed would take twice as long) | |
| S5 | Offset | The same file `@60`: `done:` after length minus 60 s | |
| S6 | Switching | MP3, `STOP` after 3 s, another MP3, `Sound = Water`, `Off`: no `decoder did not stop`, each `Card Ack` arrives, the amp goes off | |
| S7 | Stream hand-over | A Home Assistant stream while a stock MP3 plays, and the reverse | |
| S8 | Load | During an MP3: main-loop time (debug sensors), heap, and the `decoder done (stack: N bytes never used)` line | |
| S9 | Power cut | `Sound` = a stock loop, pull the plug, plug in: it comes back | |
| S10 | By ear (the maintainer) | One stock song and one stock loop: right pitch, no crackle | |
| S11 | First night | A stock loop overnight at the bedtime volume, read from the monitor log | |
| S12 | Home Assistant | After the HA deploy (approved in its session): a "Hatch Kids" story from the picker, then a toot over it and the resume | |
| U1 | Update from rc.6 (#54) | The first try (08:17, light on low) crashed rc.6 12 s in; it came back on rc.6 with Water. Second try: Sound Off and the SD player stopped, light off, OTA 0.1.1-dev.2, light put back as it was | |
| U2 | Update with the light dimly lit (the fix) | 0.1.1-dev.2 over itself with the light on low (dithering): the light breathes, no crash, chime | |
| U3 | Update over the release path | The same with the light on low, through the release manifest's `update` entity (http_request) | |
