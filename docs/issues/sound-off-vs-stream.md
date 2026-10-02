# Selecting Sound = Off does not stop a playing stream

Desk test 2026-10-02: with a story streaming, setting the `Sound` select to Off only fades the (silent) card
player; the story keeps playing. HA's `script.hatch_stop` stops the media player AND selects Off, so day-to-day
use is covered, and the hold gesture stops streams too.

Decide: should Off mean "everything off" on the device itself (stop the media player as well)? This matters
for future on-device routines (Bedtime/Off buttons) that don't go through HA.
