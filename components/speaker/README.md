# Vendored ESPHome `speaker` component (patched)

Copied unmodified from ESPHome **2026.7.4** (`esphome/components/speaker`, https://github.com/esphome/esphome),
except for one fix in `media_player/audio_pipeline.cpp` — search for `HATCH PATCH`.

ESPHome's C++ runtime code is licensed under **GPLv3**, its Python code under MIT; this copy stays under
those terms. Copyright belongs to the ESPHome authors.

Why: the SD-card loop player (`hatch_sd.h`) shares the I2S speaker with the media player's pipeline. After
a stream has played once, the stock pipeline reports PLAYING whenever the speaker runs, so the card loop
was mistaken for an announcement and switched off. Tested only on ESPHome 2026.7.4; when upgrading,
re-copy the component and re-apply the patch (or drop it if upstream has fixed it).
