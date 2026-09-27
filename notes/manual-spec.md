# Spec'd behaviour from Hatch's own documentation — mapped to the firmware findings

Sources (fetched 2026-09-27): the Rest 2nd gen fold-out user manual PDF (help.hatch.co article 24148076030615, attachment 10155906559127, "RIOT_QSG_070721" on the FCC filing), and the Hatch help-center articles for Rest 2nd gen (via the Zendesk API: 24148274333207 lights, 24148624125335 controls without the app, 24148705629591 child lock, 32302554631703 buttons the lock disables, 24146143040663 recovery reset, 37483592672535 pausing, 27289185732887 clock, 27318797985687 charging base). Label photo: **Model HBREST2**, FCC ID 2AFYZ-HBREST2, IC 23920-HBREST2, **INPUT 5 V ⎓ 1 A**, batch RSG05.

## Power
- Input **5 V DC, 1 A** via the custom power cable into the base-board port. → Bench: the base jack is a 5 V rail (the WROVER's 3.3 V is regulated on the board). No battery in the Rest 2nd gen; the Rest+ charging base is explicitly not usable with it (confirms the "I2C battery gauge/charger = Plus only" finding).

## Controls (manual + articles) ↔ firmware
| Spec'd control | Spec'd behaviour | Firmware finding | Match |
|---|---|---|---|
| **Touch ring** (metal ring on top) | Tap = turn on to first favourite; each tap cycles favourites; **tap-and-hold ≈3 s = off** | GPIO33 (SGL8022K, active-high, polled 30 ms) = button 5: tap <1 s → step advance ("Restore/Riot button press"), hold → power off | ✔ tap/cycle. ⚠ hold: fw threshold decoded as ≥1 s vs manual "approximately three seconds" — confirm the exact hold time on hardware (may be 1 s detect + 3 s countdown) |
| **Nightlight button** (circle, middle/back) | Soft fixed **yellow** light; doesn't interrupt sound; tap again = off; **not disabled by Toddler Lock**; brightness adjustable with the brightness buttons after it's on; always starts at default brightness | Expander OUT6 = button 9 "Nightlight button"; NVS NLR/NLG/NLB/NLW/NLI = nightlight colour + intensity; `meta_buttonMask` = 0xFE when lock on (all but one button masked) | ✔ (the unmasked bit is the nightlight) |
| **Volume up/down** (ridged buttons) | Push up/down to change volume of the current step | OUT4/OUT7 = volume pair (update_volume arg 0/1) | ✔ pair; up-vs-down direction not derivable → meter/test |
| **Brightness up/down** | Push up/down to change brightness of the current step | OUT5/OUT8 = brightness pair | ✔ pair; direction not derivable |
| **"Two arrows" button** (Bluetooth connection button, on the bottom) | Press **2 s** = Bluetooth connection/pairing; **hold during power-up for 10 s** = "recovery reset" (used in every troubleshooting article) | GPIO36 "CONNECT" (active-low) = button 7, 2 s hold → "BT triggered"; also the ULP/ADC deep-sleep wake pin | ✔ 2 s BT. ⚠ the **10 s boot-hold recovery reset** was NOT traced (audit said "no hardware factory-reset combo") — it exists per Hatch; likely a long-press-at-boot path in the button task (re-provisioning / Wi-Fi-cred clear?). Worth a targeted trace; and NEVER hold it at power-up during testing unless intended |
| **Dimmable clock** | On/off, 12/24 h, brightness, in the app; shows **dashes** when time isn't set/no Wi-Fi; shows a **pause icon** while paused | TM1652 on UART1 GPIO27; STR_BRIGHT 0..65535 → 21-step table; "----"/"8888" strings; GRID5 bit0 = colon, bit2 = blinking dot | ✔ clock/brightness/dashes. ⚠ pause-icon glyph not decoded (probably a font entry or GRID5 bit1) |

## Bottom indicator lights (article 24148274333207) ↔ firmware
- **Wi-Fi status light: Red = no Wi-Fi; Yellow = Wi-Fi but no internet; Green = Wi-Fi + internet.**
- **Lock light: Off = Toddler Lock off; Red = Toddler Lock on.**
- "The lights on the bottom are designed to turn on briefly when the product is flipped over, then turn back off" (prevents light seepage).
Firmware (notes/ls-ledc-group.md): indicator 0 = GPIO13 (offline → colour B; internet-no-cloud → A+B; cloud → A), indicator 2 = GPIO32 (lock on → colour B), both driven differentially against the fixed 50 % reference on GPIO23, and **forced off while the DA213 accelerometer says the unit is upright**. So the spec **pins the colours: A = green, B = red, A+B = yellow/amber**, and the "on only when flipped" behaviour is exactly the accelerometer gating. (The two small holes under the Wi-Fi and lock icons on the base plate are the light pipes.)

## Toddler Lock (articles 24148705629591 / 32302554631703)
- Enabled in the app (Settings → Child Lock), optional schedule. Disables **touch ring, volume and brightness buttons**; **nightlight button stays active**. Lock light red when on. → matches `meta_buttonMask.buttons = 0xFE` and the lock-indicator logic.

## Pause (articles 37483592672535 / 27285108381591)
- App-only pause; light stays on; clock flashes a pause icon; **after 1 hour the pause times out and the device shuts off**; any setting change un-pauses. → the 1 h timeout is a firmware timer worth mirroring in ESPHome if pause is implemented.

## Recovery reset (canonical Hatch procedure)
1. If playing, hold the touch ring / palm ≈3 s until content stops. 2. Unplug ≥5 min. 3. Press and HOLD the two-arrows button. 4. Plug back in while holding, keep holding **10 s**. 5. Wait ~5 min, reconnect in the app (accept firmware updates).
→ This is the stock "unbrick/re-provision" path. For our project: after ESPHome is flashed this path no longer exists; rollback = restoring the full 16 MB image.

## What the docs add that we did NOT have
1. Indicator colour semantics (A=green, B=red, mixed=yellow) — resolves the colour ambiguity in ls-ledc-group.md.
2. The **10 s power-up hold on the connect button** as a supported recovery reset — a real hardware reset path the audit missed; trace it, and avoid triggering it on the bench.
3. Touch-ring off = ~3 s hold (fw decode said ≥1 s) — check.
4. Pause icon on the clock and the 1 h pause timeout.
5. Nightlight = fixed yellow at a default brightness, adjustable after — good ESPHome default (a "nightlight" scene on the RGBW light).
6. 5 V / 1 A input spec.

## ESPHome implications
- Model the physical UX: touch tap = next favourite, touch hold 3 s = off, nightlight button = fixed warm-yellow at default brightness (brightness buttons adjust it), volume/brightness pairs, toddler-lock switch that masks touch+volume+brightness but not nightlight, lock indicator red when on, Wi-Fi indicator green/yellow/red from connection state, indicators only when flipped (accelerometer) — all now spec'd, not guessed.

## Resolved by notes/recovery-reset.md (2026-09-27)
- **10 s connect-button recovery reset = bootloader feature**, not app code. The `factory` partition (subtype TEST) is the "recovery base firmware" it boots; app→bootloader signalling via RTC_SLOW_MEM magic ('SKIP' written on every normal restart/shutdown, hence Hatch's "unplug ≥5 min"). Whether it erases nvs is in the bootloader → read it from the flash dump.
- **Touch-ring off = 1.0 s hold** (the manual's "≈3 s" is not in the code); tap = release <1 s; taps counted over a window → favourite advance; a tap while paused resumes. 20 s any-button = ignored; nightlight+touch >2 s = self-diagnostic.
- **Rest power-off does not deep-sleep** (" OFF" on the clock, everything off; deep sleep is Plus/console only). GPIO36 wake applies to the Plus path.
- **Pause**: 1 h one-shot timer (3,600,000 ms) → same shutdown as touch-hold; while paused the amp is dropped (OUT2 low after 500 ms), I2S stays up, volume 0, light untouched; clock shows a pause glyph = TM1652 bytes `08 00 06 30 00 00` (a '1' and an 'l' = two vertical bars ‖) breathing via 0x18 brightness frames (~3.2 s cycle).
