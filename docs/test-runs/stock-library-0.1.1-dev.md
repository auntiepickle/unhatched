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

**On the device (11-15):** the first update from rc.6 crashed it (#54, the light was dimly lit); with the light off it went on as 0.1.1-dev.2. dev.2 failed S4/S5 (#55: the light's dither timer slowed the MP3 decoder on core 0); 0.1.1-dev.3 (26875d7) fixes both and passes S1-S9 and U1-U6 (U3 waits for a release). Driver: `scripts/release-test/stocktest.py`.

**Rules for the run:** by day only, never during a nap or the bedtime routine, nothing playing when flashing, volume
at 0.05 for the tests unless someone is listening on purpose, the previous volume put back afterwards. Rollback:
`builds/hatch-rest-0.1.0-rc.6.ota.bin` over the air (the stock flash backup is the last resort).

| ID | Check | How (objective unless marked) | Result |
|---|---|---|---|
| S1 | Update from rc.6 | OTA by day; boot log clean; `Heap Free`/`PSRAM Free` against rc.6; the daytime chime plays | **pass** (11-15, dev.2 from rc.6 at 16:57, light off for #54; dev.3 over dev.2 at 17:11). Boot clean, chime `done:sfx/unhatched_chime.wav#update` 4 s after boot both times. Fresh boot: heap 178 KB, PSRAM 4.15 MB (rc.6 fresh boot 179 KB / 4.15 MB) |
| S2 | Nothing changed for plain WAVs | `Sound = Water`: the log shows the plain path (32000 Hz, looping), no decoder line; `Card Play` a `/Playtime` song: `done:` after its length | **pass** (dev.3): Water on the plain path (`32000 Hz, 1 ch ... looping`), no decoder line; `jokes/call/kk_01.wav` (14.0 s) `done:` after 13.6 s |
| S3 | A stock loop | `Sound = Rain Roof`: `WAV 44100 Hz, 2 ch -> 48 kHz mono, looping`; three loops (93 s each) with no `card decode failed`, no refill or stall in the monitor log | **pass** (dev.3): `WAV 44100 Hz, 2 ch -> 48 kHz mono (93.1 s), looping`; 284 s, still looping, no error, no stall; loop time max 85 ms, heap min 156 KB, PSRAM min 3.76 MB |
| S4 | Right speed | `Card Play` a stock MP3 of known length with a tag: `playing:` to `done:` within 1 s of its length (half speed would take twice as long) | **pass** on dev.3: 94.12 s MP3 `done:` after 94.3 s, light dimly lit. **Failed on dev.2** (99.0 s, decoder at 0.98x real time with the light dim: #55, fixed in dev.3). Speed test (from 70 s): decoder done 3.3 s before the speaker drained with the light dim, 3.7 s with it off |
| S5 | Offset | The same file `@60`: `done:` after length minus 60 s | **pass** (dev.3): `@60` `done:` after 34.2 s (34.1 s left in the file); dev.2 took 36.8 s (#55) |
| S6 | Switching | MP3, `STOP` after 3 s, another MP3, `Sound = Water`, `Off`: no `decoder did not stop`, each `Card Ack` arrives, the amp goes off | **pass** (dev.3): acks `playing:/stopped:` #s6a, `stopped:STOP#s6b`, `playing:/stopped:` #s6c in order; Water, Off, idle, amp off; no `decoder did not stop`, no error |
| S7 | Stream hand-over | A Home Assistant stream while a stock MP3 plays, and the reverse | **pass** (dev.3, 17:24, with the HA session): stock MP3 playing; HA's `play_media` (baby_beluga through its proxy, Opus) stopped it (`stopped:...#s7a`, `decoder stopped`) and played; a Card Play during the stream stopped the stream and started the MP3 (`playing:...#s7b`); STOP, amp off 3 s later. At the stream start the main loop stalled **1,596 ms** (the monitor's loop-stall reading at 17:24:54; first recorded here as ~0.55 s from the `debug` 579 ms and `interval` 548 ms warnings alone). rc.6's stream starts stayed under 300 ms. Over the 1 s limit: see #56, where the same stalls showed on rc.7 with the light dim on 11-17. **S7 is re-opened** until #56 is understood |
| S8 | Load | During an MP3: main-loop time (debug sensors), heap, and the `decoder done (stack: N bytes never used)` line | **pass** (dev.3): during the MP3, loop time max 67 ms, heap min 157 KB (largest block 110 KB), PSRAM min 3.74 MB; decoder stack: 4,196 of 6,144 bytes never used |
| S9 | Power cut | `Sound` = a stock loop, pull the plug, plug in: it comes back | **pass, as a restart** (dev.3): Rain Roof, 15 s, Restart button: back with `Sound = Rain Roof`, `loop|Rain Roof` (a clean restart also saves; the 10 s save itself is unchanged since rc.6) |
| S10 | By ear (the maintainer) | One stock song and one stock loop: right pitch, no crackle | |
| S11 | First night | A stock loop overnight at the bedtime volume, read from the monitor log | |
| S12 | Home Assistant | After the HA deploy (approved in its session): a "Hatch Kids" story from the picker, then a toot over it and the resume | |
| U1 | Update from rc.6 (#54) | The first try (08:17, light on low) crashed rc.6 12 s in; it came back on rc.6 with Water. Second try: Sound Off and the SD player stopped, light off, OTA 0.1.1-dev.2, light put back as it was | **fail, then pass**: 08:17 crashed rc.6 12 s in (#54; back on rc.6 with Water, boot partition untouched). 16:57 with the light off: OK in 11 s |
| U2 | Update with the light dimly lit (the fix) | 0.1.1-dev.2 over itself with the light on low (dithering): the light breathes, no crash, chime | **pass** (17:11): dev.2 to dev.3 with the light at 25 % teal (dithering), upload 11.5 s, no crash, chime |
| U3 | Update over the release path | The same with the light on low, through the release manifest's `update` entity (http_request) | not run: needs a published release manifest; the hooks are the same code as U2. Run at release |
| U4 | An update aborted midway, light dim (dev.3) | **pass** (17:26): client stopped 5 s into the upload; `Remote closed`, error flag set and cleared, no reboot, still dev.3, light state unchanged (that the LEDs came back is by code: `hold(false)` rewrites them; by eye still to confirm) |
| U5 | dev.3 to 0.1.0-rc.7, light dim (dev.3's update code) | **pass** (17:27): 13.8 s, chime |
| U6 | rc.7 to dev.3, light dim (rc.7's update code) | **pass** (17:28): 12.8 s, chime; the Hatch stays on dev.3 for the first night |

**0.1.1-dev.5** (11-23, the line with Story Light and #55's fix: the light driver writes the LEDC fraction bits, no
dither): S3 and S4 again with the light dim, plus stream starts, Story Light and updates, in
[led-hwdither-0.1.1-dev.5.md](led-hwdither-0.1.1-dev.5.md) (all pass; S4 94.3 s for 94.12 s). **On the household
Hatch since 11-24 10:21:02** (`builds/hatch-rest-0.1.1-dev.5-e97f59c.ota.bin`, from 0.1.1-story.1; Home Assistant's
room check at 10:19, upload 86.7 s, reset reason OTA, chime; Water, volume 0.43, Story Light on and the light off put
back and read back at 10:21:38). **First night (11-24): clean.** No reset (uptime 24.3 h at 10:37 on 11-25, reset
reason still OTA), no loop stall over 200 ms, no rebuffer, error or reconnect in the monitor log. Home Assistant:
sleep mode 19:55-07:59; a Spotify story 20:03-20:15 and a morning session 07:13-07:28 played with no drop (its
`spotify_drop`/`spotify_fault` flags stayed off, the speaker was never unavailable); Water between; the light off all
night, so the Story Light had nothing to follow. S11 as written wants a stock-library loop overnight; the household's
bedtime plays Water (a Rest WAV), so the night covers the new light driver and the line as a whole, and S11 stays open
until a bedtime uses a stock loop. **Stream starts at 24 h of uptime (11-25, as rc.8 T6; the #56 caveat): pass.** H5
(`scripts/release-test/streamtest.py`, light dim, volume 0.05) at 25.3 h of uptime, room check 11:41: four direct
FLAC starts, start-window loop max 147, 166, 224 and 149 ms (rc.8 T6 at 24 h: at most 389 ms), playing after 0.2-0.6
s, no rebuffer or error; Water, volume 0.45, Story Light on and the light off put back and read back at 11:48:37. A
first attempt at 10:50 was stopped after one start on Home Assistant's STOP (motion in the nursery); that start
rebuffered 9.5 s from 4 s in (`Stream buffer low (0 bytes)`), the only rebuffer in eleven direct starts on dev.5 (six
on 11-23, five on 11-25); not repeated, cause not known. dev.5 stays on. Rollback:
`builds/hatch-rest-0.1.1-story.1-8ecaaaf.ota.bin`.
