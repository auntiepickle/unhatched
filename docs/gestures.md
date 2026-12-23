# Gestures and buttons

What a touch on the ring, the nightlight button and the "two arrows" button do can be chosen: on the device's page under
"Buttons", or with the selects in Home Assistant. The choices are kept on the device and work without a network.

## Touch ring

| Gesture | At first | Select | Gesture event |
|---|---|---|---|
| Tap | Light on / off | `Ring Tap Action` | `tap` |
| Double tap | Next sound | `Ring Double Tap Action` | `double_tap` |
| Triple tap | Next color | `Ring Triple Tap Action` | `triple_tap` |
| Hold 1 s | Pause or resume | `Ring Hold Action` | `hold` |

A single tap waits about 0.35 s before acting, to tell it apart from a double tap.

**At night**, meaning while `Clock Display` is off, only the single tap works, so that nobody skips or stops the sound by
accident. A gesture set to `Clock On/Off` or `Wake Up` works all the same, because it ends the night. The switch
`Ring At Night` lets all of them work.

## Buttons

| Button | At first | Select |
|---|---|---|
| Volume + / − | Speaker volume | |
| Brightness + / − | Light brightness; below about 5 % the light switches off | |
| Nightlight | Warm white at 30 %, or light off | `Nightlight Button Action` |
| Connect (back, "two arrows") | Toot; in the release image: nothing | `Connect Button Action` |

## What can be chosen

| Option | What it does |
|---|---|
| `Nothing` | Nothing. The Gesture event is still sent. |
| `Light On/Off` | The light as it was last, or off. While the clock is off at most 15 % |
| `Night Light` | Warm white at 30 %, at 5 % while the clock is off. If the light is on: off |
| `Next Color` | Pink → lavender → blue → teal → mint → warm white. The current effect keeps running. If the light is off, it comes on, at most 15 % while the clock is off |
| `Next Sound` | The next sound of the same group; an alarm is never next. The next track if Spotify plays |
| `Pause/Resume` | A stream or Spotify stops. A card sound fades out; again brings it back. |
| `Bedtime Sound On/Off` | Stops whatever plays. If nothing plays: the schedule's `Bedtime Sound`, at the bedtime volume |
| `Start Bedtime`, `Wake Up` | What the schedule does at those times, right away, also when the schedule is off |
| `Everything Off` | Stops whatever plays and turns the light off |
| `Clock On/Off` | The clock |
| `Toot` | A random toot sound, in the daytime only (`Clock Display` on). It comes from Home Assistant and plays only when the speaker is free; while a playlist runs, the playlist slots it in. Gesture event `toot`. |

## Playlists

Every gesture is published on the `Gesture` event entity (`event.nursery_hatch_gesture` in Home Assistant), whatever it is set
to do on the device. A playlist reacts to the event, so with other settings both happen:
- In HA's Theme Songs list, `double_tap` goes to the next song and `hold` pauses or resumes.
- In `scripts/hatch-show.py`, `double_tap` skips, `hold` pauses or resumes, and `toot` slots in a toot.

## Color rule

The `Next Color` palette follows the nursery rule: pinks with a clear blue part, lavender, blues and greens.
Never red or orange.
