# Issues: living list

The one place to see what's open. Update it whenever an issue is found, changes or is fixed. Newest first
within each section. Detail lives in `docs/issues/<name>.md` where noted.
Status: **open**, **watching** (fix shipped, confirming in real use), **fixed**, **won't fix**.

## Open

| # | Found | Issue | Notes / next step |
|---|---|---|---|
| 21 | 10-03 | Songs stuttered in the nursery (**root cause found 08:40**) | Two causes. (1) 07:50-07:59: TTS-model downloads on cutter saturated the network; router logs prove it. (2) After that: the Hatch's own link is slow even when idle (ping 87-346 ms, spikes to 1.5 s). The galaxy projector in the same room answers in 16 ms, and the router counted 3,666 retries in 5 min. Power save is already off; the LED dithering is ruled out. **rc5 flashed 08:13: 3 s speaker buffer (PSRAM). Chris 08:20: Slippery Fish and the song before it "perfect" (watching).** 08:21: two minor stutters on Send Me on My Way (500 kbps FLAC, the heaviest). 08:24: songs switched to 128 kbps MP3 (masters kept); HA plays songs, stories and toots with bypass_proxy (no re-encode to 48k FLAC). 08:24: a song that didn't start in 8 s collided with the next one (show bug: now waits 15 s, then stops it before moving on). Bunnies: "end of song was fine". **08:35-08:40 controlled A/B at volume 0.05, same stream, network logged per second (read-ahead full at 60-70 KB/s in every run):** light off + clock: 0 underruns in 100 s; dim Beat light + Dance animation: 2 underruns in 100 s. Cause: the audio read/decode tasks ran at FreeRTOS priority 1, the same as the main loop, and the LED dither loop (dim light) plus display work starved them. **Fix rc7: pipeline task priority 5 (HATCH PATCH in components/speaker/media_player/speaker_media_player.cpp): the same Beat + Dance test was clean.** Long stress tests then still underran (6 in 4 min FLAC, 2 MP3), only with Beat + an animation together. **09:10 per-task CPU accounting (diag build) found the real cause:** the main loop took a full core (49 %) at an inherited priority of 18-23 (FreeRTOS priority inheritance from lwIP locks), because the LED dither asked the loop to spin flat out (HighFrequencyLoopRequester). Idle CPU fell to about 12 %. **Fix rc9: dithering on a 1 kHz esp_timer instead.** Loop 49 % -> 4 %, idle 12 % -> 63 %, the same test was clean. 15-min Playtime soak at volume 0.05 running. Next: find what makes the Hatch's Wi-Fi slow (loop time 55-365 ms, "interval took a long time"); then the SD-card library (#22). |
| 22 | 10-03 | Store everything on the SD card, stream as fallback | **Built (rc14):** WAV library (226 files, 485 MB, `scripts/show/card_export.py`), HA hosts it at /local/hatch/card ("sync card"), `Card Sync` button downloads into /Playtime/ only (pauses while audio plays, .part + CRC + rename), `Card Play` plays once with offset, show prefers the card when the device reports the full library. Gotcha: ESPHome builds without CONFIG_VFS_SUPPORT_DIR, so mkdir/rename failed with ENOSYS. First sync running 10:48 (~250 KB/s, ~30 min). Then: low-volume playback test. |
| 20 | 10-03 | Speech still a bit robotic | Kokoro at speed 0.88 for now. Comparing Kokoro, Chatterbox and Dia: paused (its downloads caused #21). Resume only with Playtime off, throttled. |
| 19 | 10-03 | Chipmunk phrasing was off | Re-rendered slow, then sped up like tape. Chris: pitch good. Check the new phrasing by ear. |
| 18 | 10-03 | Beat light doesn't match some songs (Chris 08:2x: "beat detection for this song is good") | Offline analysis: the old detector flashes 120-200/min on every song, and only 16-33 % land on beats in ballads. Fixed in two parts: the show/HA use a smooth swell for the 8 ballads, and rc5 has a 3-band onset detector, locked to the DAC. **watching** |
| 17 | 10-03 | Effect lost when turning the light on from off | HA `script.hatch_set_effect` works around it (on, then the effect a second later). Bench: check the firmware off→on path. |
| 16 | 10-03 | Toot should interrupt, then resume | Done in HA (card sounds, stories) and in the show. Native pause/resume needs firmware audio mixing (#5). **watching** |
| 15 | 10-03 | Grandparents Mode stayed on into the morning and blocked stories | Pending Chris's y/n: auto-off at 06:00. |
| 14 | 10-02 | Feed/diaper buttons turn the projector red, then off for the night | Breaks the no-red rule. Pending Chris's a/b/c (recommended: c = leave the projector alone in Grandparents Mode). |
| 13 | 10-02 | Clock digits: first-digit verticals warm white, the rest cool | Maybe controllable. `docs/issues/display-segment-colour.md`. Bench. |
| 12 | 10-02 | Reactive effects could run at night | HA clears the effect on every night path. Firmware guard still to do. `docs/issues/night-effects-guard.md` |
| 11 | 10-02 | Amp clicks/pops on transitions | `docs/issues/amp-pops.md`. Firmware (mixer, ramps). Bench, daytime. |
| 10 | 10-02 | Sound=Off doesn't stop a stream | `docs/issues/sound-off-vs-stream.md`. Decide. |
| 9 | 10-02 | Heartbeat inaudible at night volumes | `docs/issues/heartbeat-quiet.md`. Decide. |
| 8 | 10-02 | Loop Time high | 20 ms idle on alpha.4, 50-365 ms while streaming or after boot. Likely tied to #21. `docs/issues/loop-time.md` |
| 7 | 10-02 | Playtime runs on the laptop | Audio now streams from HA (10-03); control still on cutter (`hatch-modes.py`). Move the show logic into HA. `docs/issues/playtime-show-in-ha.md` |
| 30 | 10-03 | Room Theme (whole nursery follows the song) | Built by HA: input_boolean.room_theme; lamp, both floods, cloud lamp and galaxy projector follow the Hatch's song colour (2 s fades, one apply per song, never the beat). Daytime 07-19 only; night paths turn it off (lamp/floods off). Live-tested 10:13-10:25: 5 applies for 5 songs, nothing fired twice, exact restore. A night-path bug (day-restore fired alongside) was found and fixed. **done** |
| 29 | 10-03 | Random animal facts | Done: 30 hand-checked facts ("Did you know? ... Wow!"), Kokoro, `jokes/qa/fa_*`. Playtime's second slot now rotates phonics 35 %, animal fact 35 %, silly line 30 %. |
| 28 | 10-03 | Some songs "a little distorted" (not in the morning) | First heard about 09:55, while songs were 128k MP3 (Aladdin.mp3 at 09:56). Checked: no clipping in the decoded MP3s (peaks 14-26k of 32k); prep-audio's +3 dB limiter barely engaged (max 1 % of samples: Animal Freeze Dance; Peppa 0.5 %; most 0 %). Songs are back on FLAC since about 10:05. Next: if it persists on FLAC, ask which song and whether it's crackly (decoder/CPU) or overdriven (level/amp). Suspects: the ESPHome MP3 decoder, CPU micro-gaps, amp/LED supply. **watching** |
| 27 | 10-03 | Playtime stopped when the Hatch dropped its API connection (09:50, Peter Pan) | The show had no reconnect; it now retries for 2.5 min and carries on with the next item. HA saw the Hatch unavailable for a few seconds at 09:51:22, loop time 444 ms just before. rc11 adds Uptime + Reset Reason sensors, so the next drop shows whether it rebooted. The show also got a watchdog: an item stuck past its length is stopped (Wallace & Gromit hung 8 min at 09:59). **watching** |
| 26 | 10-03 | Task helper modes (encourage good behaviour) | Chris's idea. **Clean Up**: Barney's "Clean Up" song, cheerful encouragement in between ("You're doing great!"), a progress or countdown animation on the display, a celebration at the end (fanfare, happy face, fireworks). **Getting Dressed**: its own scene, step-by-step prompts (shirt, pants, socks, shoes) with a pause for each and praise. Triggered from HA (dashboard chips) and maybe a gesture. Same engine as Playtime (scenes = scripted sequences of songs, speech and looks). |
| 25 | 10-03 | On-screen feedback for every change | Chris: every change should show briefly on the display, then return to the current mode. Volume "U 40", brightness "b 30", sound/scene name ("OCEAN", scrolled when longer than 4 characters), colour name ("PINK", "BLUE"), effect ("BEAT", "CALM"), display mode, gestures ("SKIP", "PAUS", "PLAY"), toot ("TOOT"), and mode changes from HA (Playtime, Grandparents). Firmware: one on-screen-display helper with a hold time, triggered from the button handlers and from state changes (so HA/dashboard changes show too). Night: only while Clock Display is on, so nothing lights up at night. Next flash. |
| 24 | 10-03 | Web portal to configure and manage the Hatch | Chris: "a website/portal where we can configure the SD card and all the effects and stuff we're generating". Lower priority; build when idle. Scope: library (songs, jokes, phonics, toots, tags, with preview, enable/disable, colour/effect per song), SD-card contents (/Playtime sync, space), Playtime mix (song/joke/chipmunk/phonics ratios, volume), display art (preview, AI generator), voices (re-render), device settings (effects, gestures, faces), issue list. Must run on the LAN (it needs the device and HA), so a small web app on precious behind HA (add-on / ingress panel) is the likely home; it also gives the show a permanent server-side home (#7). |
| 23 | 10-03 | Talk face expressions at punchlines | rc6 flashed 08:26 (Chris OK). Face select (Surprised, Happy, Wink), punchline times in `cues.json`, show drives it. **watching** |
| 6 | 10-02 | AI display animations are hit and miss | `scripts/ai-display-art.py`, an 8B model. Low priority. |
| 5 | 10-01 | Speaker patch instead of a mixer | Needed for #11 and #16 (native pause). |
| 4 | 10-01 | 44.1 kHz plays at half speed | Prepare all audio at 48 kHz (prep-audio does). Cause unknown. |
| 3 | 10-01 | Pillow SPL calibration (50 dBA night ceiling) | Not done. |
| 2 | 10-01 | Bluetooth proxy / room sensor | `docs/issues/bluetooth.md`. Needs loop-time headroom (#8). |
| 1 | 10-01 | Status indicator LEDs, touch-ring hold gesture, licence choice | Backlog. |

## Fixed

| Found | Fixed | Issue | Fix |
|---|---|---|---|
| 10-03 | 10-03 | Songs streamed from the laptop, so laptop activity could stutter them | HA hosts all show audio (`/local/hatch/{themes,sfx,show}`) |
| 10-03 | 10-03 | Kazoo Kid "full video" stuttered | Replaced with the 29 s original clip |
| 10-03 | 10-03 | Chipmunk skits played too often | Play-next queue cleared; chipmunks are their own pool at 15 % |
| 10-03 | 10-03 | Song light effect never applied (effect + transition rejected) | Show sends the colour, then the effect |
| 10-03 | 10-03 | Toots inaudible (bass below the speaker's range) | 9 real CC0 recordings at -14 LUFS |
| 10-03 | 10-03 | Asked for 5 stories, got 1 | HA chain restarted; Grandparents guard root cause (#15) |
| 10-02 | 10-02 | Grandparents Mode: card Water never started (HA command burst) | HA starts the card first, then clock/display/light |
| 10-02 | 10-02 | Beat effect left on after Playtime flashed at night | HA calm-light script on every night path; the show ends with effect None |
| 10-02 | 10-02 | Songs 13-16 dB apart in loudness | All levelled to -17 LUFS (`scripts/loudnorm.py`, prep-audio) |
| 10-02 | 10-02 | Wrong Cinderella (live-action) | 1950 Ilene Woods soundtrack |
| 10-02 | 10-02 | Punchlines too fast; robotic voice; awkward giggles | Beats before punchlines, Kokoro voices, giggles removed |
| 10-02 | 10-02 | Amp dropped 3 s into a stream | alpha.3 |
