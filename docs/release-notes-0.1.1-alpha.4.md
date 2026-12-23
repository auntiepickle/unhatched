New in this alpha: **the Hatch is a Spotify Connect speaker by itself.** No server, no Home Assistant.

- Open Spotify on a phone or computer on the same network, open the device list and pick the Hatch (it carries
  the device's name). A Premium account is needed, as for every Connect speaker.
- Play, pause, skip, seek and volume work from the app. The Hatch's own `Volume` and the app's slider follow each
  other.
- One sound at a time: Spotify stops the sound loop; picking a sound pauses Spotify.
- The Hatch follows the app. Picked while the app is paused, it normally stays quiet until you press play; a
  desktop app that had just been started once began playing the moment the Hatch was picked. Check the volume
  before you pick it.

It is new and has been tested on one unit with the desktop app (version 1.3.14 of December 2026), by logs and
timing, not yet by ear, and not yet from a phone. Known so far:

- A skip or a seek takes about four seconds to be heard.
- Once in about 25 minutes of untouched playing the music stopped for about seven seconds and went on by itself.
  The cause is not known.
- If the Hatch loses its connection to Spotify at the wrong moment, the next track can stay silent. After two
  minutes the Hatch drops out of the app; pick it again.
- **Updating from the device probably does not work yet**, in this image and the earlier 0.1.1 alphas: the
  `Firmware` update entity fetches from GitHub's release downloads, and the address GitHub redirects to is
  longer than the firmware's request buffer. Found on 12-21 in the code, not yet checked on a device. The next
  image fixes it; install that one from the install page.

What to expect and what to report:
[docs/spotify.md](https://github.com/auntiepickle/unhatched/blob/v0.1.1-alpha.4/docs/spotify.md).

Also in this version:

- **Bluetooth is only up while there is no Wi-Fi** (it is used for Wi-Fi setup alone). That frees about 40 KB of
  the ESP32's memory for audio.
- 0.1.1-alpha.3 announced a Spotify receiver that could not play yet; this version replaces it.

Building from source now needs the submodule: `git clone --recurse-submodules`, or
`git submodule update --init --recursive` in an existing clone.

All changes: [CHANGELOG.md](https://github.com/auntiepickle/unhatched/blob/v0.1.1-alpha.4/CHANGELOG.md).
