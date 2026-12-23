#!/usr/bin/env python3
"""Tiny ESPHome native-API helper for bench tests. Reads the noise key from secrets.yaml (never prints it).
Usage: hatch-api.py list | light <r> <g> <b> <w> <brightness 0..1> [color_brightness 0..1] | off | switch <name-substr> on|off | play <url> | stop | volume <0..1> | select <name-substr> <option>"""
import asyncio, re, sys, os
from aioesphomeapi import APIClient
HOST = os.environ.get('HATCH_HOST', '192.168.1.4')
key = re.search(r'^api_encryption_key:\s*"?([^"\n]+)"?', open(os.path.join(os.path.dirname(__file__), '..', 'secrets.yaml')).read(), re.M).group(1)
async def main():
    c = APIClient(HOST, 6053, None, noise_psk=key)
    await c.connect(login=True)
    info = await c.device_info(); ents, _ = await c.list_entities_services()
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'list'
    if cmd == 'list':
        print(f"{info.name} | ESPHome {info.esphome_version} | {info.model} | MAC {info.mac_address}")
        for e in ents: print(f"  {type(e).__name__:<22} key={e.key:<12} name={e.name!r}")
    elif cmd in ('light', 'off'):
        L = next(e for e in ents if type(e).__name__ == 'LightInfo')
        if cmd == 'off': c.light_command(L.key, state=False)
        else:
            r, g, b, w, br = map(float, sys.argv[2:7])
            cb = float(sys.argv[7]) if len(sys.argv) > 7 else (0.0 if (r, g, b) == (0, 0, 0) else 1.0)  # colour LEDs off for white-only
            c.light_command(L.key, state=True, brightness=br, rgb=(r, g, b) if cb else (1, 1, 1), white=w, color_brightness=cb, transition_length=0.2)
        await asyncio.sleep(0.5); print("sent:", ' '.join(sys.argv[1:]))
    elif cmd in ('play', 'stop', 'volume'):
        from aioesphomeapi import MediaPlayerCommand
        M = next(e for e in ents if type(e).__name__ == 'MediaPlayerInfo')
        if cmd == 'play': c.media_player_command(M.key, media_url=sys.argv[2], announcement=True)
        elif cmd == 'stop': c.media_player_command(M.key, command=MediaPlayerCommand.STOP, announcement=True)
        else: c.media_player_command(M.key, volume=float(sys.argv[2]))
        await asyncio.sleep(0.7); print("sent:", ' '.join(sys.argv[1:]))
    elif cmd == 'select':
        sel = [e for e in ents if type(e).__name__ == 'SelectInfo' and sys.argv[2].lower() in e.name.lower()]
        S = next((e for e in sel if e.name.lower() == sys.argv[2].lower()), sel[0])   # exact name first (Sound vs Bedtime Sound)
        c.select_command(S.key, sys.argv[3]); await asyncio.sleep(0.7); print("sent:", S.name, "->", sys.argv[3])
    elif cmd == 'switch':
        S = next(e for e in ents if type(e).__name__ == 'SwitchInfo' and sys.argv[2].lower() in e.name.lower())
        c.switch_command(S.key, sys.argv[3] == 'on'); await asyncio.sleep(0.5); print("sent:", S.name, sys.argv[3])
    await c.disconnect()
asyncio.run(main())
