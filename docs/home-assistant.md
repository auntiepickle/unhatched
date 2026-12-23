# Home Assistant

## Adding the device

1. The device announces itself on the network; Home Assistant's ESPHome integration offers it under
   *Settings → Devices & services*. You can also add it by IP address.
2. When asked for the encryption key, enter `api_encryption_key` from your `secrets.yaml`. The release image
   installed from the browser has no key: it is added without one, and you then set a key from the device's ESPHome
   settings in Home Assistant. The device keeps it in flash, so it survives updates.

The device does not reboot when Home Assistant is unreachable (`api: reboot_timeout: 0s`), because a reboot
would stop a playing sound.

## Entities

The node is called `nursery-hatch` with the friendly name "Nursery Hatch" (the `substitutions:` at the top
of `hatch-rest.yaml`); the release image is called `hatch-rest-` plus the last six digits of the MAC address.
The entity IDs below assume the `hatch-rest.yaml` defaults and Home Assistant's usual naming; check the real IDs
on the device page.

| Name | Assumed entity ID | Notes |
|---|---|---|
| Light | `light.nursery_hatch_light` | RGBW. Colour and white are exclusive modes. Restores its state after a reboot (default off). |
| Speaker | `media_player.nursery_hatch_speaker` | Streaming. Stop only, no pause. Volume is shared with the card sounds. |
| Sound | `select.nursery_hatch_sound` | `Off` or one of twelve card tracks. Returns to `Off` if the card or file is missing, and after a reboot. |
| SD Sound Playing | `binary_sensor.nursery_hatch_sd_sound_playing` | On while a card track loops. |
| Clock Display | `switch.nursery_hatch_clock_display` | Off blanks the clock. Restored after a reboot (default on). |
| Volume Up / Down Button | `binary_sensor.nursery_hatch_volume_up_button`, `..._volume_down_button` | On while pressed. |
| Brightness Up / Down Button | `binary_sensor.nursery_hatch_brightness_up_button`, `..._brightness_down_button` | On while pressed. |
| Nightlight Button | `binary_sensor.nursery_hatch_nightlight_button` | On while pressed. |
| Touch Ring | `binary_sensor.nursery_hatch_touch_ring` | On while touched. |
| Connect Button | `binary_sensor.nursery_hatch_connect_button` | The "two arrows" button; does what its Action select says (see [gestures.md](gestures.md)). |
| Ring Tap / Double Tap / Triple Tap / Hold Action | `select.nursery_hatch_ring_tap_action`, `..._ring_double_tap_action`, `..._ring_triple_tap_action`, `..._ring_hold_action` | What a touch on the ring does. Kept across reboots. |
| Nightlight Button Action, Connect Button Action | `select.nursery_hatch_nightlight_button_action`, `select.nursery_hatch_connect_button_action` | What those buttons do. Kept across reboots. |
| Ring At Night | `switch.nursery_hatch_ring_at_night` | Double tap, triple tap and hold also while the clock is dark. |
| Child Lock | `switch.nursery_hatch_child_lock` | Off at first. The ring and every button do nothing, and the clock says LOC while it is on; the page, the schedule and Home Assistant work on. Wi-Fi setup over Bluetooth needs the lock off, the Hatch's own network does not. Volume - and Brightness - held together for five seconds unlock. |
| Start Bedtime | `button.nursery_hatch_start_bedtime` | What the schedule does at bedtime, now; also while the schedule is off. |
| LED Power Enable | `switch.nursery_hatch_led_power_enable` | Configuration entity. Always on; leave it alone. |
| Amp Enable | `switch.nursery_hatch_amp_enable` | Configuration entity. Driven by the firmware. |
| Restart | `button.nursery_hatch_restart` | Reboots the device. |
| Schedule | `switch.nursery_hatch_schedule` | The on-device schedule on or off. Kept across reboots. |
| Bedtime, Wake Time | `time.nursery_hatch_bedtime`, `time.nursery_hatch_wake_time` | When the schedule acts. Kept across reboots. |
| Bedtime Sound | `select.nursery_hatch_bedtime_sound` | The stock sound the schedule starts at Bedtime. |
| Firmware | `update.nursery_hatch_firmware` | Release image only; absent from a `hatch-rest.yaml` build. |

The card library, display and health entities are listed in the [README](../README.md#home-assistant-entities).

### The schedule and the web page

The schedule runs on the device: at `Bedtime` it starts `Bedtime Sound`, sets the light to a dim pink and turns
`Clock Display` off; at `Wake Time` it turns `Clock Display` on, stops the sound and turns the light off. It fires
whether or not Home Assistant is connected, so an automation that does the same thing at the same time is
redundant, and one that does something different at that time competes with it; either switch `Schedule` off and
keep the routine in Home Assistant, or keep the schedule and let Home Assistant add to it (a story before the
sound, a different colour after). The same four entities, and every other control, are on the device's own web
page at `http://<device-ip>/`, so a change made there shows up in Home Assistant and the other way round. The
`Firmware` entity on the release image shows the latest GitHub release with its notes and an Install button
([README: Updates](../README.md#updates)).

### What the physical controls do on the device

These actions run on the device and work without Home Assistant.

| Control | Action |
|---|---|
| Volume up / down | Speaker volume up / down |
| Brightness up / down | Light brightness +10 % / -10 % |
| Nightlight button | Light off if it is on; otherwise warm white at 30 % brightness |
| Touch ring | Toggle the light |
| Connect button | Toot (a short sound effect from the card) |

Because the controls already act on the device, automations on the button sensors add to that behaviour;
they do not replace it.

## Playing media

Anything played through Home Assistant is converted by Home Assistant's ESPHome proxy to the format the
media player declares: **FLAC, 48 kHz, mono**. That is why Home Assistant streams play at the correct speed
regardless of the source format. A URL sent to the device by other means is not converted, and 44.1 kHz
material then plays at half speed.

For music, prepare the files with `scripts/prep-audio.sh`.

## Example automations

These are sketches, not copies of a tested setup. Adjust entity IDs, times and media.

### Bedtime: card sound with a streaming fallback

Select a card sound. If the card cannot play it, the select goes back to `Off` and the binary sensor stays
off; in that case stream a file instead.

```yaml
automation:
  - alias: Nursery bedtime sound
    triggers:
      - trigger: time
        at: "19:00:00"
    actions:
      - action: select.select_option
        target:
          entity_id: select.nursery_hatch_sound
        data:
          option: Water
      - delay: "00:00:05"
      - if:
          - condition: state
            entity_id: binary_sensor.nursery_hatch_sd_sound_playing
            state: "off"
        then:
          - action: media_player.play_media
            target:
              entity_id: media_player.nursery_hatch_speaker
            data:
              media_content_id: media-source://media_source/local/water.mp3
              media_content_type: music
```

A stream plays once; the card loop repeats until it is switched off. Use a long file for the fallback.

### Clock off at night

```yaml
automation:
  - alias: Nursery clock off at bedtime
    triggers:
      - trigger: time
        at: "19:00:00"
    actions:
      - action: switch.turn_off
        target:
          entity_id: switch.nursery_hatch_clock_display

  - alias: Nursery clock on in the morning
    triggers:
      - trigger: time
        at: "06:00:00"
    actions:
      - action: switch.turn_on
        target:
          entity_id: switch.nursery_hatch_clock_display
```

### Stop the sound

```yaml
action: select.select_option
target:
  entity_id: select.nursery_hatch_sound
data:
  option: "Off"
```

## Limitations to plan around

- After a power loss the device starts the loop sound it was playing by itself (since 0.1.0-rc.3). Streams,
  stories and songs do not resume; Home Assistant's routines decide about those when the device is back.
- Light effects exist (`Audio Reactive`, `Beat`), and the on-device schedule covers bedtime and wake time;
  routines such as Settle or Sunrise do not exist on the device yet ([roadmap](../README.md#roadmap)), so slow
  fades come from Home Assistant transitions for now.
- The clock time zone is fixed in the YAML (`time:` section), not taken from Home Assistant.
