# Clicks and pops from the amplifier on transitions

**Reported by the maintainer, 2026-10-02:** "When we transition the amp right now, sometimes I get clicks and pops from
the amp. Worth fixing."

## Likely causes
- **The amp switching (OUT2 on the AW9110B) while I2S is stopped or restarting.** The NS4188 pops when its
  input jumps from floating or stopped clocks to running, and the same happens in reverse.
- **Streams stop with no fade.** The firmware stops a stream immediately in `on_announcement`/`on_play`, and
  so do `media_player.stop` and the hold gesture. A non-zero sample cut off mid-wave is a click.
- **The I2S speaker stopping and starting between items.** Card sounds and streams each call `start`/`stop`.

## Fix ideas (firmware, daytime flash only)
1. Turn the amp on **20-50 ms after** I2S is running and outputting silence. Turn it off only after I2S has
   played at least 100 ms of zeros.
2. Add a short ramp (10-30 ms) to zero before any stop: card player, stream stop, and gesture pause.
3. Possibly keep I2S running with silence while the amp is on, instead of stopping it between items. Stock
   firmware never stops I2S (see the speaker comment in `hatch-rest.yaml`).
4. Verify by ear and with a phone recording at the pillow. Test: card→stream, stream→card, stream→Off,
   Off→Water, and the amp-off timer firing.

## Done when
No audible click or pop on any transition at the night volume (0.48) or at 0.9.
