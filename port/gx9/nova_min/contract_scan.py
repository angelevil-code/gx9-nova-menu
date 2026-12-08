#!/usr/bin/env python3
"""GX9 plane-present contract scan (read-only).

What it does
------------
1. Loads the GX9 program image at its link base (out/gx9_dec/03_program.bin @ 0x3e80000)
   and disassembles around a set of addresses with capstone (Thumb).
2. Finds *callers* of a target function (enc_b / bl scan over the whole image).
3. Dumps the 32-bit words a function reads (pc-relative literals) so the *arguments*
   of a call site can be reconstructed.

Why a script and not "objdump | grep": the image is a raw section, the interesting
addresses are Thumb functions, and every claim in reports/plane-present.md must be
reproducible with one command.

Usage
-----
  python port/gx9/nova_min/contract_scan.py --dis 0x405f850 --len 0x180
  python port/gx9/nova_min/contract_scan.py --callers 0x405f850
  python port/gx9/nova_min/contract_scan.py --callers 0x405f850 --dis-callers 0x80
  python port/gx9/nova_min/contract_scan.py --words 0x405f9a0 --count 8

Read-only: opens files with 'rb', writes nothing.
"""
import argparse
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))

# (name, path, link base) -- base from out/gx9_sdk_report.json image_base / section table
SECTIONS = {
    'program': ('out/gx9_dec/03_program.bin', 0x03E80000),
    'pb1':     ('out/gx9_dec/05_postboot1.bin', 0x00C40000),
}

import capstone  # noqa: E402


class Image:
    def __init__(self, path, base):
        self.path = path
        self.base = base
        self.data = open(path, 'rb').read()

    def __len__(self):
        return len(self.data)

    def has(self, addr, n=4):
        return self.base <= addr and addr + n <= self.base + len(self.data)

    def off(self, addr):
        return addr - self.base

    def u32(self, addr):
        return struct.unpack_from('<I', self.data, self.off(addr))[0]

    def u16(self, addr):
        return struct.unpack_from('<H', self.data, self.off(addr))[0]

    def u8(self, addr):
        return self.data[self.off(addr)]


def load(name='program'):
    rel, base = SECTIONS[name]
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        raise SystemExit('missing image %s' % p)
    return Image(p, base)


def md():
    m = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    m.detail = True
    m.skipdata = False
    return m


def dis(img, addr, length):
    m = md()
    code = img.data[img.off(addr):img.off(addr) + length]
    out = []
    for ins in m.disasm(code, addr):
        out.append(ins)
    return out


def fmt(ins):
    return '%08x  %-30s %s %s' % (ins.address,
                                  ' '.join('%02x' % b for b in ins.bytes),
                                  ins.mnemonic, ins.op_str)


def cmd_dis(img, args):
    for ins in dis(img, args.dis, args.len):
        print(fmt(ins))


def bl_targets(img):
    """Yield (site, target) for every Thumb BL / BLX (32-bit T1) in the image.

    Only the two halfword encodings are decoded; that is enough for `bl` (11110...)
    and it is the same decoder port/gx9/disp.c's enc_b() *writes*, so a hit here is
    exactly a site the firmware can call from.
    """
    data = img.data
    n = len(data) - 4
    i = 0
    while i <= n:
        h1 = data[i] | (data[i + 1] << 8)
        if (h1 & 0xF800) == 0xF000:
            h2 = data[i + 2] | (data[i + 3] << 8)
            if (h2 & 0xD000) in (0xD000, 0xC000, 0xE000):   # BL / BLX imm
                s = (h1 >> 10) & 1
                j1 = (h2 >> 13) & 1
                j2 = (h2 >> 11) & 1
                i1 = ~(j1 ^ s) & 1
                i2 = ~(j2 ^ s) & 1
                off = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
                if off & 0x1000000:
                    off -= 0x2000000
                site = img.base + i
                tgt = (site + 4 + off) & 0xFFFFFFFF
                yield site, tgt, (h2 & 0xD000) == 0xD000
                i += 4
                continue
        i += 2


def cmd_callers(img, args, extra=('program', 'pb1')):
    want = args.callers & ~1
    found = []
    imgs = [img]
    for nm in extra:
        if nm == 'program':
            continue
        try:
            imgs.append(load(nm))
        except SystemExit:
            pass
    for im in imgs:
        for site, tgt, linked in bl_targets(im):
            if (tgt & ~1) == want:
                found.append((im, site, tgt, linked))
    print('# callers of %08x: %d' % (want, len(found)))
    for im, site, tgt, linked in found:
        ctx = dis(im, site - 0x20, 0x24 + (args.dis_callers or 0))
        print('--- site %08x in %s (%s)' % (site, os.path.basename(im.path),
                                            'bl' if linked else 'blx'))
        for ins in ctx:
            mark = '>>' if ins.address == site else '  '
            print(mark, fmt(ins))
    return found


def cmd_words(img, args):
    for k in range(args.count):
        a = args.words + 4 * k
        if not img.has(a):
            break
        print('%08x: %08x' % (a, img.u32(a)))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--dis', type=lambda s: int(s, 0))
    ap.add_argument('--len', type=lambda s: int(s, 0), default=0x100)
    ap.add_argument('--callers', type=lambda s: int(s, 0))
    ap.add_argument('--dis-callers', type=lambda s: int(s, 0), default=0)
    ap.add_argument('--words', type=lambda s: int(s, 0))
    ap.add_argument('--count', type=int, default=8)
    args = ap.parse_args(argv)

    img = load('program')
    print('# image %s base %08x size %d' % (os.path.basename(img.path), img.base, len(img)))
    if args.dis is not None:
        cmd_dis(img, args)
    if args.words is not None:
        cmd_words(img, args)
    if args.callers is not None:
        cmd_callers(img, args)
    return 0


if __name__ == '__main__':
    sys.exit(main())
