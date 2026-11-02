# Announcing Unhatched 0.1.0

The plan for the first public release of Unhatched: ESPHome firmware and a Home Assistant integration for
the Hatch Rest 2nd gen (HBREST2). Written 2026-11-02 against the state of the repository, [HANDOFF.md](../HANDOFF.md)
("Road to the first public release"), [ISSUES.md](ISSUES.md), the [HACS plan](hacs-plan.md) and
[CHANGELOG.md](../CHANGELOG.md). The posting rules below were researched on 2026-11-02; every rule has its
source URL. Rules change, so re-read each source on the day of posting.

Repository: <https://github.com/auntiepickle/unhatched> (private until release). Licence GPL-3.0-or-later.
Maintainer: "the maintainer" (GitHub: auntiepickle).

Contents: [1. Goals and audience](#1-goals-and-audience) · [2. The message](#2-the-message) ·
[3. Channels, order, timing, drafts](#3-channels-order-timing-and-drafts) · [4. Pre-announcement checklist](#4-pre-announcement-checklist) ·
[5. FAQ](#5-faq) · [6. Response plan](#6-response-plan-first-two-weeks) · [7. What not to do](#7-what-not-to-do) ·
[8. Research notes](#8-research-notes-and-what-changed-the-plan) · [Sources](#sources)

---

## 1. Goals and audience

**Goals, in order:**

1. **Find second units.** Everything works on one device in nightly use since 2026-10-01. The most valuable
   outcome of the release is three to five other HBREST2 owners who flash it, report what differs on their
   board, and keep their stock backups. Reports from other units are the contribution the project asks for
   ([CONTRIBUTING.md](../CONTRIBUTING.md)).
2. **Be findable** by someone searching "Hatch Rest ESPHome" or "Hatch Rest Home Assistant local" in a year.
   One good forum topic and a device page on devices.esphome.io do that; a burst of Reddit posts does not.
3. **Set expectations correctly** so that nobody flashes without a verified backup (the browser installer makes
   the flash easy, not the soldering or the backup), nobody expects the release image to be encrypted or
   password-protected out of the box, and nobody is surprised that the Hatch app no longer controls the device.
4. **Not** to get as many stars as possible, not to get press, and not to make claims the one-unit evidence
   does not support.

**Audience:** Home Assistant power users who own a Hatch Rest 2nd gen, run ESPHome or are willing to install a
ready-made image from the browser, can solder four wires to a module, and understand what "erase the flash" means. Secondary:
ESPHome users interested in the board (ESP32-WROVER-E, AW9110B expander, TM1652 clock, I2S amplifier, SDMMC
card) as a reference. Not the audience: parents looking for a Hatch app alternative, anyone who wants a
plug-and-play product, anyone without a stock backup.

## 2. The message

The same message everywhere, adapted in length, not in content.

- **What it is.** Open-source ESPHome firmware plus a Home Assistant integration for the Hatch Rest 2nd gen.
  After flashing, the light, clock, buttons, touch ring and speaker are ordinary Home Assistant entities; the
  stock sound loops play from the device's own microSD card with no Wi-Fi and no cloud in the audio path.
- **What you have to do.** Open the device, solder four UART wires (GND, TXD0, RXD0, IO0), back up the full
  16 MB flash twice and compare the reads, check the eFuses (the script stops if flash encryption or secure
  boot is set), then erase and flash. The backup is the only way back to stock. Make it, verify it, keep two
  copies.
- **Honest limits, stated first, not in a footnote.**
  - Tested on **one unit**. No second device has run it.
  - **Alpha.** Known issues are listed in the README ([Known issues](../README.md#known-issues)): 44.1 kHz
    audio plays at half speed, a patched copy of ESPHome's `speaker` component is required, small clicks on
    some transitions, 12-hour clock only, Rest+ 2nd gen untested.
  - **The release image installs from the browser** (Chrome or Edge, over the same four wires) and has no
    Wi-Fi password, API key or OTA password inside: Wi-Fi is set afterwards, an API key from Home Assistant once
    adopted, and until then the API is open on your network, like every ready-made ESPHome image. Building your
    own copy with the credentials compiled in needs ESPHome **2026.7.4** exactly.
  - **Warranty void**, cloud identity erased, the Hatch app no longer controls the device. Restoring the
    backup brings all of that back.
  - It is a nursery device. Test in daytime before relying on it at bedtime.
- **What makes it worth it.** No account, no subscription, no cloud dependency for the core functions;
  sounds keep playing with the network down; light, clock and sound become automations like any other;
  the speaker is a media player (music, TTS, a Spotify Connect receiver through the bridge); a library of
  songs and stories on the card plays without Wi-Fi; the device has its own web page and a bedtime and wake-time
  schedule that run without Home Assistant; updates arrive as an update entity; optional Playtime show and the
  Hatch Studio panel.
- **Tone.** Plain English. No hype, no exclamation marks, no "finally", no "revolutionary". Kid-safe wording
  throughout: it is a **toot**, never the other word. Nothing about Hatch's business, subscriptions or
  servers beyond "the firmware does not use them". The project is not affiliated with, endorsed by or
  supported by Hatch Baby, Inc.; "Hatch" and "Hatch Rest" are their trademarks, used only to name the
  hardware.

## 3. Channels, order, timing and drafts

**Order and spacing.** One channel at a time, two or more days apart, so that the first wave of questions
and bug reports from one audience is answered before the next audience arrives. Nothing goes out until the
[checklist](#4-pre-announcement-checklist) is complete. Day 0 is a weekday after Home Assistant 2026.11 has
shipped (planned 2026-11-04, see [research](#8-research-notes-and-what-changed-the-plan)), so the install
instructions are written once against the Marketplace that users actually have. A sensible Day 0 is
Tuesday 2026-11-10 or later.

| Day | Channel | Why in this slot |
|---|---|---|
| 0 | Home Assistant Community forum, one topic | The audience that will actually flash it; the topic becomes the canonical discussion link for everything else |
| 2 | devices.esphome.io pull request; one message on the ESPHome Discord | Permanent, searchable device page; Discord reaches ESPHome developers who may know the board |
| 5 | r/esphome | Smaller, technical, tolerant of soldering projects |
| 7 | r/homeassistant | Largest audience; by now the FAQ has been tested by the first readers |
| 10+ | Hackaday tips line (and a Hackaday.io project page if a clip exists) | Optional; only when the demo clip is ready and issue traffic is calm |
| 14+ | Hacker News "Show HN" | Optional; only if the first two weeks produced no bricked-unit report and the issue tracker is quiet |
| never | Hatch's official channels, any Hatch-branded community | See [section 7](#7-what-not-to-do) |

Every post links to the README, never to a release asset directly, and names the one place for questions
(GitHub issues) and the forum topic for discussion. Replies to comments come from the maintainer's own
account, in the same tone as the post.

### 3.1 Home Assistant Community forum (Day 0)

**Where.** One topic in **Share your Projects!** (<https://community.home-assistant.io/c/projects/9>),
whose description is "Show off the cool projects, automations and configurations you made with Home
Assistant!" ([About topic](https://community.home-assistant.io/t/about-the-share-your-projects-category/19)).
It has a **Custom Integrations** subcategory, "Share your custom components!"
(<https://community.home-assistant.io/c/projects/custom-integrations/47>); the only other third-party Hatch
project announced on the forum, a BLE integration for the Rest 1st gen, was posted there in November 2025
([topic 952892](https://community.home-assistant.io/t/custom-integration-for-hatch-rest-1st-gen-over-bluetooth-low-energy-ble/952892)).
Because Unhatched is firmware first and integration second, post in the parent category **Share your
Projects!** and tag the topic `esphome` and `custom-integration`. Do **not** also post in the ESPHome
category (<https://community.home-assistant.io/c/esphome/36>, "everything about ESPHome. Topics do not have
to be Home Assistant related"): the forum guidelines say "Don't cross-post the same thing in multiple
topics" ([guidelines](https://community.home-assistant.io/guidelines)). If a moderator moves the topic, let
them.

**Rules found.** The forum guidelines have no self-promotion rule beyond "Don't post spam or otherwise
vandalize the forum", "Post Only Your Own Stuff" (no content that belongs to someone else without
permission), "Don't start a topic in the wrong category" and no cross-posting
([guidelines](https://community.home-assistant.io/guidelines)). The categories page lists no additional
rules for Share your Projects! ([categories](https://community.home-assistant.io/categories)). Posting your
own open-source project in that category is what it is for.

**Format.** Title: `Unhatched: local ESPHome firmware and HA integration for the Hatch Rest 2nd gen (alpha, soldering required)`.
One opening post, short, with the warning block near the top, one screenshot of the device page in Home
Assistant and one short clip or GIF of the clock and light (no child in frame or audio). Update the opening
post as questions come in (the forum lets the author edit), rather than adding reply after reply.

**Draft post.**

> **Unhatched** is open-source ESPHome firmware plus a Home Assistant integration for the **Hatch Rest 2nd gen**
> (model HBREST2, the one with an ESP32-WROVER-E inside). After flashing, the light, the clock, the five buttons,
> the touch ring and the speaker are ordinary Home Assistant entities, and the sound loops that ship on the
> device's own microSD card keep playing locally, with no cloud and no Wi-Fi in the audio path.
>
> Repository and README: https://github.com/auntiepickle/unhatched (GPL-3.0-or-later)
>
> **Please read this part first**
>
> - You have to open the device and **solder four wires** to the module. That voids the warranty and can break
>   the device.
> - You take a **full 16 MB flash backup** before anything else (the script reads it twice and compares). It is
>   the only way back to stock, and it contains your Wi-Fi password and the device's keys, so keep it private.
> - After flashing, the **Hatch app no longer controls the device**. Restoring the backup brings it back exactly
>   as it was.
> - It has been tested on **one unit**. Yours may differ.
> - The **release image has no credentials inside**: you install it from the browser, set Wi-Fi afterwards and set
>   an API key from Home Assistant once it is adopted. Until then the API is open on your network, like every
>   ready-made ESPHome image, so use a home network you trust, or build your own copy with ESPHome 2026.7.4 (a
>   patched copy of the `speaker` component is pinned to that release) and the credentials compiled in.
> - It is alpha software for a nursery device. Try it in daytime before you rely on it at bedtime.
>
> **What works** (on the one unit, in nightly use since October): RGBW light with the stock duty limits; the
> 4-digit clock, with animations, a ticker and a talking face; the 13 stock sounds looping losslessly from the
> card, chosen with a `select`; the speaker as a `media_player` for music and TTS; every button and the touch
> ring, with tap, double tap, triple tap and hold gestures; light effects that follow the sound; a library of
> your own songs and stories synced to the card and played without Wi-Fi; the device's own web page and an
> on-device bedtime and wake-time schedule, so it works without Home Assistant; OTA, an update entity for new
> releases, fallback AP. Optional extras: a Home Assistant integration (Playback sensor, stop action, the Hatch
> Studio panel), the Playtime show, and a Spotify Connect receiver that streams to the device through a small bridge.
>
> **Install** (short version; the full procedure with the wiring table is in `docs/flashing.md`): solder GND,
> TXD0, RXD0 and IO0; run the backup and eFuse gate script; then either install the release image from
> https://auntiepickle.github.io/unhatched/ in Chrome or Edge and give it your Wi-Fi through the fallback hotspot,
> or compile and flash the minimal config over serial and the full config over the air; add the device in
> Home Assistant through the ESPHome integration. The integration installs from the Marketplace (Settings >
> Marketplace > Add from link) on 2026.11, or as a HACS custom repository on older versions.
>
> **Known issues** are listed in the README: 44.1 kHz audio plays at half speed (48 kHz is fine), small clicks
> on some transitions, 12-hour clock only, the Rest+ 2nd gen is untested, and the speaker patch has to be
> re-applied when ESPHome is upgraded.
>
> If you have a Rest 2nd gen and the tools, what would help most is a report from a second unit: board marking,
> what worked, what did not. Issues: https://github.com/auntiepickle/unhatched/issues
>
> Unhatched is not affiliated with, endorsed by or supported by Hatch Baby, Inc. "Hatch" and "Hatch Rest" are
> their trademarks and are used here only to name the hardware. No Hatch firmware or audio is distributed; the
> sounds stay on the card that came with your device.

### 3.2 devices.esphome.io and the ESPHome Discord (Day 2)

**devices.esphome.io.** Submission is a pull request, not a form
([adding devices](https://devices.esphome.io/adding-devices)): fork `esphome/devices.esphome.io`, create
`src/docs/devices/hatch-rest-2nd-gen/index.md` (hyphens, not underscores), commit on a new branch ("Do not
commit directly to `main`"), open the PR against `esphome/devices.esphome.io` `main`. Front matter: `title`,
`date-published`, `type` (one of `dimmer`, `light`, `misc`, `plug`, `relay`, `sensor`, `switch`; use
`misc`), `standard` (`global`, since the device is sold in several countries; reviewers may ask for `us`),
`board: esp32`, `project-url` (the repository), `difficulty: 4` ("Soldering required" on the site's 1 to 5
scale). Rules that affect us: the first fenced block must be `file=config.yaml`; every YAML file must parse,
must contain **no passwords or `!secret` references**, and `config.yaml` must have **no top-level `api:`,
`ota:`, `mqtt:` or `web_server:` blocks**. So the device page's `config.yaml` is a trimmed example (board,
the pin map, the `packages:` include of `unhatched.yaml` from GitHub), not a copy of `hatch-rest.yaml`.
Images go in the device folder with alt text: one photo of the board with the four solder points marked, one
of the finished device.

The page body: hardware table from [docs/hardware.md](hardware.md), the warning block, the backup step, the
link to `docs/flashing.md`, "tested on one unit", and the trademark line. No `made-for-esphome` field (that is
for manufacturer-supported devices).

**Discord.** The invite is <https://esphome.io/chat> (redirects to the server; the ESPHome site and the
developer docs both link it: <https://esphome.io/>,
<https://developers.esphome.io/contributing/code/>). The channels that could be confirmed from public
sources are `#general` and `#devs`; `#devs` is for discussing code changes with maintainers before a PR
([developers.esphome.io](https://developers.esphome.io/contributing/code/)). A "show off" channel has been
mentioned second-hand on the forum but could not be verified; **check the channel list after joining** and
use the showcase channel if one exists, otherwise `#general`. One message, no follow-up bumps, no DMs.
Discord is not a support channel for this project; point people to GitHub issues.

**Draft (Discord, one message).**

> Sharing a device project: ESPHome firmware for the Hatch Rest 2nd gen nursery sound machine (ESP32-WROVER-E,
> AW9110B expander for buttons and power rails, TM1652 clock, I2S into an NS4188 amp, SDMMC card). Light, clock,
> buttons, touch ring and speaker as entities; the stock sounds loop from the card with no cloud. Soldering
> required (four UART wires), full flash backup first, tested on one unit so far, ESPHome 2026.7.4 with a patched
> `speaker` component. README and hardware notes: https://github.com/auntiepickle/unhatched . A devices.esphome.io
> page is in review. If anyone has notes on the TM1652 or the AW9110B in ESPHome, I would like to hear them.

### 3.3 r/esphome (Day 5) and r/homeassistant (Day 7)

**Rules: read the sidebar on the day.** Reddit blocks automated access, so the rules of r/esphome
(<https://www.reddit.com/r/Esphome/>) and r/homeassistant (<https://www.reddit.com/r/homeassistant/>)
**could not be retrieved for this document** and are not quoted here. Before posting, the maintainer opens
each subreddit's rules page (`/about/rules/`), checks whether a flair is required for projects, whether links
to one's own repository need a text post rather than a link post, and whether there is a weekly share
thread. Reddit's own guidance on self-promotion is that most of an account's activity should be
participation, not promotion; third-party summaries describe it as a 90/10 ratio and note that subreddit
moderators set stricter limits ([redship.io](https://redship.io/blog/reddit-self-promotion-rules)). The
maintainer's account should have some ordinary participation before Day 5; if it does not, skip Reddit
rather than post from a fresh account. Post once per subreddit, as a **text post** (the explanation and the
warnings in the body, the link inside), with the project flair if one exists, and disclose "I made this".
Do not cross-post the same post; write each one for its audience.

**Draft (r/esphome, text post).**

> **Title:** ESPHome on the Hatch Rest 2nd gen (ESP32-WROVER-E): light, clock, buttons, speaker and the stock
> sounds from the microSD card, no cloud
>
> I replaced the firmware on a Hatch Rest 2nd gen nursery sound machine with ESPHome and have been running it
> nightly for a month. The board is an ESP32-WROVER-E with an AW9110B I/O expander (buttons, LED and SD power
> rails, amp enable), a TM1652 4-digit display over UART, I2S into an NS4188 class-D amp, and the sounds on a
> microSD card over SDMMC. Everything is in the repo, including the reverse-engineering notes and the pin map:
> https://github.com/auntiepickle/unhatched
>
> What you need to know before trying it: you solder four UART wires, you take a verified 16 MB flash backup
> first (it is the only way back to stock), the warranty is gone, and the Hatch app no longer controls the
> device afterwards. It is alpha and tested on one unit. There is a ready-made image you install from the browser
> (ESP Web Tools over the same wires; Wi-Fi through the fallback AP, no credentials inside, so set an
> API key after adoption), or you build it yourself with ESPHome 2026.7.4 because it carries a patched copy of the
> `speaker` component. The device has its own web page and a bedtime schedule, so Home Assistant is optional.
>
> Two things I would like input on: 44.1 kHz audio plays at exactly half speed on this I2S setup while 32 and
> 48 kHz are correct (details in the README), and the shared-speaker patches that might be worth an upstream
> PR (components/speaker/README.md).
>
> Not affiliated with Hatch Baby, Inc.; "Hatch" and "Hatch Rest" are their trademarks. No Hatch firmware or
> audio is in the repository.

**Draft (r/homeassistant, text post).**

> **Title:** I made local firmware and an integration for the Hatch Rest 2nd gen nursery sound machine (ESPHome,
> alpha, soldering required)
>
> Unhatched is ESPHome firmware plus a Home Assistant integration for the Hatch Rest 2nd gen (HBREST2). After
> flashing, the light, clock, buttons, touch ring and speaker are normal entities, the 13 stock sounds loop
> from the device's own microSD card without Wi-Fi, and the speaker is a media player for TTS and music. There
> is an optional panel and a Spotify Connect receiver that streams to it. README:
> https://github.com/auntiepickle/unhatched
>
> Please read before you get excited: you have to open it and solder four wires; you take a full flash backup
> first and keep it, because it is the only way back to stock; the Hatch app stops controlling the device;
> and it has been tested on exactly one unit. You can install the ready-made image from the browser (Chrome or
> Edge, over the soldered wires) and set Wi-Fi afterwards; it has no API key inside until you set one from Home
> Assistant, so use it on a network you trust, or compile your own with ESPHome 2026.7.4. It is a nursery device,
> so test it in daytime before bedtime use. Known issues are in the README.
>
> On Home Assistant 2026.11 the integration installs from Settings > Marketplace > Add from link; on older
> versions as a HACS custom repository. The firmware itself needs only the ESPHome integration.
>
> If you have one of these and the tools, a report from a second unit is the most useful thing you could send:
> https://github.com/auntiepickle/unhatched/issues
>
> Not affiliated with or endorsed by Hatch Baby, Inc.; "Hatch" and "Hatch Rest" are their trademarks and are
> used only to name the hardware.

### 3.4 Hackaday (Day 10 or later, optional)

**Rules found.** Hackaday takes tips by email at tips@hackaday.com or through the form at
<https://hackaday.com/submit-a-tip/>, and that "also includes projects you yourself document"; they want "a
descriptive subject line", not a press release, and suggest hosting photos and build details on Hackaday.io
first and then sending the tip ([submit a tip](https://hackaday.com/submit-a-tip/)). Their own advice to
submitters: say what it is, what inspired it, the parts, how it works, what failed; polish is optional but
documentation is not; say how you want to be credited; resubmit later if it is not picked up
([Some Tips About Tips](https://hackaday.com/2014/04/03/some-tips-about-tips)). Hackaday.io's terms
prohibit content that violates third-party trademark rights and stating or implying that content is
"provided, sponsored or endorsed" by the site ([hackaday.io/tos](https://hackaday.io/tos)); the trademark
line covers us.

**Format.** Optional Hackaday.io project page with the board photo, the pin map, a build log that mirrors
[docs/journal.md](journal.md) in three or four entries, and the warning block. Then one email. Credit: "the
maintainer of Unhatched (auntiepickle on GitHub)", no real name.

**Draft (email).**

> **Subject:** ESPHome replaces the cloud firmware on a Hatch Rest 2nd gen nursery sound machine
>
> Hello,
>
> I replaced the firmware on a Hatch Rest 2nd gen (an ESP32-WROVER-E nursery sound machine and night light)
> with ESPHome, so the light, the TM1652 clock, the buttons, the touch ring and the I2S speaker are local Home
> Assistant entities, and the stock sound loops play from the device's own microSD card with no cloud. The
> project is open source (GPL-3.0-or-later): https://github.com/auntiepickle/unhatched
>
> The interesting parts for your readers: the full teardown and pin map of the "RIoT Main V1.5" board (AW9110B
> expander driving the power rails and buttons, TM1652 display over 8O1 UART, SDMMC card), the eFuse gate and
> double-read flash backup before erasing, a header-only ESPHome component that loops WAV files gaplessly from
> the card while the speaker is also a media player, and a 44.1 kHz half-speed mystery that is still open.
> Soldering four wires is required and it is tested on one unit so far. It installs from the browser with ESP Web
> Tools over those wires, or users build it themselves with ESPHome 2026.7.4.
>
> Not affiliated with Hatch Baby, Inc.; "Hatch" and "Hatch Rest" are their trademarks. No Hatch firmware or
> audio is distributed.
>
> Credit, if you run it: the maintainer of Unhatched (auntiepickle on GitHub). Photos and a short clip of the
> clock and light are in the README.
>
> Thanks for reading.

### 3.5 Hacker News "Show HN" (Day 14 or later, optional)

**Rules found.** Show HN is "for sharing your personal work" and has its own rules
([HN FAQ](https://news.ycombinator.com/newsfaq.html)): it is for things people can try out, including
hardware; "Off topic: blog posts, sign-up pages, newsletters, lists, and other reading material"; the project
must be non-trivial and built by you, you must be available to discuss it, early-stage work is fine, routine
releases are not; "Please don't ask friends to upvote or comment"
([Show HN guidelines](https://news.ycombinator.com/showhn.html)). General guidelines: original titles, "don't
editorialize", "It's ok to post your own stuff part of the time", no soliciting votes, no reposting under a
different title ([guidelines](https://news.ycombinator.com/newsguidelines.html)). In March 2026 HN's
moderation discussed throttling Show HN posts from new accounts; whether that was adopted is not confirmed
([keydiscussions.com](https://keydiscussions.com/2026/03/09/hacker-news-moves-toward-restricting-show-hn-posts-amid-the-ai-slop-wave/)),
so post from an account with history or not at all.

**Judgement.** HN is optional and the least important channel: the audience is wide but the project needs
one specific nursery device and a soldering iron. Post only if the first two weeks were calm. Link to the
repository README. Title under 80 characters, no adjectives.

**Draft.**

> **Title:** Show HN: Unhatched – ESPHome firmware for the Hatch Rest 2nd gen sound machine
>
> **URL:** https://github.com/auntiepickle/unhatched
>
> **First comment (posted by the submitter):** I replaced the cloud firmware on the Hatch Rest 2nd gen in our nursery
> (ESP32-WROVER-E) with ESPHome. The light, clock, buttons, touch ring and speaker become Home Assistant
> entities and the stock sounds loop from the device's own microSD card without any network. It needs four
> soldered UART wires and a verified full flash backup first, because the backup is the only way back to stock
> and the Hatch app no longer controls the device afterwards. Tested on one unit; alpha; a ready-made image
> installs from the browser, or you build it yourself with ESPHome 2026.7.4. The repo has the board notes, the pin map, the issue list and a journal of what
> went wrong along the way. Happy to answer questions about the hardware or the audio path. Not affiliated with
> Hatch Baby, Inc.

### 3.6 Hatch's own community: do not post

No official Hatch forum, Facebook group or subreddit could be identified from public sources on 2026-11-02;
Hatch's site links only to support, privacy, terms and accessibility pages (<https://www.hatch.co/about-us>),
and whether a Hatch-themed subreddit exists could not be verified with the tools available. It does not
matter: the plan is **not to post in any Hatch-branded or Hatch-run space**, whether official or
community-run. Those spaces are for customers of Hatch's product and service; a post that tells them to open
the device, void the warranty and leave the app would be unwelcome there and would be the one thing most
likely to draw a reaction from the company. If someone from such a space finds the project and asks a
question on GitHub, answer it there.

## 4. Pre-announcement checklist

Nothing is posted until every line is ticked. Items marked (H) come from [HANDOFF.md](../HANDOFF.md).

**Release**
- [ ] (H) Release test plan passed on the release candidate, including the seven-night soak, and the maintainer
      has signed off ([release-test-plan.md](release-test-plan.md), [test-runs/](test-runs/)).
- [ ] (H) Identifier scan on the publish snapshot: no names, addresses, MACs, serials, host or share names;
      `git ls-files` shows no backups, dumps, secrets or audio.
- [ ] `CHANGELOG.md` has a `[0.1.0]` section with a date; README badges say 0.1.0 and `status: alpha`.
- [ ] (H) `components_source` default in `unhatched.yaml` points at `github://auntiepickle/unhatched@v0.1.0`
      (release test BI9) and `manifest.json` `version` is `0.1.0`.
- [ ] Repository made public; GitHub description set, topics set (`esphome`, `home-assistant`, `hacs`,
      `hatch-rest`, `esp32`, `nursery`), issues enabled, LICENSE detected by GitHub as GPL-3.0.
- [ ] Tag `v0.1.0` and a **GitHub release** (not just a tag) with the CHANGELOG section as the body. HACS and the
      Marketplace read releases, "Just publishing tags is not enough"
      ([hacs.xyz publish](https://hacs.xyz/docs/publish/start)).
- [ ] CI green on the tag: ESPHome config validation, firmware build, tests, hassfest, HACS action; the release
      image (`unhatched.factory.yaml`) and `unhatched.manifest.json` attached to the release, and the install page at
      <https://auntiepickle.github.io/unhatched/> live and pointing at that release.

**Install paths verified by someone other than the maintainer's own instance**
- [ ] Release image: a clean machine with Chrome or Edge and no ESPHome installs it from the install page over the
      wires following `docs/flashing.md` only; Wi-Fi set from the `Hatch-Rest Fallback` hotspot; Home Assistant discovers it; an API key set from Home Assistant survives a reboot
      (release test BI5).
- [ ] Update entity: `Firmware` on the release image reads the manifest and reports 0.1.0 (release test BI6; the
      install from one release to the next is first possible with the second release, BI11).
- [ ] Firmware, own build: a clean machine with ESPHome 2026.7.4 compiles `hatch-rest-minimal.yaml` and
      `hatch-rest.yaml` from the public repository following `docs/flashing.md` only.
- [ ] Without Home Assistant: the web page and the schedule (release test W1 and W2) checked with Home Assistant
      disconnected.
- [ ] Integration on Home Assistant **2026.11**: Settings > Marketplace > Add from link >
      `auntiepickle/unhatched` installs and the config flow finds the device
      ([Marketplace docs](https://next.home-assistant.io/integrations/marketplace/)).
- [ ] Integration on Home Assistant **2026.10 or older**: HACS > Custom repositories > URL > type Integration
      installs ([HACS FAQ](https://hacs.xyz/docs/faq/custom_repositories)).
- [ ] `custom_components/hatch_rest/brand/icon.png` present (needed for a later default-list application;
      harmless now).
- [ ] README install section says both paths, with the 2026.11 one first.

**Issue tracker**
- [ ] GitHub **issue forms** (YAML under `.github/ISSUE_TEMPLATE/`) replace the Markdown template: "Bug report",
      "Report from another unit", "Other Hatch model", "Question", each with a required "I have a verified flash
      backup" checkbox and a "remove secrets" reminder from CONTRIBUTING.md.
- [ ] Labels created (see [section 6](#6-response-plan-first-two-weeks)).
- [ ] A pinned issue "Reports from other units" and a pinned issue "Other Hatch models (Rest 1st gen, Rest+,
      Rest Mini, Restore)".

**Media (no child in frame, no child's voice, no room identifiers, no personal items)**
- [ ] README screenshots: the device page in Home Assistant, the Hatch Studio panel.
- [ ] A 10 to 20 second clip or GIF of the clock animations and the light changing colour, filmed on a plain
      surface in daytime, sound off or with a stock loop only.
- [ ] One photo of the board with the four solder points marked (also used for devices.esphome.io).

**Text**
- [ ] README warning block names **Hatch Baby, Inc.** as the trademark owner (today it says "their owner";
      the HATCH REST mark is registered to Hatch Baby, Inc., see [section 8](#8-research-notes-and-what-changed-the-plan)).
- [ ] FAQ ([section 5](#5-faq)) added to the README or `docs/faq.md` and linked from the posts.
- [ ] Every draft in section 3 re-read for: no names, no host names, no exclamation marks, "toot" only,
      no claims about Hatch's cloud or servers, "tested on one unit" present.
- [ ] (H) `HANDOFF.md` folded into `CONTRIBUTING.md` and `docs/development.md`, or trimmed to maintainer notes
      with no household detail.

## 5. FAQ

**Will this brick my device?**
It can, which is why the backup comes first. The flashing procedure erases the stock firmware; if anything
goes wrong afterwards you re-attach the UART wires and flash again. The two things that would make a unit
unrecoverable are skipping the backup, or flashing a unit whose eFuses show flash encryption or secure boot;
the backup script checks the eFuses and stops if they are set ([docs/flashing.md](flashing.md)). On the one
unit tested, the eFuses were clear. If the device does not boot after an OTA update it opens the
`Hatch-Rest Fallback` access point; if it does not boot at all, serial flashing still works as long as the
ESP32 is powered and the wires are attached.

**Can I go back to stock?**
Yes, if you have your backup: write the full 16 MB image back to offset 0 with `esptool`. That restores the
stock firmware and the device's identity exactly as they were ([README](../README.md#recovery-and-rollback)).
Always write the whole image, never one partition. Without a backup there is no way back; the project does
not and cannot distribute Hatch's firmware.

**Does the Hatch app still work?**
Not with this firmware on the device. The firmware contains no Hatch code and does not connect to Hatch's
services, so the app has nothing to talk to. The device is controlled from Home Assistant, from its own
buttons and touch ring, and (optionally) from the Hatch Studio panel. Restoring the backup brings the app
back.

**Is the Rest+ 2nd gen supported? The Rest 1st gen? Rest Mini? Restore?**
Only the Rest 2nd gen (HBREST2) has been tested. The Rest+ 2nd gen appears to share the main board but is
untested and its battery hardware is not supported; if you try it, back up first and report
([docs/hardware.md](hardware.md)). The Rest 1st gen is a Bluetooth device with different hardware and is
out of scope. Rest Mini and Restore have not been opened by this project; nothing is known about their
boards. Requests for other models are collected in a pinned issue, not promised.

**Is there a browser installer?**
Yes: <https://auntiepickle.github.io/unhatched/> flashes the release image from Chrome or Edge (ESP Web Tools)
over the same four soldered wires, after the backup and eFuse gate, which it does not replace. The image is built by
CI from `unhatched.factory.yaml` and attached to each GitHub release; it has no Wi-Fi password, API key or OTA
password inside. After the install the device opens the `Hatch-Rest Fallback` hotspot with a captive portal that
takes your Wi-Fi, and Home Assistant discovers it as `hatch-rest-`
plus the last six digits of its MAC address. Set an API encryption key from Home Assistant once it is adopted; the
device keeps it, and the Wi-Fi, in flash across updates. Until a key is set the API is unencrypted and there is no
OTA password, like every ready-made ESPHome image, so this is for a home network you trust. If you want the
credentials compiled in, copy `hatch-rest.yaml` and build your own with ESPHome 2026.7.4, as before.

**How do updates work?**
On the release image, a `Firmware` update entity checks the latest GitHub release once a day; Home Assistant shows
"Update available" with the release notes and an Install button that flashes the release over the air. 0.1.0 is the
first release, so there is nothing to update to yet: the entity reads the manifest and compares versions, and the
first real update happens when the second release exists. A build from `hatch-rest.yaml` has no update entity; it is
updated by rebuilding from the new tag with `esphome run`, or from ESPHome Builder after adopting the device.

**Why ESPHome 2026.7.4 only?**
The firmware ships a patched copy of ESPHome's `speaker` component (needed so the card loop survives a
stream; every patch is listed in `components/speaker/README.md`). The copy is taken from 2026.7.4 and has
only been tested there. Other versions compile at your own risk; porting the patch to current ESPHome, or
getting the general parts upstream, is on the roadmap. Do not update the device from an ESPHome Builder that
is not 2026.7.4.

**Does it need Home Assistant?**
No. With no network at all, the buttons, the touch gestures, the card sounds and the clock work on the device.
On your home network the device has its own web page at `http://<device-ip>/` (ESPHome's web server) with every
control: `Sound`, the light, `Display`, volume, `Card Play` for one library file by path, and an on-device schedule:
a `Schedule` switch, `Bedtime`, `Wake Time` and a `Bedtime Sound`. At Bedtime it starts the sound, sets the light to
a dim pink and turns the clock display off; at Wake Time it turns the clock display on, stops the sound and turns
the light off. The settings survive reboots. The page is password-protected when `web_server: auth:` is set (your
own build takes the user name and password from secrets); the release image has no password. What still needs
Home Assistant, or any other ESPHome API client: picking stories and songs from the card library by name, the
Playtime show, Spotify start and stop, and routines beyond the two schedule times. Home Assistant (through the
standard ESPHome integration) is also where you stream to it and use the Unhatched integration, the panel and the
update entity. The Spotify bridge has a direct mode that works without Home Assistant, but that mode is untested
on hardware.

**Is this legal? What about the trademarks?**
This is not legal advice. The project distributes only its own code under GPL-3.0-or-later plus a patched
copy of ESPHome's `speaker` component under ESPHome's licences. It distributes no Hatch firmware, no files
extracted from it, and no Hatch audio; the sounds are read from the card in your own device. Modifying a
device you own voids Hatch's limited warranty ([Hatch warranty](https://help.hatch.co/hc/en-us/articles/217838988-Hatch-Warranty-Info)).
"Hatch" and "Hatch Rest" are trademarks of Hatch Baby, Inc. (HATCH REST, US registration 7965074), used here
only to identify the hardware the firmware runs on; the project is not affiliated with, endorsed by or
supported by Hatch Baby, Inc.

**Why "toot"?**
Because it plays in a nursery, and that is the word the household uses. The whole project is written that
way; please keep it that way in issues and pull requests.

## 6. Response plan (first two weeks)

**Who.** The maintainer answers everything, from the maintainer's GitHub account and forum account only.
First reply within 48 hours on weekdays; a reply that says "seen, will look at it on <day>" counts. No
support over Discord, Reddit DMs or email: every thread ends with "please open an issue" and a link to the
right form.

**Where.** GitHub issues are the only tracker. Forum and Reddit comments get a short answer plus a pointer to
the issue (or to the FAQ). Discussion stays in the Day 0 forum topic; the opening post is edited when a
question comes up twice.

**Labels.**

| Label | Use |
|---|---|
| `bug` | Reproducible defect on a Rest 2nd gen |
| `unit-report` | A report from another HBREST2, good or bad; always thanked, always linked from the pinned issue |
| `other-model` | Rest 1st gen, Rest+, Rest Mini, Restore requests; one pinned collecting issue, duplicates closed with a link |
| `flashing` | Backup, eFuse, UART, esptool, first boot |
| `audio` | Speaker, card loop, streams, sample rates |
| `home-assistant` | Integration, panel, Marketplace or HACS install |
| `needs-info` | Waiting for logs, versions, board marking; closed after 14 days of silence with a note that it can be reopened |
| `recovery` | A device that does not boot or cannot be reached; highest priority |
| `docs` | Documentation gaps found by readers |
| `wontfix` | Explained and closed |

**"Support the Rest 1st gen / Rest+ / Rest Mini / Restore."** Label `other-model`, reply with the FAQ
paragraph, link to the pinned issue, and ask for what would make it possible: board photos, chip markings,
a flash backup kept private (never attached to the issue), and whether the person is willing to test. Rest+
2nd gen reports with a backup in hand are welcome as experiments at their own risk. No promises, no dates.
Do not open feature branches for hardware nobody has.

**A report of a bricked unit.** Label `recovery`, answer the same day, and treat it as the only priority.

1. Ask, in this order: do you have the verified backup; what step did you reach; what did `esptool flash-id`
   and the eFuse check print; what is wired to what; does the device draw power (any LED, any sound); what
   does the serial console show at boot. Ask for the output, not for a description.
2. Walk the recovery: hold IO0 low while applying power, `esptool` at a low baud, `erase-flash`, write the
   backup to offset 0 if they want stock back, or the minimal image to try again. Most "bricked" ESP32 reports
   are a download-mode or wiring problem.
3. If the eFuses show flash encryption or secure boot, say plainly that the gate should have stopped the
   flash, and treat it as a project bug: how did the script get past it.
4. If there is no backup, say honestly that the project cannot restore stock firmware and does not distribute
   it; help them get ESPHome running instead.
5. Write the case up in `docs/flashing.md` troubleshooting the same week, with the fix.
6. **Pause the rollout:** no further channel is posted until the cause is understood. If the cause is in the
   procedure or the firmware, edit the Day 0 forum post with a warning at the top and ship a point release
   before continuing.

**Pull requests.** Thank, test on the one unit (daytime only, never while audio plays, per HANDOFF hard
rules), merge small ones quickly, ask for a hardware test note on anything else. Anything touching
`max_power`, card writes outside `/Playtime/`, or `use_apll` is declined with the reason.

**End of week two.** Count the unit reports, list the top three issues, decide whether 0.1.1 is needed
before the 0.2 work (the ESPHome port) starts, and update the roadmap in the README. A 0.1.1 or 0.2 is also the
first chance to see the update entity install a release on a real device (release test BI11); record it. Then decide whether the optional channels (Hackaday, HN) are still worth it.

## 7. What not to do

- **No posting in Hatch's official channels** or any Hatch-branded community, official or not, and no
  tagging or messaging Hatch accounts.
- **No claims about Hatch's cloud, servers, app or business.** Say what the firmware does ("does not use
  Hatch's services"); never say what Hatch does, charges or stores.
- **Nothing about circumventing anything.** The project backs up and replaces firmware on a device the owner
  has opened; it does not bypass, unlock or defeat any protection, and the eFuse gate refuses units with
  secure boot or flash encryption. Do not describe it in those terms, and do not help anyone who asks to.
- **No Hatch firmware, no extracted files, no Hatch audio**, anywhere, including screenshots of file listings
  that show more than names, and including "just this one WAV to show the format".
- **No children's photos, video or audio.** The demo clip is the device alone, in daytime, on a plain
  surface. No stories or songs with a child's voice; no room shots.
- **No personal information.** No real names, no home host names, addresses, Wi-Fi names, MACs or serials; the
  maintainer is "the maintainer". Scrub logs before pasting them, and ask reporters to do the same.
- **No exclamation marks, no hype, and "toot" only.**
- **No cross-posting** the same text to several forum categories, and no second post on a channel to "bump".
- **No soliciting upvotes, likes or comments**, anywhere; it is against HN's rules and against the spirit of
  the rest.
- **No promises about other models or dates.**
- **No pretending to be more than one person** or more than one unit.

## 8. Research notes, and what changed the plan

Researched 2026-11-02. Sources are listed at the end.

**Home Assistant 2026.11 replaces HACS with a built-in Marketplace, and ships two days after this was
written.** The 2026.11 release notes (beta, marked work in progress) say "With this release, HACS becomes
part of Home Assistant as the new Marketplace" and "The HACS installer stops at Home Assistant 2026.11, so a
separate HACS installation is no longer possible on this version"; custom repositories are added with
Settings > Marketplace > "Add from link", and the release party is 2026-11-04
([release notes](https://rc.home-assistant.io/blog/2026/10/28/release-202611/)). The Marketplace docs give
the steps (Add from link, full GitHub URL or `owner/repository`, pick the type if asked) and say a GitHub
connection is required for custom repositories but not for catalog content
([Marketplace integration](https://next.home-assistant.io/integrations/marketplace/)). HACS's own docs
confirm: "the same catalog, the same repositories, and the same hacs.json", "HACS can't be installed on Home
Assistant 2026.11 or newer", and "Getting into the catalog still works the same, through hacs/default"
([hacs.xyz/docs/marketplace](https://hacs.xyz/docs/marketplace/)). *Change:* the install instructions and
every draft lead with the Marketplace path and keep HACS as the path for 2026.10 and older; Day 0 waits
until 2026.11 has shipped; the checklist tests both paths. The HACS plan's open question ("how a user adds a
new custom repository in the Marketplace") is answered above.

**HACS custom repository requirements** are unchanged: public GitHub repository, description, topics, a
README, `hacs.json` with at least `name`, and releases rather than tags
([publish/start](https://hacs.xyz/docs/publish/start), [custom repositories](https://hacs.xyz/docs/faq/custom_repositories)).

**Default list (catalog) inclusion: not at 0.1.0.** Requirements: works as a custom repository, HACS action
with no errors or ignores, hassfest, at least one full GitHub release, a brand icon directory, no core domain
conflict, description, issues enabled, topics, an OSI licence GitHub can identify, PR to `hacs/default` from a
personal account on a branch from `master`; "New additions take months to be reviewed and included"
([publish/include](https://hacs.xyz/docs/publish/include)); the `hacs/default` repository showed about 1,100
open pull requests on 2026-11-02 ([hacs/default](https://github.com/hacs/default)). *Change:* apply for the
catalog when 0.2 exists and a second unit has confirmed the integration; until then the install path is
"Add from link". Everything on the list except the brand icon and the release is already in place.

**Home Assistant forum.** No self-promotion rule beyond spam; no cross-posting; post in the right category
([guidelines](https://community.home-assistant.io/guidelines), [categories](https://community.home-assistant.io/categories)).
Share your Projects! has a Custom Integrations subcategory; the ESPHome category accepts non-HA topics and
carries "Project share:" style posts. *Change:* one topic only, in Share your Projects!, tagged, no second
topic in the ESPHome category.

**devices.esphome.io** is a pull request with strict YAML rules (no secrets, no top-level `api:`/`ota:`/
`mqtt:`/`web_server:` in `config.yaml`, first fence must be `config.yaml`), a `difficulty` field where 4 is
"Soldering required", and a `project-url` field ([adding devices](https://devices.esphome.io/adding-devices)).
*Change:* the device page needs its own trimmed `config.yaml`; `unhatched.yaml` cannot be pasted as is.

**ESPHome Discord.** Invite via <https://esphome.io/chat>; `#devs` is for pre-PR design discussion
([developers.esphome.io](https://developers.esphome.io/contributing/code/)); `#general` and `#devs` are the
channels named in public directories; a showcase channel could not be confirmed. *Change:* one message, in
the showcase channel if it exists, otherwise `#general`; do not use `#devs` for the announcement, but it is
the right place later for the speaker-patch upstreaming question.

**Reddit.** r/homeassistant and r/esphome rules could not be fetched: reddit.com refuses the research
tools, and mirrors failed. *Change:* the plan does not quote Reddit rules; the maintainer must read each
sidebar on the day, and Reddit is skipped if the account has no participation history. The 2023 forum
thread about r/esphome's protest shows the ESPHome category on the HA forum is an accepted alternative home
([forum](https://community.home-assistant.io/t/r-esphome-reddit-protest/581013)).

**Hackaday** wants tips by email with a descriptive subject, accepts self-documented projects, and suggests a
Hackaday.io page for details ([submit a tip](https://hackaday.com/submit-a-tip/),
[Some Tips About Tips](https://hackaday.com/2014/04/03/some-tips-about-tips)). Hackaday.io's terms forbid
third-party trademark violations and implying endorsement ([tos](https://hackaday.io/tos)). No change.

**Hacker News.** Show HN accepts hardware people can try, forbids vote solicitation, and routine releases do
not qualify ([showhn.html](https://news.ycombinator.com/showhn.html),
[newsguidelines.html](https://news.ycombinator.com/newsguidelines.html)); a March 2026 moderation discussion
about throttling Show HN from new accounts is unconfirmed
([keydiscussions.com](https://keydiscussions.com/2026/03/09/hacker-news-moves-toward-restricting-show-hn-posts-amid-the-ai-slop-wave/)).
*Change:* HN stays optional and last, from an established account only.

**Hatch's community.** No official forum or group found; whether a Hatch-themed subreddit exists could not be
verified. No change: nothing is posted in any Hatch space regardless.

**Trademark and precedent.**
- HATCH REST is a registered US trademark, serial 98849358, registration 7965074, registered 2025-09-30, owner
  Hatch Baby, Inc., Palo Alto, CA, class 9 ([gleanmark](https://gleanmark.com/trademark/uspto-98849358)).
  Hatch's site identifies the company as "Hatch Baby, Inc." ([about](https://www.hatch.co/about-us)).
  *Change:* the README and every post name **Hatch Baby, Inc.**, not "their owner".
- Hatch's Terms of Service (updated 2026-08-04) prohibit reverse engineering "any part of the Site" and
  deriving source code from "the Offerings", and say nothing about device firmware
  ([hatch.co/terms](https://www.hatch.co/terms)). The project does not use the site or the offerings; the
  posts must not describe the work as reverse engineering Hatch's software or services, only as documenting
  the board and writing new firmware for it.
- Hatch's one-year limited warranty applies to the original purchaser buying from Hatch or an authorised
  reseller ([warranty](https://help.hatch.co/hc/en-us/articles/217838988-Hatch-Warranty-Info)); the page
  itself could not be read in full. "Warranty void" stays in every post.
- **No public precedent of Hatch acting against third-party projects was found.** The unofficial cloud
  integration `dahlb/ha_hatch` (about 199 stars, in HACS, listing Rest Mini, Rest+, Rest 2nd gen, Rest+ 2nd
  gen and Restore models) has been public since 2022 with no affiliation disclaimer and no note of any
  reaction ([ha_hatch](https://github.com/dahlb/ha_hatch)); its library `hatch-rest-api` on PyPI reached
  1.35.0 on 2026-10-30 ([PyPI](https://pypi.org/project/hatch-rest-api/)); `homebridge-hatch-baby-rest` and a
  BLE integration for the Rest 1st gen announced on the HA forum in November 2025 likewise carry on
  ([forum topic](https://community.home-assistant.io/t/custom-integration-for-hatch-rest-1st-gen-over-bluetooth-low-energy-ble/952892)).
  The one cautionary story: in November 2022 a developer wrote on the HA forum that he had "bricked my unit
  twice" by sending bad data to the cloud API and needed Hatch support to recover it
  ([forum thread](https://community.home-assistant.io/t/hatch-baby-rest/188651?page=2)). *Change:* none to
  the legal posture (disclaimer, no Hatch code or audio, GPL), but the message should say plainly that this
  project does not touch Hatch's API at all, and the FAQ answer on bricking stays prominent, because readers
  of that thread will ask.
- Related litigation is about a competitor's look-alike products, not about hobby projects
  ([Bloomberg Law, Feb 2026](https://news.bloomberglaw.com/ip-law/hatch-sues-rival-over-sunrise-clock-patents-rest-trademark)).

## Sources

Home Assistant forum and Marketplace
- <https://community.home-assistant.io/categories>
- <https://community.home-assistant.io/guidelines>
- <https://community.home-assistant.io/c/projects/9>
- <https://community.home-assistant.io/t/about-the-share-your-projects-category/19>
- <https://community.home-assistant.io/c/projects/custom-integrations/47>
- <https://community.home-assistant.io/c/esphome/36>
- <https://community.home-assistant.io/t/custom-integration-for-hatch-rest-1st-gen-over-bluetooth-low-energy-ble/952892>
- <https://community.home-assistant.io/t/r-esphome-reddit-protest/581013>
- <https://rc.home-assistant.io/blog/2026/10/28/release-202611/>
- <https://next.home-assistant.io/integrations/marketplace/>
- <https://hacs.xyz/docs/marketplace/>
- <https://hacs.xyz/docs/publish/start>
- <https://hacs.xyz/docs/publish/include>
- <https://hacs.xyz/docs/faq/custom_repositories>
- <https://github.com/hacs/default>

ESPHome
- <https://esphome.io/>
- <https://esphome.io/chat>
- <https://developers.esphome.io/contributing/code/>
- <https://devices.esphome.io/adding-devices>

Reddit (rules not retrievable by the research tools; read on the day)
- <https://www.reddit.com/r/Esphome/>
- <https://www.reddit.com/r/homeassistant/>
- <https://redship.io/blog/reddit-self-promotion-rules> (third-party summary of Reddit's self-promotion guidance)

Hackaday and Hacker News
- <https://hackaday.com/submit-a-tip/>
- <https://hackaday.com/2014/04/03/some-tips-about-tips>
- <https://hackaday.io/tos>
- <https://news.ycombinator.com/newsfaq.html>
- <https://news.ycombinator.com/showhn.html>
- <https://news.ycombinator.com/newsguidelines.html>
- <https://keydiscussions.com/2026/03/09/hacker-news-moves-toward-restricting-show-hn-posts-amid-the-ai-slop-wave/>

Hatch, trademarks, precedent
- <https://gleanmark.com/trademark/uspto-98849358>
- <https://www.hatch.co/about-us>
- <https://www.hatch.co/terms>
- <https://help.hatch.co/hc/en-us/articles/217838988-Hatch-Warranty-Info>
- <https://github.com/dahlb/ha_hatch>
- <https://pypi.org/project/hatch-rest-api/>
- <https://community.home-assistant.io/t/hatch-baby-rest/188651?page=2>
- <https://news.bloomberglaw.com/ip-law/hatch-sues-rival-over-sunrise-clock-patents-rest-trademark>
