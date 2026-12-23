**The Hatch has a page of its own now, and it can update itself.**

- **A new page.** Open the Hatch's address on your phone: the lamp fills the screen in the colour and brightness of the
  real one, and tapping it switches the light. Sounds, volume, scenes and the bedtime are there too. Until now the
  releases showed ESPHome's plain list of controls.
- **Schedule you can look at.** Slide through the day and see what the Hatch will do at bedtime and in the morning.
- **Your time zone.** The clock and the bedtime were fixed to US Pacific time. The page offers to take the time zone from
  your phone.
- **Updates work from this version on.** Earlier versions could not fetch from GitHub (the request did not fit a buffer).
  Tested on a device: it found a release, installed it in half a minute and came back by itself.

Spotify on the device:

- Pressing Next several times quickly takes effect at once instead of after up to ten seconds.
- A track whose request was lost while the connection to Spotify was rebuilt is asked for again; it used to stay silent
  for two minutes.
- Play pressed in the first seconds after picking the Hatch is no longer lost (the app showed it playing, the Hatch was
  silent), and neither is a seek.

**Coming from 0.1.1-alpha.4 or older:** those versions cannot update themselves. This one has to be sent to the Hatch once,
over Wi-Fi and without wires: write to the maintainer.

Still true: tested on one unit, by logs, timing and a browser, not by ear, and Spotify not yet from a phone. A skip or a
seek takes about four seconds to be heard. What to try and what to report:
[docs/alpha-testing.md](https://github.com/auntiepickle/unhatched/blob/v0.1.1-alpha.5/docs/alpha-testing.md).
