# Alpha testing

Thank you for trying Unhatched on your own Hatch Rest (2nd gen, HBREST2). Until now it has run on one unit only:
yours is the second.

## What you are testing

**The Hatch on its own.** No Home Assistant, no server, no account: the Hatch plays its sounds, runs its light and
clock, and you control it from a web page that the Hatch itself serves, or with its buttons.

## Before you start: two things to arrange with the maintainer

1. **Opening the case.** The steps are not written up yet. The maintainer has opened theirs and walks you through
   it. Your notes and photos from doing it become that part of the guide.
2. **The backup** (step 2 of the install) runs in a terminal and needs Python and `esptool` on your computer. If
   that is new to you, do that step together. It is the only way back to the Hatch app, so it is not skipped.

You also need a soldering iron and a USB serial adapter set to 3.3 V: the first install goes through four wires
soldered to the board. After that, everything is over Wi-Fi.

## Install

Follow the install page, top to bottom: **<https://auntiepickle.github.io/unhatched/>**. It has five steps:
open and wire, back up, install from the browser (Chrome or Edge), join your Wi-Fi, use it.

If step 3 says there is nothing to install yet, no release has been published: tell the maintainer.

## The first ten minutes

Open the Hatch's page (step 5 of the install page tells you its address) and try these. Each one is a thing we want
to know works on a second unit.

1. **Sound:** pick `Water` under Sound. Then pick `Off`.
2. **Volume:** move the Volume slider. The volume buttons on the Hatch do the same, and the clock shows the level.
3. **Light:** turn Light on, change its colour and brightness. Tap the touch ring on top of the Hatch: it switches
   the light.
4. **Clock:** it shows the time once the Hatch is on your network. Switch Clock Display off and on.
5. **Schedule:** set Bedtime to two minutes from now, pick a Bedtime Sound, switch Schedule on, and wait. The sound
   should start and the light should go dim pink. Set Wake Time a few minutes later: the sound stops.
6. **Power cut:** with a sound playing, pull the plug and put it back. The same sound should come back by itself.
7. **More sounds:** the Sound list also has the other sounds that are on the card (over a hundred). Try a few.

## What to send back

Short is best: what you did, what you expected, what happened, and when (to the minute).

- **The install itself:** where you got stuck or had to guess. That is the most valuable feedback of all.
- **By ear:** at your usual volume, is the pitch right? Any crackle, or a click when a sound starts or loops?
- **By eye:** the light at its lowest brightness (1 to 10 %). Any flicker or visible steps?
- **Your nights:** did anything restart, go silent or change by itself?
- On the Hatch's page, the values under Reset Reason and Uptime help: copy them when something went wrong.

Open an issue in the repository or write to the maintainer directly. Do not post your backup file, your Wi-Fi
password or the Hatch's MAC address.

## Updates

When a new version is out, the Hatch's page shows it under Firmware: press Install. It goes over Wi-Fi and takes
a few minutes at most; the light breathes blue while it installs, and the sound comes back afterwards.

## Later, with your server

Nothing here is needed for the test above.

- **Scripts:** the page has a small web API. `GET http://<address>/select/Sound` reads the sound,
  `POST http://<address>/select/Sound/set?option=Water` picks one, `POST http://<address>/number/Volume/set?value=40`
  sets the volume. More in the [README](../README.md#without-home-assistant).
- **Home Assistant** adds stories and songs by name, bedtime routines and a dashboard:
  [home-assistant.md](home-assistant.md).
- **Spotify** on the Hatch needs a small service on a server: [runtime/spotify](../runtime/spotify/README.md).

## Known issues

The full list is in [ISSUES.md](ISSUES.md). The ones you might meet:

- **Finding the address** takes a look at your router's device list (the name starts with `hatch-rest-`).
- **The page has no password.** Anyone on your home network can open it.
- **44.1 kHz audio:** your own audio files should be 48 kHz (`scripts/prep-audio.sh` makes them so).

## Going back

- **To the Hatch app:** write your backup back
  ([flashing.md: Rollback to stock](flashing.md#rollback-to-stock)). The wires are needed again.
- **To an earlier Unhatched version:** ask the maintainer; it installs over Wi-Fi.
