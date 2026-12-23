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

## Playlists that start from the Hatch

The web page can show your playlists beside the Hatch's own sounds and start them without the Spotify app: from Sounds, from
the quick controls over the lamp, from a scene, or at bedtime.

- **Sign the Hatch in once.** Pick it in the Spotify app as described above. From then on it keeps that login, also after a
  power cut, and connects by itself when a playlist is started. "Sign the Hatch out of Spotify" (Playlists, at the bottom)
  forgets it.
- **Add a playlist** by its link (in the Spotify app: the three dots, Share, Copy link), or pick it from your own playlists.
- **Playlists whose name starts with "Hatch"** ("Hatch: Bedtime Stories", "Hatch Christmas") show up by themselves, without
  that first word. The Hatch looks when you open "Choose from your Spotify" and when you pick it in the app.
- **At bedtime** a playlist can take the place of the sound, for 15 to 90 minutes or to its end. The story that is on may
  finish; then the bedtime sound takes over. If Spotify cannot be reached within a minute, or the
  music stops for 20 seconds on the way, the bedtime sound starts instead; after a power cut it is the bedtime sound that comes
  back. Only a pause by hand stays quiet.
- The first hundred tracks of a playlist are played, in their order. One that Spotify cannot deliver is passed over. It takes ten to thirty seconds until one starts.

The login is kept in the Hatch's flash, not encrypted: somebody who has the device in their hands and reads its memory can get
it. To make it worthless, change your password or use "Sign out everywhere" on your Spotify account page. Anyone who can open
the Hatch's web page can start the playlists that are on it and see the names of yours.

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
- **After a restart of the Hatch** it is ready again about a minute and a half after power-up. It keeps the login
  for the playlists on its own page; to play from the app, pick it there again. Apps on the same network always see it; an app on another network only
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
