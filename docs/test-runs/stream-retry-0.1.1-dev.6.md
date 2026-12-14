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
| L1 | dev.6 | An hour of the Spotify bridge's live MP3 (silence, Spotify idle) with the light dim | Still playing at the end; no restart, no error |
| N1 | dev.6 | A night on the household Hatch | No restart, no stall over 1 s, no new error |

## Results

12-09, nobody home (Home Assistant watching the doors, phones and nursery motion), from the laptop over the VPN. The
test build went on at 17:20 (two earlier uploads timed out on the laptop's lossy away network; the Hatch stayed on
dev.5 each time, unharmed).

| Row | Result |
|---|---|
| AB | **pass**, 17:21-17:34. Reader on core 0: start-window loop max 70, 75, 65, 95 ms, and no `Main loop held` line at all (the loop's normal range). Unpinned (ESPHome's placement): 416, 187, 231, 201 ms, with holds of 390, 181, 160, 165 and 271 ms in which core 1 ran the reader (`ann_read`, 35-68 %) and lwIP's task (`tiT`, 22-45 %), the main loop itself 4-23 %. So the stream reader was what held the main loop at stream starts (#56), and on core 0 it doesn't. No rebuffer or error in any start |
| D1 | **pass**, 17:35-17:43: cut at 40.5 s, `Stream dropped (cut by a test) at byte 3809280 of 14195553`, `Stream back after 214 ms (try 1), resuming at byte 3809280`; the story played 485.9 s for its 484.3 s (rc.8 T6: 485.8 s), no rebuffer, no error. (The reader ran unpinned here: the AB run had left the switch off; the driver now sets it for every other row. The comeback doesn't depend on it) |
| D2 | **pass**, 17:45-17:53, reader on core 0: cuts at 3.5 s (during the first fill, at byte 1474560), 40.0, 50.1 (10 s after the previous comeback) and 120.2 s; each `Stream back ... (try 1), resuming at` the byte where it broke off: after 441, 255, about 2,300 (the second drop of a spell waits the 2 s retry gap) and 96 ms. The story played 488.2 s for its 484.3 s, no rebuffer, no error. The log's "back after" for the third counted from the spell's first drop (11,735 ms); it now counts from the latest drop |
| D3 | **pass**, 17:54-17:55: the Spotify bridge's `/spotify.mp3` (`icy-name` since 12-09; silence, Spotify idle), cut at 40.1 s: `Live stream dropped (cut by a test); reconnecting`, `Live stream back after 151 ms (try 1)`; still playing at 80 s when the driver stopped it; no rebuffer, no error |
| D4a | **pass**, 17:57-18:05: Home Assistant deauthenticated the Hatch at the router once a second from 17:57:34 to 17:57:54. That gave eight drops of about 3 s each (the Hatch rejoined each time and the next kick landed within a second), roughly 20 s of on-and-off. The stream broke once and came back (`Stream Comebacks` 6 → 7 at 17:58:00, with the API). The story played 486.5 s for its 484.3 s; no restart, no rebuffer or error seen; Home Assistant's speaker stayed "playing" throughout. (The laptop's away link then lost the API for 18:00:46-18:04:56; the story ended on time) |
| D4b | **pass**, 18:07-18:15: one clean outage. Home Assistant put the Hatch's MAC on the router's deny list and deauthenticated it at 18:07:45, and the router removed it at 18:08:30 (timed on the router itself). The Hatch rejoined at 18:08:30, the API was back at 18:08:32, and the device logged `Stream back after 46574 ms (try 24), resuming at byte 3038078`. About 90 s of the story was buffered, so it played on through the outage: 485.8 s for its 484.3 s, no rebuffer, no error, no restart (uptime 2824 → 2884 across the gap) |
| H5 | **pass** on the production dev.6 (cb3fd81, flashed 18:41 after the link settled; 61.7 s upload): start-window loop max 90, 75, 78, 89 ms; no rebuffer or error (dev.5: 166-619 ms over 16 starts on 12-06) |
| L1 | **partial**, 18:50:12-19:26:20: the bridge stream played for 36 min and was stopped by the driver's restore; the laptop's away link was down 19:04-19:26 (and again 19:32-20:24), so the driver lost the device for that time and no device log covers it. The Hatch did not restart (uptime continuous since the 18:40 update). Home Assistant's record: the Hatch available throughout, `media_player` playing 18:50:13-19:26:19, the bridge logged only the listener connecting and leaving. 36 minutes without a fault, short of the hour; repeated on 12-14 |

After the tests the Hatch was put back for the night (Water, volume 0.45, light off, Story Light on, clock display on; read back 20:26). A review of the fixes found two rare cases, fixed in 0f0643b (not yet on the device): an answer short enough to arrive with its headers (the last bytes of a file after a resume) was taken for an early end and retried for a minute; a drop long after a comeback (a pause in between) counted against the old window. Next: 0f0643b by day, a full story (a normal end) and H5 on it, L1 again.

## Nights on dev.6 (cb3fd81), 12-09 to 12-14, nobody home

| Row | Result |
|---|---|
| N1 | **pass**: no restart from the 12-09 18:40 update to 12-14 10:20 (uptime 401,823 s, 4 d 15.6 h), Water at 0.45 throughout, heap 170 KB at the end. The laptop was away or offline for much of it, so the monitor's log has gaps; it shows no restart, no main-loop stall and no error line in what it has |

## The final dev.6 (0f0643b), 12-14, nobody home

Flashed 10:20 over the VPN (56.7 s) after Home Assistant's room check; this is 0.1.1-dev.6 with the second review's
two fixes (bytes that come with the headers are read before an end is judged; a drop long after a comeback starts a
new window).

| Row | Result |
|---|---|
| F1 | **pass**, 10:22-10:30: `006_mr_vinegar` played to its normal end, 486.3 s for its 484.3 s; no rebuffer, error or restart |
| H5, L1 | **not run** on 0f0643b: the laptop's link to the house dropped at 10:35, one start into H5, and stayed down for most of an hour. H5 passed on cb3fd81 (the two builds differ only in the reader's end-of-answer and retry-window handling); the hour of the live stream is still owed |

Afterwards the Hatch was put back (Water, volume 0.45, light off, Story Light on, clock display on; read back 11:27 and confirmed by Home Assistant).
