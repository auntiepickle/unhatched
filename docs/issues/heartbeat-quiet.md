# Heartbeat card sound is nearly inaudible at night volumes

Desk test 2026-10-02: at volume 0.48 Heartbeat was close to silent; at 0.8 it was audible and at the
right speed.
- The content is 99 % below 168 Hz (centred 50-100 Hz), and this small speaker barely reproduces that.
- alpha.3 also applies the stock per-track gain: mono 0.5 × heartbeat override 0.55 = 0.275.

Options:
- Raise the Heartbeat override in `hatch_sd.h::stock_gain`, but watch the amp and speaker at full scale.
- Add a gentle 120-200 Hz boost for Heartbeat only, so the thump reads on a small speaker.
- Leave it as it is (it isn't the nursery's night sound).

Decide with the maintainer; listen at the pillow.
