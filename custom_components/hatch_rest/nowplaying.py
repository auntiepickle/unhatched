"""Parse the firmware's `Now Playing` text sensor (rc23 and later). No Home Assistant imports, so it is testable alone.

Formats sent by the device:
  card|<path>|<offset seconds>|<tag>   a file from the card's /Playtime/ library (offset and tag may be empty)
  loop|<Sound>                         a stock sound looping from the card
  stream|<media player state>          a stream through the media player (PLAYING, ANNOUNCING, ...)
  idle                                 nothing plays
"""
from __future__ import annotations

KINDS = ["idle", "card", "loop", "stream"]


def parse(raw: str | None) -> dict:
    """Return {'kind': one of KINDS or None, plus the fields for that kind}. Unknown text gives kind None."""
    if raw is None:
        return {"kind": None}
    text = raw.strip()
    if text == "idle":
        return {"kind": "idle"}
    kind, _, rest = text.partition("|")
    if kind == "card":
        path, _, rest = rest.partition("|")
        offset, _, tag = rest.partition("|")
        try:
            offset_s = float(offset) if offset else 0.0
        except ValueError:
            offset_s = None
        return {"kind": "card", "path": path, "offset_s": offset_s, "tag": tag or None}
    if kind == "loop":
        return {"kind": "loop", "sound": rest}
    if kind == "stream":
        return {"kind": "stream", "stream_state": rest or None}
    return {"kind": None}
