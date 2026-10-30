# Loop Time reaches 50-70 ms while streaming (alpha.4)

Health sensor `Loop Time`:
- alpha.3 idle: about 4 ms.
- alpha.4 idle: about 20 ms, rising to 27 ms with API clients.
- Streaming with API clients attached: 50-72 ms.
- About 340 ms in the first readings after boot.

No warnings in the log, and audio is unaffected so far: the speaker buffers 1 s and the card pump is a
10 ms interval.

Suspects:
- Display interval at 30 ms, plus a UART write and `flush()` of about 3.4 ms per changed frame.
- Beat effect at 16 ms.
- LED dithering loop.
- API state publishes from the show and HA (light, select, number churn).

Measure before adding Bluetooth (`docs/issues/bluetooth.md` needs headroom):
- Log per-component timings (`logger` VERBOSE on `component`).
- Try a 60 ms display interval and dropping `flush()`.
