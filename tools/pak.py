#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Reader/extractor for WHITE ALBUM 2 PC .pak archives.

PACK/KCAP archives have a 16-byte header ('KCAP', 8 zero bytes, uint32 count)
followed by `count` 44-byte entries:
    uint32 crypted, char name[24] (Shift-JIS), uint64 unknown, uint32 offset, uint32 size
Compressed entries store uint32 in_size, uint32 out_size, then an LZSS stream.
LAC archives have a 8-byte header ('LAC\\0', uint32 count) followed by 40-byte entries.
"""
import struct, sys, os, argparse

def lz_decompress(data, out_size):
    win = bytearray(b' ' * 0x1000)
    w = 0xFEE
    out = bytearray()
    i = 0
    while i < len(data) and len(out) < out_size:
        flag = data[i]; i += 1
        for _ in range(8):
            if i >= len(data) or len(out) >= out_size:
                break
            b1 = data[i]; i += 1
            if (flag & 1) == 0:
                if i >= len(data):
                    raise ValueError('truncated compressed stream')
                b2 = data[i]; i += 1
                r = (b1 | ((b2 & 0xF0) << 4)) & 0xFFF
                n = (b2 & 0x0F) + 3
                for _ in range(n):
                    c = win[r & 0xFFF]; r += 1
                    win[w & 0xFFF] = c; w += 1
                    out.append(c)
            else:
                win[w & 0xFFF] = b1; w += 1
                out.append(b1)
            flag >>= 1
    return bytes(out[:out_size])

def read_entries(path):
    entries = []
    with open(path, 'rb') as f:
        magic = f.read(4)
        if magic == b'KCAP':
            f.seek(4); f.read(8)
            n = struct.unpack('<I', f.read(4))[0]
            for i in range(n):
                f.seek(16 + i * 44)
                data = f.read(44)
                if len(data) < 44:
                    break
                crypted = struct.unpack('<I', data[0:4])[0]
                name = data[4:28].split(b'\x00', 1)[0].decode('shift_jis', 'replace').lower()
                offset, size = struct.unpack('<II', data[36:44])
                entries.append((name, crypted, offset, size))
        elif magic == b'LAC\x00':
            n = struct.unpack('<I', f.read(4))[0]
            for i in range(n):
                f.seek(8 + i * 40)
                data = f.read(40)
                if len(data) < 40:
                    break
                raw = bytes((~b & 0xFF) if b else 0 for b in data[0:32])
                name = raw.split(b'\x00', 1)[0].decode('shift_jis', 'replace').lower()
                size, offset = struct.unpack('<II', data[32:40])
                entries.append((name, 0, offset, size))
        else:
            raise ValueError('unknown magic %r in %s' % (magic, path))
    return entries

def extract(path, entry):
    name, crypted, offset, size = entry
    with open(path, 'rb') as f:
        f.seek(offset)
        if crypted == 0:
            return f.read(size)
        in_lim, out_lim = struct.unpack('<II', f.read(8))
        return lz_decompress(f.read(in_lim), out_lim)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('command', choices=['list', 'extract'])
    ap.add_argument('pak')
    ap.add_argument('names', nargs='*')
    ap.add_argument('-o', '--output')
    args = ap.parse_args()
    entries = read_entries(args.pak)
    if args.command == 'list':
        for e in entries:
            print('%s\tcrypted=%d\toffset=%d\tsize=%d' % e)
        return
    by_name = {e[0]: e for e in entries}
    for q in args.names:
        q = q.lower()
        e = by_name.get(q) or next((v for k, v in by_name.items() if k.rsplit('.', 1)[0] == q), None)
        if e is None:
            print('missing:', q, file=sys.stderr); continue
        data = extract(args.pak, e)
        out = args.output or os.path.basename(e[0])
        with open(out, 'wb') as f:
            f.write(data)
        print('extracted %s -> %s (%d bytes)' % (e[0], out, len(data)))

if __name__ == '__main__':
    main()
