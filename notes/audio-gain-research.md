# Audio gain structure — research and recommendation

Date 2026-10-01. Desk research plus the local notes; nothing was measured on the unit and the device was not
contacted. Chain: ESP32 I2S (16-bit mono, 32/48 kHz) → NS4188 class-D amplifier (U2) → one small speaker,
5 V / 1 A supply, digital volume only.

Marking: **(D)** datasheet fact · **(P)** published guidance / study · **(M)** measured earlier in this project
(local notes) · **(I)** my engineering inference, not verified.

## 0. Things to know before reading the rest

- **No NS4188 datasheet exists publicly** (searched Nsiway/纳芯威, LCSC, alldatasheet, distributor sites).
  Everything under "amplifier" is from the **NS4168** datasheets (same vendor, same ESOP-8 outline, same
  CTRL-pin scheme that the firmware behaviour matches). Whether the NS4188 has the same power, gain and
  NCN behaviour is **unverified**.
- **The NS4168 datasheet does not state the digital-to-output gain** (output voltage for 0 dBFS). So "does a
  full-scale sine clip at 5 V?" cannot be answered from a primary source; see §1.3 for the inference.
- **The observation record is confounded.** `docs/journal.md` (19:05) attributes the "like someone ripping
  something" sound to `use_apll: true` *at any volume*, and the "perfect" verdict was given at 80 % volume
  with a file peaking at −5 dBFS. On our taper 80 % = −9.8 dB, so **"perfect" was heard with peaks around
  −15 dBFS at the amp**. We have no clean observation of prepared music at 100 % without APLL, and none of
  full-scale music at 100 % without APLL. The distortion-at-full-scale claim should be re-tested before it is
  treated as a fact (test plan in §7).
- The speaker's impedance, diameter and rating are **not recorded anywhere** in the notes. All power and SPL
  numbers below are given for both 4 Ω and 8 Ω.

## 1. The amplifier (NS4168 as stand-in for NS4188)

Sources: ChipSourceTek NS4168 datasheet V1.3 (English) <https://www.chipsourcetek.com/Uploads/file/NS4168.pdf>;
Nsiway "NS4168 user manual V0.9" (2015), machine-translated copy
<http://robu.in/wp-content/uploads/2021/08/1046862-NS4168_EN_datasheet.pdf>, Chinese original
<https://m5stack.oss-cn-shenzhen.aliyuncs.com/resource/docs/datasheet/core/NS4168_CN_datasheet.pdf>;
LCSC listing <https://www.lcsc.com/product-detail/C910588.html>.

### 1.1 Datasheet facts (D)

| Item | Value |
|---|---|
| Supply | 3.0–5.5 V (V0.9: recommended 3–5.25 V, abs. max 5.5 V) |
| Output power | **2.5 W into 4 Ω at 5 V, 1 kHz, THD+N = 10 %**; 1.2 W at 3.6 V. No 1 % figure in the table, **no 8 Ω figure at all** |
| THD+N | 0.2 % at 1 W / 4 Ω / 5 V. From the THD-vs-power curve (read off the graph): ~0.2–0.3 % up to ≈1.2–1.5 W, rising steeply to ≈2 % around 2–2.3 W |
| Efficiency | 80 % at 2.5 W / 4 Ω / 5 V |
| Quiescent / shutdown | 13 mA / 1 µA |
| SNR / PSRR | 85 dB (at 2 W) / −80 dB at 217 Hz, −72 dB at 20 kHz |
| Modulation | filterless, spread-spectrum PDM, 430 kHz; bridge (BTL) output |
| CTRL pin | 0–0.4 V = shutdown; 0.9–1.15 V = left channel; 1.5 V–VDD = right channel. **No left+right mix mode** |
| CTRL one-wire pulses (V0.9 manual only) | a pulse train on CTRL (1–12 µs high/low, >100 µs low = off) selects one of 11 input high-pass corners: 1 rising edge = HPF2 **28 Hz** (the plain "enable" case), 3 → 40 Hz, 4 → 65 Hz, 5 → 120 Hz, 6 → 240 Hz, 7 → 458 Hz, 8 → 910 Hz, 12 → 20 Hz |
| Gain | **not specified.** Only "max. attenuation gain −10 dB" (the NCN range). No gain-select pin |
| NCN ("no-clip", anti-distortion AGC) | detects output clipping caused by "input signal overload or battery voltage drop" and reduces gain; attack 10 ms, release 1.1 s, up to −10 dB |
| Sample rates | 8–96 kHz, automatic rate detection |
| Clocking | slave only; **no MCLK pin**. BCLK may be 16/24/32/48/64 × fs; table lists 44.1 kHz at 32 fs explicitly (printed "1.422 MHz", should be 1.4112) |
| I2S format | V1.3: "I2S format (BCLK delay one clock)", i.e. Philips; the stock firmware nevertheless drives it MSB-justified (M, `audio-init.md`) |
| Protections | over-current (auto-recover), over-temperature, under-voltage shutdown, power-on/off pop suppression |
| Layout / EMI | filterless; keep output traces short; ferrite beads + capacitors at the outputs for harsh EMI (matches FB1–FB3 + C7/C8 next to U2 on our board); 100 µF + 1 µF at VDD |

### 1.2 What this means for CTRL on our board (I)

The firmware toggles CTRL through the AW9110B expander over I2C, which cannot produce 1–12 µs pulses. So the
amp sees one rising edge → channel by level (right, per the stock `slot_mask=RIGHT`) and, if the NS4188 has the
NS4168's filter, the default **28 Hz** input high-pass. That is far too low to protect a small speaker; the
amp does not do our bass management for us.

### 1.3 Does 0 dBFS clip the output at 5 V? (I)

- BTL swing at 5 V is at most ≈ ±4.5–4.8 V. 2.5 W into 4 Ω is 3.16 V rms = 4.47 V peak, and the datasheet
  calls that the 10 % THD point, i.e. already clipped. Clean power into 4 Ω is ≈ 1.5–2 W.
  Into 8 Ω the same voltage limit gives roughly **1.2–1.4 W** (estimate; no datasheet figure).
- The datasheet's NCN text says the function exists to handle "input signal overload". A digital input cannot
  be overloaded unless full scale maps above the rail, so **the internal gain very probably puts 0 dBFS at or
  above clipping for at least part of the supply range**. (Comparable I2S amplifiers such as the MAX98357A
  have selectable gains whose upper settings put 0 dBFS above a 5 V rail — stated from memory, datasheet not
  re-read for this note: <https://www.analog.com/media/en/technical-documentation/data-sheets/max98357a-max98357b.pdf>.)
- With NCN the symptom of over-driving is not hard clipping but **gain pumping**: 10 ms of clipped output,
  then up to 10 dB of gain reduction that recovers over 1.1 s. On steady noise that is inaudible (the level
  just settles lower); on music with bass hits it is audible as ducking and brief crunch. That fits "water
  noise fine at 100 %, music not", but it is a hypothesis.
- **Does the datasheet give a reason to stay at or below −6 dBFS? Not explicitly.** The indirect reasons are
  the NCN threshold (above), the supply budget (§2) and the speaker (§2). −6 dBFS is a quarter of the power:
  ≤ ~0.6 W into 4 Ω, safely inside the 0.2 % THD region and well below any plausible clip point.

### 1.4 The 44.1 kHz half-speed bug (I, with D/M inputs)

- The amp is a clock slave. It cannot change how fast the ESP32 consumes samples, and our measurement is the
  speaker's own start→stop time (30 s for a 15 s clip, `logs/ratetest2.log`, mono 44.1 kHz). **The amp's rate
  detection cannot explain a doubled playback duration.** It could at most mis-play or mute.
- The amp supports 44.1 kHz at 32 fs (D), and the stock firmware runs the same board at 44.1 kHz with the
  same clock source, `mclk_multiple` 256 and `bclk_div` 8 (M, `audio-init.md`). So the hardware is fine.
- ESP32 divider arithmetic from the 160 MHz PLL: MCLK = 256 × fs → divider 19.53 (32 k), 14.17 (44.1 k),
  13.02 (48 k). All fractional, none special; nothing here predicts an exact 2× error for 44.1 k only. APLL
  not fixing it points the same way.
- So the cause is most likely in the software data path for that rate (ESPHome speaker/pipeline or the
  ESP-IDF driver's handling), not in clocks or the amp. Decisive test: logic analyser on GPIO25 (WS) during
  44.1 kHz playback. 22.05 kHz = clock configuration; 44.1 kHz with a 30 s duration = every sample is being
  sent twice (data path). Not found in upstream issue trackers in a quick search — **unresolved**.

## 2. Power budget and the speaker

### 2.1 Supply (D for the parts, I for the sum)

- Amp input power at 2.5 W out / 80 % = 3.1 W = **0.63 A at 5 V**; at 1 W out ≈ 0.26 A; at 0.6 W (−6 dBFS
  sine, 4 Ω) ≈ 0.16 A. Into 8 Ω roughly half of each.
- ESP32 with Wi-Fi: 95–100 mA receiving, 180–240 mA transmitting, with short higher peaks
  (figures quoted from memory of the Espressif ESP32 datasheet, not re-read for this note: <https://www.espressif.com/sites/default/files/documentation/esp32_datasheet_en.pdf>);
  through a linear 3.3 V regulator that is the same current on the 5 V rail.
- LEDs: 8 RGB + 12 warm white behind a boost converter. Stock caps the PWM at 50/37/25/25 % of full duty (M,
  journal 20:16) — plausibly a power-budget decision. Not measured; a few hundred mA at full white is likely.
- Sum at full-scale audio + Wi-Fi burst + bright light: **≈ 0.63 + 0.3 + 0.2–0.4 A, at or above the 1 A
  rating.** With the stock −6 dB the amp term falls to ≈ 0.16 A and the total stays near 0.7 A. This is the
  most convincing engineering reason for Hatch's 50 % scale.
- What a sag does: bass peaks draw up to ≈ 1.1 A peak (4.5 V / 4 Ω) for milliseconds. A 100 µF bulk capacitor
  cannot carry a 50–100 Hz half-cycle, so the adapter and cable must; 0.2–0.3 Ω of cable drops 0.2–0.3 V on
  each peak. Consequences in order of likelihood: the amp's clip point drops with the rail (more NCN action /
  distortion), LED brightness modulates with the bass, and only with a weak adapter does the ESP32 brown out
  (the 3.3 V regulator has > 1 V of margin). Average power is not the problem — music averages 12–18 dB below
  its peaks — peaks are.
- Realistic clean output: **≈ 1.5 W into 4 Ω or ≈ 1.2 W into 8 Ω** before distortion, and about
  **0.5–0.6 W** if we want the whole device comfortably inside 1 A in every state.

### 2.2 Small speaker in a sealed plastic housing (textbook acoustics, I for our unit)

- For constant sound pressure a cone's excursion rises 12 dB per octave as frequency falls (4× per octave),
  down to the system resonance. Below resonance a sealed box's output falls 12 dB/octave while excursion for a
  given voltage stays at its maximum. Energy below resonance therefore makes **movement and distortion but
  almost no sound**. (Overview: <https://www.eetimes.com/achieving-loud-rich-sound-from-micro-speakers/>;
  fixed high-pass as standard excursion protection: <https://patents.google.com/patent/US9693138B2/en>.)
- A 40–50 mm full-range driver typically has a free-air resonance of 150–250 Hz, higher once it is in a small
  sealed volume, and a linear excursion of well under 1–1.5 mm. Driven hard below ~150 Hz the voice coil
  leaves the gap (odd harmonics = "buzz"), the suspension bottoms, and the housing, grille and cable rattle —
  which is the buzz we heard on bass-heavy music.
- Standard practice: a **2nd-order (12 dB/oct) Butterworth high-pass at about the box resonance**, i.e.
  100–200 Hz for this size; 4th-order when loud output is required. Hatch's own newer masters do exactly this
  (M): 2-pole ≈ 90–100 Hz on the 2024 brown noise, steep ≈ 200 Hz on the 2022 Forest Lake, narration rolled
  off at 130–140 Hz. Our 150 Hz 2-pole sits in the middle and was confirmed by ear.
- The 2017 built-in tracks have no high-pass (M): pink noise, ocean and wind carry large energy below 100 Hz
  and DC offsets up to 768 LSB. At stock level that only wastes headroom and power; at full scale it is the
  worst case for the driver and the supply.

## 3. Infant / toddler hearing safety

### 3.1 Published (P)

- **Hugh et al., Pediatrics 2014;133(4):677–81**, "Infant sleep machines and hazardous sound pressure levels"
  (<https://pubmed.ncbi.nlm.nih.gov/24590753/>, doi:10.1542/peds.2013-3617). 14 machines at maximum volume,
  measured at 30, 100 and 200 cm with a correction for a 6-month-old's ear canal. All exceeded 50 dBA at
  30 cm; three exceeded 85 dBA, which over 8 h exceeds adult occupational limits. Secondary reports of the
  full text: all but one exceeded 50 dBA at every distance, range 68.8–92.9 dBA. Recommendations to families:
  place the machine as far from the infant as possible and never in the crib or on the rail; play it at a low
  volume; play it for a short duration. To manufacturers: limit the maximum output.
  (I could read the abstract only; the 100/200 cm details and the wording of the recommendations come from
  secondary summaries, e.g. <https://www.cnn.com/2014/03/03/health/noise-machines-study>.)
- **50 dBA** is the noise limit recommended for hospital nurseries / NICUs, quoted as such in the 2014 abstract.
  It is a nursery ambient-noise recommendation, not a damage threshold.
- **AAP 2023 policy statement and technical report**, "Preventing Excessive Noise Exposure in Infants, Children,
  and Adolescents", Pediatrics 2023;152(5): e2023063752 (policy,
  <https://publications.aap.org/pediatrics/article/152/5/e2023063752/194468/>) and e2023063753 (technical
  report). On sleep machines the technical report says, as quoted by secondary sources and by Hatch: if used,
  it may be safer to locate them as far away as possible from the infant, set the volume as low as possible
  and limit the duration of use. AAP's parent page (<https://www.healthychildren.org/English/news/Pages/sounds-the-alarm-on-excessive-noise-and-risks-to-children.aspx>)
  gives no number for sleep machines; it mentions > 70 dB over prolonged periods as potentially damaging and
  warns that the 85 dB / 8 h occupational limit must not be assumed safe for children.
  **The widely repeated "AAP says ≥ 7 ft (200 cm) and ≤ 50 dB" is not something I could confirm in AAP's own
  text** (the journal site returned 403). It appears to be the 2014 study's farthest test distance and the
  nursery limit, restated by parenting sites.
- Other limits for scale: NIOSH recommended exposure limit 85 dBA for 8 h, 3 dB exchange rate (adults, work;
  <https://www.cdc.gov/niosh/bulletin/2016/noise.html>). US EPA 1974: 70 dBA averaged over 24 h to prevent any
  measurable hearing loss (same page). WHO-ITU safe-listening standard H.870: 75 dBA for 40 h per week as the
  children's/sensitive-user dose (<https://www.who.int/publications/i/item/9789241515276>).
- **Hatch** publishes no maximum SPL. Its help article "Your Hatch and Decibel Level"
  (<https://help.hatch.co/hc/en-us/articles/34411273202071>, updated 2026-07) says only that at 5–10 ft from the
  baby in an average carpeted nursery "the absolute maximum volume is below 50 decibels", and repeats the AAP
  advice (far away, as low as possible).

### 3.2 What that means for us (I)

- A night is 10–12 h, every night: about 80 h per week. Scaling the WHO children's dose (75 dBA / 40 h) by equal
  energy gives ≈ 72 dBA; EPA's 24 h figure is 70 dBA. So **below ~70 dBA at the ear is the "not a hearing
  hazard" bound, and 50 dBA is the conservative target** that the paediatric literature uses. There is a 20 dB
  gap between "recommended" and "hazardous"; aim for the first, make the second impossible.
- Rough output estimate for our unit (assumptions: speaker ≈ 80–84 dB SPL at 1 W / 1 m, 0 dBFS sine ≈ 2 W, free
  field; ± 6 dB at best): stock-scaled pink noise at maximum volume ≈ 20 mW → ≈ 65 dB at 1 m, ≈ 59 dB at 2 m.
  The same track at our present 100 % (no stock scale) is 12 dB louder, ≈ 71 dB at 2 m. So **our current
  full-volume white noise is plausibly above the 70 dBA bound at crib distance, and even the stock maximum is
  probably above 50 dBA at 2 m** in a real (reflective) room, whatever Hatch's article says. Only a
  measurement settles it.
- Firmware cannot know SPL: it depends on the track, distance, room and where the unit stands (a corner or a
  shelf adds several dB). The cap must be calibrated once per room.

### 3.3 Calibration procedure for the owner

1. Put the Hatch where it will live, ≥ 2 m (7 ft) from the bed, not on the bed frame and not aimed at the pillow.
2. Use the NIOSH Sound Level Meter app on an iPhone (within ± 2 dBA of a reference meter in NIOSH's tests:
   <https://www.cdc.gov/niosh/bulletin/2014/sound-app.html>, <https://www.cdc.gov/niosh/blogs/2017/sound-app.html>)
   or a cheap class-2 meter. Android phones vary too much between models to trust without a reference.
3. Settings: **A-weighting, slow response, read LAeq (average) over 30–60 s.** Hold the microphone where the
   child's head lies, pointing at the Hatch, door and window as at night.
4. First measure the room with the Hatch off. If the room is already at 35–40 dBA, a 50 dBA reading is mostly
   the Hatch; if the meter cannot read below ~40 dBA, note that and do not chase numbers under its floor.
5. Play the track used at night (and once the loudest one, White Noise). Raise the volume until LAeq = 50 dBA.
   Write down that volume: it is the **night ceiling**. The bedtime default goes 5 dB (two button presses)
   below it, i.e. ≈ 45 dBA, or simply the lowest setting that still masks household noise.
6. Repeat if the unit is moved or the track changes; tracks differ by several dB even after level matching
   (and LUFS under-reads bass-heavy tracks, while dBA under-reads them too — they sound louder than either
   number suggests).

## 4. Digital gain staging

### 4.1 Published practice (P)

- Loudness targets: EBU R 128 −23 LUFS, max −1 dBTP (<https://en.wikipedia.org/wiki/EBU_R_128>, <https://tech.ebu.ch/docs/r/r128.pdf>);
  ATSC A/85 −24 LKFS, −2 dBTP (<https://www.atsc.org/wp-content/uploads/2015/03/Techniques-for-establishing-and-maintaining-audio-loudness.pdf>);
  AES TD1008 for streaming: speech −18 LUFS, music −16 LUFS, max −1 dBTP at the codec input
  (TD1008 v3.13, 2021-09-24; its old aes2.org link is gone, and AES77-2023 has since replaced it).
- True peak: the reconstructed waveform between samples can exceed the highest sample by 1–3 dB, and lossy
  codecs and sample-rate converters add overshoot of their own; hence the −1 dBTP (linear PCM) and −2 dBTP
  (before lossy coding) ceilings above. ITU-R BS.1770 defines the measurement.

### 4.2 Applied to this chain (I, with M inputs)

- Why −6 dB (×0.5) is a natural choice for a mono product: it is an exact one-bit shift; L+R of two full-scale
  channels fits without clipping; two streams (outgoing and incoming track in a cross-fade, or sound plus
  chime) can be mixed without clipping; it absorbs any inter-sample / decoder overshoot; and here it quarters
  the amp's peak current (§2). Stock uses 50 % mono and 64 % stereo (M).
- **Where the scale is applied matters.** A decoder that overshoots clips at int16 full scale *before* our gain
  multiplies it. So files must still respect a true-peak ceiling of their own even if the firmware trims
  afterwards.
- Loudness matching: the stock tracks land at ≈ −24 LUFS (−18…−31) after the firmware scale (M). Speech,
  lullabies and noise at the same LUFS do not sound identical — steady noise is perceived as louder and more
  tiring than speech at equal LUFS, and bass-heavy tracks read low — but within ± 2 LU the hand-over between
  noise, story and song is not jarring. A story should sit level with or 1–2 LU above the noise bed, never below.
- At −23 LUFS, music and speech with a 15–18 dB peak-to-loudness ratio reach −5 to −8 dBFS on their own, so a
  −6 dB ceiling costs only occasional limiting. Lullabies with a wider range (Brahms, LRA 8 LU) need the limiter.
- 16-bit digital volume: at −30 dB the signal uses about 11 bits and ESPHome does not dither. With noise-like
  content this is inaudible (the content dithers itself); quiet solo music at very low volume could show
  truncation grain. Not worth engineering for now.

## 5. Volume control

- Facts (M, ESPHome 2026.7.4 source): `i2s_audio` software volume maps 0…1 linearly to −49…0 dB (0 = mute), so
  1 % = 0.49 dB and 0.1 = 4.9 dB. The speaker media player has `volume_increment` (default 0.05 = **2.45 dB**
  per button press), `volume_min` and `volume_max` (defaults 0 and 1). We set only `volume_initial: 40 %`
  (−29.4 dB).
- Assessment (I): a dB-linear taper is the right kind for loudness — equal steps sound equal. The smallest
  noticeable change on broadband sound is about 1 dB; consumer steps are usually 1.5–3 dB. **2.45 dB per press
  is good; keep 0.05.** A step of 0.04 (≈ 2 dB, 25 presses) is the alternative if finer control near the
  bedtime level is wanted. Do not go to 0.1 (4.9 dB — coarse at night).
- The 49 dB range is larger than this device needs: with level-matched content, anything below about 0.25
  (−37 dB) is inaudible in a normal room. Setting `volume_min: 0.2` would remove the dead zone at the bottom of
  the buttons' travel (optional; it also makes "0 %" no longer silent in Home Assistant unless muted).
- Combining the stages — one multiplication chain, each with one job:

  `out = sample × source_gain × volume(dB taper, clamped to [min, cap])`

  - `source_gain`: card tracks = stock table (0.50 mono, 0.64 stereo, × 0.5 pink noise, × 0.7 dryer,
    × 0.55 heartbeat, × 0.7 Thunderstorm); streams = one fixed trim (§6). Its job is "every source is equally
    loud and nothing exceeds −6 dBFS at volume 1.0".
  - prepared-file loudness target: makes every *file* equal before the trim, so the trim can be one constant.
  - volume: the user's choice, in dB steps.
  - cap: room-dependent safety limit from the calibration, applied to the volume value (not to the samples).

## 6. Recommended gain structure

All numbers are recommendations from the evidence above; items marked (verify) rest on inference.

1. **Per-track scale: yes, adopt the stock table for card tracks** (already compiled in `hatch_sd.h`, not
   flashed). Result: ≈ −24 LUFS, peaks ≤ −6 dBFS at volume 1.0 = the stock maximum. This fixes the 12 dB
   White Noise imbalance and takes ~75 % off the amp's peak current.
2. **Same ceiling for streams: a fixed ×0.5 (−6.0 dB) trim on the stream path** in the vendored speaker
   pipeline (it already carries our patch and the reactive-light tap). Then volume 1.0 means "stock maximum"
   for every source, unprepared media and TTS from Home Assistant cannot reach the amp at full scale, and
   `volume_max` can stay 1.0 as the hardware ceiling.
   - If that firmware change is not wanted: leave streams untrimmed, prepare files to **−23 LUFS / −6 dBTP**
     instead of the numbers in item 3, and accept that unprepared streams are 6 dB hot (cap them from Home
     Assistant, not with `volume_max`, which would also take 6 dB off the card tracks).
3. **Prepared files (with the stream trim in place): −17 LUFS integrated, true peak ≤ −1 dBTP** (≤ −2 dBTP if
   the delivered file is MP3), mono, 48 kHz (or 32 kHz), 16-bit FLAC. After the trim that is −23 LUFS and
   peaks ≤ −7 dBFS, level with the card tracks. Stories: same target (or +1 LU). Use
   `loudnorm=I=-17:TP=-1:LRA=11` (two-pass) followed by a limiter as a safety net.
   The two existing files (−23.1 and −23.6 LUFS) must be re-run, or they will play 6 dB quiet.
4. **High-pass: keep 150 Hz, 2-pole (12 dB/oct) in file preparation** for music and speech; 80–100 Hz for
   bass-defined material (heartbeat, brown noise). Additionally a **firmware 2-pole high-pass at ≈ 100 Hz on
   everything** (one biquad; also removes the DC offsets) is worthwhile (verify corner by ear): the amp's own
   filter is at 28 Hz at best and the 2017 noise tracks reach DC.
5. **Maximum volume:** hardware ceiling = volume 1.0 with items 1–2 (never more than −6 dBFS at the amp).
   **Night ceiling** = the calibrated value from §3.3 (50 dBA LAeq at the pillow), stored in a number entity and
   enforced on the volume buttons and on bedtime automations. Until calibrated, use 0.65 as a provisional
   night ceiling (verify) — 17 dB below the stock maximum.
6. **Default bedtime volume:** calibrated ceiling minus 0.10 (≈ −5 dB, ≈ 45 dBA at the pillow), unit ≥ 2 m from
   the bed. `volume_initial` after a boot: 0.50 once the stock table is flashed (equal to today's 0.40 minus
   the 6 dB the table removes, within 1 dB). Note the journal's point: all Home Assistant volume numbers shift by
   +0.12 when the table goes live.
7. **Button step: 0.05 (2.45 dB), unchanged.** Optional `volume_min: 0.2`. Toddler lock already disables the
   volume buttons; with it off, the night ceiling is what stops a child turning it up.
8. **Calibration:** §3.3 — NIOSH SLM app on an iPhone or a class-2 meter, A-weighting, slow, 30–60 s LAeq at the
   pillow, room measured first with the unit off.

## 7. Open points and how to close them

| Question | Status | Test |
|---|---|---|
| NS4188 = NS4168 behaviour (power, NCN, 28 Hz filter)? | no primary source | scope/analyser on the speaker terminals with a 1 kHz sine stepped −12…0 dBFS: look for the clip point and for gain reduction after 10 ms |
| Does 0 dBFS clip at 5 V? | inferred yes/near | same test; also watch the 5 V rail for sag |
| Speaker impedance / rating / resonance | unknown | multimeter (DC resistance ≈ 0.8 × nominal), read the label; sweep by ear for the buzz onset frequency |
| Was the "ripping" sound APLL, full scale, or bass? | confounded in the journal | no APLL: the unprepared original at 100 %, then the prepared file at 100 %, then the unprepared file with only the high-pass |
| SPL at the crib for any setting | unknown | §3.3 |
| "AAP: 7 ft and 50 dB" in AAP's own wording | not confirmed (paywall/403) | read the 2023 technical report text |
| 2014 study, per-distance numbers and exact recommendations | abstract + secondary only | full text |
| 44.1 kHz half speed | unresolved; not the amp | WS frequency on GPIO25 during 44.1 kHz playback |
| LED / total current at full brightness plus audio | not measured | USB power meter on the 5 V input |
