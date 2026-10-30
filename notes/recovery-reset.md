# Recovery reset, touch hold-to-off, pause — traced against the manual (fw 7.1.641)

Static RE of `analysis/riot.elf` (stock app image, Xtensa; r2 6.2 `af`/`pdf` per function, no `aaa`;
Python l32r/call8 index over the ELF program headers). Addresses are image vaddrs; "fn" = `entry`.
Companion to `notes/hardware-details.md` (button task) and `notes/manual-spec.md` (what Hatch documents).

Legend: **P** = proven (immediate / literal / string read from the binary), **I** = inferred.

Timing base used everywhere below: the button task and audio task compare `xTaskGetTickCount()`
(fn 0x40095f74) deltas against ms constants and log them as `%lu ms`; the "Resetting in 5 seconds"
path sleeps `196 + 0x1300 = 5060` ticks (0x4010a807) → **1 tick = 1 ms** (P).

## TL;DR

| Question | Answer | Conf. |
|---|---|---|
| 10 s connect-button hold at power-up | **Not in the app.** The app's only hold tier for GPIO36 (button 7) is 2 s → BLE pairing. The recovery reset is a **bootloader** feature: the app talks to it through a magic word (`'SKIP'`/`'FIRE'`/`'EVAL'`) in RTC slow memory 0x50001ffc, and has console commands "Reboot to bootloader for recovery" etc. The bootloader binary is not in this repo (only the app image), so the 10 s threshold and what it erases cannot be read yet. | P (app side) / I (bootloader) |
| Touch ring hold-to-off | **1000 ms** (`0x3e8`) hold while something is playing → `_shut_down_device` → `_riot_shutdown(forced=1)`: " OFF" on the clock, routine stopped. Tap = release before ~1.0 s. No countdown in the button task; no deep sleep on this path. | P |
| Pause | Audio-task event 4 → `_pause`: I2S driver event 1 (render stopped, amp-off requested), volume→0, shadow `paused`/`pausedAt` set, **"Pause Timeout Timer" = 3 600 000 ms one-shot** → `_riot_shutdown(1,0)` (device off). Light untouched. Clock shows `" 1l "` = two vertical bars (‖) with a 16-step brightness breathing animation (~90 ms/frame). | P |

**Bench safety:** do **not** hold the two-arrows/CONNECT button (GPIO36 low) while applying power or
releasing EN until the bootloader (flash 0x1000) has been dumped and read. The app image proves a
custom bootloader recovery path exists (`'FIRE'`/`'EVAL'` protocol, `factory`=TEST partition validated
every boot); whether that path erases `nvs` (AWS identity PEM/PRV/PUB + Wi-Fi) or only boots the
recovery image is **unknown** from the app alone. Holding the button *after* the app is up is harmless
(2 s → BLE mode, nothing destructive), and waking from deep sleep with it is harmless (`'SKIP'` is
written before every deep sleep).

---

## 1. Recovery reset (hold GPIO36 while plugging in, 10 s)

### 1.1 What the app does with button 7 (GPIO36, active-low) — P

All button handling is `butt_task_main` (fn 0x401362a4, `Touch_Buttons/Button_handler.c`). The state
array is 16 × `{state, timestamp}` at 0x3ffd86fc (`a5`), index = logical button; button 7 lives at
`a5+56/60`.

- Press/release arrive from the 30 ms poll (`{0x40137acc, 0x40137b2c, 7, 30}` in the scheduler table
  0x3f4821f0) via queue 0x3ffd8780; `xQueueReceive(…, 20)` @0x40136356. Press stores `now` at
  `a5+60` (0x401367d2..e5 / 0x40136869..7a).
- The **only** hold check for button 7 is @0x40136890: `if (now - ts7) > 0x7d0 (2000 ms) && !fired` →
  0x40136b9d **"BT triggered"** → `0x4010c9b8()` (downloader stop), display job `" ON "` for 100 ms on
  queue 0x3ffd6ff0 (0x40136bb9..df), `0x4010348c(1)` (event-group bits 0x1000/0x800 → BLE task on),
  `shadow+0x300+168 = 0x258 (600)` (BLE window, seconds — I), `0x4010347c(1)` (flag 0x3ffd6e5e). The
  `fired` flag (`a1+72`) is set so it runs once per hold (0x401368a4).
- There is **no** 5 s or 10 s tier, no `nvs_erase*`, no `esp_ota_set_boot_partition`, no `esp_restart`
  anywhere in the button task. The generic 20 s guard @0x40136686 (`0x4e20` → "butt #%lu timed out
  (held too long)") just clears the button state.
- No boot-time read of GPIO36 exists in the app: `gpio_get_level(36)` is only in the mask builder
  0x40138b84 (@0x40138bf0); there is no l32r reference to `GPIO_IN_REG`/`GPIO_IN1_REG`
  (0x3ff4c03c/0x3ff4c040) or `RTC_GPIO_IN` (0x3ff48424) in the whole image (scanned). The 10000-ms
  constant (0x2710) is referenced only by unrelated code (0x400dec68/75, 0x400e28b8/91, 0x40109179,
  0x4013af21, 0x401d2afb, 0x401eb1e6, 0x40082222 — none in the button/HAL modules).
- Because the poll init fn 0x40137acc samples the mask once at start-up and the decoder 0x40137b2c only
  posts on *changes*, a button that is already held when the app boots produces **no press event** —
  only a "released" later. So a hold that spans boot can never reach "BT triggered" either (I, from
  the decoder structure).

### 1.2 The app ↔ bootloader recovery protocol — P (app side)

`_state_reset_internal(reason, mode)` (fn 0x40133238, name string 0x3f485ae6; thin wrapper
0x40134a94(reason, mode) → `call8 0x40133238`) is the app's single reboot path ("Reset reason=%d",
"GOODBYE."). Just before `esp_restart` it writes a 32-bit magic to **RTC_SLOW_MEM last word
0x50001ffc** (literal 0x40112bc0), chosen by `mode` (0x401333c7..0x401333e1):

| `mode` | word written | ASCII | used by |
|---|---|---|---|
| 1 or 4 | `0x534B4950` | **`'SKIP'`** | normal reboots: OTA watchdog (10,1)/(8,1), NVS-error/`set_factory` (3,1), console "Reset/Restart the processor" (35,1)/(36,1), **deregistration** (11,1), "Reboot and revert" (50,4) |
| 0 | `0x46495245` | **`'FIRE'`** | console `reboot_to_bootloader_for_recovery` (38,0) — fn 0x40119d14 |
| 2 (or 3) | `0x4556414C` | **`'EVAL'`** | console `reboot_and_evaluate_recovery` (39,2) — fn 0x40119d3c; "trigger resets device" (6,3) — 0x401d15c8 |

Console command fns (`Command/reboot_recovery_ota_commands.c`, 0x3f483995): `reboot_and_skip_recovery`
0x40119cec → (37,1) `'SKIP'`; `reboot_to_bootloader_for_recovery` 0x40119d14 → (38,0) `'FIRE'`;
`reboot_and_evaluate_recovery` 0x40119d3c → (39,2) `'EVAL'`; `ota_to_recovery_base_firmware`
0x40119d64 → queues an OTA job on 0x3ffd76e8 `{ver "0.0.0", url
"https://firmware.hatchbaby.com/prod/restPlus/restPlus_DFU_3_0_0.bin?f=g", flag=1}` and logs
"Wait 2 minutes and then reset" (the Rest+ URL is hard-coded; what `flag=1` selects in the OTA
installer 0x40109ab8 was not traced — the normal installer writes to
`esp_ota_get_next_update_partition`).

`state_shutdown` (fn 0x40134948, deep-sleep entry) **also writes `'SKIP'`** to 0x50001ffc in both hw
paths (0x40134969/0x401349c3) before loading the ULP program and sleeping.

Reading: the bootloader looks at 0x50001ffc on every start. `'SKIP'` = don't evaluate recovery (set
by every orderly reboot and every deep sleep), `'FIRE'` = go to recovery now, `'EVAL'`/anything else
(cold power-up: RTC memory is unpowered) = evaluate — which is where the GPIO36 hold must be tested.
That is exactly why Hatch's procedure says **"unplug for at least 5 minutes"** before holding the
button: it drains RTC slow memory so the last `'SKIP'` is gone (I, but it fits every observation).

The other RTC word the app uses, 0x50001ff8, is only the accumulated-uptime counter of
`wifi_disc_soft_reset_check` (0x40121269) / `check_time_disconnected` (0x40135e40) — not
bootloader-related.

### 1.3 What the recovery target is — P (lookup) / I (meaning)

- The app validates the **`factory` partition, type APP, subtype 0x20 (= TEST)** at every boot:
  `app_main` 0x400e227c → 0x4010a878 → `0x401d0bd4(0, 32, "factory")` → validity check 0x400dee00;
  on failure it only logs "Problem found in the factory partition, error: %s" (0x4010a8a3) — no
  repair, no reboot. Boot log: `Checking validity of partition "factory"` → `Image hash is valid`.
- The running app is in an OTA slot (see `notes/flash-layout-nvs.md`). A validated-but-never-booted
  TEST app plus commands literally named "reboot to bootloader for recovery" / "OTA to recovery base
  firmware" = the TEST partition **is** the "recovery base firmware" that the bootloader starts when
  recovery is requested (`'FIRE'`) or evaluated (button hold). This is the stock ESP-IDF bootloader
  feature set: `CONFIG_BOOTLOADER_APP_TEST` (boot the TEST partition when a GPIO is held low for
  `CONFIG_BOOTLOADER_HOLD_TIME_GPIO` seconds — default 5 s, Hatch evidently 10 s) and/or
  `CONFIG_BOOTLOADER_FACTORY_RESET` (same GPIO-hold mechanism, but **erases the listed data
  partitions — default `nvs` — and boots the `factory` APP subtype 0x00**). Hatch clearly added the
  RTC-word logic on top (`'SKIP'/'FIRE'/'EVAL'` are not IDF).
- The `lastReset` enum reported to the cloud (strings 0x3f43b074..0x3f43b100: `ResetButt, PowerOn,
  SWReset, Panic, INTWDT, TaskWDT, ResetButt_OtherWDT, PowerOn_OtherWDT, DeepSleep, SdMountFail,
  BrownOut, SDIO, WIFI_DISC`) has no "recovery"/"factory" value — the app never learns it came back
  from recovery.

### 1.4 What gets erased / kept — what can and cannot be said

Proven about the **app** (this image): nothing hardware-triggered erases anything.
- `nvs_flash_erase` only as the `nvs_flash_init` failsafe (fn 0x400da010, from `app_main`).
- `CERT_VALID_KEY` erase only via console command `ECVK` (table 0x3f4831a0, fn 0x4011b5cc).
- Wi-Fi creds cleared only via console/BLE `clear_wifi_credentials` (fn 0x4011c0c8, "Clear WiFi
  credentials."); `set_owned_false` (fn 0x4011c748, only "in BLE mode").
- Cloud **deregistration** (`state_dereg_reboot` fn 0x40135b50) overwrites `NVSC/PUB`, `PRV`, `PEM`
  with the 31-byte dummy `"123456789012345678901234567890"` (0x40135b79..0x40135bd6), then
  `0x4011c86c(6)` and reboot (11, `'SKIP'`). `set_factory` (0x400db274) writes `PRV = "ABC"` and
  reboots (3, `'SKIP'`). So Hatch's own flows treat the identity as re-provisionable by the app.

Unknown (lives in the bootloader and in the recovery image, neither of which we have):
- whether the 10 s hold is the APP_TEST flavour (boots the TEST image, **erases nothing**) or the
  FACTORY_RESET flavour (**erases `nvs` = PEM/PRV/PUB, WFS/WFP/SSID2/3/PASS2/3, CERT_VALID, everything**);
- what the recovery base firmware then does to NVS (it must at least re-enter BLE provisioning —
  Hatch says "reconnect in the app, accept firmware updates").

Bottom line for this unit: a 10 s power-up hold **may wipe the cloud identity and Wi-Fi creds**; it
certainly changes which image boots. Treat it as destructive until the bootloader is read.

### 1.5 How to close the gap (next bench step)
1. Dump the full 16 MB flash with esptool (GPIO0 low at reset — **not** GPIO36).
2. `strings` / disassemble the bootloader at 0x1000: look for `CONFIG_BOOTLOADER_*` behaviour
   (`bootloader_common_check_long_hold_gpio`, the GPIO number 36, the hold time 10, the list of
   partitions to erase), and for the `'SKIP'/'FIRE'/'EVAL'` compares at 0x50001ffc.
3. Read the partition table at 0x8000: is there an APP subtype 0x00 `factory` (→ FACTORY_RESET
   flavour possible) or only the subtype 0x20 TEST one (→ APP_TEST flavour)?
4. If the identity matters, back up `nvs` from the dump *before* any experiment.

---

## 2. Touch ring (GPIO33 → button 5): tap vs hold, hold-to-off

All in `butt_task_main`; button 5 state/timestamp at `a5+40/44`. `now` = ms tick.

### 2.1 Tap — P
- Press (action 1): timestamp stored; the multi-tap deadline 0x3ffd86f8 is cleared for button 5
  (0x40136c00..0a); log "%d pressed".
- Release (action 0) → 0x40136d48: **`if (now - (ts5 + 16)) > 0x3d7 (983)` → "released gets ignored:
  key pressed time = %lu ms"** (i.e. press ≥ ~1000 ms is not a tap). Otherwise → `butt_not_masked(5)`
  (toddler lock) → **"Restore/Riot button press"** (tag "Buttons") → tap counting: deadline
  `0x3ffd86f8 = now + shadow[+0x2e00+64] × 1000` (the shadow field is a `double` in seconds;
  ROM float ops 0x40002c34/0x4006358c/0x40002b30 with constant `0x408F4000_00000000 = 1000.0`,
  0x40136dec..0x40136e0f); `steps_advancing++`. When the deadline passes (0x40136411..0x40136472)
  → "finalized count of taps ==> (%d) taps on idx %d" → for button 5 the count goes to control idx 0
  → `riot_button_press` (favourite cycling, `0x40128a04`/`0x4013cd60`…). **If audio is paused**
  (`0x401091ec()` = byte 0x3ffd7694+24 ≠ 0) a finalized tap instead calls **resume** 0x40108fe0
  (0x40136481..86 → 0x40136e80) — so a tap while paused un-pauses rather than advancing.

### 2.2 Hold-to-off — P
Checked on every loop pass (queue timeout 20 ms, and again after every event), block 0x401365a0:

```
if (btn5.state == 1 && (now - btn5.ts) > 0x3e8 /*1000 ms*/           @0x401365a0..a8
    && butt_not_masked(5)                                              @0x401365ae
    && (shadow[+0x200+161] != 0 || shadow[+0x600+112] != 0)  /*something playing*/ @0x401365b7..ca
    && btn9.state != 1)                                                @0x401365cd
{
    btn5.state = 0;                          // release will be ignored
    log "Shutting down due to long press on button 5"
    _shut_down_device();                     // fn 0x40136240
}
```

`_shut_down_device` (0x40136240, name 0x3f485d50): sets 0x3ffd86a8 = 1, "shutting down...",
`0x40134bcc(6)` (state/LED helper), then **`_riot_shutdown(forced = 1, triggered = 0)`** (fn
0x40133d98, name 0x3f485c06): sends display job **`" OFF"`** (type 5) to the clock queue 0x3ffd6ff0
(0x40133d9d..dc6), logs "shut down: forced = %d, routine = %llu, triggered = %d", clears the shadow
`current` (srId/step/… at +0x2000+152/156/168/198/200), stops the routine and LEDs through
0x4013a9fc / 0x4013bde8 / 0x40133af0 / 0x40133ad0 / 0x4013bdcc, reports the shadow. Afterwards
0x3ffd86f8 is cleared and 0x3ffbf649 set (tap-finalize flag).

So the decoded threshold stands: **1.0 s**, not 3 s. There is no explicit countdown/animation between
detection and the shutdown call; the " OFF" text stays on the clock until the next scheduled display
job. The manual's "approximately three seconds" is either conservative or includes the LED fade-out
performed by the routine/LED code (not traced here). If nothing is playing, a long hold does nothing at
all (and the release is ignored).

Important correction to earlier notes: **user power-off on the Rest does not enter deep sleep.**
`state_shutdown` (0x40134948: " OFF" ×6 with 500 ms delays = 3 s, `'SKIP'` to RTC, ULP program,
`esp_sleep_enable_ulp_wakeup`, deep sleep) has exactly two callers: a console command (fn 0x40119c30,
command table 0x3f4824c0) and the Rest+ power task (`power_task_do_power_button` 0x401d4920, whose
"Power button pressed for 2 seconds" → `" OFF"`/shutdown and "5 seconds" → `" RST"` tiers are the
**Plus** GreenPAK power button, not GPIO36 on the Rest). `_riot_shutdown` never calls it. (P for the
call graph; the earlier "power-off = deep sleep" statement in ls-ledc-group.md should be read as
"console/Plus only".)

### 2.3 All hold tiers in the button task — P

| Button | Threshold | Action | Site |
|---|---|---|---|
| 5 (touch) | release < ~1000 ms | tap → multi-tap count → `riot_button_press` (or resume if paused) | 0x40136d48, 0x40136411 |
| 5 (touch) | > 1000 ms, while playing, lock off, btn 9 not held | `_shut_down_device` → `_riot_shutdown(1,0)` | 0x401365a0 |
| 11 (Restore only) | > 1000 ms | same shutdown | 0x40136604 |
| 7 (GPIO36) | > 2000 ms | "BT triggered" → BLE mode, `" ON "` 100 ms | 0x40136890 |
| 9 (nightlight) | > 3000 ms (`0xbb8`) | "Nightlight button timeout" → `0x40134bcc(0)` | 0x401366ef, 0x40136b60 |
| 9 + 5 together | both > 2000 ms, flag 0x3ffbe655 == 0 and 0x3ffd8784 == 0 | "SELF-DIAGNOSTIC INITIATED!" → `0x40118d64(5, 8, "SELFTEST", now)` (factory self-test; gate meaning not resolved) | 0x401368b4..0x40136f0c |
| any | > 20000 ms (`0x4e20`) | "butt #%lu timed out (held too long)" — state cleared, no action | 0x40136686 |
| 1/2, 3/4 | while held | brightness / volume auto-repeat each loop pass | 0x401363bc..0x401363e0 |

---

## 3. Pause

### 3.1 Entry points — P
- Cloud/BLE shadow: `_handle_pause_command` (fn 0x40106530, referenced from the shadow-delta table
  0x3f480aa0) → 0x40108f94 → audio-task message type 4 (0x40108fc1 `movi.n a8,4`) to the audio
  task queue `[0x3ffd7694+12]`; error "Failed to pause audio task". Console `start_pause_command`
  (fn 0x4011c6bc, "Start pause") calls the same 0x40108f94.
- Audio task `_active_on_event` (fn 0x40107ec4): **event 4 → `_pause`** (0x40107ff4..0x40108014,
  "Audio paused"); **event 5 → resume** (0x401080ce, 0x40107df4, "Audio resumed"), issued by
  0x40108fe0 (used by the touch tap while paused, §2.1, and by the shadow un-pause).

### 3.2 `_pause` (fn 0x40107be4, tag `_pause`) — P
1. `shadow[+0x2000+172] = 1` (**`paused`**), local paused flag `0x3ffd7694+24 = 1` (0x40107c09..0c).
2. `pausedAt`: position computed by 0x401149a4, divided by 1000 (`muluh 0x10624dd3; srli 6`) →
   `shadow[+0x2000+184]` (seconds) (0x40107c41..55).
3. **Audio path:** `_queue_event(1)` to the I2S audio driver queue 0x3ffd6fd0 (fn 0x40105dc0, "Failed
   to send event %d to i2s audio driver"). In `_audio_driver_i2s_task` (fn 0x40105416) event 1
   (0x401057cf..0x4010581d) records the time, resets the render/buffer state (0x3ffd6fb4/b8/c0, driver
   state → 0) and, if the amp is on, calls **`0x40104d0c(0)` = audio_amp off request** — the amp
   driver arms its 500 ms off-timer (xTimerGenericCommand @0x40104d7a) whose callback 0x40104c70 →
   `_set_enabled(0)` (fn 0x40104ae4) drives **AW9110B OUT2 low**. I2S itself is not uninstalled (that is
   event 2 → `_uninstall`); it just stops being fed (medium confidence on the exact amp timing).
4. If the player state is 3..5, `_set_volume(player, 0, 0 ms)` (fn 0x40107124) — silence immediately.
5. `0x3ffd7694+60 = now + 800` (resume-debounce deadline), then **start the pause timer**:
   `xTimerGenericCommand(timer=[0x3ffd7694+56], START, now, NULL, 3600000)` (0x40107c9a..a3);
   on failure "Failed to start pause timer" (tag `_pause`).
6. `0x40106890()` — kick the clock pause animation (§3.4).

**Light:** `_pause` calls nothing in the LED/routine code (no `hal_enable_leds`, no LED task queue) —
the light keeps its state, matching Hatch's description. Only the timeout turns it off.

### 3.3 The 1-hour timeout — P
`audio_task_init` (fn 0x40108d44, `audio_task.c`) creates
`xTimerCreate("Pause Timeout Timer", period = 0x36EE80 = 3 600 000 ticks (= 1 h at 1 ms), autoreload
= 0, id, cb = 0x40107240)` (0x40108d5d..6b; handle stored at 0x3ffd7694+56). The callback
`audio_pause_timeout_cb` (fn 0x40107240, name 0x3f480f4c) logs **"Pause Timeout"** and calls
**`_riot_shutdown(1, 0)`** — the very same forced shutdown as the touch hold (§2.2): `" OFF"` on the
clock, routine and light off, shadow `current` cleared. Resume (event 5) stops the timer ("Failed to
stop pause timer" path in 0x40107264).

### 3.4 Clock "pause icon" — P (bytes) / I (appearance)
The animator is fn 0x40106890 (called from `_pause` and from the display scheduler):

- Text job = the 4-char string **`" 1l "`** (0x3f480ad4, `20 31 6c 20`) with GRID5 = 0, sent through
  the normal job builder 0x40137414 (`0x08` + 4 font bytes + GRID5). Font table 0x3f485dd0 (2 bytes
  per char, byte 0 used): `' '`=0x00, `'1'`=**0x06** (segments b+c), `'l'`=**0x30** (segments e+f).
  Wire bytes: **`08 00 06 30 00 00`** — digit 2 shows its two right-hand bars, digit 3 its two
  left-hand bars → two adjacent vertical bars in the middle of the display = **‖**, colon off.
  The text is written once (when the frame index wraps past 15 and flag 0x3ffd6fe7 == 0), and the
  6-byte job is mirrored into the "last shown" buffer 0x3ffbe7d8.
- "Flashing" = a brightness breathing loop on the **`0x18` display-control** frame: each frame writes
  2 bytes **`18 T[i]`** with `T` @0x3f432968 =
  `FE 7E BE 3E DE 5E 9E 1E EE 6E AE 2E CE 4E 8E 0E` (bit-reversed ctrl bytes, see
  `notes/tm1652-display.md` §3: duty level 15 → 0, segment current 7). Index 0x3ffd6fe5 ramps 0→15
  (fade out), holds 6 frames at `0x0E` (0x3ffd6fe4 counter, 0x401069a4..b5), then ramps 15→0 (fade in;
  direction flag 0x3ffd6fe3), repeat.
- Frame rate: `seg_scheduler_eval` (fn 0x40106c90) is run by the display poll 0x401070c8 (scheduler
  entry id 5, period **30 ms**); when no scheduled text job is pending and the audio is paused
  (`0x401091ec()`) it advances the animation every third call (counter 0x3ffd6fe6 == 2,
  0x40106ce4..f8 → 0x40106e94) → **~90 ms per frame**: ≈1.35 s fade-out, ≈0.54 s hold dim, ≈1.35 s
  fade-in → ≈3.2 s breathing period. A pending scheduled message (e.g. `" ON "`, favourite number)
  takes precedence; the animation resumes after it expires. When un-paused the scheduler stops
  calling the animator and the clock refresh (0x40137630, 900 ms) repaints the time.

---

## 4. For ESPHome
- Touch: tap = release ≤ ~1.0 s (multi-tap window from the shadow, default in the routine data);
  hold ≥ 1.0 s **while playing** → off (show `" OFF"`, stop audio, LEDs off); while idle → nothing.
  A tap while paused = resume.
- Pause: keep light, mute/stop I2S and drop amp enable after ~0.5 s, show `" 1l "` and breathe the
  TM1652 brightness (`18 FE … 18 0E`, ~90 ms/frame, 6-frame hold at dim), and start a 1 h one-shot
  timer that performs the same "off" as the touch hold.
- Connect button: 2 s → pairing mode (`" ON "`); nothing else. Don't emulate the recovery reset — with
  ESPHome flashed the stock bootloader/recovery image will be gone anyway (full-dump restore is the
  rollback path).

## 5. Confidence summary
| Item | Conf. |
|---|---|
| Button 7: 2 s BT only; no 5/10 s tier; no boot-time GPIO36 read in the app | P |
| `'SKIP'/'FIRE'/'EVAL'` at 0x50001ffc; `'SKIP'` before deep sleep; recovery console commands | P |
| `factory`/TEST partition validated each boot; = recovery base firmware | P / I |
| 10 s hold implemented in the bootloader; "unplug 5 min" = drain RTC `'SKIP'` | I (strong) |
| What the 10 s hold erases | unknown until bootloader dump |
| Touch tap ≤ ~1000 ms, hold > 1000 ms while playing → `_riot_shutdown(1,0)`; no deep sleep | P |
| Pause: event 4 → `_pause`; I2S event 1; volume 0; 3 600 000 ms timer → `_riot_shutdown(1,0)` | P |
| Amp OUT2 dropped via 500 ms off-timer on pause | medium |
| Pause glyph `" 1l "` = `08 00 06 30 00 00`; brightness table 0x3f432968; ~90 ms/frame | P (bytes) / I (period unit = ms) |

Scratch (not committed): `fw.py` (ELF loader, l32r/call8 index), `r2d.sh`, `butt_task_main.txt`,
`disp_task.txt`, `i2s_task.txt` in the session scratchpad.
