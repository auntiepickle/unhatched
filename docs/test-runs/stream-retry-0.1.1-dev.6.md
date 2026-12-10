# 0.1.1-dev.6: stream comeback (#60) and the stream reader on core 0 (#56)

Branch `stream-retry`. dev.6 = dev.5 plus:

- **#60:** URL streams are read by `HatchStreamReader` (`components/speaker/media_player/hatch_stream_reader.h`). A file
  stream (with a Content-Length) that drops resumes at the same byte with an HTTP Range request; a live MP3 marked
  with an `icy-*` header (the Spotify bridge sends `icy-name` since 12-09) is reopened; anything else ends as before.
  A drop is a connection error, an answer that ends early, or 10 s without a byte while there is room for one. Tries at
  once, then every 2 s, for 60 s; the output pauses meanwhile (the existing rebuffering) and the media player stays
  "playing".
- **#56:** the read task is pinned to core 0, one priority step below the decoder (it was unpinned at the pipeline's
  priority 5 and could run on the main loop's core).

Test build `hatch-rest.streamtest.yaml` (never released) adds `tests/device/streamdiag.h`: a `Main loop held N ms;
core 1 ran: ...` warning naming the tasks that ran on the main loop's core while it was held, a `Reader On Core 0`
switch for an A/B, a `Test Cut Stream` button and a `Stream Comebacks` counter. Driver:
`scripts/release-test/streamtest.py` (volume 0.05, the light dim teal, Story Light off; puts everything back).

| Row | Build | What | Pass when |
|---|---|---|---|
| AB | test | Eight direct FLAC starts (H5's four items twice), the reader alternately on core 0 and where ESPHome puts it | Every start under 1 s; the core-0 starts lower than the unpinned ones, and the `Main loop held` lines say what held the loop |
| D1 | test | `006_mr_vinegar` (484.3 s) from Home Assistant's `/local`, the connection cut at 40 s | One drop and one comeback (`resuming at byte`), the story plays to its full length, no error |
| D2 | test | The same, cut at 3 s (while the buffer first fills), 40, 50 (within 30 s of a comeback) and 120 s | Four comebacks, full length, no error |
| D3 | test | The Spotify bridge's live MP3 (silence while Spotify is idle), cut at 40 s, stopped at 80 s | `Live stream back`, still playing at 80 s, no error |
| D4a | test | `006` while Home Assistant's router drops the Hatch's Wi-Fi (deauthentication once a second until the API drops, up to 20 s) | No restart, the story plays to its full length |
| D4b | test | The same with about 40 s of deauthentication | The 10 s stall detector or a connection error leads to a comeback; full length, no restart |
| H5 | dev.6 | Four direct FLAC starts with the light dim (as before) | Under 1 s each; compare with dev.5's 166-619 ms |
| N1 | dev.6 | A night on the household Hatch | No restart, no stall over 1 s, no new error |

## Results
