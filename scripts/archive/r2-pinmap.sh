#!/usr/bin/env bash
# Static GPIO mapping of the stock app image via radare2 (Xtensa). Read-only analysis.
# Requires: radare2 (sudo pacman -S radare2). Input: analysis/riot.elf (built from firmware by build-elf).
set -euo pipefail
cd "$(dirname "$0")/.."
ELF=analysis/riot.elf
command -v r2 >/dev/null || { echo "radare2 not installed: sudo pacman -S --needed radare2"; exit 1; }
mkdir -p analysis
# Anchor string vaddrs (from analysis/strings.txt) for the driver .c files whose functions set pins.
# We find the functions that reference each driver, then their callers, then disassemble callers to read immediates.
r2 -e bin.relocs.apply=true -e anal.arch=xtensa -e asm.arch=xtensa -e asm.bits=32 -q \
   -c '
e scr.color=0
e anal.depth=256
aa
echo === FUNCTION COUNT ===
afl~?
echo === XREFS to driver strings (driver funcs) ===
echo --- ledc.c ---; axt @ 0x3f42206c
echo --- i2s ---; axt @ 0x3f41f6a5
echo --- sdmmc_host.c ---; axt @ 0x3f421c17
echo --- uart.c ---; axt @ 0x3f400df3
echo --- esp_rom_gpio.c ---; axt @ 0x3f4053a4
echo === search immediates: movi aN, 0..39 (GPIO range) near calls ===
' "$ELF" 2>&1 | tee analysis/r2-pass1.txt | tail -60
echo "(full output in analysis/r2-pass1.txt)"
