# Stock volume law — from user volume to the samples sent to the amp

2026-10-01. Static RE of `firmware/riot_DFU_7_1_641.bin` (`analysis/riot.elf`); the key code was
byte-compared against the running slot ota_0 (7.1.642) in `backups/stock-flash-16MB-20261001.bin`
(sample loop, gain computation, ramp step, decoder scale: identical instructions, code shifted by
+0xB4). Nothing measured on hardware. **[bin]** = read from the disassembly / data, **[log]** =
`extracted/Debug-1.lines`, **[inf]** = inferred.

## TL;DR

    gain16 = floor( floor(v*v / 65535) * track_pct / 100 )        v = user volume, u16 0..65535
    out    = trunc_toward_zero( sample * gain16 / 65535 )         (gain16 == 65535: sample untouched)

- **Square law**: multiplier = (v/65535)^2 x track scale = **40*log10(volume %) dB**. No table, no
  exponent setting, no floor, no cap. 100 % = unity x track scale (so -6.0 dB mono / -3.9 dB stereo).
- App/shadow `v`, button value and display percent are all the same linear u16: % = v / 655.35.
- No limiter, clipper, EQ, high-pass, DC blocker or dither anywhere in the playback path. Plain
  integer multiply with truncation.
- Volume changes are linear ramps **of v** (so quadratic in amplitude), updated once per 512-sample
  render block. Track start: 0 -> v at 65535 per 2000 ms. Track stop/replace: v -> 0 at 65535 per 3000 ms.
  Volume change (button/app): fixed 400 ms.
- Buttons: 656 (1 %) per press, 1 % per 40 ms when held, range 0..65535.

## Method

radare2 targeted disassembly (no `aaa`) + a python literal-pool xref helper (string -> literal word ->
`l32r` -> function entry; `call8` scan for callers). Chain followed: log strings `_set_volume` /
`update_volume` / `_volume_scale` -> audio task -> per-player "processor" struct -> the two processor
functions named by their `__func__` strings `audio_processor_execute` and
`audio_processor_execute_late`. ROM soft-float helpers by address as in `stock-led-mapping.md`
(0x4000c938 `__floatunsidf`, 0x40002954 `__divdf3`, 0x4006358c `__muldf3`, 0x40002b30
`__fixunsdfsi`; 0x40218dfc = `__divsf3`).

## 1. Data path [bin]

    SD/HTTP source task -> decoder task 0x40113ea0 (WAV/MP3 -> i16)
       -> audio_processor_execute 0x401d03f8      channel conversion only (see 5)
       -> hatch_ringbuf_enqueue_i16 0x401c7904    per-player render ring buffer (player+0x1e0)
    I2S render task (audio_driver_i2s.c, loop around 0x40105469)
       -> ringbuf dequeue 0x401c7d18              <= 512 samples per pass (256 when up-mixing)
       -> audio_processor_execute_late 0x401d05a8 VOLUME (+ mono->stereo duplication if needed)
       -> i2s_channel_write 0x4019d44c            buffer 0x3ffc447c, no further processing

Two players exist (cross-fade = both run, each with its own gain); the render task is attached to one
player's processor at a time (`audio_driver_i2s_attach_processor` 0x40105c28 on "Advanced to next
track"), so there is no mixer and therefore no summing/saturation stage.

Processor struct P = player + 0x1e0 (ring buffer, 152 bytes) followed by:

| P+ | player+ | field |
|---|---|---|
| 152 | 0x278 | -> format block F (player+0x1cc): F[0] valid, **F[1] u8 track scale %** (player+0x1cd, written by the decoder @0x401142aa), F+4 sample rate, F+8 source channels, F+12 render channels |
| 156/160 | | channel-conversion carry state (0x7fffffff = empty) |
| 164 | 0x284 | pending fade duration, ms (written by `_set_volume`) |
| 168 | 0x288 | u16 **current volume** `cur` |
| 170 | 0x28a | u16 **gain16** actually applied |
| 174 | 0x28e | u16 **target volume** |
| 176 | 0x290 | float: ramp interval, frames per volume unit |
| 180 | 0x294 | rate x render channels / 10 (samples per 100 ms; upper bound of one gain update chunk, @0x401142d0) |

## 2. The volume law [bin]

`audio_processor_execute_late`, gain computation @0x401d072f / 0x401d0791 and sample loop @0x401d0602:

    0x401d0791  mull   a8, a9, a9            ; cur * cur            (u32, max 0xFFFE0001)
    0x401d0797  muluh  a8, a8, 0x80008001 ; srli 15   ; / 65535 (floor)
    0x401d079f  l8ui   a10, F, 1             ; track scale percent
    0x401d07a2  mull   a8, a8, a10
    0x401d07aa  muluh  a8, a8, 0x51eb851f ; extui 5,16 ; / 100 (floor) -> gain16
    0x401d07b6  s32i   (gain16<<16 | cur) -> P+168

    0x401d0602  l16ui  a8, P, 170            ; gain16
    0x401d0605  l16si  a9, [buf]
    0x401d0608  beq    a8, 0xffff -> skip    ; unity: sample left untouched
    0x401d060e  mull   a8, a8, a9            ; gain16 * sample (signed 32-bit)
    0x401d0613  mulsh/add/srai 15/sub sign   ; signed divide by 65535, truncating toward zero
    0x401d0621  s16i   a8, [buf]

- Exponent is a hard-coded 2 (integer `v*v`); there is no float `pow`, no config-struct exponent and
  no cloud key for it (unlike the light's `bG`).
- No floor term and no cap: `update_volume` 0x40133658 -> `audio_task_set_volume` 0x40108ef0 ->
  event 9 -> `_set_volume` 0x40107124 pass the u16 unchanged (only the fade duration is limited, to
  30000 ms). v = 65535 with a 100 % track would be bit-exact pass-through; with the real track scales
  the maximum gain16 is 32767 (mono) / 41942 (stereo).
- Percent <-> u16 is linear: test command `TMV%02lx` computes `trunc(pct * 655.35)` (0x4011a37d,
  double 0x40847ACCCCCCCCCD); the clock display shows `(v + 327.675) / 655.35` (0x401336f5).
  Log: `"v":13000` = 19.8 % [log].
- Low end: integer truncation makes gain16 = 0 below v = 363 (0.55 %) for 50 %/64 % tracks (v = 512 for
  the 25 % pink noise). gain16 = 0 also makes the render task request amp-off (0x401056e6 ->
  0x40104e14, 3 s timer). At 1 % a full-scale sample becomes 1 LSB: the bottom few percent are
  effectively silent / bit-crushed. No dither.

### Table (v = trunc(% x 655.35), from the exact integer formula)

| user % | v | multiplier (track 100 %) | dB | mono 50 %: gain16 / dB | stereo 64 %: dB | peak LSB out (mono, 0 dBFS file) |
|---|---|---|---|---|---|---|
| 1 | 655 | 0.00009 | -80.8 | 3 / -86.8 | -86.8 | 1 |
| 5 | 3276 | 0.00249 | -52.1 | 81 / -58.2 | -56.0 | 40 |
| 10 | 6553 | 0.0100 | -40.0 | 327 / -46.0 | -43.9 | 163 |
| 20 | 13107 | 0.0400 | -28.0 | 1310 / -34.0 | -31.8 | 654 |
| 30 | 19660 | 0.0900 | -20.9 | 2948 / -26.9 | -24.8 | 1473 |
| 40 | 26214 | 0.1600 | -15.9 | 5242 / -21.9 | -19.8 | 2620 |
| 50 | 32767 | 0.2500 | -12.0 | 8191 / -18.1 | -15.9 | 4095 |
| 60 | 39321 | 0.3600 | -8.9 | 11796 / -14.9 | -12.7 | 5897 |
| 70 | 45874 | 0.4900 | -6.2 | 16055 / -12.2 | -10.1 | 8027 |
| 80 | 52428 | 0.6400 | -3.9 | 20971 / -9.9 | -7.8 | 10485 |
| 90 | 58981 | 0.8100 | -1.8 | 26541 / -7.9 | -5.7 | 13270 |
| 100 | 65535 | 1.0000 | 0.0 | 32767 / -6.0 | -3.9 | 16383 |

Reference points: this unit's routines `v` = 13000 (19.8 %) -> -28.1 dB (-34.1 dB after the mono
scale) [log + RDL_data.ini]; factory default routines `"v":32767` (50 %) -> -12.0 dB (-18.1 dB mono)
[bin, JSON in rodata at file offset ~0xa5d85]. "dB after scale" for the override tracks: subtract
12.0 (pink 25 %), 9.1 (dryer 35 %), 11.4 (heartbeat 27 %), 7.1 (Thunderstorm 44 %) instead of 6.0/3.9.

## 3. Ramps [bin + log]

`_set_volume(player, v, dur_ms, type)` 0x40107124 stores target (P+174) and duration (P+164); if
target == current the duration is zeroed. `type == 1` scales the duration by |delta|/65535.

`execute_late` @0x401d066d, once per call (chunk = min(samples in this call, P+180), i.e. the whole
<= 512-sample block):

    if dur != 0:  interval = (dur_ms * rate / 1000) / |target - cur|   frames per unit (float); dur = 0
    if interval <= FLT_EPSILON (0x34000000):  cur = target
    else: step = trunc( (chunk / channels) / interval );  cur moves toward target by step (clamped)
    gain16 recomputed from cur (section 2)

- The ramp is **linear in v**, hence **quadratic in amplitude** (a fade-in starts very gently, a
  fade-out drops fast at first in dB terms and has a long quiet tail).
- Not per-sample: the gain is constant within a render block and steps between blocks —
  512 mono frames = 16 ms at 32 kHz, 256 stereo frames = 5.8 ms at 44.1 kHz. E.g. 0 -> 13000 in 396 ms
  at 32 kHz = ~25 steps of ~525 units.
- Side effect of `trunc`: if the ramp is slower than one unit per block the step is 0 and `cur` does
  not move in that block (very slow fades are not something this code does well) [inf from code].
- Track start (`_start_audio_player` 0x40107490): `dur = 1000*|cur - v| / (65535000 / fadeIn_ms)`
  (literal 0x03E7FC18 @0x400d313c), `fadeIn_ms` from the play message; `__play_track` passes 2000
  (0x4013b120). `cur` starts at 0. => rate 65535 per 2 s; log `Set volume to 13000 in 396ms` = 13000 x
  2000 / 65535 = 396.7 OK. BT/command plays can pass their own `fadeInDurationMs`.
- Track stop / replaced by next (0x401079d0): `_set_volume(player, 0, cur*1000/21845)` (magic
  0xC000C001 >> 46) => rate 65535 per 3 s; log `Set volume to 0 in 595ms` = 13000 x 3000 / 65535 OK.
  So "396 ms in / 595 ms out" are not constants: they are 2 s / 3 s full-scale rates at v = 13000
  (at 50 % it is 1000 ms in / 1500 ms out). While a player is fading out further volume commands are
  dropped ("Volume command ignored because of fade-out").
- Volume change from buttons / app / shadow: `update_volume` calls
  `audio_task_set_volume(v, 400 ms, FIXED_DURATION)` (movi 0x190 @0x40133660).
- Pause / shutdown paths use `_set_volume(player, 0, 0)` = immediate (see `recovery-reset.md`).

## 4. What is NOT in the path [bin]

Read end to end: decoder output -> `execute` -> ring buffer -> `execute_late` -> `i2s_channel_write`.
There is no biquad / IIR state, no high-pass or DC blocker, no EQ, no soft limiter or `clamps`
saturation (not needed: gain <= 1, single player, no mixing), no dither, no noise gate other than the
gain16 == 0 amp-off. The DC offsets and sub-bass in the 2017 files therefore reach the amp unfiltered
(only attenuated by the gain); any high-pass is acoustic/analog (amp input coupling, speaker) [inf].

## 5. Channels and I2S format [bin, slot behaviour inf]

- Amp channel count for this hardware (v7.0.0): 0x40104e60 returns **1**. Render channels (decoder
  @0x401142b5): `src < amp_ch ? amp_ch : min(2, src)` -> **mono file -> 1 slot-mode mono, stereo file
  -> 2 (true stereo frames)**; matches "Render Channels: 2 -> 1 / 1 -> 2" [log].
- Stereo file: L and R are written unchanged to the two I2S slots (both scaled by the same gain16).
  The firmware does **not** down-mix on this hardware; which channel is heard is decided by the
  amp's slot strap (not resolvable statically). The (L+R)/2 down-mix code exists (`execute`
  @0x401d0474, sum, arithmetic >>1 rounded toward zero) but is only reachable for source 2 / render 1,
  which this build never selects (0x402144fc returns constant 2).
- Mono file: slot mode mono, `slot_mask = RIGHT` (`audio-init.md`), i.e. one slot carries the signal
  and the other the ESP32 "constant" (0). `execute` @0x401d04d3 swaps each pair of consecutive mono
  samples (with a carry across calls) — the usual ESP32 16-bit-mono FIFO word-order compensation,
  level-neutral [inf for the reason]. If the amp averaged L+R this would cost 6 dB versus writing
  both slots; an NS4168-class part selects one slot by its CTRL level, so no level difference is
  expected, but that is unverified.
- Mono -> stereo duplication (`execute_late` @0x401d0651, word = s<<16 | s) only for source 1 /
  render 2 (2-channel-amp hardware).
- **No bit shift** before `i2s_channel_write`: 16-bit samples, 16-bit slots, MSB-justified
  (`bit_shift = 0`). Full-scale digital input to the amp is never reached: max peak 16383 (mono) /
  20971 (stereo, per channel).

## 6. Buttons, defaults, limits [bin]

Volume button handler 0x40133858(dir) (wrappers 0x401339a8 up / 0x401339b4 down):

- ignored unless a sound is active (`G+0x20a8 != 0`) and flag byte `G+0x2d4c == 0`;
- base value = `riot.current.sound.v` (G+0x2288);
- first event of a press: step = 656 x 1 (`x41 << 4` @0x401338a6) = **1.001 %**;
  after the hold delay (`G+0x2028` ticks): 656 per elapsed 40 ms (`/40` @0x4013395b) = **25 %/s**;
- up: `min(65535, v + step)`, down: `max(0, v - step)`; reaching 0 or 65535 parks the state machine
  until the value changes. Then `update_volume(new, show_on_clock = 1)` (400 ms ramp).
- dB per press (40*log10((v +/- 656)/v)): at 5 %: +3.2 / -3.9; 10 %: +1.7 / -1.8; 20 %: +0.85 / -0.89;
  30 %: +0.57; 50 %: +0.34; 80 %: +0.22. The step is constant in v, not in dB.
- `update_volume` writes the same value to `audio.volume` (G+10), `restore.sound.v` (G+0x4f8) and
  `riot.current.sound.v` (G+0x2288) — the button changes the volume of the current step.

Defaults and special levels:

- No separate first-boot volume constant was found; the volume comes from the routine/step being
  played. Factory default routines carry `"v":32767` (50 %), one carries `"v":0` [bin]. This unit's
  own routines: 13000 / 13107 (20 %) [RDL_data.ini, log].
- Factory self-test (fn 0x4011b860): 0x9999 = 60 % for the TMW/TMZ/TMS sound tests, then a sweep
  0 -> 100 -> 0 % in 10 % steps every 400 ms, then 0x6666 = 40 % [bin].
- Fallback alarm (`play_fallback_wav_alarm_file`, Wind_Chimes) and routine steps use the step's own
  `v` through the same path. No alarm "time-to-rise" ramp, no per-mode or per-track maximum, no
  boot-chime level and no safety limiter were found in the audio task / processor; the only
  per-track term is the scale % (`stock-audio-analysis.md` section 6). `ignoreVolume` (routine step flag)
  and the button lock mask exist but only gate *whether* the volume is changed, not its range.
  Not traced: whether the shadow/JSON parser clamps `v` (the type is u16, so 65535 is the natural
  limit), and the shadow `"mute"` flag.

## 7. What this means for an ESPHome software volume that is dB-linear from -49 dB (0.0) to 0 dB (1.0)

Assuming our SD player applies the same per-track scale (0.50 / 0.64 / overrides) and ESPHome volume
`x` gives `-49 * (1 - x)` dB. Stock user-volume multiplier is 40*log10(p) dB, so

    x = 1 + 40*log10(p) / 49          (p = stock volume as a fraction)
    p = 10 ^ (-49 * (1 - x) / 40)

| stock % | stock dB (before track scale) | ESPHome volume x |
|---|---|---|
| 1 | -80.8 | not reachable (below -49 dB) |
| 5 | -52.1 | not reachable (x = 0.0 is stock 5.96 %) |
| 10 | -40.0 | 0.184 |
| 20 (this unit's routines: 13000 -> -28.1) | -28.0 | 0.429 (0.426) |
| 30 | -20.9 | 0.573 |
| 40 | -15.9 | 0.675 |
| 50 (factory routines) | -12.0 | 0.754 |
| 60 | -8.9 | 0.819 |
| 70 | -6.2 | 0.874 |
| 80 | -3.9 | 0.921 |
| 90 | -1.8 | 0.963 |
| 100 | 0.0 | 1.000 |

Reading it the other way: ESPHome 0.0 / 0.25 / 0.5 / 0.75 = stock 6.0 % / 12.1 % / 24.4 % / 49.4 %.

Consequences:

- The whole stock range from 6 % upward maps onto ESPHome 0..1, but compressed toward the top: the
  stock "everyday" range 15-50 % is ESPHome 0.33-0.75, and everything above 0.75 is louder than the
  factory default. `volume_initial: 40%` (-29.4 dB) is stock 18 % — about where this unit was found
  (19.8 %). The percentages are not interchangeable: ESPHome 0.5 = -24.5 dB, stock 50 % = -12 dB.
- 100 % is the same in both (unity x track scale), so no extra cap is needed once the per-track
  scale is in the player; without the scale we are 6 dB (mono) hotter than stock at every setting.
- A stock button press is 1 % of v, which is 0.85 dB at 20 % and 0.34 dB at 50 %. A fixed ESPHome
  step of 0.02 (= 0.98 dB) is close to the stock feel around 15-20 % and coarser above; 0.01
  (0.49 dB) matches the stock feel around 35-50 %.
- To mimic the stock ramps: fade in over (p x 2 s), out over (p x 3 s), linear in p (not in dB);
  400 ms for a volume change. The stock gain steps per 6-16 ms block, so nothing finer is required.
- Stock applies no high-pass / DC blocker / limiter; whatever we add (150 Hz high-pass in the prepared
  files) is our own choice, not a reproduction of firmware behaviour.

## Confidence

| item | confidence |
|---|---|
| square law, integer formula, truncation, unity bypass | high (instruction-level, same bytes in 7.1.642) |
| no filter / limiter / dither / mixer in the path | high for the path read (decoder output -> i2s write); codec-internal (ADF mp3/wav decoder) not inspected |
| ramps: linear in v, per-block, 2 s / 3 s full-scale rates, 400 ms on volume change | high (constants + both log lines reproduce exactly) |
| button step 656, repeat 656 per 40 ms, 0..65535 | high for step and clamp; hold-delay value and the meaning of the two gating flags not decoded |
| percent = v / 655.35 | high |
| stereo rendered as two slots without down-mix, mono in one slot | medium-high for the firmware side; what the amp does with the slots is unverified |
| no mode-dependent cap / alarm rise | medium (absence of evidence in the audio path and volume callers; cloud-side behaviour unknown) |
