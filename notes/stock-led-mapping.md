# Stock colour + brightness -> LEDC duty mapping, and what ESPHome does differently

2026-10-01. Static RE of `analysis/riot.elf` / `firmware/riot_DFU_7_1_641.bin` (7.1.641). The same code
bytes are present in the full flash dump in both OTA slots (ota_0 7.1.642 and ota_1 7.1.641: the engine
branch, the six floor constants, the fade-helper shifts and the `2.0f` default store all match byte for
byte). Nothing was measured on hardware. Tags: **[binary]** = read from the disassembly / data,
**[log]** = from `extracted/Debug-1.log`, **[inferred]** = best-fitting explanation.

## Method

radare2 targeted disassembly (no `aaa`) of the functions already located in `review-2.md` §1.3, plus
literal-pool tracing (python scan for `l32r` targets) to find the exponent's default and its cloud key;
ROM soft-float helpers identified by address (0x40002c34 `__extendsfdf2`, 0x40002b90 `__truncdfsf2`,
0x40002590 `__adddf3`, 0x40002b30 `__fixunsdfsi`); 0x40218dfc = FPU `__divsf3`, 0x401feec4 = `pow`
wrapper. ESPHome side read from `/usr/lib/python3.14/site-packages/esphome/components/` (2026.7.4).

## The stock pipeline

### 1. Inputs [binary + log]
Colour is five u16 values `r, g, b, w, i` (0..65535) held at `global+0x120/0x122/0x124/0x126/0x128` and
passed unmodified to the colour engine `0x40139748(r, g, b, w, i, on, immediate, rainbow)` (call sites
0x4013a155, 0x4013a1bd, 0x4013a245, 0x4013a2fb, 0x40139a8d ...). Log: `process_sr_color: id = 234,
r = 65535, g = 0, b = 0, w = 0, i = 26000`. `i` is linear percent: the clock-display helper 0x40139e20
shows `min(100, (i + 327.675) / 655.35)`, so app % = i / 655.35 (26000 = 40 %, nightlight 32780 = 50 %).

### 2. Brightness curve: fn 0x40138d28(value, i, k) [binary]

    out16 = round( value/65535 * ( k/65535 + (1 - k/65535) * (i/65535)^G ) * 65535 )     (0 if i == 0)

- It is a **power curve applied to the intensity only**. The colour value stays **linear**. No lookup
  table, no CIE curve.
- `G` is a float at `*(0x3ffd6140) + 0x2e34`. Default **2.0** (`movi a10,1; slli a10,a10,30` = 0x40000000,
  stored @0x400dad21). The shadow-delta parser (0x4012b96c, `riot_interpret_delta`) can overwrite it from
  the key **`"bG"`**. No `bG` appears in the captured log [log], so 2.0 is assumed for this unit [inferred].
- `k` is a **floor**: at the lowest non-zero intensity the output is still `value * k/65535`.
  Constants (engine 0x401398d9..0x40139941): red 203 (333 when b != 0), green 238 (273 when b != 0),
  blue 405 (0x195), white 355 (0x163). I.e. floors of 0.31-0.62 % of the 16-bit value.
- White is an independent fourth channel through the same curve; it is not derived from or mixed into
  RGB. `i == 0` or all four results zero => LED rail disabled. `rainbow` flag: hue counter 0..0x600
  generates r/g/b, same curve.

### 3. Per-channel scaling to duty: fade helper 0x401392fc [binary]

    R (GPIO5,  ch0) duty = v >> 5        max 2047
    G (GPIO18, ch1) duty = (v*3) >> 7    max 1535
    B (GPIO19, ch2) duty = v >> 6        max 1023
    W (GPIO4,  ch3) duty = v >> 6        max 1023

These are **linear scale factors** (x 1/2, 3/8, 1/4, 1/4 of full scale) applied after the curve, with
truncation - not clamps. The earlier "ceilings" 0x800/0x600/0x400 are simply the results for v = 65535.
Unscaled path only when hardware byte `[0x3ffbdec0+17] == 5` (`.data` default 3).
Floor in duty counts for a full-scale channel: R 203>>5 = 6 (333 -> 10), G 238*3>>7 = 5 (273 -> 6),
B 405>>6 = 6, W 355>>6 = 5. So **the dimmest stock light is 5-6 counts of 4096** (about 0.13 %).

### 4. LEDC and fades [binary]
Timer `{HIGH_SPEED, 12-bit, timer 0, 19500 Hz}` (0x3ffbf6e8); duty range 0..4096, stock never exceeds
2047. Channel structs (0x3ffbf658...) have hpoint 0 and `output_invert` 0 => not inverted.
Output via `ledc_set_fade_time_and_start(mode, ch, duty, t, NO_WAIT)`: t = 100 ms normally, 1 ms when
"immediate". The fade task 0x40139464 splits a colour change into 10 equal steps in 16-bit space (delta/10
per channel, each a 100 ms hardware fade), unless the last change was < 500 ms ago ("Holding Off Slow Fade
Until Brightness Changes Are Done").

### 5. Buttons, nightlight
- Brightness buttons add/subtract a step to `i`, clamped to 0..65535 (0x4013a278 / 0x4013a394); the
  repeat step is 0x290 = 656 = 1 % (0x40133009) [binary, step logic only partly read].
- Nightlight on this unit: `nightlightColor r 0, g 0, b 0, w 65535`, `nightlightIntensity 32780`
  [log] => white only at 50 % => W duty 260 (6.3 %).
- Lowest selectable (1 %): full-scale channel = 5-6 counts.

## What ESPHome does (2026.7.4)

`LightColorValues::as_rgbw`: channel = state * brightness * colour component. Then
`LightState::current_values_as_rgbw` applies the gamma LUT **to that product** (so gamma hits the colour
component as well). Then `FloatOutput::set_level`: `state * (max_power - min_power) + min_power`
(skipped for 0 when `zero_means_zero`), then `LEDCOutput::write_state`: `round(state * 4095)`.

So with our config: duty = round(4095 * cap * (c * b)^2.8). Differences from stock:
1. exponent 2.8 instead of 2.0;
2. the exponent is applied to the colour component too (green 0.35 -> 0.053 instead of 0.35);
3. no floor.

At 15 %: 0.15^2.8 = 0.0049, x 0.25 cap = 0.12 % => blue 5 counts, green 0. That is the same duty the
stock firmware uses for its absolute minimum (1 %). Stock at 15 % gives blue 29, green 14.

## Comparison (duty counts R/G/B/W, 12-bit)

| colour | brightness | stock | ours now (gamma 2.8) | recommended | recommended + sqrt colour |
|---|---|---|---|---|---|
| blue-ish (0, 0.35, 1) | 5 % | 0/3/8/0 | 0/0/0/0 | 0/6/9/0 | 0/7/9/0 |
| blue-ish | 15 % | 0/14/29/0 | 0/0/5/0 | 0/10/29/0 | 0/17/29/0 |
| blue-ish | 30 % | 0/50/97/0 | 0/3/35/0 | 0/22/97/0 | 0/53/97/0 |
| blue-ish | 50 % | 0/136/260/0 | 0/12/147/0 | 0/52/260/0 | 0/139/260/0 |
| blue-ish | 100 % | 0/537/1023/0 | 0/81/1024/0 | 0/192/1020/0 | 0/540/1020/0 |
| warm white (W only) | 5 % | 0/0/0/8 | 0/0/0/0 | 0/0/0/8 | same |
| warm white | 15 % | 0/0/0/28 | 0/0/0/5 | 0/0/0/28 | same |
| warm white | 30 % | 0/0/0/97 | 0/0/0/35 | 0/0/0/97 | same |
| warm white | 50 % | 0/0/0/260 | 0/0/0/147 | 0/0/0/259 | same |
| warm white | 100 % | 0/0/0/1023 | 0/0/0/1024 | 0/0/0/1020 | same |
| amber (1, 0.45, 0) | 5 % | 11/4/0/0 | 0/0/0/0 | 11/6/0/0 | 11/7/0/0 |
| amber | 15 % | 52/18/0/0 | 10/1/0/0 | 52/12/0/0 | 52/21/0/0 |
| amber | 30 % | 190/64/0/0 | 70/6/0/0 | 190/33/0/0 | 190/67/0/0 |
| amber | 50 % | 516/174/0/0 | 294/24/0/0 | 515/83/0/0 | 515/177/0/0 |
| amber | 100 % | 2047/691/0/0 | 2048/164/0/0 | 2043/314/0/0 | 2043/692/0/0 |

Computed with a python model of both pipelines (stock helper incl. float32 + truncating shifts; ESPHome
256-entry LUT with linear interpolation, max/min power, `roundf(x*4095)`).

Reading the owner's observations against this: ours 30 % (blue 35) "looks good" is about stock 16 %;
ours 50 % (blue 147) "too bright" is about stock 38 %. After the change the whole scale is brighter at
the same percentage, as on stock; comfortable levels will sit around 15-20 %.

## Recommendation

```yaml
output:
  - platform: ledc
    id: pwm_red
    pin: GPIO5
    frequency: 19531Hz
    min_power: 0.15%        # stock floor: 6 counts
    max_power: 49.9%        # stock scale v>>5  (max 2047/4096)
    zero_means_zero: true
  - platform: ledc
    id: pwm_green
    pin: GPIO18
    frequency: 19531Hz
    min_power: 0.13%        # 5 counts
    max_power: 37.4%        # stock v*3>>7 (max 1535/4096)
    zero_means_zero: true
  - platform: ledc
    id: pwm_blue
    pin: GPIO19
    frequency: 19531Hz
    min_power: 0.15%        # 6 counts
    max_power: 24.9%        # stock v>>6 (max 1023/4096)
    zero_means_zero: true
  - platform: ledc
    id: pwm_white
    pin: GPIO4
    frequency: 19531Hz
    min_power: 0.13%        # 5 counts
    max_power: 24.9%        # stock v>>6
    zero_means_zero: true

light:
  - platform: rgbw
    # ... unchanged ...
    gamma_correct: 2.0      # stock exponent (default of the "bG" setting)
```

- The caps are right and are used correctly as scale factors (`max_power` is a scale in ESPHome).
  Today's 50/37.5/25/25 % round to 2048/1536/1024 of 4095, one count above stock; 49.9/37.4/24.9/24.9 %
  give 2043/1532/1020 and never exceed stock. Do not raise them: nothing in the stock firmware goes
  higher on this hardware variant.
- `min_power` + `zero_means_zero` reproduces the stock floor; no separate minimum brightness is then
  needed (1 % already gives 5-6 counts, the same as stock 1 %).
- Remaining difference: ESPHome applies gamma to the colour component, stock does not. Mixed colours
  come out more saturated (green 0.35 behaves like 0.12). To get the stock hue, enter the square root of
  the secondary components, e.g. Water (0, 0.59, 1.0), Heartbeat/amber (1.0, 0.67, 0) - last table column.
  White and pure primaries are unaffected.

## Open points

- **Visibility threshold.** Ours at 15 % already drives blue at 5 counts, which equals the stock
  minimum, yet the owner sees nothing. Either the stock 1 % is itself barely visible on this unit
  (62-75 ns pulses through the boost/switch stage), or brightness was further reduced at the time (the
  `Audio Reactive` effect scales brightness below the set value). Not resolvable statically; check 1 %
  and 5 % on the bench after the change and raise `min_power` only if needed (it stays far below the caps).
- `bG` could have been set by the cloud to something other than 2.0 on this unit; only one logged
  session, no `bG` in it.
- Button step size and the 10-step fade timer period were only partly read.
