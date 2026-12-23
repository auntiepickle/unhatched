# Spotify on the Hatch

The Hatch is a Spotify Connect speaker. The music is fetched and decoded by the Hatch itself: there is no server
to run, and Home Assistant is not needed. This is new (alpha) and has been tested on one unit.

## Playing

1. Put the phone or computer on the same network as the Hatch.
2. Open Spotify, start anything, and open the device list (the speaker icon).
3. Pick the Hatch. It carries the device's name ("Hatch Rest" on a fresh install).

Connecting takes a few seconds (four to eleven in our tests): the app logs the Hatch in with your account and the
Hatch connects to Spotify. After that, play, pause, skip, seek and the volume work from the app as with any
Connect speaker. The Hatch follows the app: picked while the app is paused, it normally stays quiet until you
press play. A desktop app that had just been started once began playing the moment the Hatch was picked, so
check the volume before you pick it.

You need a Premium account. Spotify does not let free accounts play to Connect speakers of this kind.

## What to expect

- **One sound at a time.** Starting Spotify stops the sound loop, a story or a stream (`Sound` shows `Off`).
  Picking a sound, or anything else that plays, pauses Spotify; the app shows it paused.
- **Volume.** The app's volume and the Hatch's `Volume` are the same setting. Moving one moves the other.
- **Mono.** The Hatch has one speaker; left and right are mixed.
- **A second or two of delay** between a tap in the app and what you hear. A skip takes about four seconds,
  because the Hatch fetches the new track first; the app's position counter may jump back once when the track
  really starts.
- **`Now Playing`** shows `spotify|Title - Artist`; **`Spotify Connect`** (a diagnostic sensor) shows
  `starting`, `ready`, `connected` or `playing`.
- **After a restart of the Hatch** it is ready again about a minute and a half after power-up. It does not keep
  your login: pick it again in the app. Apps on the same network always see it; an app on another network only
  sees it while it is logged in.
- **Anyone on your network can play to it,** as with any Connect speaker that is found on the network.

## If something goes wrong

- **The Hatch is not in the list.** Check that the phone is on the same network (not a guest network that keeps
  devices apart), and that `Spotify Connect` on the Hatch's web page says `ready`. `starting` means wait;
  `off-after-crash` means the Hatch restarted after a fault and keeps the receiver off until its next normal
  restart (the `Restart` button on the web page).
- **The Hatch drops out of the app a few seconds after you pick it.** Spotify refused the login the app handed
  over (the log says `Spotify refused this login for playback`). Please tell us which app and version: Spotify
  changes this side of its apps now and then.
- **It connects but stays silent, stutters, or stops by itself.** That is what we want to hear about. Note the
  time, what you played and what the app showed, and if you can, copy the log from the Hatch's web page
  (lines with `spotify`).

## Naming

The name in the app comes from the substitution `spotify_name`, which defaults to the device's friendly name:

```yaml
substitutions:
  spotify_name: Nursery
```

## How it relates to the bridge

[runtime/spotify](../runtime/spotify/README.md) is the older way: a receiver on a server that streams to the Hatch
through Home Assistant. It still works and the two can exist side by side under different names. Use the bridge
when Home Assistant should start and stop Spotify as part of a routine; use the device's own receiver when you
just want to play from the app.

Under the hood: [cspot](https://github.com/feelfreelinux/cspot), an open-source Connect client.
