# Audio

## Signal chain

```
microSD WAV  --> hatch_sd.h loop player --\
                                           >--> I2S speaker --> NS4188 amplifier --> speaker
HA / URL     --> speaker media player ----/     (16-bit mono,     (enable = expander OUT2)
                 (FLAC, MP3, WAV decoders)       MSB framing)
```

- **I2S:** BCLK GPIO26, WS GPIO25, DOUT GPIO21, no MCLK, 16-bit, `i2s_comm_fmt: stand_msb`
  (left-justified, as the stock firmware uses; the Philips default is wrong for this board), `channel: mono`.
- **Amplifier:** NS4188, switched with expander OUT2. The firmware turns it on before playback and off
  3 seconds after playback ends, like the stock firmware.
- **Volume:** one speaker volume for both sources, set from the media player or the volume buttons.
  It starts at 40 % after a boot.

There are two sources and one speaker, so only one source plays at a time.

## Card playback

The stock sound loops are plain PCM WAV files on the device's microSD card. `hatch_sd.h` (in the
`hatch_rest` component) plays them without any network:

- The card is powered through expander OUT1 at boot, mounted one second later with ESP-IDF's SDMMC driver
  (slot 1, 1-bit, 20 MHz) at `/sdcard`. A failed mount never formats the card. The firmware writes only inside
  `/Playtime/` (the content library filled by `Card Sync`, see [issues/sd-library.md](issues/sd-library.md)),
  never to the stock folders.
- The player parses the RIFF chunks (including the extra chunks some stock files carry), accepts 16-bit PCM
  with one or two channels, and sets the speaker to the file's sample rate.
- A 10 ms interval tops up the speaker buffer. At the end of the data it seeks back to the start of the
  data, which gives a gapless loop.
- The build needs two things ESPHome leaves out by default: the `fatfs` and `wear_levelling` IDF components,
  and long-file-name support (`CONFIG_FATFS_LFN_NONE: n`, `CONFIG_FATFS_LFN_HEAP: y`). Both are set in the
  `esp32:` section of `hatch-rest.yaml`.

The `Sound` select maps names to files in `/Rest_Sounds/WAV/`:

| Option | File | Sample rate |
|---|---|---|
| Water | `002_waterstreamsmallclose16.wav` | 32 kHz |
| White Noise | `003_pinknoise16.wav` | 32 kHz |
| Ocean | `005_oceanwaves16.wav` | 32 kHz |
| Rain | `007_rain16.wav` | 32 kHz |
| Wind | `006_wind16.wav` | 32 kHz |
| Crickets | `010_crickets16.wav` | 32 kHz |
| Heartbeat | `001_heartbeat.wav` | 8 kHz |
| Dryer | `004_dryerclothes16.wav` | 32 kHz |
| Birds | `009_birdschorus16.wav` | 16 kHz |
| Brahms | `011_brahms16.wav` | 32 kHz |
| Twinkle | `013_twinkle16.wav` | 32 kHz |
| Rock-a-bye | `014_rockabye16.wav` | 32 kHz |

All are 16-bit mono. Water and White Noise were confirmed by ear, and Water passed a 15-minute loop test
without errors. The other tracks, in particular the 8 kHz and 16 kHz ones, have no recorded listening test.

The card also holds 44.1 kHz stereo WAVs (`Sleep_Sounds/`) and MP3s. They are not exposed: 44.1 kHz is
affected by the bug below, and stereo input has not been tested with the mono speaker setup.

The files are not part of this repository. The full track list is in
[notes/sound-map.md](../notes/sound-map.md) and [notes/sd-card-contents.md](../notes/sd-card-contents.md).

**About the card:** the original card of the reference unit had unreadable sectors in the area the stock
firmware rewrites most. It was imaged and cloned to a new card, and the unit runs from the clone
(`scripts/backup-sd.sh`, `scripts/write-new-card.sh`). Consider doing the same and keeping the original
card untouched.

## Streaming

`media_player: platform: speaker` with a single announcement pipeline. All playback, media and TTS, goes
through that pipeline.

- The declared format is **FLAC, 48000 Hz, mono**. Home Assistant's ESPHome proxy converts whatever it is
  asked to play into the declared format, so anything played through Home Assistant arrives at 48 kHz.
- FLAC, MP3 and WAV decoders are compiled in (`audio: codecs:`), so direct URLs in those formats also play.
  A direct URL is not converted and is played at its own sample rate.
- With a single pipeline there is no pause, only stop.
- 24-bit FLAC is rejected by the decoder.

## Sharing the speaker between card and stream

- Starting a stream sets `Sound` to `Off`.
- Selecting a sound while a stream plays stops the stream, waits until the media player is idle (up to
  3 seconds), and then starts the card loop.
- If the card or the file is missing, `Sound` reports `Off` again, so an automation can fall back to
  streaming.
- While a card loop plays, the media player stays idle. Use the `SD Sound Playing` binary sensor or the
  select's state to know that sound is playing.

## The speaker patch

`components/speaker/` is a copy of ESPHome 2026.7.4's `speaker` component with a small fix in
`media_player/audio_pipeline.cpp` (search for `HATCH PATCH`). It is loaded through `external_components`
in `hatch-rest.yaml`.

Why it is needed: after any stream has played once, the unpatched pipeline keeps an internal "finishing"
flag set and reports *playing* whenever the speaker is running. The card loop uses the same speaker, so it
was taken for an announcement, and the media player's own automation switched the `Sound` select off about
100 ms after it started. The patch makes the pipeline report *playing* only for audio it produced itself.

The patch is tested on ESPHome 2026.7.4 only. See [development.md](development.md#upgrading-esphome) for
upgrades and [components/speaker/README.md](../components/speaker/README.md) for the licence.

## Sample-rate bug

Measured by timing a 15-second clip:

| Sample rate | Played in | Result |
|---|---|---|
| 32000 Hz | 15.0 s | correct |
| 48000 Hz | 15.0 s | correct |
| 44100 Hz (WAV and MP3) | 30.0 s | **half speed** |

- The cause is unknown.
- `use_apll: true` on the speaker did not change it and made all audio scratchy. Do not use it.
- Workaround: keep everything at 32 kHz or 48 kHz. Streams through Home Assistant are already converted to
  48 kHz by the declared pipeline format. Re-encode files you play from a direct URL.

## Preparing music

Noise loops from the card sound fine even at full volume. Music needs preparation, because the small
speaker turns bass into buzz and distorts on full-scale peaks. The recipe that was confirmed by ear at
50 % and 80 % volume is `scripts/prep-audio.sh`:

- one conversion from the best available source (no MP3-to-MP3 re-encoding),
- mono,
- high-pass at 150 Hz,
- +3 dB, a limiter at 0.89, then loudness normalisation to -17 LUFS (`scripts/loudnorm.py`),
- 48 kHz, 16-bit FLAC.

```sh
scripts/prep-audio.sh some/file.mp3 name      # writes extracted/sounds/name.flac
```

The script needs `ffmpeg` and takes a local file you have the rights to use. Put the result where Home
Assistant hosts the Hatch content (`www/hatch/themes/`) and export it to the card with `scripts/show/card_export.py`.

The equivalent `ffmpeg` call:

```sh
ffmpeg -i in.ext \
  -af "pan=mono|c0=0.5*c0+0.5*c1,highpass=f=150:poles=2,volume=+3dB,alimiter=limit=0.89:level=false" \
  -ar 48000 -sample_fmt s16 -c:a flac out.flac
```

## Sources

- [notes/audio-init.md](../notes/audio-init.md): how the stock firmware drives I2S and the amplifier
- [notes/esphome-config.md](../notes/esphome-config.md): design rationale (partly superseded)
- [journal.md](journal.md): the measurements, with dates
