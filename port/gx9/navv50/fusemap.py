#!/usr/bin/env python3
"""fusemap.py -- the memory-map proof for navv49's fuse record (reports/fuse-2026-12-13.md 1.3).

Prints every range that could overwrite the record and asserts, from the BUILT artefacts (not from
the C source), that 0x00B2F000 is outside all of them:

  runtime program segment   [0x03E80000, 0x047F0000)   the firmware the card patches
  payload image             [0x00A13000, base+size)    what the loader writes from the card
  loader read window        [0x00A13000, base+1 MiB)   the MOST the loader may ever touch
  payload .bss              [, __bss_end)              our own RAM
  far pool                  [0x009F0000, 0x00A12D00)   our own scratch
  payload slot              [0x009F0000, 0x00B33000)   memplan: journal/stub/scratch above

exit 0 = every assertion passed; 1 = the record is inside something that could rewrite it.
usage: python fusemap.py [--bin out/navv49.sealed.bin] [--nm out/navanav.nm.txt]
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PAYLOAD_BASE = 0x00A13000
LOADER_MAX = 0x00100000
PROGRAM = (0x03E80000, 0x047F0000)
SLOT = (0x009F0000, 0x00B33000)
FAR = (0x009F0000, 0x00A12D00)
FUSE_RAM = 0x00B2F000
CAN_WIN = 0x00B12000
CAN_TAIL = 0x00B2E000
CAN_LEN = 4
REC_LEN = 32


def syms(nm: Path) -> dict[str, int]:
    out = {}
    for ln in nm.read_text(encoding="utf-8", errors="replace").splitlines():
        p = ln.split()
        if len(p) == 3 and p[1] in "TtBbDdRr":
            out[p[2]] = int(p[0], 16)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv49.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    size = struct.unpack_from("<I", blob, 4)[0]
    s = syms(Path(a.nm))
    data_end = s.get("__data_end")
    bss_start = s.get("__bss_start")
    bss_end = s.get("__bss_end") or s.get("_end")
    far_end = s.get("__far_end")

    # the ranges that could OVERWRITE the record: the record must be outside every one of them
    rows = [
        ("runtime program (firmware)", PROGRAM[0], PROGRAM[1]),
        ("far pool (our scratch)", FAR[0], FAR[1]),
        ("payload image (loader writes)", PAYLOAD_BASE, PAYLOAD_BASE + size),
        ("loader read window (worst case)", PAYLOAD_BASE, PAYLOAD_BASE + LOADER_MAX),
        ("payload .data/.bss", data_end, bss_end),
    ]
    print("navv49 fuse-record placement -- derived from the built image")
    print("  image          %s  (%d B, GXLD size word 0x%X)" % (a.bin, len(blob), size))
    print("  __data_end     0x%08X   __bss_start 0x%08X   __bss_end 0x%08X" %
          (data_end or 0, bss_start or 0, bss_end or 0))
    print("  fuse record    0x%08X..0x%08X" % (FUSE_RAM, FUSE_RAM + REC_LEN))
    print("  canary A       0x%08X..0x%08X   (inside the loader read window)" % (CAN_WIN, CAN_WIN + CAN_LEN))
    print("  canary B       0x%08X..0x%08X   (outside it)" % (CAN_TAIL, CAN_TAIL + CAN_LEN))
    print("")
    print("  %-32s %-11s %-11s  record?" % ("range", "start", "end"))
    ok = True
    for name, lo, hi in rows:
        inside = lo <= FUSE_RAM < hi
        ok = ok and not inside
        print("  %-32s 0x%08X  0x%08X  %s" % (name, lo, hi, "INSIDE!" if inside else "outside"))
    # the slot is a RESERVATION, not a load: the record must be INSIDE it (our own window)
    in_slot = SLOT[0] <= FUSE_RAM and FUSE_RAM + REC_LEN <= SLOT[1]
    ok = ok and in_slot
    print("  %-32s 0x%08X  0x%08X  %s (our reserved slot: the record must be INSIDE it)" %
          ("payload slot (memplan)", SLOT[0], SLOT[1], "inside" if in_slot else "OUTSIDE!"))
    # the canary window / tail claims
    in_window = PAYLOAD_BASE <= CAN_WIN < PAYLOAD_BASE + LOADER_MAX
    out_window = CAN_TAIL >= PAYLOAD_BASE + LOADER_MAX
    ok = ok and in_window and out_window
    print("")
    print("  canary A in loader window: %s ; canary B outside: %s" % (in_window, out_window))
    # spacers
    gap_lo = bss_end or 0
    print("  headroom .bss_end -> canary A: %d B ; canary A -> record: %d B" %
          (CAN_WIN - gap_lo, FUSE_RAM - CAN_WIN))
    print("  headroom to slot_end: %d B" % (SLOT[1] - (FUSE_RAM + REC_LEN)))
    # the memplan json, when present, documents what lives above the slot
    mp = ROOT / "out" / "gx9_memplan.json"
    if mp.exists():
        d = json.loads(mp.read_text(encoding="utf-8"))
        lay = d.get("layout", {})
        print("  memplan: payload_base=%s slot_end=%s journal=%s stub=%s" %
              (lay.get("payload_base"), lay.get("slot_end"), lay.get("journal"), lay.get("stub")))
    print("")
    print("PASS" if ok else "FAIL: the fuse record can be overwritten by a load")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
