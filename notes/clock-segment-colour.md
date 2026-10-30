# Clock segment colour: warm vs cool white? (stock fw 7.1.641, static RE)

Question: the maintainer sees the **first digit's vertical segments as warm white** and every other segment as
cool white while ESPHome animations run. Does the stock firmware select or mix colour temperature on
the clock, and can ESPHome control it?

Source: `firmware/riot_DFU_7_1_641.bin` / `analysis/riot.elf` only (7.1.642 is not on disk). The flash
backup was not opened. Method: the same as the other notes. r2 `af`/`pdf` per function, no `aaa`, plus
Python scans of the image for `call8` targets and `l32r` literal-pool loads of each address of interest.
Evidence levels: **P** = proven by code, **I** = inferred, **U** = unknown or needs the bench.

## TL;DR

- **The stock firmware has no clock colour or colour-temperature control of any kind.** (P) The display
  path is one TM1652 that gets two frame types: `08 d1 d2 d3 d4 g5` and `18 ctrl`. The control byte
  is global: one segment current and one duty for all 40 LEDs. Nothing addresses colour.
- **"Warm on digit 0 verticals only" cannot be a drive-line effect** (I, strong). In the 5×8 matrix the
  vertical segments of every digit share the same SEG lines (SEG2/3/5/6), and digit 0's horizontal
  segments share digit 0's GRID1 line. A colour that follows *only* the intersection (GRID1 × SEG2/3/5/6)
  belongs to those LED dies, the light guide, or light leaking in. It is not something the driver selects.
- **Colour control is unlikely.** The only untested places a hidden LED could live are GRID5 bits 1-7
  and the four DP bits. Stock never drives GRID5 bits 3-7 (masked off) or the DP bits on purpose. The
  bench walk below settles that in a few minutes.

## Findings

### F1. Everything sent to the TM1652 (P)

`uart_write_bytes` (0x400d77c4) has exactly 12 `call8` callers and no literal-pool (`callx8`) references.
`uart_tx_chars` and `uart_write_bytes_with_break` are not linked (no tag strings).

| site | fn | UART | bytes |
|---|---|---|---|
| 0x40138586 | `hal_check_riot_hardware` 0x401382f8 | 1 | `08 00 00 00 00 00` (rodata 0x3f485ebc), boot |
| 0x401385a1 | same | 1 | `18 00` (0x3f485ec3), boot |
| 0x401374c8 | data frame fn 0x40137414 | 1 (`a10` = mutex-take result, checked `== 1`) | `08` + 4 × FONT[c] + `msg[4] & 7` |
| 0x40137075 | brightness fn 0x4013703c | 1 | `18 TABLE21[(level*21)>>16]` |
| 0x40106878 | `seg_custom_brightness` 0x4010680c (`TLR`) | 1 | `18 TABLE16[idx]` |
| 0x4010696c | pause-glyph fade 0x40106890 | 1 | `18 TABLE16[i]` or `18 FE` |
| 0x40115279/2ae/305, 0x40118f1d/27, 0x4011cfc9 | console | **0** | not display |

- **Only two command bytes exist: `0x08` (data at address 0, auto-increment, 5 data bytes = GRID1..GRID5)
  and `0x18` (display control).** There are no other addresses, no partial writes and no other TM1652
  commands. (P)
- **Control byte bit 0 is always 0** (every TABLE21/TABLE16 entry, `0xFE`, `0x00`). Per the TM1652
  datasheet and the maxint-rd TM16xx driver, bit 0 selects the display mode: 0 = **5 grids × 8 segments**,
  1 = 6 grids × 7 segments. So stock always runs **5×8 = 40 LED positions**: GRID1-4 = digits (SEG1-8 =
  a..g, dp) and GRID5 = 8 indicator positions. (P for the bytes, I for the datasheet bit meaning)
- **FONT16 @0x3f485dd0 is read only by 0x40137414** (4 literal loads, all in that fn). Its high bytes are
  all 0x00 (checked), so there is no hidden second plane, such as a "colour" byte per character. (P)
- The control byte is one global setting (§3.3 of tm1652-display.md): bits 1-3 = segment current 1..7,
  bits 4-7 = duty 0..15. Nothing in the protocol is per-segment except on/off. (P for the bytes, I for the
  field meaning)

### F2. Every GRID5 producer (P)

The frame's 6th byte is `msg[4] & 0x07` (`extui a8,a8,0,3` @0x401374b0), so **GRID5 bits 3-7 are never
driven by stock**, whatever the producers do. Every way a misc value reaches that byte:

| path | GRID5 bits | where |
|---|---|---|
| Clock, `"%4i"` time | misc var u16 @0x3ffd87fe (only bits 0x80/0x40 from clock flags, cleared with `& ~0x84`), then `misc = (misc & ~4) \| 1` → **bit 0 = colon** | fn 0x40137630 @0x40137978/0x4013797b, 0x401379fa/0x40137a4a |
| Display-queue consumer type 0 | ORs **bit 0** if flag 0x3ffbf64a is set (set by type-1 messages: SELFTEST, refresh) | 0x40137b2c @0x40137ead..0x40137eba |
| `seg_display_dot_update` | `xor 4` → **bit 2** blinking dot | 0x40106664 @0x4010670c |
| seg_scheduler event type 1 | `cur = (cur & 0xF9) \| (msg & 0x06)`: merges bits 1-2. The only type-1 sender (refresh @0x4013770e) sends misc 0, so this **clears** bits 1-2 | 0x401069f0 @0x40106b02..0x40106b20 |
| routine-step writer | `misc &= ~7` | 0x4010671c @0x40106748 |
| display-test flag 0x3ffd8908 | misc = `0xFF` (generic writer) / `7` (`"88888"`) → bits 0-2 | 0x4010678c @0x401067b0; 0x40137630 @0x40137a70 |
| factory `TLC%1c×5` | `c - '0'` → any of bits 0-2. The firmware's own SELFTEST only uses `TLC88881` (bit 0) | 0x40119a54 |
| all other text producers | misc = 0 | 31 `call8` + 6 `callx8` (literal 0x401cb9f0) callers of the formatter 0x40137180 checked one by one (OTA, volume `%4i`, ` OFF`, ` SLP`, ` RST`, `BASE/PLUG/BATT`, ` Loc`, `Snoo` (misc = snooze flag, 0 on that path), ` ON `, `  - `, routine `displayText`, `rESt`, `LOVE`, `1234`, `OnOn`, `AOTA`) |

- **GRID5 bit 1 (0x02) is never set in normal operation.** It is set only by the all-on display test
  (misc 7/0xFF) or a factory `TLC` digit of 2, 3, 6 or 7. That proves there is an LED position the
  factory treats as "part of all-on", but not what it is. (P for the code, U for the physical part)
- **GRID5 bit 0** = colon (I: the one bit the clock always sets; confirmed by eye under ESPHome, which
  sends 0x01). **Bit 2** = blinking dot (I).

### F3. DP (0x80) use (P)

Stock never ORs 0x80 into a digit. DP appears only through font characters `!` (0x86), `%` (0xD2),
`.` (0x80) and `?` (0xD3). Those come from:
- the seg_scheduler default texts `oFF!`, `OTA!` and `%  %` (0x3f480b70 table). Producer text overwrites
  them (memcpy at 0x40106ab6), so they never show;
- the factory-load "fw minor" display (last 4 chars of the version string, e.g. `.641` → DP alone on
  digit 0), shown only when `isFactory` is set (0x401362a4 @0x40136949..71);
- cloud routine `displayText` (arbitrary 4 chars).

The factory self-test patterns (`TLC88881`, `"88888"`) use '8' = 0x7F, which **excludes DP**. So the DPs
are either not wired or not considered user-visible. (P for the code, I for the conclusion)

### F4. No clock colour or temperature setting anywhere (P)

- The cloud/shadow `clock` object (serializer 0x4012c8f0 @0x4012cbe3..0x4012ccc4, parser "CLOCK KEY ERROR"
  0x4012461c / 0x4012b7d4) has the keys **`i`, `turnOffAt`, `turnOnAt`, `turnDimAt`, `turnBrightAt`,
  `flags`, `turnOffMode`**. There are no colour keys.
- The NVS display keys are only **`DISP_FLAG`** (clock flags) and **`STR_BRIGHT`** (brightness)
  (0x401351ec / 0x401357c8 / 0x40135820).
- The clock flags (u16 at shadow+0x39c) are tested at bits 15 (snooze), 14, 11 (24 h, `bbsi a5,11`
  skips the −12), 10 (blanks digits 2-3), 7 and 6 (dot-suppress / lock). Every load and store of that
  field was found by pattern scan (0x400db090, 0x401340c8, 0x401351ec, 0x40135294, 0x40137584,
  0x40137630, 0x4013bc64, 0x4013bc94). None of them feeds a colour.
- Strings: there is no "warm", "cool", "cct" or "kelvin" anywhere. "Color"/"colour" strings all belong to
  the RGBW nightlight (`colorSeries`, `nightlightColor`, `SC%2hx…` = `SET_RAW_COLOR` for the light).
  `color_temp` appears only as `_dl_color_temp_filepath` (a download temp file for colour series).
- The factory self-test labels the light channels `BLUE`, `GREN`, ` RED`, ` SUN` (strings
  0x3f415835..5c). There is **one** white channel, "SUN" = the warm-white W LEDs on GPIO4. There is no
  "cool" channel anywhere in the product.

### F5. No second LED path for the clock (P, using earlier notes)

- `ledc_channel_config` has exactly 7 callers: 4 HIGH_SPEED RGBW (5/18/19/4) and 3 LOW_SPEED indicator
  pins (23 = 50 % reference, 13 = Wi-Fi/cloud, 32 = toddler lock). See ls-ledc-group.md. Those are
  bi-colour status LEDs on the underside, lit only while the unit is tipped over. They are **not** related
  to the clock and are not a backlight.
- AW9110B outputs are all accounted for (OUT0 LED enable, OUT1 SD, OUT2 amp, OUT3 ID_OUT, OUT4-8 buttons,
  OUT9 touch). There is no spare output.
- The pin census (audit.md) has no other GPIO output, and there is one TM1652 (U6). A per-segment
  warm+cool display would need about 64 LED positions; one TM1652 has 40.

### F6. Segment-to-grid mapping and what the observation means (I)

- The mapping is standard and confirmed on hardware: GRIDn = digit n (byte 1 = leftmost); SEG1..8 =
  a,b,c,d,e,f,g,dp (font '0' = 0x3F; ESPHome's clock reads correctly). Digit 0's verticals are
  GRID1 × SEG2 (b), SEG3 (c), SEG5 (e), SEG6 (f).
- In a multiplexed matrix the colour of a lit LED can only depend on the die at that position, the
  drive current/duty (global) and optics. SEG2/3/5/6 also drive digits 1-3's verticals, which look cool.
  GRID1 also drives digit 0's a/d/g, which look cool according to the report. So **no line-level setting can
  make exactly GRID1 × {SEG2,3,5,6} warm**. It is a property of those LEDs or of the window and light
  pipe above them, or warm light bleeding in from the nightlight (W1-W12 are warm white and the light is
  warm at night).
- Stock history fits "never noticed". 12 h mode puts only `1` (b,c) or blank on digit 0, and e/f of
  digit 0 never light outside the self-test. Phosphor ageing of the always-on digits 1-3 is another,
  weaker explanation of a colour difference (I, low).
- If it turns out to be current-dependent (a white LED's colour shifts slightly with peak current),
  the brightness byte is the only knob. That would change *all* segments together, though, not select
  warm or cool.

## Proposal for ESPHome

- **There is nothing to send that selects warm or cool.** Keep `08 d1 d2 d3 d4 g5` and `18 ctrl` as they are.
- If the bench walk (below) finds an extra LED on GRID5 bits 1/3-7 or on a DP, expose it as a raw
  "indicator bits" option. The frame is just `08 d1 d2 d3 d4 <g5>` with the found bit set, and `fr[5]`
  must stop being masked to colon-only.
- If the warm look turns out to be current-dependent, prefer **low current + high duty** control bytes
  over the current fixed `18 AE` (current 7, duty 5/16). Examples: `18 F8` (current 1, duty 15/16) or
  `18 F4` (current 2, duty 15/16). Field decoding per tm1652-display.md §3.3 (I).
- Otherwise it is cosmetic. Clock art can avoid digit 0's verticals if the mismatch bothers.

## Bench test plan (safe: TM1652 frames only, within the chip's normal ranges)

Do this in a dark room with the **nightlight OFF** (rules out leakage), and set Display mode = Custom.
The existing `Display Art` text entity takes `HHHHHHHH[:]/ms;…`. It masks digits to 0x7F and GRID5 to the
colon only, so steps 1-3 need no firmware change. A single frame with 5000 ms simply repeats.

1. **All segments, compare colour:** `7F7F7F7F:/5000`. Note whether digit 0's verticals are still warm with
   the light off. If they are not warm now → leakage from the nightlight, done.
2. **Verticals vs horizontals:** `36363636/5000` (b,c,e,f on all digits) then `49494949/5000` (a,d,g).
3. **Position-bound check:** `36000000/5000`, `00360000/5000`, `00003600/5000`, `00000036/5000`. If only the
   first is warm, it is the LEDs or optics at GRID1 (expected).

Steps 4-6 need a small temporary change (raw 6-byte frames, or let the Custom parser take a 5th hex byte
for GRID5 and stop masking 0x80). Send each frame after one `18 AE`, about 3 s per frame:

4. **GRID5 walk (bits 1 and 3-7 are the unknowns):** `08 00 00 00 00 01`, `…02`, `…04`, `…08`, `…10`,
   `…20`, `…40`, `…80`. Look for any new LED, including a backlight glow behind the digits.
   Expected: 01 = colon, 04 = dot, 02 = some indicator, 08-80 = nothing.
5. **DP walk:** `08 80 00 00 00 00`, `08 00 80 00 00 00`, `08 00 00 80 00 00`, `08 00 00 00 80 00`.
6. **Current vs duty (colour shift with current?):** with `08 7F 7F 7F 7F 01` showing, alternate
   `18 8E` (current 7, duty 1/16) and `18 F8` (current 1, duty 15/16), then `18 FE` (max, stock's top).
   If digit 0's warm cast appears at one setting only, use that finding for the brightness byte choice.

Do **not** send a control byte with bit 0 set (e.g. `18 FF`): it switches the chip to 6×7 mode, which
remaps SEG8 to a sixth grid and makes the result meaningless (harmless, but confusing).

## Open

- What GRID5 bit 1 drives physically (U → step 4).
- Whether any DP or GRID5 bit 3-7 position is populated (U → steps 4-5).
- The cause of the warm cast: LED bin, optics, leakage or current (U → steps 1-3, 6).

## Display hardware (datasheet / FCC photos)

Researched 2026-10-03, read-only (no device, no flash backup). Sources: the two Hatch FCC internal-photo
exhibits, decrypted and viewed in the browser (the PDFs are AES/RC4-protected with an empty user
password; images are only ~1050×787 px, so detail below ~3 px is not resolvable):
- Rest 2nd gen, FCC ID 2AFYZ-HBREST2: <https://fccid.io/2AFYZ-HBREST2/Internal-Photos/Internal-Photos-5375161>
  (photos 11, 12 and 14 of 16 show the display module from the top, the back and the U6 side).
- Rest+ 2nd gen, FCC ID 2AFYZ-HBRESTPLUS2 (same RIoT main board, D10/U6 footprint):
  <https://fccid.io/2AFYZ-HBRESTPLUS2/Internal-Photos/Internal-Photos-5418666> (photo 7 of 11: the
  board with the display module **unclipped from its white housing and folded out, LED face up**. This
  is the only public view of the LEDs).

### The part

| finding | ev. |
|---|---|
| Board ref **D10**, a 12-pin through-hole module in a white moulded housing whose front is curved to follow the base. It is printed **`SKT18411WAAW-6210601`** on its top face (Rest photo 11). `6210601` looks like a 2021-06-01 date/lot code (main board silkscreen is 2021-06-5). | P (marking), I (date) |
| **No datasheet is public.** Searches for `SKT18411WAAW`, `SKT18411`, `18411WAAW` (web, LCSC/Alibaba/1688 terms, Chinese 数码管 terms) return nothing. The curved housing makes it a custom part for Hatch. "SKT" is probably the maker's prefix (not identified). | P (no hit), I (custom) |
| Speculation only: the suffix `WAAW` has four letters for four digits, and the photo shows the outer two digits built differently from the inner two (below). It *could* be a per-digit LED code (W = white, A = something else). There is nothing to confirm this. | U |

### Construction (Rest+ photo 7, LED face)

Inside the white reflector housing is a small **black PCB with discrete SMD LEDs, one LED per segment**,
plus clear epoxy/lens dots. It is not a bi-colour or dual-die display.

| position | LEDs | package seen | ev. |
|---|---|---|---|
| Digit 0 (left) a, g, d (horizontals) | 3 | "winged" package (yellow phosphor body with white tabs at both ends), no silkscreen outline | P (shape), U (colour) |
| Digit 0 b, c, e, f (verticals) | 4 | plain rectangular chip LED with a white end cap, no silkscreen outline | P (shape), U (colour) |
| Digit 1 all 7 | 7 | rectangular chip LEDs inside white silkscreen boxes | P (shape) |
| Colon (centre, between digits 1 and 2) | **2** (stacked vertically) | same boxed chip LEDs | P |
| Digit 2 all 7 | 7 | boxed chip LEDs, like digit 1 | P |
| Digit 3 (right) | 7 | same as digit 0: winged horizontals, plain-chip verticals | P (shape) |
| Decimal points, icons, alarm/PM symbols | **none populated** | 4 dark, square, unlit-looking pads at the bottom edge (2 in the digit 0/1 gap, 2 in the digit 2/3 gap, mirror-symmetric about the colon). No yellow phosphor, so either empty footprints or non-LED parts | I (weak) |

**30 LEDs in total = 4 × 7 + 2.** Digit 0 is a **full 7-segment digit**, not a "1-only" half digit (P).
Every LED body photographs the same pale-yellow phosphor colour. Pixel sampling gives avg RGB around
180/190/150 on all 30 positions, with no position-dependent cast beyond JPEG noise, so **CCT cannot
be read from the photos** (U). Orientation note: the outer digits 0 and 3 are built the same way, so
the findings do not depend on whether the photo shows the module mirrored or rotated. (Reasoning from
how the module is folded, with the component/ESP side facing down in the base, the photo is the
normal front view, left = digit 0. I.)

### Wiring (inferred, no datasheet)

12 pins = **GRID1-5 + SEG1-7**. That is the only split of TM1652's 13 lines (5 grids + 8 segs) into 12
pins that keeps GRID5, and GRID5 bit 0 visibly drives the colon. So **SEG8 (DP) is not brought out**
(I, strong; consistent with F3: the factory all-on patterns exclude DP).

| TM1652 bit | GRID1 (byte 1) | GRID2 | GRID3 | GRID4 (byte 4) | GRID5 (byte 5) |
|---|---|---|---|---|---|
| 0x01 SEG1 | d0 a, winged LED | d1 a, boxed | d2 a, boxed | d3 a, winged | **colon** (I: one or both of the 2 LEDs) |
| 0x02 SEG2 | d0 b, plain chip | d1 b, boxed | d2 b, boxed | d3 b, plain chip | nothing populated, or the 2nd colon dot (U) |
| 0x04 SEG3 | d0 c, plain chip | d1 c | d2 c | d3 c, plain chip | nothing populated, or the 2nd colon dot (U) |
| 0x08 SEG4 | d0 d, winged | d1 d | d2 d | d3 d, winged | none seen (I) |
| 0x10 SEG5 | d0 e, plain chip | d1 e | d2 e | d3 e, plain chip | none seen (I) |
| 0x20 SEG6 | d0 f, plain chip | d1 f | d2 f | d3 f, plain chip | none seen (I) |
| 0x40 SEG7 | d0 g, winged | d1 g | d2 g | d3 g, winged | none seen (I) |
| 0x80 SEG8 | DP, **not wired** (I) | not wired | not wired | not wired | not wired |

All LEDs look white, but whether each is warm or cool is **U** from photos. The segment order a..g =
SEG1..7 is P from the font and from ESPHome's clock reading correctly. Common-anode/cathode polarity
does not matter here, because the TM1652 handles it.

### Verdict

- **Separately addressable warm vs cool: NO** (I, strong). There is one LED per segment, 30 in total,
  and no second die or second LED per segment. The 12-pin module has no spare line for a second colour
  plane. The only unused matrix positions are GRID5 × SEG2-7 and the unwired DP column, and the photo
  shows no LED for them, except possibly the 2nd colon dot.
- **But digit 0 is physically different, which supports the "it's the LEDs" explanation in F6:** the
  outer digits (0 and 3) use a different LED package for their **vertical** segments (plain chips) than
  for their **horizontal** segments (winged package), while the inner digits 1-2 use boxed chips for
  everything (P for the shapes). The owner's "digit 0 verticals warm, its horizontals cool" therefore
  falls exactly on a part boundary that exists on the board: different LED parts, or a different
  phosphor bin, at GRID1 × SEG2/3/5/6 (I).
- **Prediction to check:** if this is right, **digit 3's verticals (GRID4 × b, c, e, f) should show the
  same warm cast** as digit 0's. Stock never lit them on their own, and the clock rarely lights e/f on
  digit 3, so it would have gone unnoticed. If digit 3's verticals look cool, the module in the owner's
  unit differs from the FCC sample, or the cause is optical (housing ends) (U).

### Frames to settle it (add to the bench plan above, same conditions: dark room, nightlight off)

Custom-mode `Display Art` strings (no firmware change needed):
- `36000000/5000` vs `00000036/5000`: digit 0 verticals vs digit 3 verticals. **The key test.** Both
  warm = LED part (expected).
- `49000049/5000` vs `00494900/5000`: outer-digit horizontals (winged) vs inner horizontals (boxed).
- `36363636/5000`: all verticals side by side.

Raw TM1652 frames (need the temporary raw-frame change from step 4), each after `18 AE`:
- `08 00 00 00 00 01`, then `08 00 00 00 00 02`, then `08 00 00 00 00 04`: see whether bit 0 lights
  **both** colon dots and whether bit 1 or bit 2 lights one of them. Expected: 01 = both dots, 02/04 = nothing.
- `08 80 80 80 80 00`: DP column. Expected: nothing (not wired).
- `08 00 00 00 00 F8`: GRID5 × SEG4-8. Expected: nothing.

No frame selects warm or cool, because no such line exists. If a GRID5/DP position unexpectedly lights
something, record it here and expose it as a raw indicator bit (see Proposal).
