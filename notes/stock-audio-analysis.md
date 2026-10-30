# Stock audio analysis — how Hatch mastered and stored the sounds on the card

Date 2026-10-01. Source: `backups/hatch-sd-20260926.img` (read-only), every audio file extracted to the
gitignored `extracted/card-audio/` and analysed with `scripts/archive/analyze-audio.py`. Full numeric results
(1/3-octave spectra, every metric) are in `extracted/card-audio/_analysis.json` / `.tsv` (untracked).
Only numbers are recorded here, no audio.

**(M)** = measured from the files / log / firmware bytes. **(I)** = inferred, not proven on hardware.

## TL;DR

- **Hatch did not master to one loudness.** The level matching is done in the *firmware*: every file is
  played through a fixed gain — **mono 50 %, stereo 64 %**, and four hard-coded per-file overrides
  (pink noise 25 %, dryer 35 %, heartbeat 27 %, Thunderstorm 44 %). (M, firmware table + debug log)
- The 13 built-in `Rest_Sounds/WAV` tracks are all **peak-normalised to 0 dBFS** (2017, Adobe Audition) with
  loudness anywhere from −11 to −25 LUFS. After the firmware gain they land at **≈ −24 LUFS (−18…−31) with
  peaks ≤ −6 dBFS**. The stock firmware never sends more than −6 dBFS (mono) / −3.9 dBFS (stereo) to the amp. (M)
- Our firmware plays these files at 100 % of full scale, i.e. **6–12 dB hotter than stock ever did**, and
  White Noise is 12 dB hotter relative to the other tracks than Hatch intended.
- **No general high-pass.** The 2017 files contain energy down to DC (pink noise, ocean, wind; DC offsets up
  to 768 LSB). Only Hatch's *newer* masters are band-limited: the 2024 brown noise (~90–100 Hz, 2-pole,
  peak −7.3 dBFS) and the 2022 Forest Lake (~200 Hz steep high-pass, ~10 kHz low-pass, peak −6.5 dBFS). (M)
  That is where their mastering ended up, and it agrees with our 150 Hz / −5 dBFS recipe.
- **Loops are plain cuts**, no loop metadata, no crossfade markers. Noise loops are cut so the seam is
  statistically invisible; the lullabies fade in (0.25–0.5 s) and out (1–2.7 s) and simply repeat. (M)
- **Sample rates: 8 k, 16 k, 32 k, 44.1 k, 48 k all occur.** Everything outside `Rest_Sounds` is 44.1 kHz
  (or 48 kHz MP3). Two tracks in our `Sound` select are at rates we have never verified:
  **Heartbeat = 8 kHz, Birds = 16 kHz.**
- One file is damaged by the unreadable sectors (`Downloaded/RIOT_BrownNoise_CGV3_20240115.wav`), one MP3 is
  corrupt on the card itself (`Restore_Sounds/A_Zen_Flight_20200211.mp3`).

## Method

1. `analyze-audio.py --extract IMG DIR --map MAP` walks the FAT32 directly (reusing `fat32_ls.py`), follows
   cluster chains (two files are fragmented) and writes 636 files (7.2 GB). Each file's clusters are intersected
   with the non-`+` ranges of the ddrescue map → `_manifest.json`.
2. `analyze-audio.py DIR` decodes each file with ffmpeg at its native rate to float PCM and computes, streaming:
   sample peak, RMS, crest, DC, full-scale sample count and adjacent full-scale pairs (= real clipping), longest
   run of digital silence, L/R correlation and mid/side levels; Welch PSD (Hann, 50 % overlap, 3–4 Hz bins) of the
   mono mid signal → band energies, 1/3-octave levels, cumulative-energy frequencies, low-end −3/−10/−30 dB points
   (walking down from the strongest 1/3-octave-smoothed point in 20–1000 Hz), HF edge (highest frequency still
   15 dB above 16-bit quantisation noise) and steepest 1 kHz drop. Integrated loudness, LRA and true peak come
   from ffmpeg `ebur128` (file as-is, plus (L+R)/2 and right-channel-only for stereo files).
3. Loop seam: jump from last to first sample expressed as a z-score of the file's own sample-to-sample step
   (z ≈ 1 = an ordinary step, inaudible; z > 6 flagged as click), same for the slope; level of the first/last
   10 ms vs. file RMS; time for the 10 ms envelope to come within 3 dB of file RMS (fade length); 1/3-octave
   spectral distance between the last and first 200 ms compared with the distance between neighbouring 200 ms
   windows inside the file.
4. Firmware side: per-track scale read from `firmware/riot_DFU_7_1_641.bin` (decoder task fn 0x40113ea0,
   table at 0x3f481db4) and cross-checked against `extracted/Debug-1.log`.

Caveats: "low end −3/−10 dB" is the lowest significant content, which is a filter corner only for noise-like
material (for a music box it is simply the lowest note). LUFS under-weights bass, so bass-heavy tracks
(heartbeat, brown noise, wind) read quieter than they sound. True peak was not computed for MP3s (speed).
MP3 "loop seam" columns are meaningless (encoder padding) and those files are one-shots anyway.

## 1. Container / format (M)

| Folder | Files | Format | Notes |
|---|---|---|---|
| `Rest_Sounds/WAV` | 13 + 4 placeholders | PCM 16-bit **mono**; **32 kHz ×10, 16 kHz ×2, 8 kHz ×1** | all 16 bits in use. 10 files carry `LIST`(INFO: Adobe Audition CC 2017.1, 2017-08-30/31) + `id3 ` chunks **after** `data`; 009, 011, 153 are bare `fmt `+`data`. Placeholders `008/012/015/999_zero_len.wav` = 44-byte header, mono 16-bit 32 kHz, empty `data`. |
| `Rest_Sounds/BIN` | 13 | headerless **G.711 µ-law**, 8-bit mono, rate in the name | correction to `sound-map.md` (which guessed linear unsigned 8-bit): code→value mapping is exactly µ-law, sample-aligned with the WAV twin, ~109 samples shorter. Levels/spectra identical to the WAVs. Not used by the firmware. |
| `Sleep_Sounds` | 128 | PCM 16-bit **stereo 44.1 kHz** | a stock-library collection from many tools (Sound Forge 7/11, Audition, Lavf, Logic). Chunk layouts: 64× `fmt data LIST id3`, 30× `fmt data`, the rest with `bext`/`junk`/`PAD`/`JUNK`/`fact`/`iXML`/`_PMX`/`acid`/`minf`/`elm1`/`regn`/`umid`/`cue`/`smpl`/`SyLp`. **24 files have chunks before `data` other than `fmt `, 92 of all 148 WAVs have chunks after `data`** — a player must honour the `data` size (ours does). One filename contains a space (`Forest_Ambience _20210412.wav`). |
| `Downloaded` | 3 | PCM 16-bit stereo 44.1 kHz | `Forest_Lake_20220214.wav` (Logic Pro X, 2022-02-11, `JUNK fmt data LGWV ResU cue LIST bext`), `RIOT_BrownNoise_CGV3_20240115.wav` (bare, L = R, 6.0 s), `noSound.wav` = 0 bytes (the "no sound" selection). |
| `/.tmpwav` | 1 | — | byte-identical (SHA-1) to `Sleep_Sounds/Steady_Rain_20210412.wav`: a completed download that was never cleaned up. |
| `RestMini_Sounds` | 134 | MP3 44.1 kHz stereo, 128 kbps CBR (3× 192 kbps) | 16.3 h. 104 with ID3v2. 9 files byte-identical to `Restore_Sounds` copies. |
| `Restore_Sounds` | 340 | MP3 128 kbps: 44.1 k stereo ×286, **48 k stereo ×36, 48 k mono ×8**, 44.1 k mono ×5, **32 k stereo ×1**; **4 files are AAC (ADTS) with an `.mp3` name** | 98.7 h. LAME 3.100 (201), Lavf (30). `Yin_for_Quiet_Mind_20200303.mp3` is a 0.4 s stub. `A_Zen_Flight_20200211.mp3` has ~1470 undecodable frames (header says 1800 s, 1652 s decode) although its sectors read fine → corrupt at the factory. |

Loop metadata: **none usable anywhere.** One `smpl` chunk (Sunny_Beach) with zero loops, one `cue ` chunk with zero
points (Industrial_Vacuum_Cleaner), one single cue point in the 2022 Forest Lake. Looping is whole-file.

The MP3 folders belong to other products (Restore, Rest Mini) sharing the card image; the Rest 2nd-gen app tracks
are the `Rest_Sounds/WAV` set and ten `Sleep_Sounds` WAVs (`sound-map.md`). The firmware does contain an MP3
decoder and its default routine references one wind-down MP3.

## 2. Levels

Per family (M) — median [10th…90th percentile]:

| Family | Peak dBFS | RMS dBFS | LUFS as file | LUFS right ch. only | Crest dB | Clipping |
|---|---|---|---|---|---|---|
| `Rest_Sounds/WAV` (13) | **−0.0 [−0.1…0.0]** | −17.5 [−23.4…−13.9] | −16.0 [−21.5…−12.6] | (mono) | 17.5 | none (single full-scale samples only = normalisation) |
| `Sleep_Sounds` (128) | −1.8 [−9.8…0.0] | −21.4 [−28.3…−10.6] | −18.0 [−23.9…−9.3] | −20.9 [−27.5…−12.2] | 17.8 | **32 files clipped**, 20 heavily (>100 adjacent full-scale pairs): Airplane 145 k, Low_Singing_Bowl 114 k, Heartbeat_75/90/105 56–66 k, Sea_Wind 45 k, Zen_Alarm 24 k, Forged_Singing_Bowl 22 k, Mom_Heartbeat 21 k, AC_Fan 15 k, Airplane_Cabin 13 k, Meditation_Background 12 k |
| `RestMini_Sounds` MP3 (134) | −1.2 [−3.6…0.0] | −20.2 | −16.5 [−21.4…−13.9] | −19.5 [−24.3…−16.7] | 18.6 | 9 |
| `Restore_Sounds` MP3 (340) | −0.4 [−5.0…+1.0] | −20.0 | −16.5 [−26.7…−12.6] | −19.1 [−29.6…−15.5] | 19.2 | 128 MP3s decode above 0 dBFS (34 by > 1 dB, worst +5.2 dB: Thin_Singing_Bowl_*), 40 heavily clipped when rendered to 16 bit |

- **Peak ceiling:** the 2017 built-ins are normalised to 0 dBFS sample peak (true peak up to +0.4 dBTP). The
  Sleep_Sounds set has no common ceiling (−22 … 0 dBFS). The only two files Hatch mastered recently sit at
  **−6.5 dBFS (2022) and −7.3 dBFS (2024)**.
- **Loudness target:** none in the files. Spread within the built-ins is 14 LU (pink noise −11.2, rain −25.2);
  within Sleep_Sounds 34 LU (Airplane −2.1, Forest_Ambience −35.9).
- **By kind (built-ins):** noise loops RMS −11…−28 dBFS, crest 11–28 dB, LRA ≤ 1.6 LU (wind 7.5);
  lullabies RMS −17.5…−23.4, crest 17–23 dB, LRA 2.4–8.1 LU; system sound (`153_testcomplete16`) −12.8 LUFS.
- **DC offset:** mostly < 1 LSB, but `005_oceanwaves16` **768 LSB (−32.6 dBFS)**, `003_pinknoise16` 129 LSB,
  `009_birdschorus16` 72 LSB; in Sleep_Sounds `Pink_Noise_20121220` 2958 LSB, `SeaWaves` 1491 LSB,
  heartbeats 250–330 LSB. Nobody ran a DC filter.

## 3. Spectrum

Band energies (dB re total), cumulative-energy frequencies, and playback level after the firmware scale, for the
built-ins, the ten app-listed Sleep_Sounds tracks and the two downloads (M):

| File | <100 | 100–200 | 200–1k | 1k–4k | 4k–8k | >8k | 1 % / 5 % / 50 % / 99 % energy below (Hz) | DC (LSB) | crest dB | LRA LU | fw scale | eff. LUFS | eff. peak dBFS |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `001_heartbeat.wav` | -1 | -5 | -27 | -63 | – | – | 47 / 51 / 86 / 168 | 9 | 17.5 | 0.6 | 27 % | -30.4 | -11.5 |
| `002_waterstreamsmallclose16.wav` | -21 | -17 | -6 | -2 | -11 | -14 | 105 / 477 / 1422 / 13145 | 0 | 21.9 | 1.0 | 50 % | -26.3 | -6.0 |
| `003_pinknoise16.wav` | -5 | -10 | -7 | -7 | -11 | -11 | 4 / 12 / 395 / 14887 | 129 | 11.3 | 0.1 | 25 % | -23.2 | -12.0 |
| `004_dryerclothes16.wav` | -12 | -4 | -3 | -15 | -21 | -21 | 59 / 86 / 223 / 6133 | 0 | 14.3 | 0.5 | 35 % | -24.2 | -9.1 |
| `005_oceanwaves16.wav` | -4 | -13 | -5 | -8 | -19 | -20 | 4 / 4 / 211 / 8613 | 768 | 13.9 | 1.6 | 50 % | -22.0 | -6.0 |
| `006_wind16.wav` | -2 | -10 | -7 | -15 | -29 | -40 | 8 / 16 / 62 / 1906 | 0 | 15.3 | 7.5 | 50 % | -24.4 | -6.0 |
| `007_rain16.wav` | -36 | -28 | -11 | -5 | -5 | -5 | 383 / 785 / 4957 / 14004 | 0 | 27.8 | 0.8 | 50 % | -31.2 | -6.3 |
| `009_birdschorus16.wav` | -41 | -52 | -43 | -2 | -5 | – | 2242 / 2441 / 3523 / 7461 | 72 | 16.2 | 5.9 | 50 % | -18.6 | -6.0 |
| `010_crickets16.wav` | -87 | -83 | -54 | -30 | -25 | -0 | 8520 / 9035 / 10156 / 13777 | 0 | 17.8 | 0.6 | 50 % | -20.4 | -6.0 |
| `011_brahms16.wav` | -44 | -50 | -13 | -0 | -24 | -14 | 551 / 930 / 1645 / 12840 | 0 | 23.0 | 8.1 | 50 % | -26.0 | -6.0 |
| `013_twinkle16.wav` | -21 | -42 | -4 | -3 | -27 | -23 | 227 / 293 / 1848 / 3109 | 1 | 17.5 | 2.4 | 50 % | -21.8 | -6.0 |
| `014_rockabye16.wav` | -31 | -43 | -4 | -3 | -21 | -11 | 406 / 410 / 1285 / 12230 | 0 | 23.4 | 6.2 | 50 % | -27.5 | -6.0 |
| `153_testcomplete16.wav` | -47 | -35 | -4 | -9 | -3 | – | 230 / 250 / 3625 / 7438 | 0 | 15.8 | 0.0 | 50 % | -18.8 | -6.0 |
| `Brown_Noise_2_20210412.wav` | -0 | -17 | -17 | -25 | -32 | -33 | 5 / 5 / 5 / 447 | 134 | 10.0 | 0.2 | 64 % | -26.8 | -4.0 |
| `Calm_Sea_20191220.wav` | -23 | -15 | -4 | -3 | -11 | -14 | 140 / 237 / 1238 / 11972 | 0 | 21.3 | 4.4 | 64 % | -24.5 | -3.9 |
| `Campfire_Lake_2_20210412.wav` | -3 | -11 | -12 | -8 | -10 | -9 | 11 / 16 / 129 / 15870 | 5 | 30.3 | 6.1 | 64 % | -37.6 | -7.6 |
| `Crashing_Ocean_Waves_20210412.wav` | -13 | -10 | -3 | -6 | -12 | -19 | 11 / 92 / 571 / 8489 | 2 | 16.3 | 4.2 | 64 % | -30.9 | -14.8 |
| `FanNoise_20191122.wav` | -5 | -5 | -6 | -13 | -30 | -39 | 48 / 81 / 102 / 1744 | 2 | 11.5 | 0.1 | 64 % | -21.1 | -8.5 |
| `Forest_Lake_20191220.wav` | -69 | -47 | -15 | -1 | -6 | -28 | 549 / 1674 / 2929 / 6837 | 0 | 24.9 | 9.9 | 64 % | -24.8 | -3.9 |
| `Industrial_Vacuum_Cleaner_20191220.wav` | -30 | -17 | -2 | -5 | -13 | -17 | 178 / 301 / 662 / 10185 | 0 | 15.7 | 0.3 | 64 % | -23.8 | -10.0 |
| `Morning_Birds_20210412.wav` | -17 | -24 | -13 | -2 | -6 | -26 | 11 / 565 / 2530 / 6358 | 0 | 20.9 | 5.3 | 64 % | -25.1 | -7.7 |
| `Steady_Rain_20210412.wav` | -41 | -22 | -3 | -4 | -11 | -12 | 221 / 328 / 1044 / 14831 | 0 | 31.3 | 2.0 | 64 % | -38.7 | -8.1 |
| `Thunderstorm_20210412.wav` | -15 | -7 | -3 | -8 | -12 | -14 | 75 / 113 / 371 / 12193 | 3 | 16.5 | 6.5 | 44 % | -26.2 | -10.4 |
| `Forest_Lake_20220214.wav` | -56 | -36 | -11 | -1 | -8 | -23 | 296 / 716 / 2632 / 7273 | 0 | 25.1 | 7.0 | 64 % | -32.9 | -10.4 |
| `RIOT_BrownNoise_CGV3_20240115.wav` | -4 | -4 | -8 | -17 | -22 | -24 | 38 / 65 / 108 / 3941 | 1 | 13.4 | 1.7 | 64 % | -25.5 | -11.2 |

- **Low end / high-pass (M):** no common high-pass in the 2017 and 2019–2021 material.
  `003_pinknoise16` is flat per 1/3 octave from 20 Hz to 16 kHz (1 % of its energy lies below 4 Hz);
  `005_oceanwaves16` and `006_wind16` likewise reach DC — **half of the wind track's energy is below 62 Hz**.
  `001_heartbeat` is *only* bass: 99 % of its energy below 168 Hz, centred 50–100 Hz.
  `Brown_Noise_2_20210412` has half its energy **below 5 Hz** plus 134 LSB DC — almost certainly why the firmware
  calls it "problematic" and substitutes the 2024 file (I).
  Band-limited masters: `RIOT_BrownNoise_CGV3_20240115` peaks in the 100 Hz third-octave and falls ≈ 10 dB/oct
  below it — brown noise through roughly a **2-pole high-pass at 90–100 Hz** (−3 dB 70 Hz, −10 dB 43 Hz measured;
  corner/slope inferred from the shape). `Forest_Lake_20220214`: −3 dB at 221 Hz, −10 dB at 188 Hz,
  ≈ 37 dB/oct — a **steep high-pass near 200 Hz** — and a low-pass from ~8 kHz (−15 dB at 8 kHz, −35 dB at 12 kHz
  re 1 kHz) with a +4.5 dB presence peak around 3 kHz. The 2019 Forest Lake it replaced had the same 0.2–8 kHz
  content but peaked at 0 dBFS.
- **High end (M):** the 32 kHz noise loops carry content right up to Nyquist (pink noise is still on the pink
  slope at 15.5 kHz) — no visible anti-alias roll-off, so they were generated at / cleanly resampled to 32 kHz (I).
  The three 32 kHz lullabies have a **brick wall at 13.4–13.6 kHz (42–45 dB drop)**, i.e. they came from a
  band-limited source, and show a hiss/harmonic band at 8–13 kHz (I: source artefact, not an intentional boost).
  `009_birdschorus16` (16 kHz) is essentially 2.2–7.5 kHz; `010_crickets16` is a 8.5–13.8 kHz tone cluster
  (> 99 % of energy above 8 kHz). 44.1 kHz Sleep_Sounds mostly extend to 22 kHz; a handful were low-passed at
  15–16 kHz (MP3-sourced: Arctic_Wind, Bamboo_Wind_Chimes, BirdsChirping, CartoonBird, Tropical_Rain). MP3s: LAME
  low-pass at ≈ 16 kHz (median edge 16.1 kHz, 60 dB cliff).
- **EQ shape:** no family-wide curve (no common presence boost or notch). Typical MP3 story/meditation content is
  voice-band: median 50 %-energy frequency ≈ 205–250 Hz, 95 % below ≈ 1 kHz, low end −10 dB at ≈ 130–140 Hz
  (median) — i.e. Hatch's narration was already high-passed around 100–150 Hz by its producers.

## 4. Looping (M)

- The firmware loops the whole file (`Looping: true`) and cross-fades *between tracks* with volume ramps:
  new player 0 → target in **396 ms**, old player → 0 in **595 ms** (debug log).
- `Rest_Sounds/WAV` noise loops (002–007, 010): hard cut, no fade, no zero-crossing alignment (first/last samples
  are thousands of LSB apart) but the jump is 0.1–2.6 × an ordinary sample step, the level step across the seam is
  ≤ 1.7 dB and the seam's spectral distance (1.1–2.2 dB) equals the distance between neighbouring windows inside the
  file (1.1–2.2 dB). They are **seamless by construction — a steady texture cut anywhere**, not crossfaded at a
  detectable point.
- Lullabies and one-shots: `011_brahms16` fade-in 0.25 s / fade-out 2.7 s, `013_twinkle16` 0.25 / 1.4 s,
  `014_rockabye16` 0.54 / 1.0 s, both ends 30–60 dB below RMS, first/last samples within ±56 LSB of zero → they
  loop as "song, breath, song". `001_heartbeat` (3.48 s, ends 23–31 dB below RMS) and
  `009_birdschorus16` (0.75 / 0.86 s soft ends) likewise. `153_testcomplete16` is a one-shot chime.
- `Sleep_Sounds`: 77 of 128 seamless cuts (z ≤ 3) and 12 near-seamless (z ≤ 6), 32 with faded/silent ends (bowls, bells, alarms, chimes,
  breathing cues = one-shots), and **7 with a measurable click at the seam**: Airplane (z 22, also clipped),
  FanNoise (z 18), Calm_Ocean (9), Sand_Storm (8), Lazy_River (8), Rain_On_Metal_Roof (7), Wind_City_Park (6).
  `BreathingWithLightnocount` contains 7.6 s of digital silence (intentional pause).

## 5. Stereo files (M, rendering = I)

- L/R correlation in Sleep_Sounds: median 0.67, 10th percentile −0.1, minimum **−0.70**. A mono fold-down
  (L+R)/2 loses 0.8 dB at the median, > 3.5 dB for one file in ten, and **5.6–8.2 dB for the singing bowls**
  (Medium −8.2, Big −7.2, Quiet −6.2, Forged −5.6), Arctic_Wind −5.7, Pink_Noise_20121220 −5.0.
  17 files are effectively dual-mono (corr ≥ 0.99), including the 2024 brown noise (L = R exactly).
- Stock rendering: the firmware switches I2S to 2 slots for stereo files ("Render Channels: 1 → 2") and for mono
  files writes the **right slot only** (`audio-init.md`). The amp is a single-channel part with no register
  control, so it must be strapped to the right slot; **a stereo file is therefore most likely heard as its right
  channel alone** (I — not measured). That is why the tables give "right ch. only" loudness. If the amp instead
  summed L+R the anti-phase files above would nearly cancel.
- The stereo base gain (64 %) is 2.1 dB above the mono one (50 %) (M); whether that compensates for something in
  the render path is unknown.

## 6. Firmware per-track scale × file level

Rule recovered from the firmware (M, static read of the decoder task; matches all seven values in the debug log):

```
scale = (channels == 1 ? 50 : 64) %          # 0x40114228 / 0x401143e6
if basename in table: scale = scale * pct / 100
    Thunderstorm_20210412.wav 70   004_dryerclothes16.wav 70   001_heartbeat.wav 55   003_pinknoise16.wav 50
sample rate must be <= 44100 ("Unsupported sample rate"), channels <= 2
```

| Track | Scale | From log |
|---|---|---|
| any mono file (all `Rest_Sounds/WAV`) | 50 % (−6.0 dB) | twinkle 50 %, brahms 50 % ✔ |
| any stereo file | 64 % (−3.9 dB) | Calm_Sea, Forest_Lake, RIOT_BrownNoise 64 % ✔ |
| `003_pinknoise16.wav` | 25 % (−12.0 dB) | 25 % ✔ |
| `004_dryerclothes16.wav` | 35 % (−9.1 dB) | not in log |
| `001_heartbeat.wav` | 27 % (−11.4 dB) | not in log |
| `Thunderstorm_20210412.wav` | 44 % (−7.0 dB) | 44 % ✔ |

That the percentage is a linear amplitude factor is inferred. On top of it sits the user volume (0–65535; the
log shows 13000 ≈ 20 %, the factory routines use 32767 = 50 %) through a curve that was not decoded.

Effective level at full user volume = file level + 20·log10(scale) — the last two columns of the table in §3 (M
for the arithmetic, I for linearity):

- Built-ins: **−18.6 … −31.2 LUFS, median −24.2**; the four overrides pull exactly the loudest/bassiest files
  into line (pink −11.2 → −23.2, dryer −15.1 → −24.2, heartbeat → −30.4 LUFS but it is all bass, Thunderstorm
  −19.1 → −26.2). Peaks: **−6.0 dBFS** for every normal mono track, −9 … −12 dBFS for the overridden ones.
- App-listed Sleep_Sounds (right channel): −21 … −39 LUFS, median −25; all 128: median −24.8, 10–90 % −31.4 … −16.1.
  Peaks ≤ −3.9 dBFS.
- So the de-facto design target is **≈ −24 LUFS with ≥ 6 dB of digital headroom at maximum volume.** For
  comparison our own prepared files measure −23.1 LUFS / −5.2 dBFS (`bunnies_clean.flac`) and −23.6 / −3.2
  (`goldilocks_three_bears.flac`): the recipe judged "perfect" by ear sits right on the stock target.

## 7. Sample rates (M)

| Rate | Files |
|---|---|
| **8000 Hz** (untested by us) | `Rest_Sounds/WAV/001_heartbeat.wav` (+ µ-law twin) — **in our `Sound` select as "Heartbeat"** |
| **16000 Hz** (untested by us) | `Rest_Sounds/WAV/009_birdschorus16.wav` — **in our select as "Birds"**; `Rest_Sounds/WAV/153_testcomplete16.wav` (+ µ-law twins) |
| 32000 Hz (verified) | `Rest_Sounds/WAV/` 002, 003, 004, 005, 006, 007, 010, 011, 013, 014 and the four `_zero_len` placeholders (+ 10 µ-law twins); `Restore_Sounds/GentleNight_20191120.mp3` |
| **44100 Hz (plays at half speed on our firmware)** | **all 128 `Sleep_Sounds/*.wav`**; `Downloaded/Forest_Lake_20220214.wav`; `Downloaded/RIOT_BrownNoise_CGV3_20240115.wav`; `/.tmpwav`; **all 134 `RestMini_Sounds/*.mp3`**; 295 of 340 `Restore_Sounds` (286 stereo MP3, 5 mono MP3, 4 AAC) |
| 48000 Hz (verified; the *stock* firmware rejects it) | 44 `Restore_Sounds` MP3s (36 stereo, 8 mono) — listed in the appendix table as "48k" |

Totals: 8 k ×1 WAV, 16 k ×2, 32 k ×14 WAV + 1 MP3, 44.1 k ×131 WAV + 429 MP3/AAC, 48 k ×44 MP3 (plus 13 µ-law raws).
The 44.1 kHz bug therefore blocks every track on the card except the built-in twelve, and the stock firmware's own
initial I2S rate is 44100.

## Files affected by unreadable sectors

- `Downloaded/RIOT_BrownNoise_CGV3_20240115.wav`: **229,376 of 1,057,664 bytes unreadable** (file offsets
  348160–364544 and 446464–659456; fragmented file) → zero-filled, audible as 0.09 s and **1.21 s of silence at
  1.97 s and 2.53–3.74 s** of a 6.0 s loop. Its numbers in the tables are contaminated; the intact parts measure
  RMS −19.4/−19.9 dBFS, −21.0/−21.5 LUFS (right ch.), peak −7.3 dBFS. Do not use the clone's copy as a sound.
- `/.tmpwav` and everything else: no unreadable bytes (the other bad ranges fall on `RDL_data.ini` / free space).
- Not sector-related but broken: `Restore_Sounds/A_Zen_Flight_20200211.mp3` (see §1).

## Recommendations

### Firmware (`hatch_sd.h`, `hatch-rest.yaml`)

1. **Add the stock gain table to the SD player** (multiply samples before `spk->play`): 0.50 for the built-ins,
   0.25 White Noise, 0.35 Dryer, 0.27 Heartbeat; 0.64 (0.44 Thunderstorm) for Sleep_Sounds once they play. This
   reproduces Hatch's level matching (≈ −24 LUFS, peak ≤ −6 dBFS) and makes SD tracks and prepared streams
   (−23 LUFS) equally loud at the same volume setting. Today White Noise is ~12 dB louder than the lullabies.
2. **Volume:** with the table in place 100 % equals the stock maximum, so no extra cap is needed; keep
   `volume_initial: 40%` (stock routines default to 50 % of their scale, the unit was found at ~20 %). Until the
   table exists, treat ~50 % as the stock-equivalent maximum for SD tracks.
3. **Sample rates:** test 8 kHz and 16 kHz now (Heartbeat, Birds). If either misbehaves like 44.1 kHz, have the
   player upsample by sample repetition/linear interpolation ×4 / ×2 to 32 kHz (both are integer ratios) instead
   of reconfiguring I2S. Fixing 44.1 kHz unlocks 131 WAVs; until then nothing outside the built-in twelve is
   usable without resampling onto a new card.
4. **Stereo WAVs:** take **one channel (right)**, never (L+R)/2 — 10 % of the set loses > 3.5 dB and the
   singing bowls up to 8 dB in a fold-down.
5. **Looping:** keep the hard rewind — it is what the stock files are cut for. Add the stock ramps at
   start/stop/track change (**≈ 400 ms in, ≈ 600 ms out**) to avoid clicks when a noise loop starts mid-waveform.
   Optional: a 2-pole ~100 Hz high-pass (and DC block) in the player, since pink noise, ocean and wind put a
   large part of their energy below what the driver can reproduce and Ocean carries a 768 LSB DC offset.
6. The RIFF parser must keep honouring the `data` chunk length (92 WAVs have trailing chunks) and skipping
   pre-`data` chunks (24 files) — it does.

### `scripts/prep-audio.sh`

- **Keep the recipe; make the level deterministic.** Target **−23 LUFS integrated, sample peak ≤ −5 dBFS**
  (what the current chain happened to produce and what stock delivers). E.g. replace `volume=-3dB` with
  `loudnorm=I=-23:TP=-5:LRA=11` (two-pass for music) and keep `alimiter=limit=0.56` (−5 dBFS) as a safety net;
  the present `limit=0.7` allows −3.1 dBFS, 3 dB above anything stock sends to the amp.
- **High-pass: keep 150 Hz, 2-pole** for music/speech. Hatch's own recent masters use ~100 Hz (2024 noise) to
  ~200 Hz (2022 nature) and their narration MP3s roll off at 130–140 Hz; 150 Hz is in the middle. For bass-defined
  content (heartbeat, brown noise) use 80–100 Hz instead, otherwise the sound disappears. Add `dcshift`/a DC
  block implicitly via the high-pass (already the case).
- **Sample rate: 48 kHz or 32 kHz, 16-bit, mono** — unchanged. 32 kHz is what Hatch chose for the built-ins and
  loses nothing this speaker reproduces; never 44.1 kHz until the bug is fixed.
- **Mono fold-down:** check correlation first; for wide/anti-phase sources use one channel
  (`pan=mono|c0=c1`) instead of `0.5*c0+0.5*c1`.
- **Loop preparation:** for steady textures cut the file at any point after trimming fades — no crossfade is needed
  if the texture is stationary (stock seams are plain cuts with z ≤ 2.6). For non-stationary material (waves,
  birdsong) use an equal-power crossfade of the tail into the head of **0.5–1 s** (2 s for slow ocean swells) and
  verify with `analyze-audio.py` that `seam_jump_z` ≤ 3 and `seam_spec_dist_db` ≈ `inner_spec_dist_db`. For
  songs, do as stock: **fade-in ≈ 0.25–0.5 s, fade-out 1–2.5 s**, end on silence and let it repeat. Loop lengths
  in the stock set: 7.7 s (dryer) to 78 s; 20–60 s is typical.

### `Sound` select

- **Keep:** Water, White Noise, Ocean, Rain, Wind, Crickets, Dryer, Brahms, Twinkle, Rock-a-bye (all 32 kHz mono,
  clean, seamless or properly faded). Rain is the quietest (−25 LUFS, crest 28 dB) and Crickets is a pure
  8.5–14 kHz sound — both are as Hatch shipped them.
- **Verify before trusting:** Heartbeat (8 kHz) and Birds (16 kHz) — untested rates; drop them from the select if
  they play at the wrong speed until the player resamples.
- **Add when 44.1 kHz works (the app's own list):** Calm_Sea, Forest_Lake_20191220 (or the cleaner 2022 master
  in `Downloaded/`), Thunderstorm (at 44 %), Crashing_Ocean_Waves, Industrial_Vacuum_Cleaner, Morning_Birds,
  Campfire_Lake_2 and Steady_Rain (both very quiet, −34 LUFS — need +8…10 dB), Brown Noise via a re-downloaded
  `RIOT_BrownNoise_CGV3_20240115.wav`.
- **Do not add:** `Brown_Noise_2_20210412` (infrasonic; blacklisted by Hatch), the damaged clone copy of
  `RIOT_BrownNoise_CGV3`, `FanNoise_20191122` unless its seam click is fixed, and the heavily clipped files
  (Airplane, AC_Fan, Heartbeat_75/90/105, Mom_Heartbeat, Sea_Wind, Low/Forged singing bowls, Zen_Alarm).

## Per-file tables (M)

Columns: sample peak; RMS; integrated loudness of the file as stored and, for stereo, of the right channel alone;
lowest significant content (−3 / −10 dB below the strongest low-frequency third-octave; `<20` = none found);
HF edge (highest frequency above the 16-bit noise floor; ≈ Nyquist means full band); loop-seam verdict;
notes (`clip pairs` = adjacent full-scale samples, `corr` = L/R correlation, `zeros` = longest digital silence).

### Rest_Sounds/WAV

| File | Format | Dur s | Peak dBFS | RMS dBFS | LUFS (file / R-only) | Low end −3 / −10 dB Hz | HF edge kHz | Loop seam | Notes |
|---|---|---|---|---|---|---|---|---|---|
| `Rest_Sounds/WAV/001_heartbeat.wav` | PCM16 8k mono | 3.5 | -0.1 | -17.6 | -19.0 | 47 / 39 | 3.9 | faded ends |  |
| `Rest_Sounds/WAV/002_waterstreamsmallclose16.wav` | PCM16 32k mono | 55.7 | -0.0 | -21.9 | -20.3 | 477 / 348 | 15.9 | seamless cut |  |
| `Rest_Sounds/WAV/003_pinknoise16.wav` | PCM16 32k mono | 21.9 | -0.0 | -11.3 | -11.2 | <20 / <20 | 15.9 | seamless cut |  |
| `Rest_Sounds/WAV/004_dryerclothes16.wav` | PCM16 32k mono | 7.7 | 0.0 | -14.3 | -15.1 | 160 / 51 | 15.9 | seamless cut |  |
| `Rest_Sounds/WAV/005_oceanwaves16.wav` | PCM16 32k mono | 55.2 | -0.0 | -13.9 | -16.0 | <20 / <20 | 15.9 | seamless cut |  |
| `Rest_Sounds/WAV/006_wind16.wav` | PCM16 32k mono | 36.5 | -0.0 | -15.3 | -18.4 | 8 / 4 | 15.9 | seamless cut |  |
| `Rest_Sounds/WAV/007_rain16.wav` | PCM16 32k mono | 40.2 | -0.2 | -28.1 | -25.2 | 559 / 207 | 15.9 | seamless cut |  |
| `Rest_Sounds/WAV/008_zero_len.wav` | pcm_s16le 32000 | 0 | | | | | | | header-only WAV (data chunk empty) |
| `Rest_Sounds/WAV/009_birdschorus16.wav` | PCM16 16k mono | 77.2 | -0.0 | -16.2 | -12.6 | <20 / <20 | 7.9 | seamless cut |  |
| `Rest_Sounds/WAV/010_crickets16.wav` | PCM16 32k mono | 77.2 | -0.0 | -17.8 | -14.4 | 898 / 742 | 15.9 | seamless cut |  |
| `Rest_Sounds/WAV/011_brahms16.wav` | PCM16 32k mono | 54.0 | -0.0 | -23.0 | -20.0 | 488 / 484 | 15.9 | faded ends |  |
| `Rest_Sounds/WAV/012_zero_len.wav` | pcm_s16le 32000 | 0 | | | | | | | header-only WAV (data chunk empty) |
| `Rest_Sounds/WAV/013_twinkle16.wav` | PCM16 32k mono | 41.2 | -0.0 | -17.5 | -15.8 | 461 / 203 | 15.9 | faded ends |  |
| `Rest_Sounds/WAV/014_rockabye16.wav` | PCM16 32k mono | 77.7 | -0.0 | -23.4 | -21.5 | 363 / 359 | 15.9 | faded ends |  |
| `Rest_Sounds/WAV/015_zero_len.wav` | pcm_s16le 32000 | 0 | | | | | | | header-only WAV (data chunk empty) |
| `Rest_Sounds/WAV/153_testcomplete16.wav` | PCM16 16k mono | 1.0 | -0.0 | -15.8 | -12.8 | 223 / 207 | 7.9 | faded ends |  |
| `Rest_Sounds/WAV/999_zero_len.wav` | pcm_s16le 32000 | 0 | | | | | | | header-only WAV (data chunk empty) |

### Rest_Sounds/BIN (µ-law twins)

| File | Format | Dur s | Peak dBFS | RMS dBFS | LUFS (file / R-only) | Low end −3 / −10 dB Hz | HF edge kHz | Loop seam | Notes |
|---|---|---|---|---|---|---|---|---|---|
| `Rest_Sounds/BIN/001_heartbeat___8000` | raw µ-law 8k mono | 3.5 | -0.2 | -17.6 | -19.0 | 47 / 39 | 3.9 | faded ends |  |
| `Rest_Sounds/BIN/002_waterstreamsmallclose16___32000` | raw µ-law 32k mono | 55.7 | -0.2 | -21.9 | -20.3 | 477 / 348 | 15.9 | seamless cut |  |
| `Rest_Sounds/BIN/003_pinknoise16___32000` | raw µ-law 32k mono | 21.9 | -0.2 | -11.3 | -11.2 | <20 / <20 | 15.9 | seamless cut |  |
| `Rest_Sounds/BIN/004_dryerclothes16___32000` | raw µ-law 32k mono | 7.7 | -0.2 | -14.3 | -15.1 | 160 / 51 | 15.9 | seamless cut |  |
| `Rest_Sounds/BIN/005_oceanwaves16___32000` | raw µ-law 32k mono | 55.2 | -0.2 | -13.9 | -16.0 | <20 / <20 | 15.9 | seamless cut |  |
| `Rest_Sounds/BIN/006_wind16___32000` | raw µ-law 32k mono | 36.5 | -0.2 | -15.3 | -18.4 | 8 / 4 | 15.9 | seamless cut |  |
| `Rest_Sounds/BIN/007_rain16___32000` | raw µ-law 32k mono | 40.2 | -0.2 | -28.1 | -25.2 | 559 / 207 | 15.9 | seamless cut |  |
| `Rest_Sounds/BIN/009_birdschorus16___16000` | raw µ-law 16k mono | 77.2 | -0.2 | -16.2 | -12.7 | <20 / <20 | 7.9 | seamless cut |  |
| `Rest_Sounds/BIN/010_crickets16___32000` | raw µ-law 32k mono | 77.2 | -0.2 | -17.8 | -14.4 | 852 / <20 | 15.9 | seamless cut |  |
| `Rest_Sounds/BIN/011_brahms16___32000` | raw µ-law 32k mono | 54.0 | -0.2 | -23.0 | -20.0 | 488 / 484 | 15.9 | faded ends |  |
| `Rest_Sounds/BIN/013_twinkle16___32000` | raw µ-law 32k mono | 41.2 | -0.2 | -17.5 | -15.8 | 461 / 203 | 15.9 | faded ends |  |
| `Rest_Sounds/BIN/014_rockabye16___32000` | raw µ-law 32k mono | 77.7 | -0.2 | -23.4 | -21.5 | 363 / 359 | 15.9 | faded ends |  |
| `Rest_Sounds/BIN/153_testcomplete16___16000` | raw µ-law 16k mono | 1.0 | -0.2 | -15.8 | -12.8 | 223 / 207 | 7.9 | faded ends |  |

### Downloaded and /.tmpwav

| File | Format | Dur s | Peak dBFS | RMS dBFS | LUFS (file / R-only) | Low end −3 / −10 dB Hz | HF edge kHz | Loop seam | Notes |
|---|---|---|---|---|---|---|---|---|---|
| `.tmpwav` | PCM16 44.1k st | 41.7 | -4.2 | -35.5 | -31.2 / -34.8 | 280 / 167 | 21.9 | seamless cut | corr 0.68 |
| `Downloaded/Forest_Lake_20220214.wav` | PCM16 44.1k st | 178.0 | -6.5 | -31.6 | -26.0 / -29.0 | 221 / 188 | 21.9 | seamless cut | corr 0.55 |
| `Downloaded/RIOT_BrownNoise_CGV3_20240115.wav` | PCM16 44.1k st | 6.0 | -7.3 | -20.7 | -18.6 / -21.6 | 70 / 43 | 21.9 | seamless cut | **229376 B unreadable**; corr 1.00; zeros 1.21s@2.5 |
| `Downloaded/noSound.wav` |   | 0 | | | | | | | empty file (0 bytes) |

### Sleep_Sounds

| File | Format | Dur s | Peak dBFS | RMS dBFS | LUFS (file / R-only) | Low end −3 / −10 dB Hz | HF edge kHz | Loop seam | Notes |
|---|---|---|---|---|---|---|---|---|---|
| `Sleep_Sounds/AC_Fan_20191220.wav` | PCM16 44.1k st | 24.8 | 0.0 | -8.1 | -8.7 / -11.7 | 22 / 5 | 21.9 | seamless cut | clip pairs 15453; corr 1.00 |
| `Sleep_Sounds/Airplane_20191220.wav` | PCM16 44.1k st | 11.4 | 0.0 | -3.3 | -2.1 / -4.9 | 43 / 32 | 21.9 | click (z=22) | clip pairs 145153; corr 0.58 |
| `Sleep_Sounds/Airplane_Cabin_20191220.wav` | PCM16 44.1k st | 44.3 | 0.0 | -9.0 | -7.7 / -10.7 | 43 / 32 | 21.9 | faded ends | clip pairs 13062; corr 0.89 |
| `Sleep_Sounds/AlarmBeep_20191122.wav` | PCM16 44.1k st | 9.7 | -0.2 | -26.4 | -20.0 / -21.7 | 910 / 646 | 21.9 | faded ends | corr 0.14; zeros 0.20s@4.6 |
| `Sleep_Sounds/AlarmRing_20191122.wav` | PCM16 44.1k st | 4.2 | 0.0 | -10.9 | -4.5 / -7.5 | 22 / 5 | 21.9 | seamless cut | L=R |
| `Sleep_Sounds/AlarmSignal_20191122.wav` | PCM16 44.1k st | 9.0 | -3.2 | -12.5 | -8.2 / -11.2 | 581 / 576 | 21.9 | faded ends | corr 0.97 |
| `Sleep_Sounds/Arctic_Wind_20191220.wav` | PCM16 44.1k st | 20.9 | -6.0 | -20.8 | -18.4 / -20.9 | 307 / 199 | 14.9 | seamless cut | corr -0.46 |
| `Sleep_Sounds/Bamboo_Wind_Chimes_20191220.wav` | PCM16 44.1k st | 68.3 | -5.0 | -33.8 | -29.5 / -31.6 | 872 / 818 | 14.9 | faded ends | corr 0.65 |
| `Sleep_Sounds/Beach_20191223.wav` | PCM16 44.1k st | 70.0 | -2.9 | -24.3 | -21.6 / -24.7 | 5 / <20 | 21.9 | seamless cut | corr 0.09 |
| `Sleep_Sounds/Beach_Ambience_20191223.wav` | PCM16 44.1k st | 180.0 | 0.0 | -23.1 | -20.6 / -23.7 | 22 / 11 | 21.9 | seamless cut | clip pairs 48; corr 0.67 |
| `Sleep_Sounds/Bells_20191122.wav` | PCM16 44.1k st | 31.5 | -1.8 | -20.9 | -14.3 / -16.4 | 11 / <20 | 21.9 | faded ends | corr 0.45 |
| `Sleep_Sounds/Big_Singing_Bowl_20191220.wav` | PCM16 44.1k st | 19.4 | 0.0 | -11.2 | -7.7 / -8.9 | 167 / 167 | 21.9 | faded ends | clip pairs 1853; corr -0.65 |
| `Sleep_Sounds/Big_Singing_Bowl_20200115.wav` | PCM16 44.1k st | 19.4 | -3.5 | -18.2 | -14.7 / -15.9 | 167 / 167 | 21.0 | faded ends | corr -0.65 |
| `Sleep_Sounds/BirdsChirping_20191122.wav` | PCM16 44.1k st | 25.0 | 0.0 | -24.0 | -17.0 / -18.3 | 22 / 11 | 14.9 | seamless cut | corr -0.10 |
| `Sleep_Sounds/Birds_City_Park_20191220.wav` | PCM16 44.1k st | 40.0 | -0.3 | -24.8 | -17.7 / -20.0 | 32 / 16 | 21.9 | seamless cut | corr -0.33 |
| `Sleep_Sounds/Blizzard_20191220.wav` | PCM16 44.1k st | 56.2 | -5.6 | -21.2 | -18.9 / -21.9 | 253 / 92 | 21.6 | seamless cut | corr 0.68 |
| `Sleep_Sounds/BreathewlightInhale_20201201.wav` | PCM16 44.1k st | 0.7 | -2.2 | -16.7 | -14.7 / -17.7 | 108 / 92 | 21.8 | faded ends | corr 1.00; zeros 0.17s@0.5 |
| `Sleep_Sounds/Breathewlightexhale_20201201.wav` | PCM16 44.1k st | 0.8 | -3.2 | -18.6 | -15.1 / -18.1 | 113 / 97 | 21.9 | faded ends | corr 0.98; zeros 0.17s@0.6 |
| `Sleep_Sounds/Breathewlightpause_20201201.wav` | PCM16 44.1k st | 1.0 | -3.9 | -21.2 | -17.9 / -20.9 | 92 / 86 | 21.9 | faded ends | corr 0.99; zeros 0.12s@0.0 |
| `Sleep_Sounds/BreathingWithLightCount_20201201.wav` | PCM16 44.1k st | 15.0 | -0.2 | -19.9 | -16.4 / -19.4 | 92 / 86 | 21.9 | faded ends | corr 0.99; zeros 0.49s@10.1 |
| `Sleep_Sounds/BreathingWithLightnocount_20201201.wav` | PCM16 44.1k st | 17.4 | -2.2 | -27.1 | -16.8 / -19.8 | 102 / 92 | 21.9 | faded ends | corr 0.99; zeros 7.56s@9.9 |
| `Sleep_Sounds/Brown_Noise_20191220.wav` | PCM16 44.1k st | 6.9 | -5.0 | -17.9 | -15.1 / -18.1 | 92 / 38 | 21.9 | seamless cut | corr 1.00 |
| `Sleep_Sounds/Brown_Noise_2_20210412.wav` | PCM16 44.1k st | 10.0 | -0.1 | -10.1 | -19.9 / -22.9 | <20 / <20 | 21.9 | seamless cut | corr -0.08 |
| `Sleep_Sounds/Calm_Ocean_20191220.wav` | PCM16 44.1k st | 26.9 | -0.0 | -17.1 | -14.9 / -18.0 | 38 / 5 | 21.9 | click (z=9) | corr 0.61 |
| `Sleep_Sounds/Calm_Sea_20191220.wav` | PCM16 44.1k st | 30.2 | -0.0 | -21.3 | -17.0 / -20.6 | 140 / 97 | 21.9 | seamless cut | corr 0.84 |
| `Sleep_Sounds/Campfire_20191220.wav` | PCM16 44.1k st | 104.0 | -2.8 | -27.0 | -21.3 / -22.4 | 113 / 70 | 21.9 | seamless cut | corr 0.04 |
| `Sleep_Sounds/Campfire_Lake_2_20210412.wav` | PCM16 44.1k st | 33.9 | -3.7 | -34.0 | -30.6 / -33.7 | 5 / <20 | 21.9 | seamless cut | corr 0.89 |
| `Sleep_Sounds/CartoonBird_20191122.wav` | PCM16 44.1k st | 6.6 | -5.3 | -24.9 | -16.4 / -20.4 | <20 / <20 | 15.4 | faded ends | corr 0.85 |
| `Sleep_Sounds/Cascading_Waterfalls_20191220.wav` | PCM16 44.1k st | 10.2 | -5.3 | -19.4 | -14.3 / -17.4 | 124 / 43 | 21.9 | seamless cut | corr 0.71 |
| `Sleep_Sounds/ChimesA_20191122.wav` | PCM16 44.1k st | 6.2 | 0.0 | -20.9 | -12.6 / -14.9 | <20 / <20 | 21.9 | faded ends | clip pairs 3; corr 0.67 |
| `Sleep_Sounds/ChimesB_20191122.wav` | PCM16 44.1k st | 9.2 | 0.0 | -21.2 | -12.6 / -15.7 | <20 / <20 | 21.9 | faded ends | clip pairs 5; corr 0.69 |
| `Sleep_Sounds/Chinese_Bell_20191220.wav` | PCM16 44.1k st | 10.0 | 0.0 | -23.5 | -11.9 / -13.4 | 140 / 70 | 21.9 | faded ends | corr 0.55 |
| `Sleep_Sounds/Crashing_Ocean_Waves_20210412.wav` | PCM16 44.1k st | 45.0 | -10.9 | -27.2 | -23.9 / -27.0 | 75 / <20 | 21.9 | seamless cut | corr 0.84 |
| `Sleep_Sounds/Crowd_20200303.wav` | PCM16 44.1k st | 36.4 | -13.2 | -30.6 | -28.1 / -31.1 | 183 / 113 | 21.9 | seamless cut | corr 0.48 |
| `Sleep_Sounds/Dishwasher_20191220.wav` | PCM16 44.1k st | 180.0 | -2.5 | -17.9 | -16.1 / -19.0 | 48 / 43 | 21.9 | seamless cut | corr 0.81 |
| `Sleep_Sounds/EternalSpace_20191122.wav` | PCM16 44.1k st | 5.3 | -1.9 | -14.0 | -12.6 / -15.4 | 54 / 48 | 21.9 | seamless cut | corr 0.25 |
| `Sleep_Sounds/EthnicAtmosphere_20191122.wav` | PCM16 44.1k st | 37.3 | 0.0 | -10.9 | -8.3 / -11.3 | 135 / 129 | 21.9 | faded ends | clip pairs 8420; corr 0.99 |
| `Sleep_Sounds/FanNoise_20191122.wav` | PCM16 44.1k st | 8.8 | -4.6 | -16.2 | -14.5 / -17.2 | 86 / 70 | 21.9 | click (z=18) | corr 0.84 |
| `Sleep_Sounds/Fan_20191223.wav` | PCM16 44.1k st | 103.7 | -8.8 | -23.5 | -20.7 / -22.9 | 32 / 22 | 21.9 | faded ends | corr 0.65 |
| `Sleep_Sounds/Fireplace_20191220.wav` | PCM16 44.1k st | 31.7 | 0.0 | -30.8 | -25.6 / -28.7 | 38 / 27 | 21.9 | seamless cut | clip pairs 135; corr 1.00 |
| `Sleep_Sounds/Fireplace_20200303.wav` | PCM16 44.1k st | 31.4 | 0.0 | -30.8 | -25.7 / -28.7 | 38 / 27 | 21.9 | seamless cut | clip pairs 59; corr 1.00 |
| `Sleep_Sounds/Forest_Ambience _20210412.wav` | PCM16 44.1k st | 33.1 | -22.2 | -38.8 | -35.9 / -39.5 | 108 / <20 | 21.9 | near-seamless | corr 0.67 |
| `Sleep_Sounds/Forest_Lake_20191220.wav` | PCM16 44.1k st | 178.2 | 0.0 | -24.9 | -18.0 / -20.9 | 296 / 210 | 21.9 | seamless cut | clip pairs 43; corr 0.69 |
| `Sleep_Sounds/Forest_Rain_20191220.wav` | PCM16 44.1k st | 26.3 | -0.2 | -25.9 | -20.2 / -22.6 | 409 / 43 | 21.9 | seamless cut | corr 0.53 |
| `Sleep_Sounds/Forest_Song_20191220.wav` | PCM16 44.1k st | 16.5 | 0.0 | -18.1 | -9.6 / -12.6 | 65 / 43 | 21.9 | seamless cut | clip pairs 11; corr 0.67 |
| `Sleep_Sounds/Forest_Waterfall_20191220.wav` | PCM16 44.1k st | 30.2 | -3.7 | -28.3 | -22.8 / -25.9 | 614 / 264 | 21.9 | near-seamless | corr 0.66 |
| `Sleep_Sounds/Forged_Singing_Bowl_20191220.wav` | PCM16 44.1k st | 19.0 | 0.0 | -9.8 | -6.1 / -6.7 | 167 / 167 | 21.9 | faded ends | clip pairs 21596; corr -0.58 |
| `Sleep_Sounds/Frozen_Rain_20191220.wav` | PCM16 44.1k st | 28.0 | 0.0 | -19.7 | -13.4 / -16.4 | 339 / 161 | 21.9 | seamless cut | clip pairs 150; corr 1.00 |
| `Sleep_Sounds/Hair_Dryer_20191220.wav` | PCM16 44.1k st | 6.0 | -14.3 | -27.1 | -23.4 / -26.4 | 651 / 479 | 21.9 | seamless cut | corr 0.98 |
| `Sleep_Sounds/Hair_Dryer_2_20210412.wav` | PCM16 44.1k st | 14.7 | -6.2 | -20.3 | -15.0 / -18.0 | 786 / 668 | 21.9 | seamless cut | corr 1.00 |
| `Sleep_Sounds/Heartbeat_105_20191220.wav` | PCM16 44.1k st | 22.8 | 0.0 | -10.2 | -9.5 / -12.7 | 43 / 38 | 21.9 | seamless cut | clip pairs 56046; corr 0.98 |
| `Sleep_Sounds/Heartbeat_75_20191220.wav` | PCM16 44.1k st | 25.6 | 0.0 | -10.6 | -9.5 / -12.2 | 43 / 38 | 21.9 | seamless cut | clip pairs 58903; corr 0.98 |
| `Sleep_Sounds/Heartbeat_90_20191220.wav` | PCM16 44.1k st | 24.0 | 0.0 | -9.9 | -9.1 / -12.2 | 43 / 38 | 21.9 | seamless cut | clip pairs 66155; corr 0.97 |
| `Sleep_Sounds/Heartbeat_Blood_Pumping_20210412.wav` | PCM16 44.1k st | 43.9 | -3.1 | -17.5 | -19.1 / -22.1 | 16 / 11 | 6.5 | faded ends | corr 1.00 |
| `Sleep_Sounds/Heavy_Rain_20191220.wav` | PCM16 44.1k st | 21.0 | -6.2 | -24.7 | -20.5 / -23.4 | 242 / 118 | 20.2 | seamless cut | corr 0.13 |
| `Sleep_Sounds/Highway_20191220.wav` | PCM16 44.1k st | 58.9 | -1.3 | -18.6 | -15.9 / -19.2 | 54 / 27 | 21.6 | near-seamless | corr 0.54 |
| `Sleep_Sounds/Industrial_Vacuum_Cleaner_20191220.wav` | PCM16 44.1k st | 31.6 | -6.1 | -21.8 | -18.0 / -19.9 | 366 / 215 | 20.6 | seamless cut | corr 0.61 |
| `Sleep_Sounds/Inside_Train_20210412.wav` | PCM16 44.1k st | 47.3 | -3.1 | -26.9 | -23.9 / -27.3 | 178 / 54 | 21.9 | seamless cut | corr 0.67 |
| `Sleep_Sounds/Isolated_Thunder_20210412.wav` | PCM16 44.1k st | 17.1 | -3.0 | -28.0 | -24.1 / -26.3 | 129 / 65 | 21.9 | near-seamless | corr 0.91 |
| `Sleep_Sounds/Large_Bamboo_Wind_Chimes_20191220.wav` | PCM16 44.1k st | 60.8 | -0.0 | -24.7 | -21.4 / -24.6 | 501 / 458 | 21.9 | faded ends | corr -0.05 |
| `Sleep_Sounds/Lazy_River_20191220.wav` | PCM16 44.1k st | 20.0 | -6.6 | -23.2 | -19.3 / -22.8 | 328 / 199 | 21.9 | click (z=8) | corr 0.67 |
| `Sleep_Sounds/Light_Rain_20191220.wav` | PCM16 44.1k st | 11.0 | -13.5 | -33.5 | -29.1 / -32.0 | 102 / 86 | 21.9 | seamless cut | corr 0.57 |
| `Sleep_Sounds/Loud_Fan_Noise_20191223.wav` | PCM16 44.1k st | 35.5 | -0.0 | -13.5 | -11.5 / -14.7 | 156 / 140 | 21.9 | seamless cut | corr 0.92 |
| `Sleep_Sounds/Low_Singing_Bowl_20191220.wav` | PCM16 44.1k st | 90.6 | 0.0 | -8.0 | -5.7 / -8.7 | 113 / 108 | 21.9 | faded ends | clip pairs 114370; corr 0.40 |
| `Sleep_Sounds/Meditation_Background_20191223.wav` | PCM16 44.1k st | 406.0 | 0.0 | -15.8 | -12.4 / -15.4 | 108 / 86 | 21.9 | seamless cut | clip pairs 11873; corr -0.03 |
| `Sleep_Sounds/Meditative_Flute_20191220.wav` | PCM16 44.1k st | 102.0 | -1.4 | -14.4 | -11.5 / -13.9 | 350 / 345 | 21.9 | faded ends | corr 0.89 |
| `Sleep_Sounds/Medium_Singing_Bowl_20191220.wav` | PCM16 44.1k st | 26.5 | 0.0 | -10.5 | -7.4 / -10.4 | 172 / 167 | 21.9 | faded ends | clip pairs 585; corr -0.70 |
| `Sleep_Sounds/Mid_Distance_Waves_20191223.wav` | PCM16 44.1k st | 110.0 | 0.0 | -21.8 | -18.0 / -21.1 | 113 / 22 | 21.9 | seamless cut | corr 0.90 |
| `Sleep_Sounds/Mighty_River_20191220.wav` | PCM16 44.1k st | 18.0 | -0.9 | -19.4 | -15.1 / -18.1 | 86 / 75 | 21.9 | seamless cut | corr 0.35 |
| `Sleep_Sounds/Mom_Heartbeat_20191122.wav` | PCM16 44.1k st | 8.0 | 0.0 | -9.5 | -9.3 / -12.4 | 43 / 22 | 21.9 | faded ends | clip pairs 20907; corr 1.00 |
| `Sleep_Sounds/Morning_Birds_20210412.wav` | PCM16 44.1k st | 36.5 | -3.8 | -24.7 | -18.6 / -21.2 | <20 / <20 | 21.9 | seamless cut | corr 0.11 |
| `Sleep_Sounds/Morning_River_20191220.wav` | PCM16 44.1k st | 30.8 | -1.7 | -26.0 | -22.2 / -25.0 | 447 / 377 | 21.9 | seamless cut | corr 0.82 |
| `Sleep_Sounds/Mountain_Alps_20191220.wav` | PCM16 44.1k st | 20.0 | -0.4 | -21.0 | -19.2 / -21.8 | <20 / <20 | 21.9 | seamless cut | corr -0.07 |
| `Sleep_Sounds/Mountain_Stream_20191220.wav` | PCM16 44.1k st | 20.0 | -9.8 | -22.2 | -18.9 / -21.9 | 129 / 5 | 21.9 | seamless cut | corr 0.02 |
| `Sleep_Sounds/Mountain_Waterfall_20191220.wav` | PCM16 44.1k st | 10.3 | -0.0 | -21.2 | -16.0 / -19.3 | 425 / 307 | 21.9 | seamless cut | corr 0.78 |
| `Sleep_Sounds/Night_Tranquility_20191220.wav` | PCM16 44.1k st | 54.9 | -6.5 | -25.7 | -19.4 / -21.8 | 635 / 328 | 21.9 | seamless cut | corr -0.15 |
| `Sleep_Sounds/Old_Clock_Chimes_20191220.wav` | PCM16 44.1k st | 28.0 | -0.0 | -19.5 | -14.8 / -18.5 | 334 / 328 | 21.9 | faded ends | corr 0.76; zeros 0.40s@27.6 |
| `Sleep_Sounds/Owl_20191122.wav` | PCM16 44.1k st | 8.3 | -9.2 | -23.4 | -17.3 / -20.2 | 684 / 657 | 4.9 | faded ends | corr 0.95 |
| `Sleep_Sounds/Pink_Noise_20121220.wav` | PCM16 44.1k st | 25.6 | -5.0 | -17.7 | -17.9 / -20.3 | 11 / 5 | 21.9 | seamless cut | corr -0.38 |
| `Sleep_Sounds/Pink_Noise_2_20191220.wav` | PCM16 44.1k st | 15.0 | -17.6 | -23.6 | -20.3 / -23.3 | <20 / <20 | 21.9 | seamless cut | corr -0.01 |
| `Sleep_Sounds/Pink_Noise_2_20210412.wav` | PCM16 44.1k st | 30.0 | -17.3 | -30.4 | -27.3 / -30.3 | <20 / <20 | 21.9 | seamless cut | corr -0.00 |
| `Sleep_Sounds/Quiet_Singing_Bowl_20191220.wav` | PCM16 44.1k st | 26.0 | -1.1 | -16.9 | -12.3 / -13.1 | 172 / 167 | 20.8 | faded ends | corr -0.70 |
| `Sleep_Sounds/Raging_Sea_20191220.wav` | PCM16 44.1k st | 20.4 | -1.1 | -19.0 | -20.3 / -23.1 | <20 / <20 | 21.9 | seamless cut | corr 0.15 |
| `Sleep_Sounds/Rain_Canvas_20191220.wav` | PCM16 44.1k st | 24.8 | 0.0 | -26.5 | -22.7 / -26.8 | 258 / 43 | 21.9 | seamless cut | clip pairs 3; corr 0.84 |
| `Sleep_Sounds/Rain_Car_20191220.wav` | PCM16 44.1k st | 93.1 | -3.4 | -19.6 | -19.7 / -24.1 | 97 / <20 | 21.9 | seamless cut | corr -0.15 |
| `Sleep_Sounds/Rain_Lake_20191220.wav` | PCM16 44.1k st | 16.4 | -0.1 | -20.8 | -16.1 / -18.8 | 748 / 398 | 21.9 | near-seamless | corr 0.85 |
| `Sleep_Sounds/Rain_Leaves_20191220.wav` | PCM16 44.1k st | 22.4 | 0.0 | -28.5 | -22.8 / -26.2 | 388 / <20 | 21.9 | seamless cut | clip pairs 15; corr 0.00 |
| `Sleep_Sounds/Rain_On_Metal_Roof_20210412.wav` | PCM16 44.1k st | 92.6 | -3.7 | -22.9 | -19.3 / -21.9 | 484 / 135 | 21.9 | click (z=7) | corr 0.63 |
| `Sleep_Sounds/Rain_Roof_20191220.wav` | PCM16 44.1k st | 93.1 | 0.0 | -22.0 | -18.2 / -21.1 | 22 / <20 | 21.9 | seamless cut | corr 0.31 |
| `Sleep_Sounds/Rainstorm_20191220.wav` | PCM16 44.1k st | 21.7 | -1.5 | -20.0 | -18.4 / -22.0 | 43 / 22 | 21.9 | seamless cut | corr 0.72 |
| `Sleep_Sounds/River_Creek_20191220.wav` | PCM16 44.1k st | 30.0 | -6.1 | -23.8 | -19.5 / -22.5 | 280 / 183 | 21.9 | seamless cut | L=R |
| `Sleep_Sounds/Sand_Storm_20191220.wav` | PCM16 44.1k st | 18.0 | -1.8 | -23.0 | -19.1 / -21.7 | 215 / 161 | 21.9 | click (z=8) | corr 0.64 |
| `Sleep_Sounds/SeaWaves_20191122.wav` | PCM16 44.1k st | 7.4 | -1.5 | -20.6 | -14.5 / -16.9 | 27 / <20 | 21.9 | seamless cut | corr 0.96 |
| `Sleep_Sounds/Sea_Wind_20191220.wav` | PCM16 44.1k st | 30.8 | 0.0 | -6.7 | -10.4 / -13.6 | 5 / <20 | 21.9 | seamless cut | clip pairs 44606; corr 0.17 |
| `Sleep_Sounds/Shower_20191220.wav` | PCM16 44.1k st | 12.1 | 0.0 | -17.4 | -11.1 / -13.9 | 307 / 215 | 21.9 | seamless cut | corr 1.00 |
| `Sleep_Sounds/Small_Waterfall_20191220.wav` | PCM16 44.1k st | 7.9 | -15.0 | -23.1 | -19.7 / -22.9 | 334 / 178 | 21.9 | near-seamless | corr -0.00 |
| `Sleep_Sounds/Snowstorm_20191220.wav` | PCM16 44.1k st | 15.0 | -1.9 | -17.8 | -15.5 / -18.4 | 210 / 81 | 21.9 | seamless cut | corr 0.78 |
| `Sleep_Sounds/Soft_White_Noise_20191220.wav` | PCM16 44.1k st | 10.0 | -9.5 | -20.5 | -15.0 / -18.0 | 27 / 22 | 21.9 | near-seamless | corr 0.24 |
| `Sleep_Sounds/Sparrows_Tweeting_20191220.wav` | PCM16 44.1k st | 8.9 | -5.1 | -25.5 | -18.9 / -22.6 | <20 / <20 | 21.9 | faded ends | corr 0.83 |
| `Sleep_Sounds/Spring_Rain_20191220.wav` | PCM16 44.1k st | 21.8 | -6.4 | -26.4 | -21.9 / -24.0 | 32 / 27 | 21.9 | seamless cut | corr 0.61 |
| `Sleep_Sounds/Steady_Rain_20210412.wav` | PCM16 44.1k st | 41.7 | -4.2 | -35.5 | -31.2 / -34.8 | 280 / 167 | 21.9 | seamless cut | corr 0.68 |
| `Sleep_Sounds/Summer_Night_20191220.wav` | PCM16 44.1k st | 18.8 | -1.0 | -17.5 | -11.2 / -16.7 | 350 / 248 | 21.9 | seamless cut | corr 0.16 |
| `Sleep_Sounds/Summer_Night_2_20191220.wav` | PCM16 44.1k st | 34.3 | -3.1 | -20.0 | -13.7 / -18.8 | 388 / 296 | 21.9 | seamless cut | corr 0.10 |
| `Sleep_Sounds/Sunny_Beach_20191220.wav` | PCM16 44.1k st | 31.0 | -5.1 | -23.0 | -20.0 / -23.4 | 81 / 16 | 21.9 | near-seamless | corr -0.12 |
| `Sleep_Sounds/Swamp_20191220.wav` | PCM16 44.1k st | 29.5 | -7.7 | -21.9 | -15.9 / -18.4 | 705 / 522 | 21.7 | seamless cut | corr 0.11 |
| `Sleep_Sounds/Thin_Singing_Bowl_20191220.wav` | PCM16 44.1k st | 23.5 | 0.0 | -27.2 | -21.6 / -24.6 | 436 / 436 | 21.9 | faded ends | clip pairs 114; corr -0.17; zeros 0.32s@23.2 |
| `Sleep_Sounds/Thunderstorm_20210412.wav` | PCM16 44.1k st | 28.7 | -3.3 | -19.8 | -16.2 / -19.1 | 108 / 59 | 21.9 | seamless cut | corr 0.82 |
| `Sleep_Sounds/Thunderstorm_Wind_20210412.wav` | PCM16 44.1k st | 50.6 | -5.0 | -26.1 | -23.3 / -27.5 | 54 / 27 | 21.9 | seamless cut | corr 0.44 |
| `Sleep_Sounds/Tibetan_Bells_20191220.wav` | PCM16 44.1k st | 8.0 | -0.0 | -26.7 | -18.8 / -24.6 | <20 / <20 | 21.9 | faded ends | clip pairs 2; corr 0.64 |
| `Sleep_Sounds/Tibetan_Singing_Bowl_20191220.wav` | PCM16 44.1k st | 31.9 | -1.4 | -26.2 | -21.2 / -28.5 | 355 / 355 | 4.2 | faded ends | corr 0.09 |
| `Sleep_Sounds/Tropical_Rain_20191220.wav` | PCM16 44.1k st | 6.0 | -10.7 | -25.0 | -20.2 / -23.8 | 522 / 167 | 16.2 | seamless cut | corr 1.00 |
| `Sleep_Sounds/Urban_Rain_20191220.wav` | PCM16 44.1k st | 98.7 | -0.0 | -24.5 | -19.2 / -22.5 | 27 / 22 | 21.9 | seamless cut | corr 0.13 |
| `Sleep_Sounds/Vacuum_20210412.wav` | PCM16 44.1k st | 25.0 | -8.7 | -27.0 | -23.2 / -26.1 | 544 / 199 | 21.9 | seamless cut | corr 0.85 |
| `Sleep_Sounds/Vacuum_Cleaner_20191220.wav` | PCM16 44.1k st | 24.4 | -11.2 | -21.7 | -17.7 / -20.1 | 237 / 231 | 21.9 | seamless cut | corr 0.36 |
| `Sleep_Sounds/Village_Birds_20191220.wav` | PCM16 44.1k st | 25.0 | 0.0 | -17.8 | -13.8 / -17.1 | 436 / 404 | 21.9 | near-seamless | clip pairs 166; corr 0.89 |
| `Sleep_Sounds/Warm_Winter_Night_20191220.wav` | PCM16 44.1k st | 93.6 | 0.0 | -19.6 | -18.4 / -21.0 | 16 / 11 | 21.9 | near-seamless | clip pairs 38; corr -0.04 |
| `Sleep_Sounds/Washer_20191220.wav` | PCM16 44.1k st | 89.0 | 0.0 | -16.6 | -14.7 / -17.7 | 70 / 48 | 21.9 | near-seamless | clip pairs 18; corr 1.00 |
| `Sleep_Sounds/Water_Seawaves_20191223.wav` | PCM16 44.1k st | 40.0 | -4.3 | -26.0 | -21.2 / -24.7 | 11 / <20 | 21.9 | seamless cut | corr 0.08 |
| `Sleep_Sounds/Water_Sprinkler_20191220.wav` | PCM16 44.1k st | 25.5 | -2.5 | -25.7 | -19.6 / -22.6 | 651 / 199 | 21.9 | seamless cut | corr 0.95 |
| `Sleep_Sounds/White_Noise_20191220.wav` | PCM16 44.1k st | 10.0 | -10.5 | -21.5 | -16.0 / -19.0 | 27 / 22 | 21.9 | near-seamless | corr 0.24 |
| `Sleep_Sounds/Wide_River_20191220.wav` | PCM16 44.1k st | 23.8 | -8.1 | -22.6 | -18.1 / -21.1 | 285 / 172 | 21.9 | seamless cut | corr 0.57 |
| `Sleep_Sounds/Wild_River_20191220.wav` | PCM16 44.1k st | 15.6 | -4.0 | -21.4 | -17.3 / -20.4 | 5 / <20 | 21.9 | seamless cut | corr 1.00 |
| `Sleep_Sounds/Wind_Chimes_20191220.wav` | PCM16 44.1k st | 31.0 | -12.1 | -34.2 | -29.1 / -32.5 | 102 / 81 | 21.9 | seamless cut | corr 0.44 |
| `Sleep_Sounds/Wind_City_Park_20191220.wav` | PCM16 44.1k st | 73.0 | 0.0 | -20.1 | -19.1 / -21.4 | 38 / <20 | 21.9 | click (z=6) | clip pairs 265; corr 0.46 |
| `Sleep_Sounds/Wind_Tent_20191220.wav` | PCM16 44.1k st | 55.0 | 0.0 | -26.5 | -23.4 / -26.4 | 43 / 27 | 21.9 | seamless cut | clip pairs 65; corr 0.81 |
| `Sleep_Sounds/WoodenWindChimes_20191122.wav` | PCM16 44.1k st | 8.3 | -2.0 | -31.7 | -25.1 / -28.6 | 786 / 619 | 21.8 | seamless cut | corr 0.89 |
| `Sleep_Sounds/Woodland_Birds_20191220.wav` | PCM16 44.1k st | 64.7 | -5.7 | -27.8 | -20.8 / -24.3 | 673 / 447 | 21.9 | seamless cut | corr 0.42 |
| `Sleep_Sounds/Zen_Alarm_20191220.wav` | PCM16 44.1k st | 118.2 | 0.0 | -10.2 | -8.5 / -11.8 | 70 / 48 | 21.9 | seamless cut | clip pairs 23788; corr 0.23 |

### Appendix: RestMini_Sounds (MP3; loop column not meaningful)

| File | Format | Dur s | Peak dBFS | RMS dBFS | LUFS (file / R-only) | Low end −3 / −10 dB Hz | HF edge kHz | Loop seam | Notes |
|---|---|---|---|---|---|---|---|---|---|
| `RestMini_Sounds/AfricanLullaby_20210218.mp3` | mp3 44.1k st 128k | 168.2 | -0.0 | -15.6 | -13.8 / -16.7 | 65 / 59 | 15.9 | faded ends | corr 0.85 |
| `RestMini_Sounds/AggravatinPapa_20210218.mp3` | mp3 44.1k st 128k | 334.2 | -1.8 | -21.0 | -18.8 / -22.1 | 65 / 59 | 15.9 | faded ends | corr 0.86; zeros 0.05s@334.1 |
| `RestMini_Sounds/Amber_20201201.mp3` | mp3 44.1k st 128k | 168.4 | -0.2 | -15.5 | -12.9 / -15.8 | 43 / 38 | 15.7 | faded ends | corr 0.12; zeros 0.05s@0.0 |
| `RestMini_Sounds/Aperture_20210211.mp3` | mp3 44.1k st 128k | 231.8 | -0.4 | -20.5 | -17.2 / -20.3 | 345 / 226 | 13.7 | faded ends | corr 0.78; zeros 4.00s@227.8 |
| `RestMini_Sounds/AreYouSleeping_20210218.mp3` | mp3 44.1k st 128k | 122.9 | -0.1 | -15.2 | -12.5 / -15.5 | 205 / 199 | 15.9 | faded ends | corr 0.43; zeros 0.40s@0.0 |
| `RestMini_Sounds/BabyColorsShapes_ThreeLanguages_20210324.mp3` | mp3 44.1k st 128k | 217.4 | -0.4 | -24.4 | -17.5 / -20.6 | 172 / 151 | 15.9 | faded ends | corr 0.97; zeros 0.08s@0.0 |
| `RestMini_Sounds/BabyColors_English_20210322.mp3` | mp3 44.1k st 128k | 84.3 | -0.3 | -26.5 | -20.1 / -23.3 | 172 / 151 | 15.9 | faded ends | corr 0.94; zeros 2.13s@82.2 |
| `RestMini_Sounds/BabyColors_French_20210322.mp3` | mp3 44.1k st 128k | 80.1 | -1.2 | -23.5 | -16.6 / -19.6 | 167 / 151 | 15.9 | faded ends | corr 0.97; zeros 1.67s@78.4 |
| `RestMini_Sounds/BabyColors_Spanish_20210322.mp3` | mp3 44.1k st 128k | 81.6 | -1.2 | -24.5 | -17.6 / -20.7 | 178 / 156 | 15.9 | faded ends | corr 0.96; zeros 1.77s@79.8 |
| `RestMini_Sounds/BabyCounting_English_20210324.mp3` | mp3 44.1k st 128k | 181.0 | -0.2 | -23.6 | -16.5 / -19.6 | 172 / 156 | 15.9 | faded ends | corr 0.97; zeros 0.11s@180.6 |
| `RestMini_Sounds/BabyCounting_French_20210322.mp3` | mp3 44.1k st 128k | 152.0 | -0.2 | -20.4 | -13.6 / -16.7 | 178 / 161 | 16.0 | faded ends | corr 0.99; zeros 1.27s@150.8 |
| `RestMini_Sounds/BabyCounting_Spanish_20210322.mp3` | mp3 44.1k st 128k | 168.3 | -0.1 | -20.1 | -13.5 / -16.5 | 188 / 161 | 15.9 | faded ends | corr 0.99; zeros 3.53s@164.7 |
| `RestMini_Sounds/BabyCounting_ThreeLanguages_20210324.mp3` | mp3 44.1k st 128k | 476.9 | -0.0 | -21.1 | -14.3 / -17.3 | 183 / 161 | 15.9 | faded ends | corr 0.99 |
| `RestMini_Sounds/BabyWords_English_20210324.mp3` | mp3 44.1k st 128k | 158.7 | -0.5 | -25.6 | -19.3 / -22.7 | 178 / 156 | 15.9 | faded ends | corr 0.96; zeros 0.07s@0.0 |
| `RestMini_Sounds/BabyWords_French_20210322.mp3` | mp3 44.1k st 128k | 177.0 | -0.2 | -24.4 | -17.4 / -20.6 | 183 / 156 | 15.9 | faded ends | corr 0.97; zeros 8.74s@168.2 |
| `RestMini_Sounds/BabyWords_Spanish_20210324.mp3` | mp3 44.1k st 128k | 155.2 | -1.5 | -25.4 | -18.5 / -21.7 | 172 / 156 | 15.9 | faded ends | corr 0.96; zeros 0.08s@0.0 |
| `RestMini_Sounds/BabyWords_ThreeLanguages_20210322.mp3` | mp3 44.1k st 128k | 480.8 | -0.2 | -25.0 | -18.2 / -21.4 | 178 / 156 | 15.9 | faded ends | corr 0.97; zeros 2.44s@478.3 |
| `RestMini_Sounds/BeKindToYourselfToday_20210211.mp3` | mp3 44.1k st 128k | 118.1 | -0.2 | -24.0 | -20.1 / -23.1 | 172 / 156 | 15.9 | faded ends | corr 0.99; zeros 1.88s@116.2 |
| `RestMini_Sounds/BealeStreetBlues_20210218.mp3` | mp3 44.1k st 128k | 181.3 | -0.1 | -17.5 | -15.4 / -18.1 | 65 / 59 | 15.9 | faded ends | corr 0.61; zeros 0.37s@0.0 |
| `RestMini_Sounds/BedtimeBreathing_20210211.mp3` | mp3 44.1k st 128k | 273.5 | -0.2 | -24.0 | -18.6 / -21.6 | 156 / 135 | 16.1 | faded ends | corr 0.98; zeros 1.94s@271.6 |
| `RestMini_Sounds/BeeBeBig_20210218.mp3` | mp3 44.1k st 128k | 258.5 | -0.1 | -17.3 | -15.0 / -17.7 | 59 / 54 | 15.9 | faded ends | corr 0.84 |
| `RestMini_Sounds/Beethoven1SameFilesAs2_20210218.mp3` | mp3 44.1k st 128k | 210.4 | -0.7 | -21.0 | -18.1 / -21.0 | 393 / 226 | 8.9 | faded ends | corr 0.45 |
| `RestMini_Sounds/BeethovenPianoSonatina_20210218.mp3` | mp3 44.1k st 128k | 188.5 | -1.6 | -21.2 | -18.4 / -21.8 | 517 / 307 | 8.9 | faded ends | corr 0.47; zeros 0.07s@188.4 |
| `RestMini_Sounds/BestMemoryOfTheDay_20210211.mp3` | mp3 44.1k st 128k | 116.6 | -3.5 | -26.6 | -21.7 / -24.6 | 178 / 161 | 15.9 | faded ends | corr 0.98; zeros 4.83s@111.7 |
| `RestMini_Sounds/BreathCounting_20210211.mp3` | mp3 44.1k st 128k | 212.1 | -4.1 | -26.9 | -22.4 / -25.5 | 151 / 129 | 16.1 | faded ends | corr 0.98; zeros 1.19s@210.9 |
| `RestMini_Sounds/BreathingWithBaby_BellyBreathing_20210324.mp3` | mp3 44.1k st 128k | 253.2 | 1.0 | -17.9 | -13.9 / -16.9 | 108 / 92 | 16.2 | faded ends | corr 0.92 |
| `RestMini_Sounds/BreathingWithBaby_ComfortingSips_20210324.mp3` | mp3 44.1k st 128k | 255.1 | -0.0 | -18.0 | -13.9 / -16.8 | 108 / 92 | 16.2 | faded ends | corr 0.92 |
| `RestMini_Sounds/BreathingWithBaby_Relaxing448_20210324.mp3` | mp3 44.1k st 128k | 274.1 | -0.2 | -20.2 | -16.2 / -19.1 | 102 / 86 | 16.2 | faded ends | corr 0.90 |
| `RestMini_Sounds/ByTheAshTree_20210211.mp3` | mp3 44.1k st 128k | 196.3 | -0.6 | -17.4 | -14.8 / -17.5 | 140 / 129 | 15.9 | faded ends | corr 0.55 |
| `RestMini_Sounds/CaptainsSong_20210218.mp3` | mp3 44.1k st 128k | 224.4 | -2.0 | -19.9 | -17.8 / -20.9 | 65 / 59 | 15.9 | faded ends | corr 0.78 |
| `RestMini_Sounds/CatAndCow_20210211.mp3` | mp3 44.1k st 128k | 251.7 | -0.3 | -20.1 | -16.6 / -19.6 | 108 / 92 | 16.2 | faded ends | corr 0.98; zeros 2.69s@249.0 |
| `RestMini_Sounds/CrawlingInTheSky_20210218.mp3` | mp3 44.1k st 128k | 199.1 | -0.1 | -18.1 | -15.0 / -17.7 | 65 / 59 | 15.9 | faded ends | corr 0.90; zeros 1.66s@197.4 |
| `RestMini_Sounds/DannyBoy_20210218.mp3` | mp3 44.1k st 128k | 165.0 | 0.1 | -14.7 | -12.6 / -15.8 | 65 / 43 | 16.1 | faded ends | clip pairs 3; corr 0.75; zeros 0.24s@164.8 |
| `RestMini_Sounds/DaytimeExplorers_Anger_20210217.mp3` | mp3 44.1k st 128k | 471.2 | -4.6 | -18.9 | -16.0 / -19.1 | 167 / 140 | 16.2 | faded ends | corr 0.99; zeros 0.18s@0.0 |
| `RestMini_Sounds/DaytimeExplorers_Brave_20210217.mp3` | mp3 44.1k st 128k | 524.5 | -3.2 | -18.7 | -16.0 / -19.0 | 183 / 151 | 16.1 | faded ends | corr 1.00; zeros 0.18s@0.0 |
| `RestMini_Sounds/DaytimeExplorers_Embarassed_20210223.mp3` | mp3 44.1k st 128k | 486.5 | -3.2 | -18.9 | -16.0 / -19.1 | 172 / 145 | 16.2 | faded ends | corr 0.99; zeros 0.14s@0.0 |
| `RestMini_Sounds/DaytimeExplorers_Frustrated_20210223.mp3` | mp3 44.1k st 128k | 547.1 | -3.1 | -18.7 | -16.0 / -19.0 | 156 / 135 | 16.1 | faded ends | corr 1.00; zeros 0.18s@0.0 |
| `RestMini_Sounds/DaytimeExplorers_Guilt_20210223.mp3` | mp3 44.1k st 128k | 552.3 | -3.3 | -18.7 | -16.0 / -19.0 | 183 / 151 | 16.1 | faded ends | corr 1.00; zeros 0.18s@0.0 |
| `RestMini_Sounds/DaytimeExplorers_Happy_20210217.mp3` | mp3 44.1k st 128k | 520.8 | -2.8 | -18.7 | -16.0 / -19.0 | 156 / 135 | 16.1 | faded ends | corr 0.99; zeros 0.18s@0.0 |
| `RestMini_Sounds/DaytimeExplorers_Jealous_20210223.mp3` | mp3 44.1k st 128k | 610.0 | -2.8 | -18.7 | -16.0 / -19.0 | 178 / 145 | 16.1 | faded ends | corr 1.00; zeros 0.18s@0.0 |
| `RestMini_Sounds/DaytimeExplorers_Pride_20210223.mp3` | mp3 44.1k st 128k | 511.0 | -3.8 | -18.8 | -16.0 / -19.0 | 161 / 140 | 16.1 | faded ends | corr 1.00; zeros 0.18s@0.0 |
| `RestMini_Sounds/DaytimeExplorers_Sad_20210223.mp3` | mp3 44.1k st 128k | 535.6 | -3.6 | -18.7 | -16.0 / -19.0 | 161 / 140 | 16.1 | faded ends | corr 1.00; zeros 0.18s@0.0 |
| `RestMini_Sounds/DaytimeExplorers_Worry_20210223.mp3` | mp3 44.1k st 128k | 576.0 | -3.5 | -18.7 | -16.0 / -19.0 | 183 / 151 | 16.1 | faded ends | corr 1.00; zeros 0.18s@0.0 |
| `RestMini_Sounds/DimondSandBeach_20200228.mp3` | mp3 44.1k st 128k | 1800.1 | 0.9 | -21.1 | -18.1 / -22.0 | 48 / 32 | 16.1 | faded ends | clip pairs 6; corr 0.55 |
| `RestMini_Sounds/DreamDreamDream_20210218.mp3` | mp3 44.1k st 128k | 135.2 | -0.3 | -18.8 | -16.4 / -18.8 | 231 / 151 | 15.9 | faded ends | corr 0.63 |
| `RestMini_Sounds/EasingIntoBedtime_20210211.mp3` | mp3 44.1k st 128k | 199.7 | -0.2 | -25.6 | -21.2 / -24.2 | 172 / 161 | 15.9 | faded ends | corr 0.98; zeros 2.89s@196.8 |
| `RestMini_Sounds/ElephantBreathing_20210211.mp3` | mp3 44.1k st 128k | 164.3 | -0.4 | -19.7 | -16.1 / -19.1 | 108 / 92 | 16.2 | faded ends | corr 0.97; zeros 1.47s@162.8 |
| `RestMini_Sounds/ExplorersS1_Jupiter_20210202.mp3` | mp3 44.1k st 128k | 679.1 | -3.5 | -20.3 | -16.5 / -19.5 | 161 / 140 | 16.8 | faded ends | corr 0.95; zeros 0.13s@0.0 |
| `RestMini_Sounds/ExplorersS1_Mars_20210202.mp3` | mp3 44.1k st 128k | 618.5 | -3.3 | -20.3 | -16.5 / -19.5 | 161 / 140 | 16.8 | faded ends | corr 0.95; zeros 0.13s@0.0 |
| `RestMini_Sounds/ExplorersS1_Mercury_20210202.mp3` | mp3 44.1k st 128k | 603.3 | -3.7 | -20.3 | -16.5 / -19.5 | 167 / 145 | 16.8 | faded ends | corr 0.95; zeros 0.13s@0.0 |
| `RestMini_Sounds/ExplorersS1_MilkyWay_20210202.mp3` | mp3 44.1k st 128k | 622.9 | -3.6 | -20.4 | -16.5 / -19.5 | 161 / 140 | 16.8 | faded ends | corr 0.95; zeros 0.13s@0.0 |
| `RestMini_Sounds/ExplorersS1_Moon_20210202.mp3` | mp3 44.1k st 128k | 687.3 | -3.8 | -20.4 | -16.5 / -19.6 | 161 / 140 | 16.8 | faded ends | corr 0.96; zeros 0.13s@0.0 |
| `RestMini_Sounds/ExplorersS1_Pluto_20210202.mp3` | mp3 44.1k st 128k | 607.1 | -2.7 | -20.2 | -16.5 / -19.5 | 167 / 145 | 16.8 | faded ends | corr 0.95; zeros 0.13s@0.0 |
| `RestMini_Sounds/ExplorersS1_Saturn_20210202.mp3` | mp3 44.1k st 128k | 588.9 | -2.5 | -20.2 | -16.5 / -19.5 | 167 / 145 | 16.8 | faded ends | corr 0.94; zeros 0.13s@0.0 |
| `RestMini_Sounds/ExplorersS1_SpaceDust_20210202.mp3` | mp3 44.1k st 128k | 600.8 | -2.4 | -20.2 | -16.5 / -19.5 | 167 / 145 | 16.8 | faded ends | corr 0.95; zeros 0.13s@0.0 |
| `RestMini_Sounds/ExplorersS1_Sun_20210202.mp3` | mp3 44.1k st 128k | 675.6 | -3.1 | -20.3 | -16.5 / -19.5 | 167 / 140 | 16.8 | faded ends | corr 0.95; zeros 0.13s@0.0 |
| `RestMini_Sounds/ExplorersS1_Venus_20210202.mp3` | mp3 44.1k st 128k | 605.8 | -3.4 | -20.3 | -16.5 / -19.5 | 167 / 145 | 16.8 | faded ends | corr 0.95; zeros 0.13s@0.0 |
| `RestMini_Sounds/ExplorersS2_Brachiosaurus_20210202.mp3` | mp3 44.1k st 128k | 537.1 | -3.0 | -18.3 | -14.3 / -17.3 | 172 / 145 | 16.1 | faded ends | corr 0.97; zeros 0.85s@536.2 |
| `RestMini_Sounds/ExplorersS2_Crocodile_20210202.mp3` | mp3 44.1k st 128k | 530.2 | -3.1 | -18.4 | -14.3 / -17.3 | 167 / 140 | 16.1 | faded ends | corr 0.97; zeros 0.84s@529.4 |
| `RestMini_Sounds/ExplorersS2_Megalodon_20210202.mp3` | mp3 44.1k st 128k | 594.8 | -3.0 | -17.4 | -14.3 / -17.3 | 167 / 140 | 16.1 | faded ends | corr 0.92; zeros 0.94s@593.8 |
| `RestMini_Sounds/ExplorersS2_Microraptor_20210202.mp3` | mp3 44.1k st 128k | 540.5 | -3.1 | -18.3 | -14.3 / -17.3 | 172 / 151 | 16.1 | faded ends | corr 0.97; zeros 0.88s@539.6 |
| `RestMini_Sounds/ExplorersS2_Minmi_20210202.mp3` | mp3 44.1k st 128k | 543.4 | -3.0 | -18.2 | -14.3 / -17.3 | 167 / 145 | 16.1 | faded ends | corr 0.97; zeros 0.88s@542.5 |
| `RestMini_Sounds/ExplorersS2_Prerodactyl_20210202.mp3` | mp3 44.1k st 128k | 552.1 | -2.9 | -17.8 | -14.3 / -17.3 | 172 / 145 | 16.1 | faded ends | corr 0.96; zeros 0.88s@551.2 |
| `RestMini_Sounds/ExplorersS2_Stegosaurus_20210202.mp3` | mp3 44.1k st 128k | 540.8 | -3.0 | -18.1 | -14.3 / -17.3 | 172 / 145 | 16.1 | faded ends | corr 0.97; zeros 0.88s@540.0 |
| `RestMini_Sounds/ExplorersS2_Triceratops_20210202.mp3` | mp3 44.1k st 128k | 550.3 | -3.0 | -18.2 | -14.3 / -17.3 | 172 / 145 | 16.1 | faded ends | corr 0.95; zeros 0.88s@549.4 |
| `RestMini_Sounds/ExplorersS2_TyrannosaurusRex_20210202.mp3` | mp3 44.1k st 128k | 538.2 | -3.1 | -18.2 | -14.3 / -17.3 | 129 / 75 | 16.1 | faded ends | corr 0.98; zeros 0.86s@537.3 |
| `RestMini_Sounds/ExplorersS2_Velociraptor_20210202.mp3` | mp3 44.1k st 128k | 526.4 | -3.0 | -18.3 | -14.3 / -17.3 | 172 / 151 | 16.2 | faded ends | corr 0.97; zeros 0.85s@525.6 |
| `RestMini_Sounds/ExplorersS3_Beach_20210202.mp3` | mp3 44.1k st 128k | 870.5 | -1.5 | -21.1 | -16.5 / -19.3 | 172 / 151 | 16.8 | faded ends | corr 0.91 |
| `RestMini_Sounds/ExplorersS3_FairyLand_20210202.mp3` | mp3 44.1k st 128k | 742.0 | -2.0 | -21.5 | -16.5 / -19.5 | 178 / 156 | 16.8 | faded ends | corr 0.93 |
| `RestMini_Sounds/ExplorersS3_MagicIsland_20210202.mp3` | mp3 44.1k st 128k | 692.6 | -2.0 | -20.7 | -16.5 / -19.4 | 178 / 151 | 16.8 | faded ends | corr 0.83 |
| `RestMini_Sounds/ExplorersS3_MagicalForest_20210202.mp3` | mp3 44.1k st 128k | 828.6 | -2.0 | -19.5 | -16.4 / -19.5 | 178 / 151 | 16.8 | faded ends | corr 0.86 |
| `RestMini_Sounds/ExplorersS3_Rainbow_20210202.mp3` | mp3 44.1k st 128k | 880.1 | -1.6 | -20.9 | -16.5 / -19.4 | 167 / 145 | 16.8 | faded ends | corr 0.89 |
| `RestMini_Sounds/ExplorersS3_RocketToTheMoon_20210202.mp3` | mp3 44.1k st 128k | 838.8 | -2.2 | -21.7 | -16.5 / -19.4 | 172 / 151 | 16.8 | faded ends | corr 0.91 |
| `RestMini_Sounds/ExplorersS3_TheMountain_20210202.mp3` | mp3 44.1k st 128k | 779.1 | -2.1 | -21.0 | -16.5 / -19.4 | 178 / 156 | 16.8 | faded ends | corr 0.91; zeros 0.09s@779.0 |
| `RestMini_Sounds/ExplorersS3_UnderTheSea_20210202.mp3` | mp3 44.1k st 128k | 841.0 | -2.0 | -19.7 | -16.4 / -19.5 | 183 / 156 | 16.8 | faded ends | corr 0.67 |
| `RestMini_Sounds/FareTheeWell_20210218.mp3` | mp3 44.1k st 128k | 201.4 | -0.9 | -18.8 | -16.1 / -19.3 | 86 / 65 | 16.1 | faded ends | corr 0.90 |
| `RestMini_Sounds/FeelingsAreLikeClouds_20210211.mp3` | mp3 44.1k st 128k | 140.1 | -0.2 | -23.7 | -19.5 / -22.6 | 172 / 161 | 15.9 | faded ends | corr 0.99; zeros 1.79s@138.3 |
| `RestMini_Sounds/FiveLittleMonkeys_20210218.mp3` | mp3 44.1k st 128k | 123.0 | 0.2 | -16.9 | -14.3 / -17.1 | 70 / 38 | 16.1 | faded ends | clip pairs 4; corr 0.75; zeros 0.28s@122.8 |
| `RestMini_Sounds/FlowerBreath_20210211.mp3` | mp3 44.1k st 128k | 196.1 | -0.6 | -20.7 | -17.1 / -20.1 | 102 / 86 | 16.2 | faded ends | corr 0.97; zeros 1.01s@195.1 |
| `RestMini_Sounds/HeadShouldersKneesandToes_20210218.mp3` | mp3 44.1k st 128k | 71.4 | 0.2 | -13.5 | -11.8 / -14.6 | 59 / 22 | 16.2 | faded ends | clip pairs 5; corr 0.87; zeros 0.35s@71.1 |
| `RestMini_Sounds/HushLittleBaby_20210218.mp3` | mp3 44.1k st 128k | 153.0 | -0.0 | -14.1 | -11.6 / -14.2 | 156 / 75 | 16.1 | faded ends | corr 0.60; zeros 0.77s@152.2 |
| `RestMini_Sounds/IfYoureHappyAndYouKnowIt_20210218.mp3` | mp3 44.1k st 128k | 61.7 | 0.3 | -12.8 | -10.7 / -14.1 | 59 / 38 | 16.2 | faded ends | clip pairs 16; corr 0.91; zeros 0.22s@61.5 |
| `RestMini_Sounds/IndianSummer_20210218.mp3` | mp3 44.1k st 128k | 224.4 | -2.3 | -19.5 | -17.3 / -20.0 | 65 / 59 | 15.9 | faded ends | corr 0.81 |
| `RestMini_Sounds/JapaneseFairtales_20210211.mp3` | mp3 44.1k st 128k | 1265.4 | -0.2 | -22.7 | -18.8 / -21.8 | 172 / 156 | 15.9 | faded ends | corr 1.00; zeros 32.62s@1232.8 |
| `RestMini_Sounds/JapaneseRyoLullaby_20210218.mp3` | mp3 44.1k st 128k | 201.6 | -1.8 | -19.9 | -18.4 / -21.0 | 54 / 43 | 15.9 | faded ends | corr 0.87 |
| `RestMini_Sounds/KindnessForAllEvenYou_20210324.mp3` | mp3 44.1k st 192k | 94.1 | -1.8 | -22.4 | -17.1 / -20.1 | 156 / 129 | 21.9 | faded ends | corr 0.99; zeros 0.05s@0.1 |
| `RestMini_Sounds/LateAutumn_20210218.mp3` | mp3 44.1k st 128k | 155.8 | -0.2 | -17.2 | -15.1 / -17.8 | 65 / 54 | 15.9 | faded ends | corr 0.85 |
| `RestMini_Sounds/LightHailVirginia_20200228.mp3` | mp3 44.1k st 128k | 1800.1 | -0.3 | -32.6 | -26.5 / -29.7 | 598 / 420 | 16.6 | faded ends | corr 0.34 |
| `RestMini_Sounds/MagicPasta_20210218.mp3` | mp3 44.1k st 128k | 184.8 | 0.1 | -18.7 | -17.0 / -20.1 | 65 / 59 | 15.9 | faded ends | corr 0.89 |
| `RestMini_Sounds/MakingARainbow_20210211.mp3` | mp3 44.1k st 128k | 269.7 | -0.4 | -19.1 | -15.3 / -18.3 | 113 / 92 | 16.2 | faded ends | corr 0.97; zeros 3.39s@266.3 |
| `RestMini_Sounds/ManuelTheDreamer_20210218.mp3` | mp3 44.1k st 128k | 146.0 | -3.6 | -19.9 | -17.4 / -20.9 | 59 / 43 | 15.9 | faded ends | corr 0.74; zeros 0.18s@0.0 |
| `RestMini_Sounds/MatildesBicycle_20210218.mp3` | mp3 44.1k st 128k | 117.4 | -0.5 | -18.0 | -14.8 / -18.2 | 65 / 59 | 15.9 | faded ends | corr 0.71 |
| `RestMini_Sounds/MozartPianoMinuet_20210218.mp3` | mp3 44.1k st 128k | 207.6 | -1.8 | -20.9 | -17.4 / -20.7 | 781 / 226 | 10.0 | faded ends | corr 0.48 |
| `RestMini_Sounds/MozartPianoSonatina_20210218.mp3` | mp3 44.1k st 128k | 338.7 | -0.2 | -19.3 | -16.4 / -20.0 | 393 / 258 | 10.0 | faded ends | corr 0.49; zeros 0.11s@338.6 |
| `RestMini_Sounds/Oliver_20210218.mp3` | mp3 44.1k st 128k | 304.0 | -0.8 | -18.1 | -15.7 / -18.1 | 65 / 59 | 15.9 | faded ends | corr 0.79; zeros 0.37s@303.7 |
| `RestMini_Sounds/OwlsAndButterflies_20210211.mp3` | mp3 44.1k st 128k | 246.1 | -1.3 | -21.6 | -17.7 / -20.7 | 102 / 86 | 16.2 | faded ends | corr 0.97; zeros 4.31s@241.8 |
| `RestMini_Sounds/PeacefulPiano_Extended_20210324.mp3` | mp3 44.1k st 128k | 2566.8 | -4.0 | -26.3 | -22.7 / -24.9 | 75 / 65 | 15.7 | faded ends | corr 0.02 |
| `RestMini_Sounds/PelicanMood_20210218.mp3` | mp3 44.1k st 128k | 219.8 | -0.3 | -18.3 | -15.9 / -18.4 | 65 / 59 | 15.9 | faded ends | corr 0.87 |
| `RestMini_Sounds/Pinchon_20201201.mp3` | mp3 44.1k st 128k | 125.3 | -12.8 | -31.1 | -28.0 / -31.6 | 258 / 86 | 3.3 | faded ends | corr 0.52; zeros 3.71s@121.5 |
| `RestMini_Sounds/PizzaTime_20210211.mp3` | mp3 44.1k st 128k | 303.1 | -0.3 | -19.8 | -15.9 / -18.8 | 113 / 97 | 16.2 | faded ends | corr 0.96; zeros 0.56s@302.6 |
| `RestMini_Sounds/PoorButterfly_20210218.mp3` | mp3 44.1k st 128k | 238.9 | -2.4 | -18.9 | -16.5 / -19.3 | 65 / 43 | 15.9 | faded ends | corr 0.75; zeros 0.13s@238.8 |
| `RestMini_Sounds/PortlandCityscape_20201201.mp3` | mp3 44.1k st 128k | 3843.6 | -0.5 | -30.1 | -30.0 / -32.4 | 16 / 11 | 15.9 | faded ends | corr 0.77; zeros 0.05s@3843.6 |
| `RestMini_Sounds/PressPause_20210211.mp3` | mp3 44.1k st 128k | 167.2 | -0.3 | -25.3 | -20.2 / -23.2 | 172 / 161 | 15.9 | faded ends | corr 0.99; zeros 1.44s@165.7 |
| `RestMini_Sounds/RainyNap_20210218.mp3` | mp3 44.1k st 128k | 205.4 | -0.2 | -17.3 | -15.3 / -18.0 | 65 / 59 | 16.0 | faded ends | corr 0.83 |
| `RestMini_Sounds/RestWellLittleOne_20210324.mp3` | mp3 44.1k st 192k | 82.8 | -3.0 | -22.8 | -17.8 / -20.8 | 145 / 129 | 21.9 | faded ends | corr 0.99; zeros 0.07s@0.1 |
| `RestMini_Sounds/RiverRainforestThailand_20201201.mp3` | mp3 44.1k st 128k | 3264.1 | -7.9 | -38.8 | -33.4 / -36.2 | 463 / 151 | 15.9 | faded ends | corr 0.04; zeros 0.40s@0.0 |
| `RestMini_Sounds/RockAByeBaby_20210218.mp3` | mp3 44.1k st 128k | 84.6 | 0.1 | -16.2 | -13.8 / -16.5 | 194 / 145 | 15.9 | faded ends | clip pairs 1; corr 0.61; zeros 0.80s@83.8 |
| `RestMini_Sounds/RoseRoom_20210218.mp3` | mp3 44.1k st 128k | 222.5 | -0.5 | -19.6 | -17.6 / -20.8 | 65 / 59 | 15.9 | faded ends | corr 0.88; zeros 0.09s@222.4 |
| `RestMini_Sounds/RowRowRowYourBoat_20210218.mp3` | mp3 44.1k st 128k | 130.0 | 0.1 | -14.6 | -12.3 / -15.4 | 54 / 38 | 15.9 | faded ends | clip pairs 1; corr 0.57; zeros 0.35s@129.6 |
| `RestMini_Sounds/SameMoon_20201201.mp3` | mp3 44.1k st 128k | 193.3 | -0.5 | -16.1 | -14.4 / -17.4 | 38 / 32 | 6.8 | faded ends | corr 0.51; zeros 1.78s@191.5 |
| `RestMini_Sounds/SchuberValsesSentimentales567_20210218.mp3` | mp3 44.1k st 128k | 294.0 | -3.0 | -22.6 | -19.6 / -23.0 | 522 / 393 | 7.7 | faded ends | corr 0.22 |
| `RestMini_Sounds/SchubertBalsesSentimentales12_20210218.mp3` | mp3 44.1k st 128k | 209.8 | -1.6 | -20.9 | -18.2 / -21.7 | 463 / 307 | 8.7 | faded ends | corr 0.13; zeros 0.65s@0.0 |
| `RestMini_Sounds/SchubertBalsesSentimentales9101112_20210218.mp3` | mp3 44.1k st 128k | 286.2 | -2.4 | -20.7 | -17.6 / -21.4 | 522 / 388 | 8.6 | faded ends | corr 0.23 |
| `RestMini_Sounds/ShoulderBreath_20210211.mp3` | mp3 44.1k st 128k | 178.3 | -1.4 | -21.1 | -17.4 / -20.4 | 102 / 86 | 16.2 | faded ends | corr 0.96; zeros 0.92s@177.3 |
| `RestMini_Sounds/SnakeBreath_20210211.mp3` | mp3 44.1k st 128k | 209.6 | -0.3 | -19.6 | -14.4 / -17.1 | 113 / 92 | 16.2 | faded ends | corr 0.75; zeros 1.82s@207.8 |
| `RestMini_Sounds/StrollingAround_20210218.mp3` | mp3 44.1k st 128k | 224.8 | 0.1 | -16.6 | -14.3 / -16.3 | 65 / 59 | 16.1 | faded ends | clip pairs 7; corr 0.88 |
| `RestMini_Sounds/StuffedAnimalBellyBreathing_20210211.mp3` | mp3 44.1k st 128k | 156.0 | -0.7 | -21.6 | -17.5 / -20.5 | 108 / 92 | 16.2 | faded ends | corr 0.96; zeros 1.47s@154.5 |
| `RestMini_Sounds/SwingingMorning_20210218.mp3` | mp3 44.1k st 128k | 304.4 | -0.2 | -17.6 | -15.0 / -18.0 | 43 / 27 | 16.2 | faded ends | corr 0.69 |
| `RestMini_Sounds/ThankYouBusyBrainKids_20210211.mp3` | mp3 44.1k st 128k | 116.6 | -0.2 | -26.0 | -21.4 / -24.4 | 183 / 161 | 15.9 | faded ends | corr 0.98; zeros 0.86s@115.7 |
| `RestMini_Sounds/ThanksBody_20210211.mp3` | mp3 44.1k st 128k | 150.1 | -0.2 | -26.9 | -22.0 / -25.0 | 172 / 161 | 15.9 | faded ends | corr 0.98; zeros 1.79s@148.3 |
| `RestMini_Sounds/TheDinoTheLullabyAndPaco_20210218.mp3` | mp3 44.1k st 128k | 263.3 | -1.1 | -16.8 | -14.4 / -17.0 | 97 / 86 | 10.2 | faded ends | corr 0.80 |
| `RestMini_Sounds/TheMagicFeather_20210211.mp3` | mp3 44.1k st 128k | 512.3 | -7.2 | -27.7 | -23.4 / -26.5 | 156 / 135 | 16.0 | faded ends | corr 0.97; zeros 1.33s@511.0 |
| `RestMini_Sounds/TheNicestThingYouDidToday_20210211.mp3` | mp3 44.1k st 128k | 163.9 | -0.2 | -25.7 | -20.8 / -23.8 | 183 / 161 | 15.9 | faded ends | corr 0.99; zeros 1.23s@162.7 |
| `RestMini_Sounds/TheStoryBookOfScience_20210211.mp3` | mp3 44.1k st 128k | 1314.1 | -0.2 | -24.0 | -20.3 / -23.3 | 172 / 156 | 15.9 | faded ends | corr 1.00; zeros 2.25s@1311.8 |
| `RestMini_Sounds/TheWheelsOnTheBus_20210218.mp3` | mp3 44.1k st 128k | 66.2 | 0.5 | -12.5 | -10.5 / -13.5 | 48 / 32 | 16.2 | faded ends | clip pairs 42; corr 0.90; zeros 0.26s@65.9 |
| `RestMini_Sounds/ThreeGratitudesBeforeBed_20210211.mp3` | mp3 44.1k st 128k | 250.6 | -7.0 | -27.6 | -23.3 / -26.4 | 161 / 140 | 16.1 | faded ends | corr 0.97; zeros 1.78s@248.8 |
| `RestMini_Sounds/TwinkleTwinkleLittleStar_20210218.mp3` | mp3 44.1k st 128k | 62.1 | -0.2 | -14.2 | -11.7 / -14.8 | 151 / 43 | 16.1 | faded ends | corr 0.65; zeros 0.13s@0.0 |
| `RestMini_Sounds/TwinkleTwinkleNighttimeStar_20210211.mp3` | mp3 44.1k st 128k | 212.1 | -5.4 | -26.1 | -21.4 / -24.5 | 156 / 140 | 16.1 | faded ends | corr 0.98; zeros 1.03s@211.1 |
| `RestMini_Sounds/TwoMinutesForYou_20210324.mp3` | mp3 44.1k st 192k | 102.1 | -3.1 | -24.7 | -21.4 / -24.3 | 86 / 81 | 17.5 | faded ends | corr 0.97; zeros 0.11s@101.7 |
| `RestMini_Sounds/WakingUpTheSun_20210211.mp3` | mp3 44.1k st 128k | 216.5 | -1.3 | -20.1 | -16.4 / -19.4 | 108 / 92 | 16.2 | faded ends | corr 0.96; zeros 0.80s@215.7 |
| `RestMini_Sounds/WhatDoYouSee_20210211.mp3` | mp3 44.1k st 128k | 122.6 | -4.4 | -23.9 | -19.4 / -22.4 | 172 / 156 | 15.9 | faded ends | corr 0.99; zeros 0.86s@121.8 |
| `RestMini_Sounds/Whispering_20210218.mp3` | mp3 44.1k st 128k | 330.8 | -2.7 | -20.6 | -18.6 / -21.3 | 65 / 59 | 15.9 | faded ends | corr 0.84; zeros 0.10s@0.0 |
| `RestMini_Sounds/WoodlandSavannaAustralia_20201201.mp3` | mp3 44.1k st 128k | 2066.4 | -6.5 | -38.7 | -33.5 / -36.3 | 608 / 501 | 15.9 | faded ends | corr 0.08; zeros 0.72s@0.0 |
| `RestMini_Sounds/YourFavoriteThings_20210211.mp3` | mp3 44.1k st 128k | 167.1 | -0.2 | -23.1 | -18.5 / -21.6 | 178 / 156 | 15.9 | faded ends | corr 0.99; zeros 2.63s@164.5 |

### Appendix: Restore_Sounds (MP3/AAC; loop column not meaningful)

| File | Format | Dur s | Peak dBFS | RMS dBFS | LUFS (file / R-only) | Low end −3 / −10 dB Hz | HF edge kHz | Loop seam | Notes |
|---|---|---|---|---|---|---|---|---|---|
| `Restore_Sounds/ABlockFromHome_20200225.mp3` | mp3 48k mono 128k | 929.8 | -3.1 | -28.4 | -26.0 | 167 / 146 | 20.4 | faded ends |  |
| `Restore_Sounds/AMonseigneurLeDauphinetdautres_20201201.mp3` | mp3 44.1k st 128k | 1239.5 | -0.6 | -15.1 | -10.8 / -13.8 | 178 / 167 | 16.1 | faded ends | corr 0.99; zeros 3.52s@1236.0 |
| `Restore_Sounds/ANewLeaf_20200225.mp3` | mp3 48k mono 128k | 1222.5 | -4.2 | -29.7 | -27.2 | 152 / 144 | 20.4 | faded ends |  |
| `Restore_Sounds/ARainyDayMakingSoup_20200225.mp3` | mp3 48k mono 128k | 1269.5 | -4.9 | -30.0 | -27.3 | 161 / 146 | 20.3 | faded ends |  |
| `Restore_Sounds/ASecretHidingInTheOpen_20201201.mp3` | mp3 44.1k st 128k | 474.1 | -0.8 | -15.2 | -12.8 / -15.9 | 167 / 81 | 5.5 | faded ends | corr 0.29; zeros 2.20s@472.0 |
| `Restore_Sounds/A_Regeneration_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -5.9 | -21.7 | -19.2 / -22.7 | 113 / 86 | 16.1 | faded ends | corr -0.08 |
| `Restore_Sounds/A_Stormy_Cabin_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -5.1 | -19.3 | -18.0 / -21.2 | 113 / 16 | 16.1 | faded ends | corr 0.77 |
| `Restore_Sounds/A_Zen_Flight_20200211.mp3` | mp3 44.1k st 128k | 1651.8 | -3.6 | -20.4 | -70.0 / -70.0 | 188 / 172 | 12.8 | click (z=7) | corr -0.02; **2946 decoder error lines** |
| `Restore_Sounds/Acceptance_20191120.mp3` | mp3 44.1k st 128k | 300.3 | -1.6 | -20.7 | -18.3 / -20.8 | 86 / 75 | 16.1 | faded ends | corr 0.57 |
| `Restore_Sounds/Active_Body_20191230.mp3` | mp3 44.1k st 128k | 974.9 | -0.6 | -21.3 | -16.5 / -19.6 | 151 / 129 | 16.8 | faded ends | corr 1.00; zeros 0.77s@974.1 |
| `Restore_Sounds/Aerlendumsvidum_20201201.mp3` | mp3 44.1k st 128k | 149.2 | 0.2 | -12.7 | -10.3 / -13.3 | 43 / 11 | 15.9 | faded ends | clip pairs 6; corr 0.43; zeros 0.38s@148.8 |
| `Restore_Sounds/AesopsFables_20201201.mp3` | mp3 44.1k st 128k | 1169.0 | 0.2 | -18.0 | -14.6 / -17.6 | 156 / 75 | 15.9 | faded ends | clip pairs 4779; corr 1.00; zeros 1.97s@1167.1 |
| `Restore_Sounds/Afasawaya_20201201.mp3` | mp3 44.1k st 128k | 180.9 | -4.1 | -14.5 | -13.8 / -17.0 | 27 / 27 | 16.2 | faded ends | corr 0.75 |
| `Restore_Sounds/AladdinandtheMagicLamp_20201201.mp3` | mp3 44.1k st 128k | 1371.5 | 0.9 | -17.4 | -13.0 / -16.0 | 145 / 124 | 16.2 | faded ends | clip pairs 1922; corr 0.99; zeros 16.63s@1354.9 |
| `Restore_Sounds/All_Night_Peace_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | 1.2 | -19.0 | -16.8 / -19.5 | 156 / 140 | 16.5 | faded ends | clip pairs 3; corr 0.75 |
| `Restore_Sounds/Amber_20201201.mp3` | mp3 44.1k st 128k | 168.4 | -0.2 | -15.5 | -12.9 / -15.8 | 43 / 38 | 15.7 | faded ends | corr 0.12; zeros 0.05s@0.0 |
| `Restore_Sounds/AnxietyBellyBreath_20200227.mp3` | mp3 44.1k mono 128k | 711.7 | -1.2 | -24.4 | -20.1 | 172 / 156 | 20.0 | faded ends |  |
| `Restore_Sounds/Aperture_20201201.mp3` | mp3 44.1k st 128k | 231.8 | -0.4 | -20.5 | -17.2 / -20.3 | 345 / 226 | 13.7 | faded ends | corr 0.78; zeros 4.14s@227.6 |
| `Restore_Sounds/Arriving_to_Soft_Slumber_20200229.mp3` | mp3 44.1k st 128k | 2707.1 | -0.3 | -20.8 | -18.8 / -21.6 | 151 / 129 | 16.2 | faded ends | corr 0.61 |
| `Restore_Sounds/AtEase_20191120.mp3` | mp3 44.1k st 128k | 361.9 | -1.1 | -20.4 | -18.0 / -21.9 | 275 / 118 | 16.1 | faded ends | corr 0.53 |
| `Restore_Sounds/Attitude_Grattitude_20191230.mp3` | mp3 44.1k st 128k | 915.4 | -0.9 | -26.4 | -21.4 / -24.5 | 156 / 140 | 16.7 | faded ends | corr 0.99 |
| `Restore_Sounds/AustinLandOfLittleRain_20200229.mp3` | mp3 48k st 128k | 1370.7 | -0.5 | -16.1 | -12.3 / -15.3 | 158 / 141 | 16.6 | faded ends | corr 0.99 |
| `Restore_Sounds/AutobiographyofAnnieBesant_20201201.mp3` | mp3 44.1k st 128k | 1384.0 | 0.2 | -19.2 | -15.4 / -18.4 | 172 / 161 | 16.0 | faded ends | clip pairs 1804; corr 1.00; zeros 5.71s@1378.3 |
| `Restore_Sounds/AutobiographyofBenjaminFranklin_20201201.mp3` | mp3 44.1k st 128k | 1202.3 | 0.2 | -17.3 | -13.5 / -16.5 | 178 / 161 | 16.0 | faded ends | clip pairs 1997; corr 1.00; zeros 1.22s@1201.1 |
| `Restore_Sounds/Autogenic_20200227.mp3` | mp3 44.1k mono 128k | 885.1 | -0.4 | -21.1 | -17.1 | 172 / 151 | 19.9 | faded ends |  |
| `Restore_Sounds/AwakeTheWorld_20201201.mp3` | mp3 44.1k st 128k | 123.5 | -0.2 | -15.0 | -12.6 / -15.8 | 86 / 81 | 15.9 | faded ends | corr 0.14; zeros 2.95s@120.6 |
| `Restore_Sounds/Awaken_Your_Core_20200228.mp3` | mp3 44.1k st 128k | 715.5 | -16.2 | -34.3 | -30.8 / -33.7 | 167 / 151 | 16.5 | faded ends | corr 0.99 |
| `Restore_Sounds/Awareness_Inside_Out_20191231.mp3` | mp3 44.1k st 128k | 494.9 | -1.0 | -26.2 | -21.2 / -24.2 | 194 / 86 | 16.8 | faded ends | corr 0.96 |
| `Restore_Sounds/BackToYou_20201201.mp3` | mp3 44.1k st 128k | 246.0 | 0.8 | -13.7 | -12.3 / -15.3 | 38 / 32 | 16.2 | faded ends | clip pairs 1; corr 0.75; zeros 0.41s@245.6 |
| `Restore_Sounds/Back_to_Sleep_20200229.mp3` | mp3 44.1k st 128k | 577.1 | 0.0 | -18.3 | -16.2 / -19.0 | 97 / 86 | 16.2 | faded ends | corr 0.78 |
| `Restore_Sounds/Back_to_Sleep_9min_20200229.mp3` | mp3 44.1k st 128k | 307.1 | 0.0 | -16.2 | -13.7 / -16.6 | 97 / 86 | 16.2 | faded ends | corr 0.87 |
| `Restore_Sounds/Balance_Breath_Meditation_20191230.mp3` | mp3 44.1k st 128k | 408.7 | -0.4 | -21.2 | -16.4 / -19.4 | 156 / 145 | 16.6 | faded ends | corr 1.00; zeros 4.15s@401.6 |
| `Restore_Sounds/Balancing_Body_Scan_20200229.mp3` | mp3 44.1k st 128k | 607.1 | 0.2 | -16.1 | -13.7 / -16.5 | 102 / 86 | 16.1 | faded ends | clip pairs 10; corr 0.87 |
| `Restore_Sounds/Ballet_20201201.mp3` | mp3 44.1k st 128k | 250.9 | -0.6 | -23.9 | -20.7 / -21.9 | 86 / 81 | 6.7 | faded ends | corr -0.13; zeros 0.07s@0.0 |
| `Restore_Sounds/BashkirtseffAMeeting_20200229.mp3` | mp3 48k st 128k | 1323.1 | -0.4 | -17.8 | -13.9 / -16.9 | 161 / 141 | 16.6 | faded ends | corr 0.99 |
| `Restore_Sounds/Be_Asleep_20200229.mp3` | mp3 44.1k st 128k | 2707.1 | 2.7 | -16.1 | -13.1 / -15.8 | 145 / 129 | 16.5 | faded ends | clip pairs 502; corr 0.87 |
| `Restore_Sounds/BeachThailand_20201201.mp3` | mp3 44.1k st 128k | 1833.6 | -10.4 | -39.1 | -35.9 / -39.2 | 75 / 27 | 15.9 | faded ends | corr 0.43; zeros 0.16s@1833.5 |
| `Restore_Sounds/BeforeDawn_20201201.mp3` | mp3 44.1k st 128k | 254.4 | 0.1 | -14.4 | -12.3 / -15.5 | 59 / 48 | 15.9 | faded ends | clip pairs 14; corr 0.56; zeros 0.05s@0.0 |
| `Restore_Sounds/BeginAgain_20201201.mp3` | mp3 44.1k st 128k | 73.7 | -1.8 | -22.7 | -18.8 / -21.6 | 92 / 81 | 15.9 | faded ends | corr 0.97; zeros 2.24s@71.5 |
| `Restore_Sounds/BellamyLooking_20200229.mp3` | mp3 48k st 128k | 1293.1 | -0.1 | -18.1 | -14.6 / -17.6 | 158 / 141 | 16.6 | faded ends | corr 1.00 |
| `Restore_Sounds/BellyBreathing_20191120.mp3` | mp3 44.1k st 128k | 240.0 | -0.7 | -20.3 | -13.9 / -16.9 | 167 / 145 | 16.2 | faded ends | corr 0.99 |
| `Restore_Sounds/Big_Singing_Bowl_10min_20200228.mp3` | mp3 44.1k st 128k | 601.8 | -3.9 | -18.6 | -15.2 / -16.4 | 167 / 167 | 13.9 | faded ends | corr -0.65 |
| `Restore_Sounds/Big_Singing_Bowl_15min_20200228.mp3` | mp3 44.1k st 128k | 892.9 | -3.8 | -18.6 | -15.2 / -16.4 | 167 / 167 | 13.9 | faded ends | corr -0.65 |
| `Restore_Sounds/Big_Singing_Bowl_3min_20200228.mp3` | mp3 44.1k st 128k | 194.1 | -3.9 | -18.6 | -15.2 / -16.4 | 167 / 167 | 13.9 | faded ends | corr -0.65 |
| `Restore_Sounds/Big_Singing_Bowl_5min_20200228.mp3` | mp3 44.1k st 128k | 310.5 | -3.9 | -18.6 | -15.2 / -16.4 | 167 / 167 | 13.9 | faded ends | corr -0.65 |
| `Restore_Sounds/Blackbone_Flow_20191230.mp3` | mp3 44.1k st 128k | 480.0 | -0.7 | -24.5 | -20.3 / -23.3 | 161 / 151 | 16.8 | faded ends | corr 1.00; zeros 0.60s@479.4 |
| `Restore_Sounds/BlindFaith_20201201.mp3` | mp3 44.1k st 128k | 231.1 | 0.1 | -12.8 | -10.5 / -12.1 | 48 / 43 | 15.9 | faded ends | clip pairs 3; corr 0.30; zeros 0.24s@0.0 |
| `Restore_Sounds/Blindspot_20201201.mp3` | mp3 44.1k st 128k | 207.2 | -0.3 | -17.3 | -15.9 / -19.2 | 32 / 27 | 15.9 | faded ends | corr 0.92; zeros 3.29s@203.9 |
| `Restore_Sounds/BodyAwareness_20200227.mp3` | mp3 44.1k mono 128k | 613.8 | -0.5 | -25.1 | -19.8 | 161 / 145 | 19.9 | faded ends |  |
| `Restore_Sounds/Body_Scan_For_Ease_20200106.mp3` | mp3 44.1k st 128k | 300.1 | 0.5 | -17.6 | -12.1 / -15.1 | 140 / 129 | 16.6 | faded ends | clip pairs 3; corr 1.00 |
| `Restore_Sounds/Body_Scan_For_Ease_20200229.mp3` | mp3 44.1k st 128k | 307.1 | 1.7 | -14.9 | -11.6 / -14.5 | 140 / 129 | 16.6 | faded ends | clip pairs 23; corr 0.90 |
| `Restore_Sounds/Break_20201201.mp3` | mp3 44.1k st 128k | 269.7 | 0.2 | -16.1 | -13.7 / -16.8 | 86 / 27 | 16.1 | faded ends | clip pairs 1; corr 0.55; zeros 0.24s@269.5 |
| `Restore_Sounds/BreathAwareness_20191120.mp3` | mp3 44.1k st 128k | 308.0 | -0.2 | -24.2 | -16.6 / -19.4 | 167 / 151 | 16.1 | faded ends | corr 0.98 |
| `Restore_Sounds/Breathe_Deep_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | 1.9 | -16.1 | -13.2 / -15.9 | 151 / 135 | 16.3 | faded ends | clip pairs 106; corr 0.87 |
| `Restore_Sounds/Breathe_Out_Blue_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | -0.2 | -20.4 | -18.7 / -21.6 | 92 / 86 | 16.1 | faded ends | corr 0.64 |
| `Restore_Sounds/Breathe_Out_For_Release_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | 0.1 | -18.6 | -16.8 / -19.7 | 92 / 86 | 16.1 | faded ends | clip pairs 3; corr 0.75 |
| `Restore_Sounds/Breathing_Your_Way_to_Sleep_20200229.mp3` | mp3 44.1k mono 128k | 607.1 | -0.5 | -19.0 | -19.6 | 97 / 86 | 19.9 | faded ends |  |
| `Restore_Sounds/Breeathe_to_Sleep_20200229.mp3` | mp3 44.1k st 128k | 307.1 | 0.6 | -15.5 | -12.5 / -15.3 | 140 / 129 | 16.4 | faded ends | clip pairs 16; corr 0.89 |
| `Restore_Sounds/BrownThreeYearsInEurope_20200229.mp3` | mp3 48k st 128k | 1678.1 | -0.4 | -17.8 | -14.1 / -17.1 | 141 / 129 | 16.6 | faded ends | corr 1.00 |
| `Restore_Sounds/ByTheAshTree_20201201.mp3` | mp3 44.1k st 128k | 196.3 | -0.6 | -17.4 | -14.8 / -17.5 | 140 / 129 | 15.9 | faded ends | corr 0.55; zeros 0.05s@0.0 |
| `Restore_Sounds/Calm_Sleep_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | -0.1 | -19.9 | -18.2 / -21.1 | 92 / 86 | 16.1 | faded ends | corr 0.67 |
| `Restore_Sounds/Calm_Your_Mind_20191230.mp3` | mp3 44.1k st 128k | 365.8 | -0.5 | -22.1 | -16.5 / -19.5 | 172 / 156 | 16.5 | faded ends | corr 1.00; zeros 2.08s@363.8 |
| `Restore_Sounds/CampervanRainIceland_20200227.mp3` | mp3 44.1k st 128k | 900.0 | 0.0 | -29.7 | -23.9 / -26.6 | 38 / 22 | 16.7 | seamless cut | corr 0.03 |
| `Restore_Sounds/CapeKiwandaPacificCityBeach_20201201.mp3` | mp3 44.1k st 128k | 3234.9 | -0.5 | -20.5 | -26.7 / -30.7 | 5 / <20 | 15.9 | faded ends | corr -0.08 |
| `Restore_Sounds/CavendishTheBlazing_20200229.mp3` | mp3 48k st 128k | 1311.1 | -0.4 | -16.9 | -13.3 / -16.3 | 155 / 138 | 16.6 | faded ends | corr 1.00 |
| `Restore_Sounds/Celestial_Cello_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -8.9 | -24.3 | -22.5 / -26.0 | 113 / 108 | 9.8 | faded ends | corr 0.51 |
| `Restore_Sounds/Chocolate_Сhip_Сookies_20191231.mp3` | mp3 48k st 128k | 2084.2 | -0.1 | -33.3 | -27.0 / -30.0 | 422 / 229 | 16.8 | faded ends | corr 0.99 |
| `Restore_Sounds/CitySoundscapeGuanajuato_20191120.mp3` | mp3 44.1k st 128k | 3605.1 | -0.1 | -31.3 | -28.5 / -31.9 | 65 / 32 | 15.9 | faded ends | corr 0.33 |
| `Restore_Sounds/CitySounscapeMonterrey_20200227.mp3` | mp3 44.1k st 128k | 2700.0 | -0.4 | -21.4 | -19.9 / -23.2 | 43 / 16 | 16.2 | faded ends | corr 0.88 |
| `Restore_Sounds/Cleanse_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -4.9 | -20.2 | -18.1 / -21.2 | 113 / 75 | 16.1 | faded ends | corr 0.39 |
| `Restore_Sounds/Cleansing_Bath_20191230.mp3` | mp3 44.1k st 128k | 3631.5 | 3.7 | -24.8 | -19.9 / -23.0 | 258 / 253 | 16.3 | faded ends | clip pairs 59; corr 0.73 |
| `Restore_Sounds/ClosingUpShop_20200225.mp3` | mp3 48k mono 128k | 1026.9 | -3.1 | -27.6 | -25.4 | 170 / 152 | 20.4 | faded ends |  |
| `Restore_Sounds/Core_Strong_20191230.mp3` | mp3 44.1k st 128k | 806.2 | -0.8 | -24.5 | -19.6 / -22.6 | 151 / 135 | 16.8 | faded ends | corr 1.00; zeros 22.32s@162.6 |
| `Restore_Sounds/CountYourGratitudes_20200229.mp3` | mp3 48k st 128k | 1294.1 | -0.4 | -18.2 | -15.9 / -18.6 | 146 / 132 | 16.1 | faded ends | corr 0.75 |
| `Restore_Sounds/Countdownfrom500byJayne_20201201.mp3` | mp3 44.1k st 128k | 1575.7 | 0.2 | -18.1 | -12.9 / -15.9 | 188 / 172 | 15.9 | faded ends | clip pairs 6174; corr 1.00; zeros 17.37s@1558.4 |
| `Restore_Sounds/Countdownfrom500byJon_20201201.mp3` | mp3 44.1k st 128k | 1241.9 | 0.0 | -25.9 | -21.1 / -24.2 | 86 / 81 | 15.9 | faded ends | corr 0.97; zeros 8.09s@1233.8 |
| `Restore_Sounds/Countdownfrom500byNicole_20201201.mp3` | mp3 44.1k st 128k | 1604.5 | 0.6 | -19.3 | -14.2 / -17.2 | 161 / 145 | 16.2 | faded ends | clip pairs 740; corr 0.99; zeros 41.07s@1563.4 |
| `Restore_Sounds/Counting_Down_to_Sleep_20200229.mp3` | mp3 44.1k st 128k | 607.1 | 0.9 | -17.2 | -14.6 / -17.3 | 151 / 135 | 16.4 | faded ends | clip pairs 11; corr 0.83 |
| `Restore_Sounds/CresentLake_20201201.mp3` | mp3 44.1k st 128k | 2610.4 | -1.8 | -31.5 | -26.4 / -29.1 | 183 / <20 | 16.1 | faded ends | corr -0.01; zeros 0.07s@2610.4 |
| `Restore_Sounds/Cultivate_Joy_20191230.mp3` | mp3 44.1k st 128k | 783.7 | -0.4 | -20.7 | -14.9 / -17.9 | 156 / 140 | 16.8 | faded ends | corr 1.00; zeros 11.44s@90.5 |
| `Restore_Sounds/DarkHollowFalls_20200228.mp3` | mp3 44.1k st 128k | 900.1 | -0.5 | -19.8 | -14.7 / -17.2 | 102 / 59 | 16.2 | faded ends | corr 0.44 |
| `Restore_Sounds/DarknessMeditation_20200226.mp3` | mp3 44.1k st 128k | 689.6 | -0.4 | -23.1 | -13.8 / -16.8 | 167 / 145 | 16.1 | faded ends | corr 0.98 |
| `Restore_Sounds/DarwinVoyageOfTheBeagle_20200229.mp3` | mp3 48k st 128k | 1482.1 | -0.5 | -17.9 | -14.3 / -17.3 | 141 / 132 | 16.6 | faded ends | corr 1.00 |
| `Restore_Sounds/Decom_Spine_and_Mind_20191230.mp3` | mp3 44.1k st 128k | 648.0 | -0.5 | -21.2 | -16.2 / -19.3 | 156 / 140 | 16.8 | faded ends | corr 0.98; zeros 9.84s@394.7 |
| `Restore_Sounds/DeepGratitude_20200229.mp3` | mp3 48k st 128k | 2700.0 | -0.4 | -18.1 | -15.8 / -18.6 | 152 / 138 | 16.1 | faded ends | corr 0.68 |
| `Restore_Sounds/Deep_Body_Relax_20200229.mp3` | mp3 44.1k st 128k | 2707.1 | 0.3 | -20.3 | -18.6 / -21.4 | 86 / 65 | 16.2 | faded ends | clip pairs 4; corr 0.66 |
| `Restore_Sounds/Deep_Breaths_20200229.mp3` | mp3 44.1k st 128k | 149.1 | 0.2 | -17.2 | -14.5 / -17.3 | 135 / 124 | 16.5 | faded ends | clip pairs 5; corr 0.85 |
| `Restore_Sounds/Deep_Muscle_Relax_20200229.mp3` | mp3 44.1k st 128k | 607.1 | 0.3 | -17.1 | -15.0 / -17.8 | 97 / 86 | 16.2 | faded ends | clip pairs 26; corr 0.83 |
| `Restore_Sounds/Deep_Quiet_Night_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | -0.4 | -21.3 | -19.6 / -22.4 | 86 / 86 | 16.1 | faded ends | corr 0.59 |
| `Restore_Sounds/Deep_Relax_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | 0.4 | -18.8 | -16.8 / -19.6 | 97 / 86 | 16.2 | faded ends | clip pairs 9; corr 0.76 |
| `Restore_Sounds/Deep_Waterfall_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -6.1 | -21.4 | -19.9 / -24.0 | 113 / 86 | 16.1 | faded ends | corr 0.38 |
| `Restore_Sounds/Deeprest_20191120.mp3` | mp3 44.1k st 128k | 241.5 | -0.3 | -22.4 | -19.6 / -21.4 | 86 / 75 | 16.1 | faded ends | corr 0.65 |
| `Restore_Sounds/DimondSandBeach_20200228.mp3` | mp3 44.1k st 128k | 1800.1 | 0.9 | -21.1 | -18.1 / -22.0 | 48 / 32 | 16.1 | faded ends | clip pairs 6; corr 0.55 |
| `Restore_Sounds/Distant_Echos_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -8.0 | -23.9 | -22.0 / -25.9 | 113 / 108 | 9.2 | faded ends | corr 0.43 |
| `Restore_Sounds/Drifting_Into_Deep_Sleep_20200229.mp3` | mp3 44.1k st 128k | 2707.1 | 1.9 | -17.7 | -15.2 / -17.9 | 151 / 135 | 16.5 | faded ends | clip pairs 146; corr 0.81 |
| `Restore_Sounds/Drifting_Off_To_Dreamland_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | 1.2 | -16.1 | -13.2 / -16.0 | 156 / 140 | 16.3 | faded ends | clip pairs 95; corr 0.88 |
| `Restore_Sounds/Drifting_to_Rest_20200229.mp3` | mp3 44.1k st 128k | 607.1 | 0.3 | -17.2 | -14.9 / -17.6 | 102 / 86 | 16.3 | faded ends | clip pairs 13; corr 0.83 |
| `Restore_Sounds/DuBoisSoulsOfBlackFolk_20200229.mp3` | mp3 48k st 128k | 1552.1 | -2.2 | -22.2 | -18.3 / -21.3 | 161 / 144 | 16.7 | faded ends | corr 1.00 |
| `Restore_Sounds/Dyrholaey_20200228.mp3` | mp3 44.1k st 128k | 1800.0 | -3.3 | -19.7 | -17.9 / -20.9 | 54 / 22 | 16.7 | faded ends | corr 0.79 |
| `Restore_Sounds/EaseandMobility_20201201.mp3` | mp3 44.1k st 128k | 230.4 | 0.8 | -16.3 | -12.1 / -15.0 | 210 / 86 | 16.2 | faded ends | clip pairs 2216; corr 0.95; zeros 0.47s@0.0 |
| `Restore_Sounds/Effortless_Reset_20191230.mp3` | aac 44.1k st | 1497.4 | -0.1 | -20.4 | -13.7 / -16.8 | 161 / 145 | 19.5 | faded ends | corr 1.00; zeros 33.74s@1032.6 |
| `Restore_Sounds/EliotScenesOfClericalLife_20200229.mp3` | mp3 48k st 128k | 1385.5 | -0.3 | -20.7 | -17.4 / -20.4 | 158 / 141 | 16.7 | faded ends | corr 1.00 |
| `Restore_Sounds/Endless_Dreams_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -7.2 | -24.4 | -22.6 / -26.0 | 113 / 81 | 12.5 | faded ends | corr 0.05 |
| `Restore_Sounds/Energize_for_the_Day_20191230.mp3` | mp3 44.1k st 128k | 650.9 | -0.5 | -21.3 | -17.6 / -20.6 | 167 / 145 | 16.8 | faded ends | corr 1.00; zeros 1.50s@438.9 |
| `Restore_Sounds/EveningBreathingDayFive_20201201.mp3` | mp3 44.1k st 128k | 330.4 | 0.1 | -19.8 | -15.8 / -18.8 | 108 / 97 | 16.2 | faded ends | clip pairs 65; corr 0.97; zeros 3.11s@327.3 |
| `Restore_Sounds/EveningBreathingDayFour_20201201.mp3` | mp3 44.1k st 128k | 285.5 | 0.1 | -20.3 | -16.1 / -19.1 | 102 / 86 | 16.1 | faded ends | clip pairs 11; corr 0.98; zeros 5.67s@279.8 |
| `Restore_Sounds/EveningBreathingDayOne_20201201.mp3` | mp3 44.1k st 128k | 327.5 | 0.0 | -20.6 | -16.4 / -19.4 | 102 / 86 | 16.1 | faded ends | corr 0.98; zeros 1.56s@326.0 |
| `Restore_Sounds/EveningBreathingDayThree_20201201.mp3` | mp3 44.1k st 128k | 220.8 | 0.1 | -20.2 | -16.1 / -19.0 | 108 / 92 | 16.2 | faded ends | clip pairs 14; corr 0.97; zeros 2.68s@218.1 |
| `Restore_Sounds/EveningBreathingDayTwo_20201201.mp3` | mp3 44.1k st 128k | 244.1 | 0.1 | -21.5 | -17.0 / -20.0 | 102 / 86 | 16.2 | faded ends | clip pairs 3; corr 0.97; zeros 1.71s@242.3 |
| `Restore_Sounds/Exhale_into_Sleep_20200229.mp3` | mp3 44.1k st 128k | 307.1 | 0.3 | -16.5 | -14.2 / -17.0 | 97 / 86 | 16.1 | faded ends | clip pairs 5; corr 0.86 |
| `Restore_Sounds/Falling_into_Sleep_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | 2.7 | -17.1 | -14.5 / -17.2 | 145 / 129 | 16.5 | faded ends | clip pairs 72; corr 0.83 |
| `Restore_Sounds/FallsCreek_20201201.mp3` | mp3 44.1k st 128k | 1820.3 | -2.3 | -28.2 | -23.0 / -27.5 | 264 / 183 | 16.2 | faded ends | corr 0.05 |
| `Restore_Sounds/Finding_Stillness_20200229.mp3` | mp3 44.1k st 128k | 607.1 | 1.1 | -15.4 | -12.3 / -15.2 | 140 / 129 | 16.5 | faded ends | clip pairs 54; corr 0.89 |
| `Restore_Sounds/FirefliesOnASummerNight_20200225.mp3` | mp3 48k mono 128k | 1504.1 | -4.1 | -30.1 | -26.7 | 155 / 144 | 20.4 | faded ends |  |
| `Restore_Sounds/FirstSnowfall_20200227.mp3` | mp3 44.1k st 128k | 900.3 | 1.0 | -20.5 | -14.7 / -17.3 | 54 / 27 | 16.6 | faded ends | corr 0.19 |
| `Restore_Sounds/Float_To_Sleep_20200229.mp3` | mp3 44.1k st 128k | 2707.1 | 0.3 | -19.4 | -17.6 / -20.4 | 86 / 86 | 16.1 | faded ends | clip pairs 19; corr 0.72 |
| `Restore_Sounds/Focusing_on_Breath_20191230.mp3` | mp3 44.1k st 128k | 410.2 | -0.5 | -16.4 | -11.6 / -14.6 | 156 / 140 | 16.6 | faded ends | corr 1.00; zeros 0.98s@409.2 |
| `Restore_Sounds/Fog_Horns_20200228.mp3` | mp3 44.1k st 128k | 1800.0 | 0.6 | -16.7 | -14.3 / -18.2 | 81 / 38 | 16.7 | faded ends | clip pairs 12; corr 0.88 |
| `Restore_Sounds/ForPeace_20201201.mp3` | mp3 44.1k st 128k | 104.0 | -8.2 | -24.9 | -22.2 / -25.1 | 161 / 161 | 15.8 | faded ends | corr 0.69; zeros 3.63s@100.4 |
| `Restore_Sounds/ForestWalk_20200228.mp3` | mp3 44.1k st 128k | 898.8 | -0.1 | -34.3 | -28.3 / -32.0 | 22 / 5 | 16.7 | faded ends | corr 0.11 |
| `Restore_Sounds/Forged_Singing_Bowl_10min_20200228.mp3` | mp3 44.1k st 128k | 608.0 | -0.2 | -19.9 | -16.1 / -16.6 | 167 / 167 | 13.7 | faded ends | corr -0.56 |
| `Restore_Sounds/Forged_Singing_Bowl_15min_20200228.mp3` | mp3 44.1k st 128k | 893.0 | -0.2 | -19.9 | -16.1 / -16.6 | 167 / 167 | 13.7 | faded ends | corr -0.56 |
| `Restore_Sounds/Forged_Singing_Bowl_3min_20200228.mp3` | mp3 44.1k st 128k | 190.0 | -0.3 | -19.9 | -16.1 / -16.6 | 167 / 167 | 13.7 | faded ends | corr -0.56 |
| `Restore_Sounds/Forged_Singing_Bowl_5min_20200228.mp3` | mp3 44.1k st 128k | 304.0 | -0.2 | -19.9 | -16.1 / -16.6 | 167 / 167 | 13.7 | faded ends | corr -0.56 |
| `Restore_Sounds/FreudDreamPsychology_20200229.mp3` | mp3 48k st 128k | 1313.1 | -3.3 | -23.3 | -20.1 / -23.1 | 158 / 141 | 16.6 | faded ends | corr 1.00 |
| `Restore_Sounds/Garden_20191231.mp3` | mp3 48k st 128k | 1831.9 | -0.4 | -27.6 | -23.1 / -26.1 | 158 / 141 | 16.7 | faded ends | corr 1.00 |
| `Restore_Sounds/Gaze_20201201.mp3` | mp3 44.1k st 128k | 160.3 | -0.9 | -18.2 | -15.3 / -18.6 | 161 / 151 | 13.1 | faded ends | corr 0.19; zeros 4.91s@155.3 |
| `Restore_Sounds/GentleNight_20191120.mp3` | mp3 32k st 128k | 203.6 | -0.9 | -19.1 | -17.3 / -19.8 | 86 / 59 | 15.3 | faded ends | corr 0.12 |
| `Restore_Sounds/GentleRiseforaSleepyBody_20201201.mp3` | mp3 44.1k st 128k | 87.0 | 1.0 | -17.0 | -12.9 / -15.8 | 151 / 129 | 16.2 | faded ends | clip pairs 111; corr 0.95; zeros 1.90s@85.1 |
| `Restore_Sounds/Getaway_20200225.mp3` | mp3 48k mono 128k | 1279.4 | -6.3 | -30.8 | -27.8 | 155 / 144 | 20.3 | faded ends |  |
| `Restore_Sounds/GibranTheProphet_20200229.mp3` | mp3 48k st 128k | 1358.1 | -0.4 | -17.7 | -14.1 / -17.1 | 155 / 141 | 16.7 | faded ends | corr 1.00 |
| `Restore_Sounds/GlacierLagoon_20200227.mp3` | mp3 44.1k st 128k | 2700.3 | -0.3 | -35.5 | -30.0 / -32.1 | 43 / 5 | 16.7 | faded ends | corr 0.05 |
| `Restore_Sounds/GrasslandNepalBardia_20201201.mp3` | mp3 44.1k st 128k | 1996.9 | -3.5 | -39.0 | -32.8 / -36.2 | 22 / 5 | 15.9 | faded ends | corr 0.08; zeros 0.50s@0.0 |
| `Restore_Sounds/GratitudeForDeepSleep_20200229.mp3` | mp3 48k st 128k | 1800.0 | -0.5 | -19.1 | -16.8 / -19.6 | 146 / 135 | 16.1 | faded ends | corr 0.66 |
| `Restore_Sounds/GratitudeReflections_20200229.mp3` | mp3 48k st 128k | 2700.0 | -0.4 | -19.0 | -16.8 / -19.7 | 155 / 138 | 16.1 | faded ends | corr 0.64 |
| `Restore_Sounds/Gratitude_Before_Bed_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | 1.8 | -17.7 | -15.3 / -18.0 | 140 / 129 | 16.2 | faded ends | clip pairs 108; corr 0.81 |
| `Restore_Sounds/GreetYourselfintheMorning_20201201.mp3` | mp3 44.1k st 128k | 93.3 | 1.1 | -16.3 | -11.5 / -14.3 | 151 / 129 | 16.2 | faded ends | clip pairs 349; corr 0.96; zeros 3.76s@89.5 |
| `Restore_Sounds/GreyLock_20201201.mp3` | mp3 44.1k st 128k | 205.8 | -0.4 | -15.7 | -14.7 / -17.2 | 54 / 32 | 15.9 | faded ends | corr 0.90; zeros 1.41s@204.4 |
| `Restore_Sounds/GuideToNewZealand_20201201.mp3` | mp3 44.1k st 128k | 937.5 | 0.2 | -18.4 | -15.7 / -18.7 | 86 / 81 | 15.9 | faded ends | clip pairs 406; corr 0.99; zeros 2.41s@935.1 |
| `Restore_Sounds/HBDeepRest_20200227.mp3` | mp3 44.1k st 128k | 800.3 | -0.2 | -28.7 | -21.2 / -24.2 | 161 / 145 | 16.6 | faded ends | corr 0.97 |
| `Restore_Sounds/Hands_on_Breathing_20200229.mp3` | mp3 44.1k st 128k | 307.1 | 1.2 | -15.2 | -12.2 / -15.1 | 140 / 129 | 16.5 | faded ends | clip pairs 7; corr 0.89 |
| `Restore_Sounds/Happiness_Before_Sleep_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | 0.3 | -19.2 | -17.0 / -19.8 | 140 / 129 | 16.5 | faded ends | clip pairs 11; corr 0.74 |
| `Restore_Sounds/Healthy_Joints_20191230.mp3` | mp3 44.1k st 128k | 691.3 | -0.7 | -25.6 | -20.0 / -23.0 | 156 / 135 | 16.8 | faded ends | corr 1.00; zeros 5.64s@500.6 |
| `Restore_Sounds/HearLook_20201201.mp3` | mp3 44.1k st 128k | 236.6 | -1.4 | -19.8 | -15.7 / -18.6 | 307 / 65 | 15.7 | faded ends | corr -0.00; zeros 0.07s@0.0 |
| `Restore_Sounds/Heart_Meditation_20191230.mp3` | mp3 44.1k st 128k | 554.5 | -0.7 | -27.8 | -22.2 / -25.2 | 145 / 129 | 16.7 | faded ends | corr 1.00; zeros 5.00s@498.8 |
| `Restore_Sounds/HokusaiDawnAtIsawa_20200229.mp3` | mp3 48k st 128k | 1317.0 | -0.4 | -16.8 | -13.0 / -15.9 | 149 / 135 | 16.7 | faded ends | corr 0.99 |
| `Restore_Sounds/HowtoEnjoyParisin1842_20201201.mp3` | mp3 44.1k st 128k | 948.8 | 0.2 | -19.9 | -17.3 / -20.3 | 86 / 81 | 15.9 | faded ends | clip pairs 89; corr 1.00; zeros 3.63s@945.2 |
| `Restore_Sounds/IAmMine_20201201.mp3` | mp3 44.1k st 128k | 218.9 | -0.2 | -16.4 | -14.6 / -17.1 | 48 / 43 | 15.9 | faded ends | corr 0.90; zeros 0.62s@218.3 |
| `Restore_Sounds/ImpressionsofSpain_20201201.mp3` | mp3 44.1k st 128k | 937.5 | 0.2 | -15.5 | -12.8 / -15.8 | 86 / 81 | 15.9 | faded ends | clip pairs 7890; corr 1.00; zeros 1.86s@935.6 |
| `Restore_Sounds/In_Gratitude_20191230.mp3` | mp3 44.1k st 128k | 437.6 | -0.6 | -22.3 | -17.4 / -20.4 | 145 / 129 | 16.8 | faded ends | corr 1.00; zeros 2.61s@283.1 |
| `Restore_Sounds/Increase_Your_Prana_20191230.mp3` | mp3 44.1k st 128k | 909.5 | -0.6 | -18.0 | -14.8 / -17.8 | 167 / 151 | 16.8 | faded ends | corr 1.00; zeros 3.24s@83.7 |
| `Restore_Sounds/InviteYourBodytoRest_20201201.mp3` | mp3 44.1k st 128k | 146.3 | 0.6 | -18.3 | -12.6 / -15.6 | 145 / 129 | 16.2 | faded ends | clip pairs 57; corr 0.99; zeros 4.04s@142.3 |
| `Restore_Sounds/Jalais_Hill_20191231.mp3` | mp3 48k st 128k | 1447.4 | -0.4 | -25.3 | -20.7 / -23.7 | 237 / 114 | 16.6 | faded ends | corr 1.00 |
| `Restore_Sounds/Journey_to_Callisto_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -1.7 | -22.1 | -20.6 / -24.1 | 54 / 48 | 9.9 | faded ends | corr -0.05 |
| `Restore_Sounds/Joyous_Reverie_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -6.3 | -23.3 | -21.3 / -24.3 | 113 / 86 | 8.4 | faded ends | corr 0.24 |
| `Restore_Sounds/KembleRecordsOfAGirhood_20200229.mp3` | mp3 48k st 128k | 1203.8 | -0.5 | -16.4 | -13.4 / -16.4 | 152 / 135 | 16.7 | faded ends | corr 1.00 |
| `Restore_Sounds/Kindness_For_Bedtime_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | 0.5 | -18.9 | -16.7 / -19.5 | 145 / 129 | 16.5 | faded ends | clip pairs 26; corr 0.74 |
| `Restore_Sounds/KindnessforEveryoneEvenYourself_20201201.mp3` | mp3 44.1k st 128k | 123.0 | 0.8 | -20.6 | -14.2 / -17.2 | 156 / 129 | 16.2 | faded ends | corr 0.99; zeros 2.82s@120.2 |
| `Restore_Sounds/LeLionEtLeRatetdautres_20201201.mp3` | mp3 44.1k st 128k | 1256.1 | -0.5 | -15.3 | -11.5 / -14.5 | 172 / 156 | 16.1 | faded ends | corr 0.98; zeros 1.03s@1255.0 |
| `Restore_Sounds/LeMeuniersonfilsEtLAneetdautres_20201201.mp3` | mp3 44.1k st 128k | 1263.6 | -0.7 | -15.2 | -11.1 / -14.1 | 167 / 151 | 16.1 | faded ends | corr 0.99; zeros 1.74s@1261.9 |
| `Restore_Sounds/LegStretches_20201201.mp3` | mp3 44.1k st 128k | 309.3 | 0.8 | -16.6 | -12.1 / -15.1 | 108 / 92 | 16.2 | faded ends | clip pairs 3521; corr 0.95; zeros 0.47s@308.9 |
| `Restore_Sounds/LennoxTheFemaleQuixote_20200229.mp3` | mp3 48k st 128k | 1353.8 | -0.5 | -16.8 | -13.6 / -16.6 | 155 / 138 | 16.7 | faded ends | corr 1.00 |
| `Restore_Sounds/LesFrelonsetLesMouchesAMieletdautres_20201201.mp3` | mp3 44.1k st 128k | 1236.2 | -0.5 | -15.0 | -11.1 / -14.1 | 178 / 161 | 16.1 | faded ends | corr 0.98; zeros 2.37s@1233.9 |
| `Restore_Sounds/Letting_Go_Back_Into_Sleep_20200229.mp3` | mp3 44.1k st 128k | 607.1 | 0.3 | -17.1 | -15.0 / -17.7 | 97 / 86 | 16.2 | faded ends | clip pairs 19; corr 0.84 |
| `Restore_Sounds/Letting_Go_into_Stillness_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | 1.7 | -16.6 | -13.8 / -16.5 | 151 / 135 | 16.4 | faded ends | clip pairs 84; corr 0.85 |
| `Restore_Sounds/Letting_Go_of_the_Day_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | 0.2 | -17.7 | -15.6 / -18.3 | 102 / 86 | 16.2 | faded ends | clip pairs 18; corr 0.82 |
| `Restore_Sounds/LhommeEtSonImageetdautres_20201201.mp3` | mp3 44.1k st 128k | 1305.6 | -0.7 | -14.6 | -10.7 / -13.7 | 183 / 167 | 16.1 | faded ends | corr 0.99; zeros 2.03s@1303.6 |
| `Restore_Sounds/LightHailVirginia_20200228.mp3` | mp3 44.1k st 128k | 1800.1 | -0.3 | -32.6 | -26.5 / -29.7 | 598 / 420 | 16.6 | faded ends | corr 0.34 |
| `Restore_Sounds/LightsandShadowsofNewYork_20201201.mp3` | mp3 44.1k st 128k | 933.6 | 0.2 | -17.2 | -14.4 / -17.4 | 86 / 75 | 15.9 | faded ends | clip pairs 3934; corr 0.99; zeros 2.17s@931.5 |
| `Restore_Sounds/LowBackandHips_20201201.mp3` | mp3 44.1k st 128k | 289.8 | 1.6 | -14.8 | -10.3 / -13.3 | 210 / 86 | 16.2 | faded ends | clip pairs 11163; corr 0.96; zeros 0.47s@0.0 |
| `Restore_Sounds/Meadowland_20201201.mp3` | mp3 44.1k st 128k | 151.5 | -5.7 | -25.2 | -22.6 / -25.3 | 86 / 81 | 15.9 | faded ends | corr 0.74; zeros 0.79s@150.8 |
| `Restore_Sounds/Meeting_Sleep_with_Ease_20200229.mp3` | mp3 44.1k st 128k | 607.1 | 2.8 | -16.5 | -13.4 / -16.2 | 145 / 135 | 16.5 | faded ends | clip pairs 2; corr 0.87 |
| `Restore_Sounds/Mindful_Body_Scan_20200106.mp3` | mp3 44.1k st 128k | 353.6 | -5.3 | -28.3 | -26.6 / -29.6 | <20 / <20 | 16.6 | seamless cut | corr 1.00 |
| `Restore_Sounds/MoreGratitudePlease_20200229.mp3` | mp3 48k st 128k | 1200.0 | -3.7 | -22.1 | -19.6 / -22.3 | 144 / 135 | 16.1 | faded ends | corr 0.77 |
| `Restore_Sounds/MorningBreathingDayFive_20201201.mp3` | mp3 44.1k st 128k | 346.7 | 0.4 | -16.1 | -12.0 / -15.0 | 108 / 86 | 16.2 | faded ends | clip pairs 4447; corr 0.96; zeros 0.49s@346.2 |
| `Restore_Sounds/MorningBreathingDayFour_20201201.mp3` | mp3 44.1k st 128k | 164.1 | 0.5 | -20.1 | -16.1 / -19.1 | 215 / 86 | 16.2 | faded ends | clip pairs 18; corr 0.94; zeros 1.78s@162.3 |
| `Restore_Sounds/MorningBreathingDayOne_20201201.mp3` | mp3 44.1k st 128k | 230.6 | 1.0 | -17.6 | -13.6 / -16.5 | 102 / 86 | 16.2 | faded ends | clip pairs 504; corr 0.95; zeros 0.47s@0.0 |
| `Restore_Sounds/MorningBreathingDayThree_20201201.mp3` | mp3 44.1k st 128k | 410.6 | 0.6 | -16.3 | -12.7 / -15.6 | 102 / 86 | 16.2 | faded ends | clip pairs 5091; corr 0.96; zeros 0.47s@0.0 |
| `Restore_Sounds/MorningBreathingDayTwo_20201201.mp3` | mp3 44.1k st 128k | 285.8 | 0.5 | -16.8 | -13.0 / -15.9 | 97 / 86 | 16.2 | faded ends | clip pairs 2864; corr 0.95; zeros 0.54s@285.2 |
| `Restore_Sounds/MorningMontreal_20200228.mp3` | mp3 44.1k st 128k | 2700.0 | 0.8 | -20.4 | -18.5 / -21.9 | 32 / 22 | 15.9 | faded ends | corr 0.52 |
| `Restore_Sounds/Morning_Calm_20200229.mp3` | mp3 44.1k st 128k | 307.1 | 0.2 | -15.7 | -12.7 / -15.5 | 140 / 124 | 16.6 | faded ends | clip pairs 19; corr 0.88 |
| `Restore_Sounds/Morning_Flow_Glow_20191230.mp3` | mp3 44.1k st 128k | 709.5 | -0.5 | -23.8 | -19.8 / -22.8 | 172 / 151 | 16.7 | faded ends | corr 1.00; zeros 7.43s@672.4 |
| `Restore_Sounds/Morning_Mood_Booster_20191230.mp3` | mp3 44.1k st 128k | 371.5 | -0.6 | -26.8 | -21.8 / -24.8 | 178 / 156 | 16.5 | faded ends | corr 1.00; zeros 0.60s@370.9 |
| `Restore_Sounds/Morning_Positivity_Boost_20200229.mp3` | mp3 44.1k st 128k | 307.1 | 0.2 | -18.2 | -16.0 / -18.8 | 92 / 86 | 16.2 | faded ends | corr 0.80 |
| `Restore_Sounds/MountainAlpineNepal_20201201.mp3` | mp3 44.1k st 128k | 2037.1 | -4.0 | -40.6 | -32.4 / -41.2 | <20 / <20 | 15.9 | faded ends | corr -0.22; zeros 2.16s@2034.9 |
| `Restore_Sounds/MountainForestTasmania_20201201.mp3` | mp3 44.1k st 128k | 2061.7 | -5.0 | -38.7 | -31.6 / -35.5 | 5 / <20 | 15.8 | faded ends | corr 0.03; zeros 0.50s@0.0 |
| `Restore_Sounds/MyFathersDragon_20201201.mp3` | mp3 44.1k st 128k | 1388.0 | 1.5 | -17.4 | -12.5 / -15.5 | 151 / 129 | 16.2 | faded ends | clip pairs 1184; corr 0.99; zeros 2.91s@1385.1 |
| `Restore_Sounds/MythsandLegendsofAncientGreece_20201201.mp3` | mp3 44.1k st 128k | 1269.6 | 0.1 | -19.4 | -16.2 / -19.2 | 81 / 70 | 15.9 | faded ends | clip pairs 1217; corr 0.99; zeros 1.43s@1268.2 |
| `Restore_Sounds/MythsandLegendsofJapan_20201201.mp3` | mp3 44.1k st 128k | 1255.4 | 0.3 | -15.8 | -12.5 / -15.5 | 167 / 81 | 15.9 | faded ends | clip pairs 24947; corr 1.00; zeros 8.84s@1246.6 |
| `Restore_Sounds/NYCCityscape_20200228.mp3` | mp3 44.1k st 128k | 1800.0 | -0.7 | -25.0 | -23.1 / -26.9 | 54 / 27 | 15.9 | faded ends | corr 0.35 |
| `Restore_Sounds/NatulTortuosa_20201201.mp3` | mp3 44.1k st 128k | 199.6 | -0.6 | -15.5 | -13.3 / -16.4 | 32 / 27 | 12.0 | faded ends | corr 0.60; zeros 0.05s@0.0 |
| `Restore_Sounds/Navigating_The_Nightscape_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | 1.5 | -16.0 | -13.2 / -15.9 | 145 / 135 | 16.5 | faded ends | clip pairs 66; corr 0.87 |
| `Restore_Sounds/Night_Rest_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | 0.0 | -19.9 | -18.1 / -21.0 | 92 / 86 | 16.1 | faded ends | corr 0.67 |
| `Restore_Sounds/Nighttime_Breaths_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | 0.1 | -20.0 | -18.3 / -21.1 | 86 / 65 | 16.1 | faded ends | clip pairs 2; corr 0.68 |
| `Restore_Sounds/Nighttime_Noting_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | 0.3 | -17.5 | -15.4 / -18.1 | 102 / 86 | 16.2 | faded ends | clip pairs 34; corr 0.81 |
| `Restore_Sounds/NorseMythology_20201201.mp3` | mp3 44.1k st 128k | 1286.8 | 0.4 | -15.9 | -12.6 / -15.6 | 92 / 86 | 15.9 | faded ends | clip pairs 15167; corr 1.00; zeros 6.96s@1279.9 |
| `Restore_Sounds/OceanOfGratitude_20200229.mp3` | mp3 48k st 128k | 635.3 | -5.2 | -21.9 | -19.5 / -22.2 | 149 / 135 | 15.9 | faded ends | corr 0.77 |
| `Restore_Sounds/Ochre_20201201.mp3` | mp3 44.1k st 128k | 192.6 | -0.4 | -16.3 | -12.7 / -15.2 | 210 / 156 | 15.9 | faded ends | corr 0.23; zeros 5.15s@187.5 |
| `Restore_Sounds/OhiyesaCharlesEastman_20200229.mp3` | mp3 48k st 128k | 1496.5 | -0.5 | -16.6 | -13.0 / -16.0 | 158 / 141 | 16.7 | faded ends | corr 1.00 |
| `Restore_Sounds/OneThing_20200229.mp3` | mp3 48k st 128k | 328.1 | -4.2 | -20.0 | -17.3 / -20.1 | 146 / 132 | 16.1 | faded ends | corr 0.80 |
| `Restore_Sounds/One_Day_a_Time_20200229.mp3` | mp3 44.1k st 128k | 607.1 | 1.0 | -15.2 | -11.9 / -14.8 | 140 / 129 | 16.6 | faded ends | clip pairs 76; corr 0.90 |
| `Restore_Sounds/Open_to_Opportunity_20191230.mp3` | mp3 44.1k st 128k | 390.8 | -0.5 | -22.9 | -18.9 / -21.9 | 129 / 118 | 16.7 | faded ends | corr 1.00; zeros 3.08s@385.0 |
| `Restore_Sounds/OpeningUpTheCottage_20200225.mp3` | mp3 48k mono 128k | 1522.8 | -5.8 | -31.0 | -27.8 | 152 / 141 | 20.3 | faded ends |  |
| `Restore_Sounds/Opening_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -5.6 | -21.0 | -19.0 / -22.7 | 70 / 65 | 16.1 | faded ends | corr 0.21 |
| `Restore_Sounds/Overlook_20201201.mp3` | mp3 44.1k st 128k | 184.4 | -0.0 | -16.1 | -13.0 / -16.3 | 43 / 38 | 15.9 | faded ends | corr 0.33; zeros 0.62s@183.8 |
| `Restore_Sounds/PavingTheRunway_20201201.mp3` | mp3 44.1k st 128k | 205.1 | -11.8 | -30.7 | -27.8 / -31.0 | 135 / 54 | 15.6 | faded ends | corr 0.34; zeros 0.05s@0.0 |
| `Restore_Sounds/Peace_20201201.mp3` | mp3 44.1k st 128k | 196.1 | 0.7 | -12.4 | -10.1 / -13.1 | 38 / 32 | 16.0 | faded ends | clip pairs 93; corr -0.07; zeros 0.05s@0.0 |
| `Restore_Sounds/Peace_Within_20200229.mp3` | mp3 44.1k st 128k | 607.1 | 1.8 | -16.4 | -13.6 / -16.3 | 140 / 129 | 16.5 | faded ends | clip pairs 32; corr 0.86 |
| `Restore_Sounds/PerkinsGilman_20200229.mp3` | mp3 48k st 128k | 1340.1 | -0.5 | -18.0 | -14.4 / -17.4 | 152 / 135 | 16.7 | faded ends | corr 1.00 |
| `Restore_Sounds/PermissiontoRest_20201201.mp3` | mp3 44.1k st 128k | 100.1 | -1.1 | -24.2 | -18.6 / -21.6 | 86 / 81 | 15.9 | faded ends | corr 1.00; zeros 4.13s@95.9 |
| `Restore_Sounds/PeterPan_20201201.mp3` | mp3 44.1k st 128k | 1255.4 | 0.9 | -17.8 | -13.5 / -16.5 | 151 / 129 | 16.2 | faded ends | clip pairs 1738; corr 1.00; zeros 1.65s@1253.8 |
| `Restore_Sounds/Pictures_from_Italy_20191231.mp3` | mp3 48k st 128k | 1523.1 | -0.6 | -28.9 | -23.5 / -26.5 | 413 / 155 | 16.8 | faded ends | corr 1.00 |
| `Restore_Sounds/Pillow_Talk_20191230.mp3` | mp3 44.1k st 128k | 730.2 | -0.5 | -23.3 | -18.8 / -21.8 | 156 / 140 | 16.7 | faded ends | corr 1.00; zeros 15.85s@293.7 |
| `Restore_Sounds/Pinchon_20201201.mp3` | mp3 44.1k st 128k | 125.3 | -12.8 | -31.1 | -28.0 / -31.6 | 258 / 86 | 3.3 | faded ends | corr 0.52; zeros 3.71s@121.5 |
| `Restore_Sounds/Pinky_to_Pinky_20200106.mp3` | mp3 44.1k st 128k | 306.4 | -1.8 | -28.1 | -24.6 / -27.6 | 135 / 129 | 16.6 | click (z=12) | corr 1.00 |
| `Restore_Sounds/PortlandCityscape_20201201.mp3` | mp3 44.1k st 128k | 3843.6 | -0.5 | -30.1 | -30.0 / -32.4 | 16 / 11 | 15.9 | faded ends | corr 0.77; zeros 0.05s@3843.6 |
| `Restore_Sounds/Preparing_for_Bed_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | 2.0 | -15.5 | -12.4 / -15.2 | 151 / 135 | 16.6 | faded ends | clip pairs 81; corr 0.89 |
| `Restore_Sounds/Productive_Day_Ahead_20200229.mp3` | mp3 44.1k st 128k | 320.1 | -0.1 | -18.8 | -16.5 / -19.4 | 92 / 86 | 16.2 | faded ends | corr 0.77 |
| `Restore_Sounds/PutAwaytheDay_20191120.mp3` | mp3 44.1k st 128k | 168.0 | -0.8 | -24.9 | -16.6 / -18.3 | 161 / 145 | 16.1 | faded ends | corr 0.97 |
| `Restore_Sounds/Quiet_Mind_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | -0.2 | -20.2 | -18.4 / -21.3 | 92 / 86 | 16.1 | faded ends | corr 0.66 |
| `Restore_Sounds/Quintana_20201201.mp3` | mp3 44.1k st 128k | 252.6 | -0.5 | -19.4 | -16.3 / -18.8 | 318 / 129 | 15.9 | faded ends | corr 0.59; zeros 0.07s@0.0 |
| `Restore_Sounds/RainWindowDC_20200227.mp3` | mp3 44.1k st 128k | 902.5 | -1.0 | -36.5 | -32.7 / -39.3 | 81 / 5 | 16.6 | faded ends | corr -0.16 |
| `Restore_Sounds/RainforestAustraliaCapeYork_20201201.mp3` | mp3 44.1k st 128k | 1911.0 | -6.0 | -40.5 | -33.6 / -36.5 | 904 / 5 | 15.9 | faded ends | corr 0.01; zeros 1.94s@1909.1 |
| `Restore_Sounds/RainforestMalaysiaKinabatanganDawn_20201201.mp3` | mp3 44.1k st 128k | 2113.3 | -3.7 | -38.6 | -33.2 / -36.3 | 953 / 167 | 16.1 | faded ends | corr 0.07; zeros 0.25s@2113.0 |
| `Restore_Sounds/Rejuvenating_Sleep_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | 1.5 | -16.3 | -13.5 / -16.3 | 145 / 129 | 16.5 | faded ends | clip pairs 33; corr 0.86 |
| `Restore_Sounds/Relax_and_Fall_Asleep_20200229.mp3` | mp3 44.1k st 128k | 547.1 | 0.0 | -18.2 | -16.1 / -18.9 | 102 / 86 | 16.1 | faded ends | corr 0.80 |
| `Restore_Sounds/RelaxintoSleep_20191120.mp3` | mp3 44.1k st 128k | 816.7 | -0.1 | -21.4 | -14.0 / -17.0 | 167 / 151 | 16.1 | faded ends | corr 0.99 |
| `Restore_Sounds/Release_Into_Rest_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | -0.7 | -20.4 | -18.7 / -21.6 | 92 / 86 | 16.1 | faded ends | corr 0.67 |
| `Restore_Sounds/Releasing_Thoughts_20200229.mp3` | mp3 44.1k st 128k | 607.1 | 1.3 | -17.4 | -14.8 / -17.5 | 140 / 129 | 16.2 | faded ends | clip pairs 27; corr 0.83 |
| `Restore_Sounds/RestWellLittleOne_20201201.mp3` | mp3 44.1k st 128k | 100.1 | -0.2 | -20.6 | -14.9 / -17.9 | 145 / 129 | 16.1 | faded ends | corr 0.99; zeros 4.13s@95.9 |
| `Restore_Sounds/Rest_and_Restore_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | 2.0 | -15.1 | -11.9 / -14.8 | 151 / 135 | 16.4 | faded ends | clip pairs 107; corr 0.90 |
| `Restore_Sounds/Rhythmic_Falling_Back_to_Sleep_20200229.mp3` | mp3 44.1k st 128k | 607.1 | 0.7 | -15.9 | -12.9 / -15.7 | 140 / 129 | 16.5 | faded ends | clip pairs 20; corr 0.88 |
| `Restore_Sounds/Rings_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -8.5 | -24.7 | -23.5 / -27.0 | 113 / 108 | 13.8 | faded ends | corr 0.21 |
| `Restore_Sounds/Rise_Shine_Morning_20200229.mp3` | mp3 44.1k st 128k | 307.1 | 0.2 | -14.7 | -11.5 / -14.5 | 140 / 124 | 16.7 | faded ends | clip pairs 36; corr 0.91 |
| `Restore_Sounds/Rise_and_Shine_20191230.mp3` | mp3 44.1k st 128k | 589.0 | -1.0 | -23.9 | -19.4 / -22.4 | 129 / 113 | 16.7 | faded ends | corr 1.00 |
| `Restore_Sounds/RiverRainforestMalaysia_20201201.mp3` | mp3 44.1k st 128k | 2725.6 | -4.0 | -34.5 | -29.4 / -32.9 | 468 / 269 | 15.9 | faded ends | corr -0.08; zeros 0.26s@0.0 |
| `Restore_Sounds/RiverRainforestThailand_20201201.mp3` | mp3 44.1k st 128k | 3264.1 | -7.9 | -38.8 | -33.4 / -36.2 | 463 / 151 | 15.9 | faded ends | corr 0.04; zeros 0.40s@0.0 |
| `Restore_Sounds/RizalsOwnStoryofHisLife_20201201.mp3` | mp3 44.1k st 128k | 1361.3 | 0.2 | -18.9 | -14.9 / -17.9 | 178 / 161 | 15.9 | faded ends | clip pairs 1069; corr 1.00; zeros 3.59s@1357.7 |
| `Restore_Sounds/Rounded_Edges_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -6.8 | -22.0 | -20.6 / -24.1 | 113 / 108 | 11.3 | faded ends | corr 0.27 |
| `Restore_Sounds/SameMoon_20201201.mp3` | mp3 44.1k st 128k | 193.3 | -0.5 | -16.1 | -14.4 / -17.4 | 38 / 32 | 6.8 | faded ends | corr 0.51; zeros 1.78s@191.5 |
| `Restore_Sounds/SeacoleWonderfuleAdventures_20200229.mp3` | mp3 48k st 128k | 1304.5 | -0.5 | -17.0 | -13.9 / -16.9 | 155 / 141 | 16.7 | faded ends | corr 1.00 |
| `Restore_Sounds/Seas_and_Waves_20200229.mp3` | mp3 44.1k st 128k | 307.1 | 0.2 | -17.5 | -15.3 / -18.1 | 97 / 86 | 16.1 | faded ends | clip pairs 8; corr 0.83 |
| `Restore_Sounds/Seven_Instrument_Bath_20191230.mp3` | mp3 44.1k st 128k | 2693.5 | 3.1 | -23.9 | -19.2 / -22.2 | 231 / 215 | 16.4 | faded ends | clip pairs 66; corr 1.00 |
| `Restore_Sounds/ShelleysASixWeeksTour_20200229.mp3` | mp3 48k st 128k | 1307.0 | -0.4 | -15.5 | -12.3 / -15.2 | 155 / 141 | 16.7 | faded ends | corr 1.00 |
| `Restore_Sounds/ShoulderandNeckRelease_20201201.mp3` | mp3 44.1k st 128k | 230.6 | 0.6 | -17.2 | -12.7 / -15.7 | 108 / 92 | 16.2 | faded ends | clip pairs 1058; corr 0.94; zeros 0.47s@0.0 |
| `Restore_Sounds/ShrublandAustraliaNombinnieDawn_20201201.mp3` | mp3 44.1k st 128k | 1889.1 | -2.7 | -36.9 | -29.8 / -35.2 | 226 / 16 | 15.9 | faded ends | corr 0.22; zeros 1.70s@1887.4 |
| `Restore_Sounds/Side_Sleeper_20191230.mp3` | mp3 44.1k st 128k | 472.6 | -0.5 | -26.5 | -21.0 / -24.0 | 156 / 140 | 16.8 | faded ends | corr 1.00 |
| `Restore_Sounds/SimplyBeing_20200227.mp3` | mp3 44.1k st 128k | 616.6 | -2.1 | -24.6 | -16.2 / -18.9 | 161 / 145 | 15.9 | faded ends | corr 0.97 |
| `Restore_Sounds/Skogafoss_20200228.mp3` | mp3 44.1k st 128k | 1800.0 | -5.8 | -22.1 | -18.0 / -20.1 | 22 / 11 | 16.1 | faded ends | corr 0.42 |
| `Restore_Sounds/SleepAffirmation_20191120.mp3` | mp3 44.1k st 128k | 163.7 | -0.5 | -22.0 | -13.9 / -16.6 | 172 / 140 | 16.1 | faded ends | corr 0.98 |
| `Restore_Sounds/Sleep_Tight_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | -0.0 | -19.6 | -17.8 / -20.7 | 86 / 86 | 16.1 | faded ends | corr 0.73 |
| `Restore_Sounds/Sleeping_Soundly_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | 2.1 | -19.1 | -16.8 / -19.6 | 145 / 129 | 16.4 | faded ends | clip pairs 21; corr 0.76 |
| `Restore_Sounds/Sleeping_Well_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | 0.3 | -17.9 | -15.9 / -18.7 | 97 / 86 | 16.3 | faded ends | clip pairs 3; corr 0.80 |
| `Restore_Sounds/Slow_WakeUp_20191230.mp3` | mp3 44.1k st 128k | 680.6 | -0.4 | -17.6 | -14.4 / -17.4 | 167 / 151 | 16.8 | faded ends | corr 0.99; zeros 0.45s@680.2 |
| `Restore_Sounds/Slow_and_Gentle_Rise_20191230.mp3` | mp3 44.1k st 128k | 809.9 | -0.6 | -21.6 | -18.0 / -21.2 | 161 / 140 | 16.8 | faded ends | corr 1.00; zeros 1.80s@311.8 |
| `Restore_Sounds/Smiling_to_the_Body_20200106.mp3` | mp3 44.1k st 128k | 499.2 | -2.0 | -29.1 | -26.6 / -29.6 | 145 / 135 | 16.6 | click (z=19) | corr 1.00 |
| `Restore_Sounds/Snuggle_In_20191230.mp3` | mp3 44.1k st 128k | 307.6 | -0.6 | -25.0 | -20.1 / -23.1 | 124 / 113 | 16.8 | faded ends | L=R; zeros 4.61s@201.4 |
| `Restore_Sounds/SomewhereWithYou_20201201.mp3` | mp3 44.1k st 128k | 163.0 | -10.4 | -30.0 | -27.3 / -31.7 | 172 / 156 | 13.7 | faded ends | corr 0.66; zeros 0.37s@162.7 |
| `Restore_Sounds/SongForOne_20201201.mp3` | mp3 44.1k st 128k | 301.6 | -1.4 | -18.1 | -15.2 / -18.2 | 32 / 27 | 8.9 | faded ends | corr 0.38; zeros 0.33s@300.9 |
| `Restore_Sounds/Sound_Healing_Bath_20191230.mp3` | mp3 44.1k st 128k | 833.5 | -3.8 | -21.8 | -17.5 / -23.2 | 231 / 194 | 15.8 | faded ends | corr 0.43 |
| `Restore_Sounds/SpringpointLighthouse_20200228.mp3` | mp3 44.1k st 128k | 2700.8 | -0.9 | -27.2 | -26.0 / -28.8 | 22 / 11 | 16.7 | faded ends | corr 0.98 |
| `Restore_Sounds/StarrySky_20191120.mp3` | mp3 44.1k st 128k | 358.1 | -0.6 | -20.5 | -18.3 / -22.0 | 86 / 54 | 16.1 | faded ends | corr 0.65 |
| `Restore_Sounds/Starry_Night_Sky_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | 1.8 | -17.8 | -15.4 / -18.1 | 156 / 135 | 16.3 | faded ends | clip pairs 58; corr 0.80 |
| `Restore_Sounds/Start_Sleeping_Now_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | 2.4 | -18.1 | -15.7 / -18.5 | 151 / 135 | 16.5 | faded ends | clip pairs 70; corr 0.79 |
| `Restore_Sounds/Start_With_An_Open_Heart_20191230.mp3` | mp3 44.1k st 128k | 407.1 | -0.6 | -24.1 | -19.3 / -22.3 | 161 / 145 | 16.8 | faded ends | corr 1.00; zeros 10.79s@137.2 |
| `Restore_Sounds/Start_Your_Day_with_Ease_20200229.mp3` | mp3 44.1k st 128k | 122.1 | -0.1 | -18.2 | -16.0 / -18.9 | 92 / 86 | 16.1 | faded ends | corr 0.80 |
| `Restore_Sounds/Start_the_Day_in_Peace_20200229.mp3` | mp3 44.1k st 128k | 130.1 | 1.4 | -16.0 | -13.0 / -15.9 | 140 / 124 | 16.5 | faded ends | clip pairs 17; corr 0.88 |
| `Restore_Sounds/StormCloudForestMalaysia_20201201.mp3` | mp3 44.1k st 128k | 2395.0 | -4.2 | -35.3 | -31.8 / -35.7 | 81 / <20 | 15.9 | faded ends | corr 0.52; zeros 1.09s@2393.9 |
| `Restore_Sounds/StormRainforestMalaysiaBorneo_20201201.mp3` | mp3 44.1k st 128k | 2126.6 | -6.1 | -36.9 | -33.7 / -37.0 | <20 / <20 | 15.9 | faded ends | corr 0.42; zeros 0.81s@2125.8 |
| `Restore_Sounds/StormRainforestSriLanka_20201201.mp3` | mp3 44.1k st 128k | 2825.5 | -7.7 | -39.1 | -33.4 / -36.5 | 22 / 11 | 15.9 | faded ends | corr -0.02; zeros 0.39s@0.0 |
| `Restore_Sounds/Streams_of_Desire_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -2.8 | -20.3 | -18.5 / -21.6 | 108 / 75 | 16.1 | faded ends | corr 0.03 |
| `Restore_Sounds/Stretch_and_Shine_20191230.mp3` | mp3 44.1k st 128k | 710.3 | -0.4 | -24.5 | -19.6 / -22.6 | 151 / 135 | 16.8 | faded ends | corr 1.00; zeros 5.50s@555.9 |
| `Restore_Sounds/Summer_on_the_Lakes_20191231.mp3` | mp3 48k st 128k | 1670.1 | -0.5 | -30.4 | -24.8 / -27.8 | 425 / 144 | 16.8 | faded ends | corr 1.00 |
| `Restore_Sounds/Sunset_cello_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -3.8 | -22.8 | -20.3 / -22.9 | 113 / 81 | 16.0 | faded ends | corr 0.15 |
| `Restore_Sounds/Sweet_Dreams_20191230.mp3` | aac 44.1k st | 1873.9 | -0.1 | -20.0 | -12.7 / -15.8 | 161 / 151 | 19.4 | faded ends | corr 1.00; zeros 60.60s@1181.8 |
| `Restore_Sounds/Tackle_the_Day_20191230.mp3` | mp3 44.1k st 128k | 668.7 | -0.5 | -21.3 | -16.5 / -19.5 | 161 / 140 | 16.8 | faded ends | corr 1.00; zeros 14.47s@629.0 |
| `Restore_Sounds/TannerGateway_20200229.mp3` | mp3 48k st 128k | 1239.1 | -0.4 | -18.0 | -14.1 / -17.1 | 152 / 138 | 16.6 | faded ends | corr 1.00 |
| `Restore_Sounds/Tears_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -5.1 | -20.2 | -17.7 / -20.7 | 113 / 108 | 16.1 | faded ends | corr 0.24 |
| `Restore_Sounds/TemperateForestSpain_20201204.mp3` | mp3 44.1k st 128k | 2035.3 | -7.2 | -38.0 | -30.2 / -33.1 | 463 / 16 | 15.9 | faded ends | corr 0.04; zeros 3.10s@2032.2 |
| `Restore_Sounds/ThailandCambodiaandLaos_20201201.mp3` | mp3 44.1k st 128k | 929.3 | 0.1 | -16.7 | -13.9 / -17.0 | 86 / 81 | 15.9 | faded ends | clip pairs 1367; corr 1.00; zeros 3.18s@926.1 |
| `Restore_Sounds/ThankYouBreath_20200229.mp3` | mp3 48k st 128k | 1819.2 | -0.4 | -18.4 | -16.1 / -18.9 | 146 / 135 | 16.0 | faded ends | corr 0.69 |
| `Restore_Sounds/ThankYouBusyMind_20201201.mp3` | mp3 44.1k st 128k | 99.0 | -1.6 | -23.5 | -17.6 / -20.7 | 86 / 81 | 15.9 | faded ends | corr 1.00; zeros 1.97s@97.0 |
| `Restore_Sounds/Thankful_Body_20191230.mp3` | mp3 44.1k st 128k | 833.7 | -0.9 | -24.6 | -19.6 / -22.6 | 151 / 129 | 16.8 | faded ends | corr 1.00; zeros 1.74s@156.9 |
| `Restore_Sounds/TheGoodnessOfGratitude_20200229.mp3` | mp3 48k st 128k | 648.0 | -0.4 | -17.8 | -15.3 / -18.1 | 146 / 132 | 16.1 | faded ends | corr 0.79 |
| `Restore_Sounds/TheLilacThief_20200225.mp3` | mp3 48k mono 128k | 1330.3 | -4.6 | -30.1 | -26.7 | 152 / 141 | 20.3 | faded ends |  |
| `Restore_Sounds/TheSpaciousSideStretch_20201201.mp3` | mp3 44.1k st 128k | 210.9 | 0.4 | -17.1 | -12.7 / -15.7 | 102 / 86 | 16.2 | faded ends | clip pairs 1420; corr 0.95; zeros 0.77s@210.1 |
| `Restore_Sounds/TheStoryofMyLifebyHelenKeller_20201201.mp3` | mp3 44.1k st 128k | 1316.3 | 0.2 | -17.9 | -14.3 / -17.3 | 178 / 161 | 16.0 | faded ends | clip pairs 1131; corr 1.00; zeros 0.63s@1315.7 |
| `Restore_Sounds/TheTaleofJohnnyTownMouse_20201201.mp3` | mp3 44.1k st 128k | 843.2 | 1.0 | -16.9 | -12.9 / -15.9 | 140 / 124 | 16.2 | faded ends | clip pairs 1097; corr 1.00; zeros 1.49s@841.7 |
| `Restore_Sounds/TheThingsYourEyesHaveSeen_20201201.mp3` | mp3 44.1k st 128k | 257.2 | -0.4 | -14.6 | -12.4 / -14.7 | 291 / 70 | 15.9 | faded ends | corr -0.20; zeros 0.10s@0.0 |
| `Restore_Sounds/TheTwoWordsOfGratitude_20200229.mp3` | mp3 48k st 128k | 334.4 | -0.4 | -17.7 | -15.0 / -17.8 | 146 / 132 | 16.1 | faded ends | corr 0.76 |
| `Restore_Sounds/TheVelveteenRabbit_20201201.mp3` | mp3 44.1k st 128k | 1276.7 | 0.3 | -24.5 | -19.8 / -22.8 | 151 / 129 | 16.1 | faded ends | corr 0.99; zeros 0.24s@1276.1 |
| `Restore_Sounds/The_Bridge_Back_20200229.mp3` | mp3 44.1k st 128k | 307.1 | 0.1 | -16.7 | -14.0 / -16.8 | 140 / 129 | 16.2 | faded ends | clip pairs 1; corr 0.86 |
| `Restore_Sounds/There_is_a_Field_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -6.1 | -22.7 | -20.9 / -23.2 | 38 / 38 | 12.8 | faded ends | corr 0.20 |
| `Restore_Sounds/Thin_Singing_Bowl_10min_20200228.mp3` | mp3 44.1k st 128k | 611.9 | 5.2 | -27.6 | -21.4 / -24.5 | 436 / 436 | 16.8 | faded ends | clip pairs 378; corr -0.17 |
| `Restore_Sounds/Thin_Singing_Bowl_15min_20200228.mp3` | mp3 44.1k st 128k | 894.4 | 5.0 | -27.6 | -21.4 / -24.5 | 436 / 436 | 16.8 | faded ends | clip pairs 512; corr -0.17 |
| `Restore_Sounds/Thin_Singing_Bowl_3min_20200228.mp3` | mp3 44.1k st 128k | 188.3 | 3.2 | -27.6 | -21.4 / -24.5 | 436 / 436 | 16.8 | faded ends | clip pairs 40; corr -0.17 |
| `Restore_Sounds/Thin_Singing_Bowl_5min_20200228.mp3` | mp3 44.1k st 128k | 306.0 | 3.3 | -27.6 | -21.4 / -24.5 | 436 / 436 | 16.8 | faded ends | clip pairs 112; corr -0.17 |
| `Restore_Sounds/Three_Dim_Meditation_20191230.mp3` | mp3 44.1k st 128k | 456.8 | -0.6 | -23.5 | -18.9 / -22.0 | 161 / 145 | 16.7 | faded ends | corr 1.00; zeros 12.79s@337.4 |
| `Restore_Sounds/Tibetan_Healing_Sounds_20191230.mp3` | mp3 44.1k st 128k | 1827.1 | -6.4 | -28.4 | -26.3 / -29.2 | 113 / 108 | 16.1 | faded ends | corr 0.31 |
| `Restore_Sounds/Tibetan_Singing_Bowl_10min_20200228.mp3` | mp3 44.1k st 128k | 605.6 | -1.8 | -26.6 | -21.5 / -28.7 | 355 / 355 | 4.2 | faded ends | corr 0.09 |
| `Restore_Sounds/Tibetan_Singing_Bowl_15min_20200228.mp3` | mp3 44.1k st 128k | 892.5 | -1.9 | -26.6 | -21.5 / -28.7 | 355 / 355 | 4.2 | faded ends | corr 0.09 |
| `Restore_Sounds/Tibetan_Singing_Bowl_3min_20200228.mp3` | mp3 44.1k st 128k | 191.3 | -1.9 | -26.6 | -21.5 / -28.8 | 355 / 355 | 4.2 | faded ends | corr 0.09 |
| `Restore_Sounds/Tibetan_Singing_Bowl_5min_20200228.mp3` | mp3 44.1k st 128k | 318.8 | -1.9 | -26.6 | -21.5 / -28.8 | 355 / 355 | 4.2 | faded ends | corr 0.09 |
| `Restore_Sounds/TokyoRain_20191120.mp3` | mp3 44.1k st 128k | 2711.0 | -4.0 | -38.8 | -35.3 / -39.4 | 22 / 11 | 16.8 | faded ends | corr 0.36 |
| `Restore_Sounds/Twilight_Painting_20191231.mp3` | mp3 48k st 128k | 1360.3 | -0.0 | -26.9 | -22.0 / -25.0 | 234 / 108 | 16.7 | faded ends | corr 1.00 |
| `Restore_Sounds/Twists_and_Flow_20191230.mp3` | mp3 44.1k st 128k | 601.9 | -0.2 | -23.6 | -18.9 / -21.9 | 86 / 75 | 16.8 | faded ends | corr 0.98 |
| `Restore_Sounds/TwoMinutesforYou_20201201.mp3` | mp3 44.1k st 128k | 121.5 | -0.1 | -22.5 | -18.5 / -21.5 | 86 / 81 | 15.9 | faded ends | corr 0.97; zeros 0.43s@0.0 |
| `Restore_Sounds/Unguided_timer_10_20200229.mp3` | mp3 44.1k st 128k | 614.1 | -0.4 | -17.6 | -15.9 / -18.7 | 86 / 59 | 6.6 | faded ends | corr 0.37 |
| `Restore_Sounds/Unguided_timer_20_20200229.mp3` | mp3 44.1k st 128k | 1220.1 | -0.2 | -17.6 | -15.9 / -18.7 | 86 / 59 | 6.5 | faded ends | corr 0.37 |
| `Restore_Sounds/Unguided_timer_30_20200229.mp3` | mp3 44.1k st 128k | 1798.0 | -0.9 | -23.2 | -21.5 / -24.3 | 86 / 59 | 5.8 | faded ends | corr 0.37 |
| `Restore_Sounds/Unguided_timer_5_20200229.mp3` | mp3 44.1k st 128k | 318.1 | -0.5 | -17.7 | -15.9 / -18.7 | 86 / 59 | 6.8 | faded ends | corr 0.37 |
| `Restore_Sounds/Unique_Body_20191230.mp3` | mp3 44.1k st 128k | 995.6 | -0.5 | -24.5 | -19.8 / -22.8 | 151 / 129 | 16.7 | faded ends | corr 1.00; zeros 2.39s@640.1 |
| `Restore_Sounds/Unwind_20200229.mp3` | mp3 44.1k st 128k | 1207.1 | 0.6 | -17.0 | -14.9 / -17.6 | 102 / 86 | 16.3 | faded ends | clip pairs 16; corr 0.83 |
| `Restore_Sounds/VerneTwentyThousand_20200229.mp3` | mp3 48k st 128k | 1357.2 | -0.5 | -16.0 | -12.4 / -15.4 | 155 / 138 | 16.7 | faded ends | corr 1.00 |
| `Restore_Sounds/WakeUp_Stretch_20200225.mp3` | mp3 44.1k st 128k | 669.2 | -1.0 | -21.7 | -16.8 / -19.8 | 161 / 140 | 16.7 | faded ends | corr 0.99 |
| `Restore_Sounds/WakeUp_and_Smile_20191230.mp3` | mp3 44.1k st 128k | 254.6 | -0.5 | -18.4 | -13.6 / -16.6 | 156 / 140 | 16.6 | faded ends | corr 0.99; zeros 7.45s@20.5 |
| `Restore_Sounds/WakeUp_the_Core_20200228.mp3` | mp3 44.1k st 128k | 635.9 | 0.1 | -23.1 | -18.8 / -21.7 | 86 / 81 | 16.7 | faded ends | clip pairs 16; corr 0.97 |
| `Restore_Sounds/Wake_the_Fire_20191230.mp3` | mp3 44.1k st 128k | 484.9 | -0.2 | -24.1 | -19.7 / -22.8 | 161 / 145 | 16.8 | faded ends | corr 1.00; zeros 6.59s@170.6 |
| `Restore_Sounds/Wake_up_2min_20200229.mp3` | mp3 44.1k st 128k | 130.1 | 0.3 | -17.3 | -14.8 / -17.6 | 92 / 86 | 16.2 | faded ends | clip pairs 7; corr 0.85 |
| `Restore_Sounds/Waking_with_Intention_20200229.mp3` | mp3 44.1k st 128k | 607.1 | -0.1 | -17.3 | -15.2 / -18.0 | 97 / 86 | 16.2 | faded ends | corr 0.83 |
| `Restore_Sounds/Wallwork_20191230.mp3` | mp3 44.1k st 128k | 805.7 | -0.6 | -22.9 | -17.9 / -20.9 | 161 / 145 | 16.7 | faded ends | corr 1.00; zeros 12.95s@641.9 |
| `Restore_Sounds/Wash_Away_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -4.5 | -21.8 | -19.2 / -22.0 | 113 / 81 | 16.1 | faded ends | corr 0.31 |
| `Restore_Sounds/Wash_Worries_Away_20200229.mp3` | mp3 44.1k st 128k | 307.1 | 0.4 | -16.2 | -13.9 / -16.7 | 97 / 86 | 16.2 | faded ends | clip pairs 13; corr 0.88 |
| `Restore_Sounds/Weehours_20191120.mp3` | mp3 44.1k st 128k | 263.7 | -1.0 | -20.2 | -14.4 / -17.4 | 167 / 151 | 15.5 | faded ends | corr 0.99 |
| `Restore_Sounds/WellsWarOfTheWorlds_20200229.mp3` | mp3 48k st 128k | 1383.3 | -0.2 | -16.3 | -12.8 / -15.8 | 152 / 138 | 16.6 | faded ends | corr 1.00 |
| `Restore_Sounds/WetlandAustraliaSweetwater_20201201.mp3` | mp3 44.1k st 128k | 2438.4 | -6.0 | -40.1 | -34.9 / -37.7 | 59 / 5 | 15.9 | faded ends | corr 0.08; zeros 0.52s@2437.9 |
| `Restore_Sounds/Whales_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -4.4 | -20.4 | -19.8 / -22.9 | 113 / 11 | 10.4 | faded ends | corr -0.02 |
| `Restore_Sounds/Whats_Not_Wrong_20200106.mp3` | mp3 44.1k st 128k | 213.8 | -0.3 | -25.0 | -24.3 / -27.3 | <20 / <20 | 16.6 | click (z=11) | corr 1.00 |
| `Restore_Sounds/WhereAnimalsTalkWestAfricanFolkLore_20201201.mp3` | mp3 44.1k st 128k | 1256.0 | 0.2 | -17.8 | -14.3 / -17.3 | 97 / 86 | 15.9 | faded ends | clip pairs 2171; corr 0.99; zeros 2.65s@1253.4 |
| `Restore_Sounds/WholeBodyRelaxation_20200227.mp3` | mp3 44.1k st 128k | 1402.5 | -0.6 | -22.9 | -16.0 / -19.0 | 167 / 151 | 16.1 | faded ends | corr 0.98 |
| `Restore_Sounds/Wise_Night_Release_20200229.mp3` | mp3 44.1k st 128k | 1807.1 | 2.6 | -17.6 | -15.2 / -17.9 | 156 / 140 | 16.4 | faded ends | clip pairs 43; corr 0.81 |
| `Restore_Sounds/WonderfulAdventuresofMarySeacole_20201201.mp3` | mp3 44.1k st 128k | 1408.7 | 0.2 | -18.1 | -14.1 / -17.1 | 178 / 156 | 15.9 | faded ends | clip pairs 2272; corr 1.00; zeros 11.72s@1397.0 |
| `Restore_Sounds/WoodlandSavannaAustralia_20201201.mp3` | mp3 44.1k st 128k | 2066.4 | -6.5 | -38.7 | -33.5 / -36.3 | 608 / 501 | 15.9 | faded ends | corr 0.08; zeros 0.72s@0.0 |
| `Restore_Sounds/WoodlandTropicalDayThailand_20201201.mp3` | mp3 44.1k st 128k | 2011.3 | -2.7 | -36.4 | -30.3 / -33.0 | 673 / 16 | 15.9 | faded ends | corr 0.06; zeros 0.73s@0.0 |
| `Restore_Sounds/Yin_for_Quiet_Mind_20200102.mp3` | aac 44.1k st | 921.4 | -0.0 | -18.7 | -13.6 / -16.7 | 151 / 140 | 19.5 | faded ends | corr 1.00; zeros 20.67s@872.5 |
| `Restore_Sounds/Yin_for_Quiet_Mind_20200303.mp3` | mp3 44.1k mono 128k | 0.4 | 4.2 | -4.4 | -1.5 | 490 / 388 | 20.7 | seamless cut | clip pairs 228 |
| `Restore_Sounds/Yoga_Nidra_20191230.mp3` | aac 44.1k st | 1917.8 | -17.1 | -40.6 | -33.3 / -36.3 | 151 / 135 | 14.3 | faded ends | L=R |
| `Restore_Sounds/You_Are_Enough_20191230.mp3` | mp3 44.1k st 128k | 396.8 | -0.5 | -23.1 | -18.2 / -21.3 | 156 / 140 | 16.8 | faded ends | corr 1.00; zeros 17.20s@247.7 |
| `Restore_Sounds/You_are_Loved_20200211.mp3` | mp3 44.1k st 128k | 1800.1 | -5.4 | -20.9 | -18.6 / -21.6 | 113 / 108 | 16.1 | faded ends | corr 0.36 |
| `Restore_Sounds/YouveGotThis_20201201.mp3` | mp3 44.1k st 128k | 74.1 | 0.0 | -23.5 | -19.8 / -23.0 | 86 / 81 | 15.9 | faded ends | corr 0.96; zeros 2.08s@72.1 |
