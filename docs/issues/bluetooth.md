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
| | Current | Passive proxy + debug sensors | Active proxy, 3 slots |
|---|---|---|---|
| `firmware.ota.bin` | 1,254,624 B | 1,668,224 B (+414 KB) | 1,682,464 B (+428 KB) |
| Share of the 8,126,464 B app slot | 15 % | 20.5 % | 20.7 % |
| Static `.data` + `.bss` | 55.6 KB | 67.8 KB | 68.0 KB |

- Internal RAM: the BT controller reserves 56 KB of DRAM at link time; with statics and IRAM about 73 KB
  of internal RAM is gone before runtime allocations. `esp32_ble: use_psram: true` moves host allocations
  to PSRAM (docs: frees ~40 kB); controller memory and task stacks stay internal.
- Host stack: Bluedroid, BLE-only controller.
- Tasks: BT controller (prio 23) and Bluedroid are pinned to core 0 with Wi-Fi; the ESPHome main loop
  (which runs the SD pump) is on core 1; the speaker task is prio 19, unpinned.
- Default scan on 2026.7.4: window 30 ms / interval 320 ms ≈ 9.4 % listen time. (2026.8 widens the
  default to window = interval — keep ours explicit.)

## Proposed first step (validated and compiled in scratch)
```yaml
esp32_ble:
  use_psram: true
esp32_ble_tracker:
  id: ble_tracker
  scan_parameters:
    active: false
    interval: 320ms
    window: 30ms
bluetooth_proxy:
  active: false
debug:
  update_interval: 30s
sensor:
  - platform: debug
    free: { name: Heap Free }
    block: { name: Heap Max Block }
    loop_time: { name: Loop Time }
```
Not yet compiled: stop scanning while a stream plays (`esp32_ble_tracker.stop_scan` in the media player's
`on_play`/`on_announcement`, `start_scan` with `continuous: true` in `on_idle`), plus a template switch as
a kill switch that needs no reflash.

## Validation plan
1. Flash only the `debug` sensors: baseline internal heap, max block, loop time (unknown today).
2. Flash the BLE build in the daytime; compare heap, loop time, Wi-Fi RSSI and API disconnects.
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
- [ ] Baseline debug sensors recorded
- [ ] Passive proxy build soaks a full night with no audio glitch and no API drop
- [ ] Room temperature/humidity sensor visible in HA through the Hatch
- [ ] Kill switch + stop-scan-while-streaming in place
