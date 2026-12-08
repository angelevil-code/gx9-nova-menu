#!/usr/bin/env python3
"""scan_callers.py -- who calls a firmware address?  (T147 evidence for report §3.3)

Two independent ways a function can be reached, both scanned over every decrypted segment:

  1. 32-bit Thumb-2 branches (BL / B.W / BLX) -- decoded from the T4/S/I1/I2/imm10/imm11
     bit fields with a 2-byte stride, so a branch table or a literal cannot hide one;
  2. literal function pointers: a `<I` word equal to `addr` or `addr|1` anywhere in the
     segment (this is what "-1 bit" mistakes in a table look like).

Why the entry point matters: a hook placed on the FUNCTION ENTRY covers everything that
table finds; a hook on one call site does not.  The numbers this prints for the two T147
sites (1 caller for the applier, 2 for the plane-source setter, 0 literal pointers for
both) are the reason planepin patches entries instead of call sites.

Usage:
    python port/gx9/planepin/scan_callers.py                # the three T147 targets
    python port/gx9/planepin/scan_callers.py 0x0407F9AA ...
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
DEC = os.path.join(ROOT, "out", "gx9_dec")

# runtime base of every decrypted segment (reports/HANDOVER-2026-12-06.md §23)
SEGS = [
    ("00_loader1", 0x00000000), ("01_loader2", 0x00001000), ("02_loader3", 0x00009000),
    ("03_program", 0x03E80000), ("05_postboot1", 0x047F0000), ("06_postboot2", 0x05370000),
    ("07_postboot3", 0x06000000), ("08_postboot4", 0x06020000), ("09_postboot5", 0x06040000),
]

DEFAULT = [
    ("applier entry  0x0407F9AA", 0x0407F9AA),
    ("plane src entry 0x0405F850", 0x0405F850),
    ("visibility builder 0x0406C2B2", 0x0406C2B2),
]


def branch_target(hw1, hw2, addr):
    """Thumb-2 B.W / BL: 11110 S imm10 / 11 J1 1 J2 imm11  -> absolute target."""
    s = (hw1 >> 10) & 1
    imm10 = hw1 & 0x3FF
    j1 = (hw2 >> 13) & 1
    j2 = (hw2 >> 11) & 1
    imm11 = hw2 & 0x7FF
    i1 = 1 - (j1 ^ s)
    i2 = 1 - (j2 ^ s)
    off = (s << 24) | (i1 << 23) | (i2 << 22) | (imm10 << 12) | (imm11 << 1)
    if off & (1 << 24):
        off -= 1 << 25
    return addr + 4 + off, (hw2 >> 14) & 3


def main(argv):
    targets = []
    for a in argv:
        targets.append((f"target {a}", int(a, 16)))
    if not targets:
        targets = DEFAULT
    segs = []
    for name, base in SEGS:
        path = os.path.join(DEC, name + ".bin")
        if os.path.exists(path):
            d = open(path, "rb").read()
            if len(d) >= 8:
                segs.append((name, base, d))
    print(f"scan_callers: {len(segs)} segments, {len(targets)} targets")
    dump = {}
    for name, base, d in segs:
        n32 = 0
        per = {t: [] for _, t in targets}
        m = len(d) - 4
        for i in range(0, m, 2):
            hw1 = struct.unpack_from("<H", d, i)[0]
            if (hw1 & 0xF800) != 0xF000:
                continue
            hw2 = struct.unpack_from("<H", d, i + 2)[0]
            n32 += 1                      # every 32-bit branch encoding, not only calls
            dest, kind = branch_target(hw1, hw2, base + i)
            if kind not in (2, 3):        # 2 = B.W, 3 = BL; skip BLX/other
                continue
            for _, t in targets:
                if dest in (t, t & ~1):
                    per[t].append((base + i, kind))
        for _, t in targets:
            for pat in (struct.pack("<I", t), struct.pack("<I", t | 1)):
                j = 0
                while True:
                    j = d.find(pat, j)
                    if j < 0:
                        break
                    per[t].append((base + j, -1))
                    j += 2
        for label, t in targets:
            hits = per[t]
            if hits:
                kinds = "".join("L" if k < 0 else "B" for _, k in sorted(hits))
                print(f"  {label:34s} {name:12s} hits={len(hits):3d} ({kinds}) "
                      + " ".join(f"0x{a:08X}" for a, _ in sorted(hits)[:8]))
        dump[name] = n32
    print("  F000-family halfword pairs per segment (branch or data): "
          + ", ".join(f"{k}={v}" for k, v in dump.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
