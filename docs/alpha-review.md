# Alpha first-run review

**On hold (Chris, 12-14): the alpha is paused until a wireless first-flash exists — a remote tester soldering a
nursery device is not acceptable. Nothing is public. The go-live steps below are parked; the wireless-convert
scope is in `analysis/wireless-convert-scope.md`. The install page, the guide and the Volume slider stay in the
repo, ready for when a convert (or a pre-flashed unit) makes onboarding realistic.**


Working document for the maintainer. It stays out of the public snapshot (`scripts/publish-snapshot.sh` excludes it).
Walk through it as the tester would: someone with no Home Assistant who wants the Hatch to just work.
Write your feedback under each step.

## Open these three things

1. **The first-run page**, served on this computer only: <http://127.0.0.1:8765/> in Chromium.
   If it is not running: `scripts/preview-install-page.sh` in the repository.
   The Install button is real and carries the locally built image. Without a Hatch on a serial adapter, it stops at
   the port chooser.
2. **The tester's guide:** [alpha-testing.md](alpha-testing.md).
3. **The control page the tester ends up on.** Yours is the same page with a password: `http://<your Hatch>/`.
   It is ESPHome's stock page, and it is the whole "no server" experience.

## What the hardware allows

- **The first install needs four soldered wires.** The Hatch has no USB socket for its chip.
- **Not from the SD card.** The chip does not start software from the card; the card only holds audio.
- **Not over the air the first time.** A stock Hatch offers no way in over Wi-Fi that we have. Every later update is
  over the air, which is how your own Hatch has been updated all along.
- So the flow is: open, solder four wires, back up, click Install in a browser and watch the bar, join Wi-Fi on a
  phone, use the Hatch's own page.
- A tester who can't solder needs a hardware answer (a clip or jig with spring pins on the pads), not software.

## What the mock run and the two reviewers found

| Finding | State |
|---|---|
| The Hatch's own page had **no volume control** (ESPHome's page shows no media player) | **Fixed in 0.1.1-dev.7:** a `Volume` slider. Built; not yet on a device |
| The install page and README read as "Home Assistant required" | **Fixed:** the page is rewritten as five steps that end on the Hatch's own page |
| **No release is published**, so the Install button on the real site has nothing to install | Yours: the go-live steps below. Until then the page says so plainly |
| "Tag it as a pre-release" (my earlier advice) was wrong: the page and the update check only see a normal release | Corrected below |
| The release image has **never run on a device**. Yours runs the same firmware with credentials compiled in | Open. The tester's unit would be the first. See question 2 |
| **Finding the Hatch's address** after Wi-Fi setup takes the router's device list or the MAC address | Open. See question 3 |
| **The backup is a terminal step** (Python, `esptool`, a script) | Open. See question 4 |
| **Opening the case** is not written (BI10) | Yours, or written with the tester while they do it |
| One reviewer said the web API examples were wrong | Checked against ESPHome 2026.7.4's source: they are right (entities go by name) |
| The test records said when the house was empty | Reworded before going public |

Not verified on a device, so watch for it with the tester: the Firmware entry with an Install button on the Hatch's
page (your unit has that entity removed), and the Wi-Fi setup page of the release image.

## Walk-through

### Step 0: the top of the page

- Does "Before you start" tell a newcomer what they are in for, without scaring off someone who can solder?
- "Plan for about two hours" is my estimate. Correct it from your own first time.

Feedback:

### Step 1: open and wire

- The page links the wiring guide and says the case steps aren't written.
  Is that acceptable for the first tester, given you walk them through it?

Feedback:

### Step 2: backup

- Read [flashing.md step 4](flashing.md#4-backup-and-efuse-gate) as someone who has never used a terminal.

Feedback:

### Step 3: install

- Click **Install Unhatched**. The port chooser opens; with no adapter there is nothing to pick.
- To see the page before any release exists: `scripts/preview-install-page.sh --no-release 8766`, then
  <http://127.0.0.1:8766/>.

Feedback:

### Step 4: Wi-Fi

- This is ESPHome's stock setup page on the Hatch's own hotspot. I can't show it without a unit running the
  release image.

Feedback:

### Step 5: use it

- Open your own Hatch's page and judge it as the tester's daily control surface: Sound, Light, Schedule, Bedtime.
  (Volume arrives with dev.7.)
- It is functional and plain: every entity the firmware has, not a screen designed for a parent.

Feedback:

## Questions that are yours

1. **Version name for the first public release.** The tag must equal the firmware's version string. Keep
   `0.1.1-dev.7`, or rename it (for example `0.1.1-alpha.1`)? A rename is a one-line change and a rebuild.
2. **First run of the release image.** Accept that the tester's Hatch is the first device to run it (their backup
   is the way back)? Or first try it on a bare ESP32-WROVER board, if you have one: Wi-Fi setup and the page work
   without the rest of the Hatch.
3. **Finding the address.** Proposal: the Hatch shows its address on its own clock when you hold a button for three
   seconds. Which button? The two-arrows button is the toot button on a short press.
4. **Backup for someone without a terminal.** Proposal: a "Save a copy" button on the install page that reads the
   chip in the browser, twice, and downloads the file. I can build it, but it must be proven on a real chip before
   anyone relies on it.
5. **Is the stock control page good enough for the alpha**, or do you want a simpler first screen (sound, volume,
   light, schedule only)?

## Go-live steps (yours, in this order)

Do not start before dev.7 is confirmed on your Hatch; I'll say when.

1. **Push the snapshot** to the private repository: `! ~/hatch-alpha-push.sh`
2. **Make the repository public.** On GitHub: Settings, General, Danger Zone, Change visibility.
   This can't be taken back in practice: anyone can copy it from then on.
3. **Turn on Pages:** Settings, Pages, Source: GitHub Actions.
4. **Tag the release** (the tag must match the version in `unhatched.yaml`):
   `git tag v0.1.1-dev.7 publish && git push github v0.1.1-dev.7`
   The release workflow builds the image and drafts a release, in a few minutes.
5. **Publish the draft as a normal release**, not a pre-release:
   `gh release edit v0.1.1-dev.7 --draft=false --latest`
   Pages then copies the image next to the install page.
6. **Check** <https://auntiepickle.github.io/unhatched/>: step 3 must say "This installs version 0.1.1-dev.7."
7. Send the tester the link to `docs/alpha-testing.md`.
