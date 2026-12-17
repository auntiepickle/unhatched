# Alpha testing

Thank you for trying Unhatched on your own Hatch Rest (2nd gen, HBREST2). Until now it has run on one unit only:
yours is the second.

## What you are testing

**The Hatch on its own.** No Home Assistant, no server, no account: the Hatch plays its sounds, runs its light and
clock, and you control it from a web page that the Hatch itself serves, or with its buttons.

## How to install

**Wireless cloud OTA (proven, no opening the case).** Your Hatch must be set up, on your Wi-Fi, and online in the
Hatch app. A laptop on the same network runs a script that pushes the firmware through the Hatch cloud — you tap
"Continue" once in the Hatch app, and the Hatch downloads and installs Unhatched over your Wi-Fi. No soldering, no
teardown, no serial cable.

Requirements: Python 3.10+, the `awsiotsdk` package, your Hatch account email and password, and a computer on the
same LAN as the Hatch.

```
pip install awsiotsdk
python3 scripts/cloud_ota/first_flash.py cloud <firmware.ota.bin>
```

The script logs into the Hatch cloud, sets up a local HTTP server for the firmware file, and updates the device
shadow to point at it. Then open the Hatch app — you should see an "Update your Hatch" prompt. Tap **Continue**.
The Hatch downloads the firmware (takes about 20 seconds), reboots, and comes up running Unhatched.

> **Why does the Hatch app need to be involved?** The cloud shadow update tells the device a new firmware is
> available, but the device waits for the app to confirm before downloading. We are investigating whether this
> step can be automated (see `analysis/wireless-ota-analysis.md`).

**Serial fallback (opening the case).** If your Hatch is not set up in the app, is offline, or the wireless path
doesn't work, four wires soldered to the board let you flash directly. Arrange this with the maintainer — they
have opened theirs and can walk you through it. After the first install, everything is over Wi-Fi.

## Going back to the Hatch app

Two rollback paths, depending on how you got here:

1. **Cloud OTA rollback:** run the same script with the stock firmware to push it back:
   `python3 scripts/cloud_ota/first_flash.py cloud firmware/riot_DFU_7_1_642.bin`
   (The device must be on ESPHome and cloud-reachable for this to work — the script connects
   through the cloud, not through the ESPHome API.)

2. **ESP-IDF automatic rollback:** if stock firmware was pushed over ESPHome, the bootloader
   will revert to ESPHome automatically after ~7 minutes (or on power cycle), because stock
   can't mark itself valid on ESPHome's partition table. Use
   `python3 scripts/cloud_ota/rollback_to_esphome.py wait --device-ip <IP>` to watch for it.

3. **Serial restore:** write your backup back with esptool. The wires are needed again.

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
