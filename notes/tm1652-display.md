# TM1652 clock display — protocol, font, brightness (fw 7.1.641, static RE)

Hardware (from notes/gpio-map.md, proven there): TM1652 (U6) driven by **UART1 TX = GPIO27**,
**19200 baud, 8 data bits, ODD parity, 1 stop**, TX only. Everything below was read from the
app image (`analysis/riot.elf`); nothing has been scoped yet. Legend: **P** proven from bytes /
immediates, **I** inferred.

## 1. UART frames

### 1.1 Display-data frame — fn 0x40137414 (P)

`fn(const uint8_t msg[5])` — `msg[0..3]` = 4 ASCII chars, `msg[4]` = "misc" byte. It builds a
**6-byte** buffer on the stack and sends it with `uart_write_bytes(1, buf, 6)`:

| byte | value | source |
|---|---|---|
| 0 | **`0x08`** | `movi.n a8,8; s8i a8,a1,0` @0x4013742b — TM1652 "write display data, start at GRID1, auto-increment" |
| 1 | `FONT[msg[0]]` | leftmost digit (GRID1) |
| 2 | `FONT[msg[1]]` | GRID2 |
| 3 | `FONT[msg[2]]` | GRID3 |
| 4 | `FONT[msg[3]]` | rightmost digit (GRID4) |
| 5 | **`msg[4] & 0x07`** | `extui a8,a8,0,3` @0x401374b0 → GRID5 = the three indicator segments (colon etc.) |

Per char: `idx = (c - 32) & 0xff; seg = (idx <= 191) ? FONT16[idx] : 0` where FONT16 is a
2-byte-stride table at **0x3f485dd0** (`addx2 a8,a8,a9; l8ui a9,a8,0` → low byte of a u16).
Only the 96 entries for chars 32..127 exist (192 bytes, the next thing in rodata is the string
`GPIO_seg_queue_init` @0x3f485e90); the bounds check (≤191) is too lax, so chars ≥128 would show
garbage from neighbouring strings — never send them.

Sequence: `clock_mutex_take()` (fn 0x400d9c90, 200-tick timeout, must return 1) →
`uart_write_bytes(1, buf, 6)` (fn 0x400d77c4) → `uart_wait_tx_done(1, 100 ticks)` (fn 0x400d7610)
→ `vTaskDelay(10 ticks)` (0x40097014) → mutex give (fn 0x400d9edc). Before sending, if the
"brightness dirty" flag (byte @0x3ffd6fe7, fn 0x401067f0) is set it first sends the brightness
frame (§3) with the stored brightness (`global+0x3a0`) and clears the flag (fn 0x401067fc).

So the **whole display is always rewritten as one 6-byte frame**; there is no partial update and
no periodic refresh — frames are sent **on change only** (each producer keeps a "last sent" copy:
0x3ffbe7d8 for `seg_generic_display_func`, 0x3ffbe7d0 for `seg_display_routine_steps`, and the
current content is mirrored in the 6-byte DRAM struct @0x3ffd6fdc / `"88888"` buffer @0x3ffbe7e0).

Boot init in `hal_check_riot_hardware` (P, gpio-map.md): after `uart_driver_install(1,…)` it writes
`uart_write_bytes(1, 0x3f485ebc, 6)` = **`08 00 00 00 00 00`** (all segments off, incl. GRID5) and
`uart_write_bytes(1, 0x3f485ec3, 2)` = **`18 00`** (display control = off/0).

### 1.2 The "misc" byte (P for the mechanics, I for the physical meaning)

The log line `write seg display -> 8888 (misc: 0x38)` prints the *message* byte `msg[4]` **before**
masking; only bits 0..2 reach the wire. Producers:

| bit | who sets it | meaning |
|---|---|---|
| 0 (0x01) | clock update fn 0x40137630: after formatting the time (`"%4i"` @0x3f414646, leading '0' → ' ' @0x40137a02..0a) it does `misc = (misc & ~4) | 1` (0x4013797b..88 and 0x40137a4a..52); also forced on by the queue consumer 0x40137b2c when flag @0x3ffbf64a is set | **colon** between HH and MM (I — it is the one bit the clock always sets) |
| 1 (0x02) | not found in any producer | second indicator (PM / alarm?) — unknown |
| 2 (0x04) | `seg_display_dot_update` fn 0x40106664 toggles it (`xor 4`) on a 13-tick modulus (`x*20165 & 0xffff <= 0x13b1` ⇔ `x % 13 == 0`), logs `update 7seg dot: [0x%02x -> 0x%02x]` | blinking **dot** indicator |
| 3..5 (0x38) | boot self-test message only | dropped by the mask (probably the display-queue "LED level" bits used by message type 2 → LEDC indicator LEDs, see hardware-details.md §LEDC) |
| 6 (0x40) | flag in the current-content buffer `"88888"[4]` | "display locked / don't overwrite" (routine-step writer bails out if set, `bbsi a7,6`) |
| 7 (0x80) | clock fn, from state flag bit 7 | "dot update suppressed" (`sext`/`bltz` test in fn 0x40106664) |

Factory-test command `TLC%1c%1c%1c%1c%1c` (fn 0x40119a54): 4 chars + one digit; the digit
(`c - '0'`) becomes `msg[4]`. **`TLC88881` = show "8888" with indicator bit 0 (colon) on** — the
self-test "all segments" pattern. Siblings: `TLCTEST0`, `TLCBLUE0`, `TLCGREN0`, `TLC RED0`,
`TLC SUN0`, `TLCDONE0`, `TLCE%.3d0` (error code), `TLR%2hd` (brightness index 0..15, §3.2),
`TLL%2lx` (LEDC indicator levels). If the digit is 0, a "clear" message (type 1) is queued first.

Digit order (P): the clock writes the hour-tens digit into `msg[0]` (leading-zero suppression at
`msg[0]`), so **byte 1 after 0x08 = leftmost digit**. Test 4-char strings `"  1 "`, `"  2 "`
(routine step display) confirm right-aligned numbers.

## 2. Font table (P — 96 × u16 @0x3f485dd0, low byte used; chars 32..127)

Bit → segment (I, from '1'=0x06, '7'=0x07, '-'=0x40, '_'=0x08, '.'=0x80): **a=0x01 b=0x02 c=0x04
d=0x08 e=0x10 f=0x20 g=0x40 dp=0x80** (standard; UART sends LSB first so bit0 = SEG1 = a).

```
' ' 00  '!' 86  '"' 22  '#' 7e  '$' 6d  '%' d2  '&' 46  ''' 20  '(' 29  ')' 0b  '*' 21  '+' 70  ',' 10  '-' 40  '.' 80  '/' 52
'0' 3f  '1' 06  '2' 5b  '3' 4f  '4' 66  '5' 6d  '6' 7d  '7' 07  '8' 7f  '9' 6f  ':' 09  ';' 0d  '<' 61  '=' 48  '>' 43  '?' d3
'@' 5f  'A' 77  'B' 7c  'C' 39  'D' 5e  'E' 79  'F' 71  'G' 3d  'H' 76  'I' 30  'J' 1e  'K' 75  'L' 38  'M' 15  'N' 37  'O' 3f
'P' 73  'Q' 6b  'R' 33  'S' 6d  'T' 78  'U' 3e  'V' 3e  'W' 2a  'X' 76  'Y' 6e  'Z' 5b  '[' 39  '\' 64  ']' 0f  '^' 23  '_' 08
'`' 02  'a' 5f  'b' 7c  'c' 58  'd' 5e  'e' 7b  'f' 71  'g' 6f  'h' 74  'i' 10  'j' 0c  'k' 75  'l' 30  'm' 14  'n' 54  'o' 5c
'p' 73  'q' 67  'r' 50  's' 6d  't' 78  'u' 1c  'v' 1c  'w' 14  'x' 76  'y' 6e  'z' 5b  '{' 46  '|' 30  '}' 70  '~' 01  DEL 00
```

As a C array (index = c - 32):

```c
static const uint8_t TM1652_FONT[96] = {
 0x00,0x86,0x22,0x7e,0x6d,0xd2,0x46,0x20,0x29,0x0b,0x21,0x70,0x10,0x40,0x80,0x52,
 0x3f,0x06,0x5b,0x4f,0x66,0x6d,0x7d,0x07,0x7f,0x6f,0x09,0x0d,0x61,0x48,0x43,0xd3,
 0x5f,0x77,0x7c,0x39,0x5e,0x79,0x71,0x3d,0x76,0x30,0x1e,0x75,0x38,0x15,0x37,0x3f,
 0x73,0x6b,0x33,0x6d,0x78,0x3e,0x3e,0x2a,0x76,0x6e,0x5b,0x39,0x64,0x0f,0x23,0x08,
 0x02,0x5f,0x7c,0x58,0x5e,0x7b,0x71,0x6f,0x74,0x10,0x0c,0x75,0x30,0x14,0x54,0x5c,
 0x73,0x67,0x50,0x6d,0x78,0x1c,0x1c,0x14,0x76,0x6e,0x5b,0x46,0x30,0x70,0x01,0x00 };
```

(It is the common "7-segment ASCII" table; `'.'` alone = dp only — the firmware never ORs dp into a
digit, a decimal point would need its own char position.)

## 3. Brightness — display-control frame `0x18 <ctrl>` (P)

### 3.1 Normal path — fn 0x4013703c `(uint16_t level)`

`idx = (level * 21) >> 16` (`addx2`/`subx8` = ×21, `extui …,16,16`), `ctrl = TABLE21[idx]`,
send **2 bytes** `18 <ctrl>` (`movi.n a8,24 … uart_write_bytes(1, buf, 2)`, then the same
`uart_wait_tx_done(1,100)` + `vTaskDelay(10)` + mutex give). `level` is the NVS `STR_BRIGHT` /
shadow `clock.i` value 0..65535 (log: `returning brightness 655` → idx 0).

TABLE21 @0x3f41a277 (21 bytes, index 0 = dimmest … 20 = brightest):

```
idx : 0    1    2    3    4    5    6    7    8    9    10   11   12   13   14   15   16   17   18   19   20
ctrl: 0x88 0x84 0x8c 0x82 0x8a 0x86 0x8e 0x4e 0xce 0x2e 0xae 0x6e 0xee 0x1e 0x9e 0x5e 0xde 0x3e 0xbe 0x7e 0xfe
```

### 3.2 Factory / "custom" path — fn 0x4010680c `seg_custom_brightness(idx 0..15)` (`TLR%2hd`)

TABLE16 @0x3f432968, index **0 = brightest … 15 = dimmest** (error `Specified brightness index
exceeds bounds (between 0 and 15)`):

```
idx : 0    1    2    3    4    5    6    7    8    9    10   11   12   13   14   15
ctrl: 0xfe 0x7e 0xbe 0x3e 0xde 0x5e 0x9e 0x1e 0xee 0x6e 0xae 0x2e 0xce 0x4e 0x8e 0x0e
```

### 3.3 Decoding the control byte (I)

Bit-reversing every table entry gives a clean structure: TABLE21 = rev(0x11,0x21,…,0x71,0x72,…,0x7f),
TABLE16 = rev(0x7f,0x7e,…,0x70). I.e. Hatch wrote the datasheet bit pattern "first-transmitted bit
on the left": on the wire, **bit 0 is always 0, bits 1..3 (3-bit field, MSB at bit 1) = segment
drive-current level 1..7, bits 4..7 (4-bit field, MSB at bit 4) = duty/gray level 0..15**. The
21-step ramp first raises current 1→7 at duty 1, then duty 2→15 at current 7. `18 00` = both
fields 0 = display off (used at boot). For ESPHome just copy the tables; a plain 16-step slider
can use TABLE16 reversed (idx 15 → 0 for dim → bright).

## 4. Timing / quirks

- Framing 19200 8O1 is fixed in `uart_config_t` (P, gpio-map.md); TM1652 is a UART-style 1-wire
  slave, idle high, no clock.
- After every frame: `uart_wait_tx_done(1, 100 ticks)` then `vTaskDelay(10 ticks)` (10–100 ms
  depending on the tick rate) — a gap is kept between consecutive frames (I: TM1652 needs idle
  time to latch; keep ≥ 3 ms between frames).
- Frames only on change; no periodic refresh needed (the chip holds its RAM).
- Data frame is always full length (0x08 + 5 data bytes); the brightness frame is separate. The
  order at boot is data first, then control; power-up default of the chip is off, so **send `18 xx`
  after the first data frame** or nothing shows.
- Digit blanking uses char `' '` (0x00), not a shorter frame. Leading-zero suppression is done by
  the app (`'0'` → `' '` in position 0 for the hour).
- `"88888"` (5 × '8') @0x3f41a349 is the self-test content (4 digits + misc 7 = all three
  indicators) written when the display-test flag @0x3ffd8908 is set (`movi.n a12,7` @0x40137a70).
- `" 1l "` @0x3f480ad4 with the 16-entry table is used by a fade routine (fn 0x40106890, ramps the
  index up to 14 / down to 0 one step per call) — cosmetic, not needed for a port.
- `TLC88881` = factory command "display 8888 + indicator bit0", nothing more.

## 5. ESPHome implementation sketch

```yaml
uart:
  - id: tm1652_uart
    tx_pin: GPIO27
    baud_rate: 19200
    data_bits: 8
    parity: ODD
    stop_bits: 1
```

Byte sequences (all P except the indicator-bit meaning):

```
show "12:34" (colon on):   08 06 5B 4F 66 01      # 0x08, FONT['1'],FONT['2'],FONT['3'],FONT['4'], misc=colon
show " 7:05":              08 00 07 3F 6D 01
blank:                     08 00 00 00 00 00
brightness dim (idx 0/21): 18 88
brightness mid  (idx 10):  18 AE
brightness max  (idx 20):  18 FE
display off:               18 00
```

Minimal custom component / lambda:

```cpp
static const uint8_t FONT[96] = { /* table from §2 */ };
static const uint8_t BRT[21]  = {0x88,0x84,0x8c,0x82,0x8a,0x86,0x8e,0x4e,0xce,0x2e,0xae,
                                 0x6e,0xee,0x1e,0x9e,0x5e,0xde,0x3e,0xbe,0x7e,0xfe};

void tm1652_text(uart::UARTDevice &u, const char txt[4], uint8_t misc) {
  uint8_t f[6] = {0x08, 0, 0, 0, 0, (uint8_t)(misc & 7)};
  for (int i = 0; i < 4; i++) { uint8_t c = txt[i]; f[1+i] = (c >= 32 && c < 128) ? FONT[c-32] : 0; }
  u.write_array(f, 6); u.flush(); delay(5);
}
void tm1652_brightness(uart::UARTDevice &u, uint8_t idx /*0..20, 255=off*/) {
  uint8_t f[2] = {0x18, idx > 20 ? (uint8_t)0x00 : BRT[idx]};
  u.write_array(f, 2); u.flush(); delay(5);
}
// clock: snprintf(buf,5,"%2d%02d",h12,min); tm1652_text(u, buf, 0x01 /*colon*/);
```

To verify on hardware: send `08 7F 7F 7F 7F 07` + `18 FE` — every segment of the four digits and
all three GRID5 indicators should light; then walk `misc` = 1, 2, 4 to map colon / the other two
indicators, and try `18 xx` values to confirm the brightness order.

## 6. Not proven / to check with the analyzer

- Physical meaning of GRID5 bits 1 and 2 (bit 0 = colon is inferred from the clock code).
- Exact TM1652 control-byte field semantics (§3.3 is a structural inference; the tables themselves are exact).
- Tick rate (10-tick delay = 10 or 100 ms).
- Whether the board wires SEG1..8 = a..g,dp in the standard order (font suggests yes: '0'=0x3f).


**Audit note:** any brightness example using `0x04` as the control byte was wrong — valid control bytes are the table values `0x88..0xFE` (dim→bright) or `0x00` = off (notes/audit.md).
