#!/usr/bin/env python3
"""test_navv10_real.py -- the commits run through the REAL firmware dispatcher, not a model.

This suite loads nothing from port/gx9/navv10/: it maps out/gx9_dec/03_program.bin at its load
address (0x03E80000) and the hardware RAM dump out/ramdump/GX9RAM.BIN (the settings mirror, the
G_BLOCK, page 0's row table and every sub value table) into a bare unicorn ARM context, then calls
the REAL entry 0x04270042 with the same G_BLOCK recipe the payload presents:

    G_BLOCK{page=0, item=id, value=sub[idx], level=2, table=0x05EB08E0}  -> call -> read the field

What it can prove, and what it cannot
  A  the read side is right: every one of the 24 field rows, read from the hardware dump the way
     page0_fields.h says, yields a value that items.json's own live_values recorded for that dump.
  B  19 of the 22 committable rows really move (and then move back) through the firmware's own case
     body + setter, with no byte of the payload in the loop.  The value used is always one whose
     entry in the row's sub table has state==4 in the dump -- the firmware's gate checks exactly that
     (0x0413C810 `ldrb r0,[r0,#2]; cmp r0,#4`), so a disabled value is not an honest test.
  C  the 3 rows that CANNOT be proved offline: 0x1A ISO Limit, 0x36 Shading Comp., 0x07 Stabilizer.
     Their setter chains read peripheral state the model does not map (the address 0x10000000 …) and
     the emulated camera then reverts the value; the field ends up back at what it held.  The
     assertion here is the honest one -- nothing is left half-written -- and the payload's read-back
     protocol turns exactly this case into `p0wr ... ok=0 why=back` with the row showing the camera's
     value.  They need a hardware flight (README section 8).
  D  the refusals: the two sub==0 rows do not move, a value whose state is not 4 does not move, the
     wrong table (0x05EB0800, the menu block head) does not move, an out-of-range item does not move,
     and level 0/1 write no field (level 1 reaches the open handler 0x0426F412 instead).
  E  the read-modify-write: 0x18 and 0x17 share mirror+0x3904 (bits 25/27) and 0x7E shares
     mirror+0x3910 with 0x7C (bit 9).  Committing one leaves every other bit of the shared word
     exactly as it was, because the value goes through the firmware's `bfi`, not through a store of
     ours.  This is the assertion that a direct `p_poke` implementation would fail.

usage: python port/gx9/navv10/test_navv10_real.py [--img ...] [--dump ...]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv10_harness as NH                        # noqa: E402  (the generated-table reader)

from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UcError, UC_HOOK_CODE)  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_SP                   # noqa: E402

DISPATCH = 0x04270042
OPEN_L1 = 0x0426F412
G_BLOCK = 0x0613B0E0
PG0 = 0x05EB08E0
MENU_HEAD = 0x05EB0800          # the menu block head: a tempting but WRONG table
CURSOR = 0x05EC1A94
STOP = 0x06FFFFF0

FAILED: list[str] = []
CHECKS = 0


def ck(ok, what, detail=""):
    global CHECKS
    CHECKS += 1
    if not ok:
        FAILED.append(what)
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


class Fw:
    """the real firmware image + the hardware RAM, in a bare ARM context"""

    def __init__(self, img: bytes, dump: bytes, trace: list | None = None):
        self.blocks = {}
        off = 16
        while off + 8 <= len(dump):
            a, n = struct.unpack_from("<II", dump, off)
            off += 8
            self.blocks[a] = dump[off:off + n]
            off += n
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.mem_map(0, 0x03E00000)
        uc.mem_map(0x03E00000, 0x03000000)      # the program segment + RAM up to 0x06E00000
        uc.mem_map(0x06E00000, 0x01200000)      # the stack / G_BLOCK window
        uc.mem_map(0x08000000, 0x02000000)      # the display/plane window
        uc.mem_write(0x03E80000, img)
        for a, b in self.blocks.items():
            uc.mem_write(a, b)
        uc.reg_write(UC_ARM_REG_SP, 0x06F00000)
        # the cursor record the level-0 branch reads (navset's finding, R2/R5): {?, cursor, table}
        uc.mem_write(CURSOR, struct.pack("<HHI", 0, 0xFFFF, PG0))
        if trace is not None:
            uc.hook_add(UC_HOOK_CODE, lambda uc_, a, s, u: trace.append(a),
                        begin=OPEN_L1, end=OPEN_L1 + 3)
        self.uc = uc

    def peek(self, addr: int, n: int = 1) -> bytes:
        for a, b in self.blocks.items():
            if a <= addr and addr + n <= a + len(b):
                return b[addr - a: addr - a + n]
        return b"\0" * n

    def rd(self, addr: int, n: int) -> bytes:
        return bytes(self.uc.mem_read(addr, n))

    def row(self, item: int):
        i = 0
        while True:
            id_, st, ty, sub = struct.unpack("<HBBI", self.peek(PG0 + 8 * i, 8))
            if id_ == 0xFFFF:
                return None
            if id_ == item:
                return (id_, st, ty, sub)
            i += 1

    def values(self, item: int):
        r = self.row(item)
        if not r or not r[3]:
            return []
        out, i = [], 0
        while True:
            v, st, ty, s = struct.unpack("<HBBI", self.peek(r[3] + 8 * i, 8))
            if v == 0xFFFF:
                return out
            out.append((v, st))
            i += 1

    def run(self, item: int, value: int, level: int = 2, table: int = PG0):
        gb = bytearray(0x30)
        gb[0] = 0                                  # page 0
        struct.pack_into("<H", gb, 2, item)
        struct.pack_into("<H", gb, 4, value)
        gb[0xA] = level
        struct.pack_into("<I", gb, 0xC, table)
        self.uc.mem_write(G_BLOCK, bytes(gb))
        self.uc.reg_write(UC_ARM_REG_LR, STOP | 1)
        err = None
        try:
            self.uc.emu_start(DISPATCH | 1, STOP, count=3_000_000)
        except UcError as exc:
            err = str(exc).split("(")[0]
        return err

    def field(self, row: int) -> int:
        return NH.read_field(self, row)



def val_of(fw: Fw, row: int) -> int:
    f = NH.FIELDS[row]
    if f["kind"] == 1:
        return fw.rd(f["addr"], 1)[0]
    if f["kind"] == 2:
        return struct.unpack("<H", fw.rd(f["addr"], 2))[0]
    w = struct.unpack("<I", fw.rd(f["addr"], 4))[0]
    return (w >> f["bit"]) & 1


def word_of(fw: Fw, addr: int) -> int:
    return struct.unpack("<I", fw.rd(addr, 4))[0]


# the three rows whose setter chain needs peripheral state the offline model does not have
UNPROVEN = {13: "0x1A ISO Limit Set", 16: "0x36 Shading Comp.", 18: "0x07 Stabilizer"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--img", default=str(ROOT / "out" / "gx9_dec" / "03_program.bin"))
    ap.add_argument("--dump", default=str(ROOT / "out" / "ramdump" / "GX9RAM.BIN"))
    args = ap.parse_args()
    img = Path(args.img).read_bytes()
    dump = Path(args.dump).read_bytes()
    ck(dump[:4] == b"GXRM", "the RAM dump is a GXRM image (%d B)" % len(dump))
    ck(len(img) == 0x970000, "the program segment is the 0x970000 B image", hex(len(img)))

    print("A the read side: the dump, read through page0_fields.h, gives items.json's live values")
    fw = Fw(img, dump)
    ck(len(fw.values(0x000C)) == 4, "page 0's row table has Aspect Ratio with 4 values")
    got = {}
    for i, f in enumerate(NH.FIELDS):
        if f["kind"] == 0:
            continue
        got[i] = val_of(fw, i)
    import json
    import io
    items = json.load(io.open(ROOT / "out" / "page0-map" / "items.json", encoding="utf-8"))["items"]
    live_bad = []
    for i, f in enumerate(NH.FIELDS):
        if f["kind"] == 0:
            continue
        want = items[i].get("live_values", {}).get("GX9RAM")
        if want is None:
            continue
        txt = want.strip()
        if txt.startswith("bit"):            # the analysis wrote "bit25=0x0" for the bitfields
            txt = txt.split("=", 1)[1]
        w = int(txt, 16)
        if got[i] != w:
            live_bad.append((i, items[i]["id"], hex(got[i]), hex(w)))
    ck(not live_bad, "every field row reads the value the analysis recorded for this dump",
       str(live_bad[:3]))
    ck(got[0] == 0x0100, "Aspect Ratio reads 0x0100 = 4:3 from the hardware dump", hex(got[0]))
    ck(got[13] == 0x08, "ISO Limit Set reads 0x08 -- a value that is NOT in its own table", hex(got[13]))
    ck(NH.FIELDS[13]["sub"] and 8 not in NH.FIELDS[13]["sub"],
       "…which is why that row is drawn as '?' and refused by ui_value_count()")

    print("B 19 of the 22 committable rows move, and move back, through the firmware's own handler")
    proven, unproven = [], []
    for i, f in enumerate(NH.FIELDS):
        if f["kind"] == 0 or not f["sub"] or f["gate"]:
            continue
        fw = Fw(img, dump)
        cur = val_of(fw, i)
        enabled = [v for v, st in fw.values(f["id"]) if st == 4]
        cand = [v for v in enabled if (v & 1 if f["kind"] == 3 else v) != cur]
        if not cand:
            unproven.append((i, "no enabled value"))
            ck(False, "row %d 0x%04X has an enabled value to commit" % (i, f["id"]))
            continue
        want = cand[0]
        fw.run(f["id"], want)
        back = val_of(fw, i)
        ok = (back & 1 if f["kind"] == 3 else back) == (want & 1 if f["kind"] == 3 else want)
        if not ok:
            unproven.append((i, "chain reverts under emulation"))
            continue
        proven.append(i)
        ck(True, "row %2d 0x%04X: %04X -> %04X through the real commit" % (i, f["id"], cur, want),
           "bit %d" % f["bit"] if f["kind"] == 3 else "")
        # and back
        fw.run(f["id"], cur)
        ck(val_of(fw, i) == cur, "row %2d 0x%04X: the same recipe restores %04X" % (i, f["id"], cur),
           hex(val_of(fw, i)))
    ck(len(proven) == 19, "19 rows are proven end-to-end against the real firmware bytes",
       str(len(proven)))
    ck([u[0] for u in unproven] == sorted(UNPROVEN),
       "exactly the three documented rows cannot be proven offline",
       str([(u[0], hex(NH.FIELDS[u[0]]["id"])) for u in unproven]))
    for i, why in unproven:
        ck(UNPROVEN.get(i) is not None, "row %d is in the README's unverified list (%s)" % (i, UNPROVEN[i]))

    print("C the three offline-unprovable rows leave nothing half-written")
    for i in sorted(UNPROVEN):
        f = NH.FIELDS[i]
        fw = Fw(img, dump)
        cur = val_of(fw, i)
        enabled = [v for v, st in fw.values(f["id"]) if st == 4]
        cand = [v for v in enabled if (v & 1 if f["kind"] == 3 else v) != cur]
        fw.run(f["id"], cand[0])
        ck(val_of(fw, i) == cur,
           "row %2d 0x%04X: the emulated chain reverts to %02X (nothing half-written)"
           % (i, f["id"], cur), hex(val_of(fw, i)))

    print("D the refusals (all of them silent in the firmware, which is why the payload reads back)")
    for i in (1, 22):
        f = NH.FIELDS[i]
        fw = Fw(img, dump)
        cur = val_of(fw, i)
        fw.run(f["id"], 1)
        ck(val_of(fw, i) == cur,
           "row %2d 0x%04X (sub==0) is refused by the level-2 gate" % (i, f["id"]), hex(cur))
    fw = Fw(img, dump)
    cur = val_of(fw, 10)
    disabled = [v for v, st in fw.values(NH.FIELDS[10]["id"]) if st != 4]
    ck(bool(disabled), "i.Resolution has a value whose state is not 4", str([hex(v) for v in disabled]))
    fw.run(NH.FIELDS[10]["id"], disabled[0])
    ck(val_of(fw, 10) == cur,
       "0x0029 with a state!=4 value 0x%04X is refused" % disabled[0], hex(val_of(fw, 10)))
    fw = Fw(img, dump)
    fw.run(0x000C, 0x0200, 2, MENU_HEAD)
    ck(val_of(fw, 0) == 0x0100, "table=0x05EB0800 (the menu block head) is refused: 0x48C unchanged")
    fw = Fw(img, dump)
    fw.run(0x000C, 0x0999)
    ck(val_of(fw, 0) == 0x0100, "value 0x0999 (not in the row's table) is refused")
    fw = Fw(img, dump)
    fw.run(0x0200, 0x0200)
    ck(val_of(fw, 0) == 0x0100, "item 0x0200 (out of the dispatcher's range) writes nothing")
    fw = Fw(img, dump)
    fw.run(0x000C, 0x0200, 0)
    ck(val_of(fw, 0) == 0x0100, "level 0 does not write a field (it fills G_ITEM and sets level 1)")
    gb = fw.rd(G_BLOCK, 0x2C)
    ck(gb[0xA] == 1, "…and it really ran: G_LEVEL is 1 afterwards", str(gb[0xA]))
    trace: list[int] = []
    fw = Fw(img, dump, trace=trace)
    fw.run(0x0002, 0x0000, 1)
    ck(val_of(fw, 1) == struct.unpack("<H", fw.peek(0x06138112, 2))[0],
       "level 1 writes no field either (it opens a screen)")
    ck(len(trace) > 0, "level 1 reaches the firmware's OPEN handler 0x0426F412", str(len(trace)))

    print("E read-modify-write: the shared words keep their other bits")
    fw = Fw(img, dump)
    w0 = word_of(fw, 0x0613B594)
    fw.run(0x0017, 0x0001)                      # Long Shtr NR ON  = bit 27
    w1 = word_of(fw, 0x0613B594)
    ck(w1 & (1 << 27), "0x0017 sets bit 27 of mirror+0x3904")
    ck((w1 & ~(1 << 27)) == (w0 & ~(1 << 27)),
       "…and changes no other bit of that word", "%08X -> %08X" % (w0, w1))
    fw.run(0x0018, 0x0001)                      # Red-Eye ON = bit 25, bit 27 must survive
    w2 = word_of(fw, 0x0613B594)
    ck((w2 >> 25) & 1, "0x0018 sets bit 25 of the SAME word")
    ck((w2 >> 27) & 1, "…and bit 27 (0x0017's) is still set: the firmware's bfi is the RMW")
    ck((w2 & ~((1 << 25) | (1 << 27))) == (w0 & ~((1 << 25) | (1 << 27))),
       "…and no other bit of the word moved", "%08X -> %08X" % (w1, w2))
    fw.run(0x0018, 0x0000)
    w3 = word_of(fw, 0x0613B594)
    ck(not (w3 >> 25) & 1, "0x0018 = 0 clears bit 25")
    ck((w3 >> 27) & 1, "…and leaves bit 27 alone", "%08X" % w3)
    w0 = word_of(fw, 0x0613B510)
    a0 = word_of(fw, 0x0613B5A0)
    fw.run(0x007E, 0x0001)                      # Diffraction = bit 11 of 0x3910
    a1 = word_of(fw, 0x0613B5A0)
    ck((a1 >> 11) & 1, "0x007E sets bit 11 of mirror+0x3910")
    ck((a1 >> 9) & 1 == 0, "…and bit 9 (0x7C 4K PHOTO, which has no sub table) stays clear")
    ck((a1 & ~(1 << 11)) == (a0 & ~(1 << 11)),
       "…and no other bit of 0x3910 moved", "%08X -> %08X" % (a0, a1))

    print("F determinism: the same recipe twice gives the same bytes")
    fw1 = Fw(img, dump)
    fw2 = Fw(img, dump)
    for f in (fw1, fw2):
        f.run(0x000C, 0x0400)
        f.run(0x0003, 0x0001)
        f.run(0x0012, 0x0002)
    same = fw1.rd(0x06137C00, 0x800) == fw2.rd(0x06137C00, 0x800)
    ck(same, "two independent runs leave the whole mirror window byte-identical",
       "0x800 B @0x06137C00")
    ck(val_of(fw1, 0) == 0x0400 and val_of(fw1, 2) == 0x0001 and val_of(fw1, 23) == 0x0002,
       "the three committed values are the ones that were asked for")

    print()
    print(f"{CHECKS} checks, {len(FAILED)} failed")
    if FAILED:
        print("FAIL")
        return 1
    print("PASS -- the level-2 recipe works through the real firmware; the gate and the RMW are "
          "the firmware's, not ours")
    return 0


if __name__ == "__main__":
    sys.exit(main())
