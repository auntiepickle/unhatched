# Clock display: some segments look warm white, others cool white. Is the colour controllable?

**Reported by the maintainer, 2026-10-02:** the first digit's vertical segments look **warm white**, while the rest
of the display is **cool white**. They noticed it once the new display modes (Bunny, art) started lighting
digit-0 segments that the stock clock never uses beyond "1". Their thought: "You might be able to control all
of them?"

## What we know
- TM1652 on UART1 TX GPIO27 (`notes/tm1652-display.md`). Frame `0x08` + 4 digit bytes + GRID5.
- GRID5 has 3 bits. Bit 0 is the colon; bits 1 and 2 are physically unknown. Stock masks with `& 0x07`.
- In 12-hour mode the stock clock only ever lights `b c` on digit 0, for the leading "1".

## Hypotheses
1. Digit 0 uses different LEDs (warm) from digits 1-3 (cool). That's fixed in hardware: nothing to
   control, just choose art that suits it.
2. Some segments are bi-colour or doubled (warm and cool LEDs on separate grid or segment lines), selected by
   GRID5 bits 1-2 or by the unused 8th bit (0x80, "DP"). In that case the colour may be controllable.
3. Brightness/duty: the TM1652 drive level makes some LEDs look warmer at low current. Try the brightness
   table (`0x18` frame).

## Bench plan (daytime, at the device)
- Light each segment of each digit alone, then with `0x80` added. Walk GRID5 = 1, 2, 4. Note the colour
  each time. A small script with `scripts/hatch-api.py`-style access to a test text entity or the `Custom`
  display mode can do this: `Display Art` frames like `01000000/1500;02000000/1500;…`.
- Photograph the display PCB when the unit is next opened. LED part markings and count per segment tell
  us which hypothesis holds.

## Done when
We know whether colour per segment is selectable. If it is, add it to the art format (a colour flag per
frame).
