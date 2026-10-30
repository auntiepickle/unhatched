#!/usr/bin/env python3
"""Pass text through kid_words.json (the kid-version word table) before it is spoken or displayed.
Usage: kidify.py "text"   or   echo text | kidify.py   (also importable: from kidify import kidify)"""
import json, os, re, sys
TABLE = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'show', 'content', 'kid_words.json')))['words']
# Longest keys first so "shut up" wins over a shorter key inside it.
_KEYS = sorted(TABLE, key=len, reverse=True)
_RX = re.compile(r'\b(' + '|'.join(re.escape(k) for k in _KEYS) + r')\b', re.I)

def kidify(text: str) -> str:
    def sub(m):
        rep = TABLE[m.group(0).lower()]
        return rep[:1].upper() + rep[1:] if rep and m.group(0)[0].isupper() else rep
    out = _RX.sub(sub, text)
    return re.sub(r'\s{2,}', ' ', re.sub(r'\s+([,.!?])', r'\1', out)).strip()

if __name__ == '__main__':
    print(kidify(' '.join(sys.argv[1:]) if len(sys.argv) > 1 else sys.stdin.read()))
