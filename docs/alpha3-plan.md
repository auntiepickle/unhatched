# 0.1.0-alpha.3 — prepared, not flashed (2026-10-01 night)

Build: `builds/hatch-rest-0.1.0-alpha.3-rc1.ota.bin` (gitignored; rebuild with `esphome compile hatch-rest.yaml`).
The Hatch still runs alpha.2 plus the smooth Audio Reactive build of 20:36.

## What changes
- **Card sounds get the stock per-track gain**: mono 50 %, stereo 64 %, White Noise/Dryer/Heartbeat cut further.
- **Streams are played at half scale**, so volume 100 % is the same ceiling (−6 dBFS) for every source.
- `scripts/prep-audio.sh` prepares files 6 dB hotter (peak ≈ −1 dBFS) so prepared audio sounds the same as before.
- Not yet verified on the unit from earlier builds: fade-out to Off, track-to-track switching.

## Flash-day checklist (daytime, someone listening)
1. Flash; restore Water. Set volume **0.48** (was 0.36) — should sound the same as last night.
2. HA shifts its volumes: 0.36→0.48, 0.35→0.47, 0.22→0.34, 0.13→0.25, story 0.40→0.52; White Noise needs about +0.25.
   Files already prepared (Goldilocks, the LibriVox set at −19 LUFS/−3 dBTP) will play 6 dB quieter: re-export
   them with the new recipe or add +0.12 to the story volume.
3. Listen: Water, White Noise, Ocean, a story, a song. Switch tracks and select Off (first test of those fades).
4. Full-scale test: prepared song at 100 % — any distortion/pumping? (No clean evidence yet either way.)
5. Calibrate: phone sound-level app at the pillow, A-weighted, slow, 30-60 s; find the volume that reads 50 dBA
   = night ceiling; bedtime default about 5 dB (one to two button steps) below. Provisional ceiling 0.65.
6. Test Heartbeat (8 kHz) and Birds (16 kHz): correct speed?
7. Re-pick light levels by eye with HA (brightness scale changed in alpha.2).
8. If good: tag `v0.1.0-alpha.3`.

Background: notes/stock-volume-law.md, notes/audio-gain-research.md, notes/stock-audio-analysis.md.
