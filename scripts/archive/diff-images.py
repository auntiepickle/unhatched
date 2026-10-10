#!/usr/bin/env python3
"""Block-level diff of two raw images of the Hatch card (A = golden, B = later snapshot).
Reports which 32 KiB clusters changed, maps them to files (via B's FAT), and lists files added/removed/resized."""
import sys, importlib.util, os
A, B = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location('f', os.path.join(os.path.dirname(__file__), 'fat32_ls.py'))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

def tree(img):
    f, rootc, readdir, chain, coff, cl = m.parse(img)
    out = {}
    def walk(c, path):
        for name, attr, first, size in readdir(c):
            p = path + '/' + name
            if attr & 0x10: walk(first, p)
            else: out[p] = (size, [coff(x) for x in chain(first)] if first else [])
    walk(rootc, '')
    return out, cl

ta, cl = tree(A); tb, _ = tree(B)
print(f"== files: A={len(ta)} B={len(tb)}")
for p in sorted(set(tb) - set(ta)): print(f"  ADDED   {tb[p][0]:>10} {p}")
for p in sorted(set(ta) - set(tb)): print(f"  REMOVED {ta[p][0]:>10} {p}")
for p in sorted(set(ta) & set(tb)):
    if ta[p][0] != tb[p][0]: print(f"  RESIZED {ta[p][0]:>10} -> {tb[p][0]:<10} {p}")

# block diff
BS = 1 << 20
fa, fb = open(A, 'rb'), open(B, 'rb')
n = min(os.path.getsize(A), os.path.getsize(B))
changed = []  # (offset, length) merged runs of differing 4 KiB pages
off = 0
while off < n:
    a = fa.read(BS); b = fb.read(BS)
    if a != b:
        for i in range(0, len(a), 4096):
            if a[i:i+4096] != b[i:i+4096]:
                o = off + i
                if changed and changed[-1][0] + changed[-1][1] == o: changed[-1][1] += 4096
                else: changed.append([o, 4096])
    off += BS
tot = sum(l for _, l in changed)
print(f"== changed: {tot/1024:.0f} KiB in {len(changed)} run(s)")
# map to files in B
owner = {}
for p, (size, offs) in tb.items():
    for o in offs: owner[o] = p
# fixed regions
f, rootc, readdir, chain, coff, cl2 = m.parse(B)
for o, l in changed:
    who = set()
    for x in range(o - (o % cl), o + l, cl):
        if x in owner: who.add(owner[x])
    region = 'MBR/reserved' if o < 8192*512 else ('FAT/reserved area' if o < coff(2) else '')
    label = ', '.join(sorted(who)) or region or '(free space / directory cluster)'
    print(f"  0x{o:010X} +{l:>8} B  {label}")
