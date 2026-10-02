# Integrate the ESP32's Bluetooth (BLE proxy / room sensor)

**Goal.** Use the Hatch as the nursery's BLE "room sensor": Home Assistant gets Bluetooth coverage in the
room (temperature/humidity sensor adverts, optionally presence) without any impact on the all-night audio.

**Verdict of the headroom study (2026-10-01, scratch compiles on ESPHome 2026.7.4 / ESP-IDF 5.5.5, nothing
flashed):** feasible. Flash and static RAM are not the constraint; the open risk is radio time-sharing with
a weak Wi-Fi link (about -79 dBm in the nursery), which can only be measured on the device.

## Options
- **Passive `bluetooth_proxy` — recommended first step.** HA decodes BTHome/Xiaomi/Govee/SwitchBot adverts
  itself and Bermuda-style presence uses proxy RSSI, so this covers the room-sensor use case with no
  on-device parsers.
- **Active connections — defer.** While connecting/connected the tracker switches coexistence to
  prefer-BT, the worst case for a weak Wi-Fi link.
- **On-device sensor platforms** (bthome/xiaomi/pvvx/atc): workable, same radio cost, less flexible.
- **Presence** (`ble_rssi`, `ble_presence`, beacon): coarse at the low scan duty below.

ESPHome's own docs warn that BLE components "are known to cause issues when used in combination with
Voice Assistant and/or other audio components".

## Numbers (measured by compile)
Re-measured 2026-10-01 night against the 0.1.0-alpha.3 build (light driver, Audio Reactive effect, card-player
fades and the new health sensors included):

| | alpha.3 (no Bluetooth) | alpha.3 + passive proxy (`hatch-rest-ble.yaml`) |
|---|---|---|
| `firmware.ota.bin` | 1,266,992 B | 1,677,968 B (+411 KB) |
| Share of the 8,126,464 B app slot | 15.6 % | 20.6 % |

From the first study (alpha.1 baseline, same components, still valid in substance):
- Internal RAM: the BT controller reserves 56 KB of DRAM at link time; with statics and IRAM about 73 KB
  of internal RAM is gone before runtime allocations. `esp32_ble: use_psram: true` moves host allocations
  to PSRAM (docs: frees ~40 kB); controller memory and task stacks stay internal.
- Host stack: Bluedroid, BLE-only controller.
- Tasks: BT controller (prio 23) and Bluedroid are pinned to core 0 with Wi-Fi; the ESPHome main loop
  (which runs the SD pump and, since alpha.2, the LED dithering loop) is on core 1; the speaker task is prio 19, unpinned.
- Default scan on 2026.7.4: window 30 ms / interval 320 ms ≈ 9.4 % listen time. (2026.8 widens the
  default to window = interval — ours is explicit.)
- New since alpha.2: the light driver requests a high-frequency main loop while LEDs are dim (dithering).
  Whether that interacts with BLE/Wi-Fi timing is unknown — watch `Loop Time`.

## Proposed first step (config written and compiled: `hatch-rest-ble.yaml`)
`hatch-rest-ble.yaml` = `hatch-rest.yaml` as a package + passive `bluetooth_proxy`, `esp32_ble` with `use_psram`,
explicit 30/320 ms passive scan, a `Bluetooth Scanning` kill switch (no reflash needed), and an interval that
scans only while the media player is idle (a stream gets the whole radio; card playback uses no radio so
scanning continues during it). The health sensors (`Heap Free`, `Heap Max Block`, `Loop Time`, `WiFi Signal`)
are part of the base config from alpha.3 on, so the baseline is recorded before Bluetooth is ever flashed.
Compiled, never flashed.

## Validation plan
1. Flash alpha.3 (it carries the health sensors) and record a day of baseline: internal heap, max block, loop time, Wi-Fi signal.
2. Flash `hatch-rest-ble.yaml` in the daytime; compare heap, loop time, Wi-Fi RSSI and API disconnects.
3. Soak for hours: SD loop, then an HTTP stream with scanning on and stopped; listen and watch for
   speaker/pipeline warnings.
4. Confirm HA actually receives the room sensor's adverts at 9.4 % duty before widening the window.

Rollback: OTA the previous tag. Worst case is a UART reflash (opening the unit).

## Risks / unknowns
- Expected, not measured: SD playback unaffected (no radio, loop on core 1); HTTP streaming is the exposed
  path; runtime heap cost some tens of KB beyond the static 73 KB; advert latency of tens of seconds at
  9.4 % duty (fine for temperature, poor for presence).
- Unknown: interaction with the patched `speaker` component.

## Acceptance
- [x] BLE variant config written and compiled (2026-10-01)
- [ ] Baseline health sensors recorded (needs alpha.3 on the unit)
- [ ] Passive proxy build soaks a full night with no audio glitch and no API drop
- [ ] Room temperature/humidity sensor visible in HA through the Hatch
- [ ] Kill switch + stop-scan-while-streaming in place
