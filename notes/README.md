# Working notes

Reverse-engineering notes, written while the stock firmware was analysed and the device was brought up.
They are kept as they were written and are **not** maintained as documentation. For the current state use
the [README](../README.md) and [docs/](../docs/); where a note disagrees with those or with
`hatch-rest.yaml`, the note is out of date.

Many notes start with a corrections banner or end with correction sections. Read those first.

| File | Content | Status |
|---|---|---|
| [gpio-map.md](gpio-map.md) | ESP32 pin map from the stock firmware, with evidence and hardware confirmations | Current; body partly superseded, read its corrections and the "confirmed on hardware" section |
| [hardware-details.md](hardware-details.md) | AW9110B pin map, buttons, LED topology, touch | Current; read its corrections banner |
| [audio-init.md](audio-init.md) | How the stock firmware sets up I2S and the amplifier | Current |
| [tm1652-display.md](tm1652-display.md) | Clock display protocol, font table, brightness | Current |
| [clock-segment-colour.md](clock-segment-colour.md) | Is there warm/cool control on the clock? Every TM1652 frame and GRID5 bit the stock firmware produces, plus a bench test plan | Current; from firmware analysis only, bench test pending |
| [ls-ledc-group.md](ls-ledc-group.md) | The status indicator LEDs on GPIO13 / GPIO32 / GPIO23 | Current; from firmware analysis only, not verified on hardware |
| [flash-layout-nvs.md](flash-layout-nvs.md) | Stock partitions, OTA scheme, NVS contents, what the flash dump contains | Current for the stock firmware; the last three sections are the measured facts |
| [recovery-reset.md](recovery-reset.md) | Stock recovery reset, touch hold-to-off, pause | Reference for stock behaviour |
| [manual-spec.md](manual-spec.md) | Behaviour documented by the vendor, mapped to the firmware findings | Reference for stock behaviour |
| [sound-map.md](sound-map.md) | Tracks on the card: names, files, formats | Current; the "proposed swap test" section is historical |
| [sd-card-contents.md](sd-card-contents.md) | Card layout, folders, card health | Current; the open question at the end is answered in boot-log-findings.md |
| [boot-log-findings.md](boot-log-findings.md) | What the stock firmware wrote to the card in one session; how it selects sounds | Historical (stock firmware) |
| [audit.md](audit.md) | Independent re-derivation of the main claims | Historical review, done before hardware testing |
| [review-2.md](review-2.md) | Second, blind review | Historical review, done before hardware testing |
| [board-inventory.md](board-inventory.md) | Chips, connectors, first guesses | Historical; early guesses corrected in its later sections and in gpio-map.md |
| [flash-paths.md](flash-paths.md) | Options for getting firmware onto the device | Historical; the UART route was taken, see [docs/flashing.md](../docs/flashing.md) |
| [flashing-procedure.md](flashing-procedure.md) | Runbook written before flashing day | Superseded in parts by [docs/flashing.md](../docs/flashing.md) |
| [audio-gain-research.md](audio-gain-research.md) | Gain structure research: stock levels, what to aim for at the speaker | Reference |
| [stock-audio-analysis.md](stock-audio-analysis.md) | How the stock sounds were mastered and stored on the card | Current |
| [stock-led-mapping.md](stock-led-mapping.md) | Stock colour and brightness to LEDC duty mapping (basis of `components/hatch_led`) | Current |
| [stock-volume-law.md](stock-volume-law.md) | Stock volume law, from user volume to amp samples | Current |
| [esphome-config.md](esphome-config.md) | Design rationale of the first ESPHome config | Superseded in parts by [docs/](../docs/); the last two sections (SD playback, audio preparation) are current |
