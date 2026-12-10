# Vendored ESPHome `speaker` component (patched)

Copied from ESPHome **2026.7.4** (`esphome/components/speaker`, https://github.com/esphome/esphome). Every
change is marked `HATCH PATCH` in the source; nothing else differs from the upstream release.

ESPHome's C++ runtime code is licensed under **GPLv3**, its Python code under MIT; this copy stays under
those terms. Copyright belongs to the ESPHome authors.

## What changed and why

The SD-card loop player (`components/hatch_rest/hatch_sd.h`) shares the I2S speaker with the media player's
pipelines. The stock pipeline assumes it is the speaker's only user, and the Hatch's LED dithering competes with
it for CPU time. The patches:

| File | Change | Why | General? |
|---|---|---|---|
| `media_player/audio_pipeline.cpp` | Treat a running speaker as "this pipeline is finishing" only if the pipeline actually had tasks; otherwise report STOPPED | After a stream had played once, the card loop was mistaken for an announcement and switched off | Yes, for any shared speaker |
| `media_player/audio_pipeline.cpp` | A stop that arrives with no tasks alive is applied at once and forgotten; clear a stale `is_finishing_` | A lingering stop cut the tail of the next stream | Yes |
| `media_player/audio_pipeline.cpp`, `audio_pipeline.h` | `error_ms_`: 10 s after a reader or decoder error, if only the speaker is still "finishing", stop it and log once where the pipeline is stuck | A stream stayed PLAYING after its reader failed (issue #38) | Yes |
| `media_player/audio_pipeline.cpp` | An optional, weak `hatch_audio_tap()` receives the decoded audio | The light's Audio Reactive and Beat effects follow streamed audio too; links unchanged without it | No, project hook |
| `media_player/speaker_media_player.cpp` | Media and announcement pipeline task priority 5 instead of 1 | At priority 1 the main loop (LED dithering) starved the pipelines and streams stuttered | Possibly, as an option |
| `media_player/audio_pipeline.cpp` | A URL stream starts after ~6 s of buffer (not 1 s) and, when the buffer runs low while the stream is still arriving, output pauses until ~4 s are buffered again; each refill is logged | On a slow link the stock pipeline played whatever trickled in, which sounds like constant buffering (11-02) | Yes, as options |
| `media_player/audio_pipeline.h`, `audio_pipeline.cpp` | The decode task is pinned to core 0 (`HatchPinnedTask`) | Opus decoding takes about half a core on the ESP32; at priority 5 it starved the main loop for 3.9 s at the start of a stream | Possibly, as an option |
| `media_player/audio_pipeline.h`, `audio_pipeline.cpp` | The read task is pinned to core 0 too, one priority step below the decoder (`hatch_reader_on_core0`, on by default) | Unpinned at priority 5 it ran on the main loop's core while a stream filled its buffer at link speed, holding the clock, buttons and light up to ~600 ms at every stream start (issue #56) | Possibly, as an option |
| `media_player/hatch_stream_reader.h` (new), `audio_pipeline.cpp` | URL streams are read by `HatchStreamReader`, a subclass of ESPHome's `AudioReader`: a file (with a Content-Length) that drops resumes at the same byte with an HTTP Range request; a live MP3 stream (no length, not chunked) is reopened; anything else ends as before. Tries for 60 s, the output pauses meanwhile (the rebuffering above). The 30 s "Timed out" no longer counts time spent with a full buffer | A one-second Wi-Fi drop ended a 45-minute story (issue #60): ESPHome's reader gives up at the first connection error | Yes (Range resume), as an option |

## Upgrading ESPHome

Re-copy the component from the new release, re-apply each `HATCH PATCH`, and drop any that upstream has fixed.
Then run the release test plan ([docs/release-test-plan.md](../../docs/release-test-plan.md)) on the new build.
The general fixes are candidates for an upstream pull request.
