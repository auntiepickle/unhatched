# Firmware guard: no reactive light effects at night

**Status: fixed in rc15 (2026-10-03, ISSUES #12).** With `Clock Display` off, Beat and Audio Reactive hold the light
steady whatever sets them, and Home Assistant clears effects on every night path.

2026-10-02 ~16:45: an accidental bedtime run left the light on with the **Beat** effect still active (from
Playtime), so the light flashed along with Water. The maintainer: "too much". It was fixed live (effect set to None).
HA now resets the effect in every night path, and the show ends with effect None.

Defence in depth, for the next daytime flash: while `Clock Display` is off (night), make the Beat and Audio
Reactive effects hold modulation at 1.0, so the light stays steady, or have the device drop to effect None
by itself. That way no future automation or forgotten effect can make the night light flash.
