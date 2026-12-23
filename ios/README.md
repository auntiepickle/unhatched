# Unhatched on your iPhone

An app for a Hatch that runs Unhatched. It finds the Hatch on your home Wi-Fi, remembers its password, and shows the same
page as your browser, on the whole screen. When the Hatch cannot be reached it says so and keeps trying. Siri and the
Shortcuts app can turn the light on and off, play and stop a sound, and start bedtime.

It talks to your Hatch. Only Spotify playlists use the internet, for their names and covers. It needs iOS 17 or newer.

This is the first version, and it has not been tried on a real iPhone yet.

## Before you start

The app is not in the App Store. You put it on your iPhone yourself with a helper program and your own Apple ID. A free
Apple ID is enough, with limits that Apple sets:

- The app stops opening after 7 days, until you renew it with the same helper program.
- You can have 3 apps of this kind on one iPhone at a time.

If that is too much trouble, the page in Safari does the same, without Siri.

## Get the app file

1. Sign in to GitHub and open this project's **Actions** page.
2. Choose **iOS app** on the left, then the newest run in the list.
3. At the bottom, under **Artifacts**, download **Unhatched-unsigned** and unpack it. You get `Unhatched-unsigned.ipa`.

GitHub removes these files after a while. If there is none, somebody has to start a new run.

## Put it on your iPhone

Choose one helper. These programs are made by others, not by this project. They ask for your Apple ID, because Apple has
to sign the app for your iPhone. If you would rather not type your main Apple ID there, make a second, free one for this.

**[Sideloadly](https://sideloadly.io), for a Windows PC or a Mac.** The simplest one to begin with.

1. Connect the iPhone with its cable.
2. Drag `Unhatched-unsigned.ipa` into Sideloadly, enter your Apple ID and let it install the app.
3. For later: Sideloadly has an automatic renewal that runs in the background on the computer.

**[AltStore Classic](https://altstore.io), for a Windows PC or a Mac.** It puts its own app on the iPhone. That one tries to
renew the others in the background, and does it right away when you tap **Refresh All**.

**[SideStore](https://sidestore.io), for Windows, Mac or Linux.** It needs a computer only the first time. After that the
iPhone renews its apps by itself, with a small helper app called LocalDevVPN switched on.

### The first time you open it

- **Your iPhone asks for Developer Mode.** Open Settings, Privacy & Security, Developer Mode, and turn it on. The iPhone
  restarts; then confirm with **Enable** and your passcode. The row is not there until the iPhone has been connected to
  a computer in this way.
- **It says that the developer is not trusted.** Open Settings, General, VPN & Device Management, tap the developer's
  name, here your own Apple ID, and trust it. You need to be on the internet for this.
- **It asks to find devices on your local network.** Tap **Allow**. Without it the app can neither find your Hatch nor
  reach it. If you tapped the other one: Settings, Privacy & Security, Local Network, turn on Unhatched.

## Good to know

- **The app's own settings**: hold your finger on the app's icon and choose **App settings**. There you change to another
  Hatch, add one, log out, or forget one.
- **Scenes and recent sounds** are kept on each phone and in each browser separately. The ones you saved in Safari do not
  come along to the app.
- **Your password** is kept in the iPhone's own Keychain, on this iPhone only.
- **Away from home** the app cannot reach your Hatch. If your iPhone connects to your home by VPN, add the Hatch by its
  number, like 192.168.1.20: its name works only on your own Wi-Fi.
- **Siri**, after you have opened the app once: say "Turn on the Hatch light", "Play Rain on Hatch" or "Start bedtime on
  Hatch". If Siri does not know what you mean, say "Unhatched" in place of "Hatch". The Shortcuts app shows all of them.

## Build it yourself

With a Mac, Xcode 27.1 and [XcodeGen](https://github.com/yonaskolb/XcodeGen):

```
xcodegen generate --spec ios/project.yml
open ios/Unhatched.xcodeproj
```

The tests need a Hatch to talk to. This starts a pretend one on the Mac; no real one is involved:

```
python3 tests/webui/standin.py --port 8080 --user hatch --password test --state rgb
```

`.github/workflows/ios.yml` does all of this on GitHub, for pushes to branches called `ios/...` and by hand, and keeps the
pictures that the tests took.
