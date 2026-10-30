#!/usr/bin/env python3
"""Read-only FAT32 directory walker for a raw disk image (works on partial images).
Usage: fat32_ls.py IMAGE [--extract PATH OUT]  -> prints listing: path, size, first byte offset, cluster chain contiguous?"""
import struct, sys

def parse(img):
    f = open(img, 'rb')
    mbr = f.read(512)
    lba = struct.unpack('<I', mbr[446+8:446+12])[0]
    f.seek(lba*512); bs = f.read(512)
    bps = struct.unpack('<H', bs[11:13])[0]; spc = bs[13]; rsv = struct.unpack('<H', bs[14:16])[0]; nf = bs[16]
    spf = struct.unpack('<I', bs[36:40])[0]; rootc = struct.unpack('<I', bs[44:48])[0]
    f.seek((lba+rsv)*512); fat = f.read(spf*512)
    data0 = (lba+rsv+nf*spf)*512; cl = bps*spc
    def coff(c): return data0 + (c-2)*cl
    def chain(c):
        out=[]; seen=set()
        while 2 <= c < 0x0FFFFFF8 and c not in seen and c*4+4 <= len(fat):
            out.append(c); seen.add(c); c = struct.unpack_from('<I', fat, c*4)[0] & 0x0FFFFFFF
        return out
    def readdir(c):
        ents=[]; lfn=[]
        for cc in chain(c):
            f.seek(coff(cc)); buf = f.read(cl); buf = buf + b'\0'*(cl-len(buf))
            for i in range(0, cl, 32):
                e = buf[i:i+32]
                if e[0] == 0: return ents
                if e[0] == 0xE5: lfn=[]; continue
                attr = e[11]
                if attr == 0x0F:
                    part = e[1:11]+e[14:26]+e[28:32]
                    lfn.insert(0, part.decode('utf-16le', errors='replace').split('\x00')[0].rstrip('￿'))
                    continue
                name = ''.join(lfn) if lfn else (e[0:8].decode(errors='replace').rstrip()+('.'+e[8:11].decode(errors='replace').rstrip() if e[8:11].strip(b' ') else ''))
                lfn=[]
                first = (struct.unpack('<H', e[20:22])[0] << 16) | struct.unpack('<H', e[26:28])[0]
                size = struct.unpack('<I', e[28:32])[0]
                if name in ('.', '..'): continue
                ents.append((name, attr, first, size))
        return ents
    return f, rootc, readdir, chain, coff, cl

def walk(readdir, chain, coff, cl, c, path, out):
    for name, attr, first, size in readdir(c):
        p = path + '/' + name
        if attr & 0x10:
            out.append((p+'/', 0, coff(first) if first else 0, True)); walk(readdir, chain, coff, cl, first, p, out)
        else:
            ch = chain(first) if first else []
            contig = all(ch[i+1]==ch[i]+1 for i in range(len(ch)-1))
            out.append((p, size, coff(first) if first else 0, contig))

if __name__ == '__main__':
    f, rootc, readdir, chain, coff, cl = parse(sys.argv[1])
    if len(sys.argv) > 2 and sys.argv[2] == '--extract':
        want, dest = sys.argv[3], sys.argv[4]
        out=[]; walk(readdir, chain, coff, cl, rootc, '', out)
        for p, size, off, contig in out:
            if p == want:
                # find chain again
                name = p.rsplit('/',1)[1]
                # brute: re-walk to get first cluster
                def find(c, path):
                    for n,a,fi,s in readdir(c):
                        q=path+'/'+n
                        if q==want: return fi,s
                        if a&0x10:
                            r=find(fi,q)
                            if r: return r
                fi,s = find(rootc,'')
                with open(dest,'wb') as o:
                    left=s
                    for cc in chain(fi):
                        f.seek(coff(cc)); o.write(f.read(min(cl,left))); left-=cl
                        if left<=0: break
                print('extracted', p, s); sys.exit(0)
        sys.exit('not found')
    out=[]; walk(readdir, chain, coff, cl, rootc, '', out)
    for p, size, off, contig in out:
        print(f"{size:>12} {off:>12} {'contig' if contig else 'FRAG'} {p}")
