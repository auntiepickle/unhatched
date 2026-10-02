# Gestures and buttons

Firmware 0.1.0-alpha.4.

## Touch ring

| Gesture | What happens on the device | Gesture event |
|---|---|---|
| Tap | Light on / off | `tap` |
| Double tap | Next card sound, if one is looping | `double_tap` |
| Triple tap | Next colour: pink → lavender → blue → teal → mint → warm white. The current effect keeps running. | `triple_tap` |
| Hold 1 s | Pause or resume. A stream stops. A card sound fades out; hold again to bring it back. | `hold` |

A single tap waits about 0.35 s before acting, to tell it apart from a double tap.

## Playlists

Every gesture is published on the `Gesture` event entity (`event.nursery_hatch_gesture` in Home Assistant).
A playlist reacts to the event:
- In HA's Theme Songs list, `double_tap` goes to the next song and `hold` pauses or resumes.
- In `scripts/hatch-show.py`, `double_tap` skips, `hold` pauses or resumes, and `toot` slots in a toot.

## Buttons

| Button | Action |
|---|---|
| Volume + / − | Speaker volume |
| Brightness + / − | Light brightness; below about 5 % the light switches off |
| Nightlight | Warm white at 30 %, or off |
| Connect (back) | **Toot.** Plays a random toot sound in the daytime only, meaning while `Clock Display` is on. It plays only when the speaker is free; while a playlist runs, the playlist slots it in. Gesture event `toot`. |

## Colour rule

The triple-tap palette follows the nursery rule: pinks with a clear blue part, lavender, blues and greens.
Never red or orange.
