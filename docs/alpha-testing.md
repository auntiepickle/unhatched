# Alpha testing

Thank you for trying Unhatched on your own Hatch Rest (2nd gen, HBREST2). Until now it has run on one unit only:
yours is the second.

## What you are testing

**The Hatch on its own.** No Home Assistant, no server, no account: the Hatch plays its sounds, runs its light and
clock, and you control it from a web page that the Hatch itself serves, or with its buttons.

## How to install

**Without opening the case.** This works for a Hatch that is set up and online in the Hatch app. The tool for it is not in
this project yet: write to the maintainer and choose a time by day. You need a computer on the same Wi-Fi as the Hatch and
about half an hour. Nobody but you should type your Hatch password.

**Serial fallback (opening the case).** If your Hatch is not set up in the app, is offline, or that way
doesn't work, four wires soldered to the board let you flash directly. Arrange this with the maintainer — they
have opened theirs and can walk you through it. After the first install, everything is over Wi-Fi.

## Before you start

- This is an alpha that has run on one Hatch. Install it by day, not an hour before bedtime.
- The Hatch app stops working with this Hatch. **Going back needs the maintainer:** there is no way back yet that you could do on your own. If that worries you, wait.
- Your Wi-Fi has to have a 2.4 GHz network (nearly all do); the Hatch cannot use 5 GHz.
- Do not unplug the Hatch while it installs.

## The first start

Follow [the first start](first-start.md). Tell us where you had to guess.

## The first ten minutes

Open the Hatch's page and try these. Each one is a thing we want to know works on a second unit.

1. **Clock:** tap "Set the Hatch's clock to ...". That sets the Hatch's clock from your phone.
2. **Sound:** tap the name next to the round button, choose Basics, tap `Water`. Then tap Stop.
3. **Volume:** go back, tap Sound at the bottom, move the slider. The volume buttons on the Hatch do the same, and the clock
   shows the level.
4. **Light:** tap Light at the bottom, then a color, then move the slider. Drag the lamp: it turns. A tap on the lamp puts
   the controls away, another one brings them back. Tap the ring on top of the Hatch: it switches the light, and the lamp on
   the page follows.
5. **Scenes:** tap Scenes at the bottom, then Bedtime, then All Off.
6. **Schedule:** tap More, then Schedule, choose a bedtime sound and volume, and set Bedtime to two minutes from now.
   That turns the schedule on. Wait: the sound starts, the light goes dim pink and the clock goes dark. Set the wake-up time
   a few minutes later: the sound and the light go off and the clock comes back.
7. **Power cut:** with a sound playing, pull the plug and put it back. The same sound should come back by itself.
8. **Spotify** (Premium account): turn the volume down first. Two minutes after the Hatch has started, open Spotify, start a
   song, open the device list and pick the name the page shows under Settings, Music. **Nobody has tried
   this from a phone yet**, so tell us what happened either way. Stop on the page stops it. More in [spotify.md](spotify.md).

## What to send back

Short is best: what you did, what you expected, what happened, and when (to the minute).

- **The install itself:** where you got stuck or had to guess. That is the most valuable feedback of all.
- **By ear:** at your usual volume, is the pitch right? Any crackle, or a click when a sound starts or loops?
- **By eye:** the light at its lowest brightness (1 to 10 %). Any flicker or visible steps?
- **Your nights:** did anything restart, go silent or change by itself?
- On the Hatch's page, Settings, Updates and restart, "Details for getting help": copy what it says when something went wrong.

Open an issue in the repository or write to the maintainer directly. Do not post your backup file, your Wi-Fi
password or the Hatch's MAC address.

## Updates

The Hatch looks for a new version after it starts and then once a day. Its page shows a dot on
More. Tap More, Settings, Updates and restart, then "Install it now". It takes a minute or two; the light
breathes blue, the Hatch restarts and its own sound comes back. Keep it plugged in for two more minutes after that.

**Versions 0.1.1-alpha.4 and older cannot do this:** they cannot fetch from GitHub. A Hatch on one of them needs the next
version sent to it once, over Wi-Fi and without wires. Write to the maintainer.

## Later, with your server

Nothing here is needed for the test above.

- **Scripts:** the page has a small web API. `GET http://<address>/select/Sound` reads the sound,
  `POST http://<address>/select/Sound/set?option=Water` picks one, `POST http://<address>/number/Volume/set?value=40`
  sets the volume. More in the [README](../README.md#without-home-assistant).
- **Home Assistant** adds stories and songs by name, bedtime routines and a dashboard:
  [home-assistant.md](home-assistant.md).

## Known issues

The ones you might meet:

- **The page has no password.** Anyone on your home network can open it.
- **44.1 kHz audio:** your own audio files should be 48 kHz (`scripts/prep-audio.sh` makes them so).
