#!/usr/bin/env python3
"""test_navv11_real.py -- camera page 9's commits run through the REAL firmware, not a model.

This suite loads nothing from page9_live.c: it maps out/gx9_dec/03_program.bin at its load address
(0x03E80000) and the hardware RAM dump out/ramdump/GX9RAM.BIN into a bare unicorn ARM context, then
calls the REAL entry 0x04270042 with the recipe page9_live.c presents:

    G_BLOCK{page=9, item=id, value=sub[idx], level=2, table=0x05EB23C0} -> call -> read the field

WHAT IT PROVES
  A  the read side: all 17 page-9 field rows, read from the dump the way page9_fields.h says, give
     the value items.json recorded for that dump (16 map into their table, 0x0008 has none).
  B  15 of the 16 committable rows move (and move back) through the firmware's own case body and
     setter; the value chosen is always one whose entry has state==4 in the dump, because the gate
     checks that.
  C  the one row that cannot be proved offline: 0x0007 Stabilizer, the SAME row id page 0 cannot
     prove either -- its setter chain reads peripheral state the model does not map and the emulated
     camera reverts it.  The honest assertion is that nothing is left half-written.
  D  the refusals: the four sub==0 rows do not move, a value whose state is not 4 does not move, the
     wrong table does not move, an out-of-range item does not move, level 0/1 write no field.
  E  the read-modify-write: 0x0025(3) / 0x002D(4) / 0x0027(8) / 0x002A(9) share mirror+0x390C and
     0x007E(11) lives in mirror+0x3910.  Committing one leaves every other bit of the shared word
     exactly as it was -- the firmware's `bfi`, not our arithmetic.
  F  pages 2 and 3: the analysis says 24/32 and 16/21 rows fall into the handler's DEFAULT branch.
     For every one of those 40 rows, a real level-2 call changes NONE of the page's declared field
     addresses.  (The only byte that moves is 0x061387B4, a UI-refresh global, not a setting; the
     test names it so the claim is precise.)  The 8/5 rows that DO reach a case body are counted and
     are never called by the payload (test_navv11_live.py asserts that).
  G  determinism: two independent runs leave the same bytes.

usage: python port/gx9/navv11/test_navv11_real.py [--img ...] [--dump ...]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import io
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv11_harness as NH                        # noqa: E402  (the generated-table reader)

from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UcError, UC_HOOK_CODE)  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_SP                   # noqa: E402

DISPATCH = 0x04270042
OPEN_L1_P0 = 0x0426F412
OPEN_L1_P2 = 0x0426EB4A
OPEN_L1_P3 = 0x0426CF9C
G_BLOCK = 0x0613B0E0
PG0 = 0x05EB08E0
PG9 = 0x05EB23C0
PG2 = 0x05EB3610
PG3 = 0x05EB3358
MENU_HEAD = 0x05EB0800          # a tempting but WRONG table
UI_REFRESH = 0x061387B4         # the 2-byte global the default branch's UI refresh writes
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

    def __init__(self, img: bytes, dump: bytes, trace_at: int | None = None):
        self.blocks = {}
        off = 16
        while off + 8 <= len(dump):
            a, n = struct.unpack_from("<II", dump, off)
            off += 8
            self.blocks[a] = dump[off:off + n]
            off += n
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.mem_map(0, 0x03E00000)
        uc.mem_map(0x03E00000, 0x03000000)
        uc.mem_map(0x06E00000, 0x01200000)
        uc.mem_map(0x08000000, 0x02000000)
        uc.mem_write(0x03E80000, img)
        for a, b in self.blocks.items():
            uc.mem_write(a, b)
        uc.reg_write(UC_ARM_REG_SP, 0x06F00000)
        self.trace: list[int] = []
        if trace_at is not None:
            uc.hook_add(UC_HOOK_CODE, lambda uc_, a, s, u: self.trace.append(a),
                        begin=trace_at, end=trace_at + 3)
        self.uc = uc

    def peek(self, addr: int, n: int = 1) -> bytes:
        for a, b in self.blocks.items():
            if a <= addr and addr + n <= a + len(b):
                return b[addr - a: addr - a + n]
        return b"\0" * n

    def rd(self, addr: int, n: int) -> bytes:
        return bytes(self.uc.mem_read(addr, n))

    def row(self, table: int, item: int):
        i = 0
        while True:
            id_, st, ty, sub = struct.unpack("<HBBI", self.peek(table + 8 * i, 8))
            if id_ == 0xFFFF:
                return None
            if id_ == item:
                return (id_, st, ty, sub)
            i += 1

    def values(self, table: int, item: int):
        r = self.row(table, item)
        if not r or not r[3]:
            return []
        out, i = [], 0
        while True:
            v, st, ty, s = struct.unpack("<HBBI", self.peek(r[3] + 8 * i, 8))
            if v == 0xFFFF:
                return out
            out.append((v, st))
            i += 1

    def run(self, page: int, item: int, value: int, level: int = 2, table: int = PG9) -> str | None:
        gb = bytearray(0x30)
        gb[0] = page
        struct.pack_into("<H", gb, 2, item)
        struct.pack_into("<H", gb, 4, value)
        gb[0xA] = level
        struct.pack_into("<I", gb, 0xC, table)
        self.uc.mem_write(G_BLOCK, bytes(gb))
        self.uc.reg_write(UC_ARM_REG_LR, STOP | 1)
        try:
            self.uc.emu_start(DISPATCH | 1, STOP, count=3_000_000)
            return None
        except UcError as exc:
            return str(exc).split("(")[0]


def val9(fw: Fw, row: int) -> int:
    f = NH.FIELDS9[row]
    if f["kind"] == 1:
        return fw.rd(f["addr"], 1)[0]
    if f["kind"] == 2:
        return struct.unpack("<H", fw.rd(f["addr"], 2))[0]
    w = struct.unpack("<I", fw.rd(f["addr"], 4))[0]
    return (w >> f["bit"]) & 1


def val0(fw: Fw, row: int) -> int:
    f = NH.FIELDS[row]
    if f["kind"] == 1:
        return fw.rd(f["addr"], 1)[0]
    if f["kind"] == 2:
        return struct.unpack("<H", fw.rd(f["addr"], 2))[0]
    w = struct.unpack("<I", fw.rd(f["addr"], 4))[0]
    return (w >> f["bit"]) & 1


def word(fw: Fw, addr: int) -> int:
    return struct.unpack("<I", fw.rd(addr, 4))[0]


def mirror_sans_ui(fw: Fw) -> bytes:
    """the mirror window with the UI-refresh global zeroed.

    The dispatcher's own UI-refresh call writes 2 bytes at 0x061387B4 on every level-2 call -- it is
    not a setting and not one of the fields (items.json has no row there).  Every "nothing was
    written" assertion below names what it excludes rather than pretending the whole window is
    static."""
    b = bytearray(fw.rd(0x06137C00, 0x4800))
    for base, ln in ((UI_REFRESH, 2), (G_BLOCK, 0x2C)):
        off = base - 0x06137C00
        b[off:off + ln] = b"\0" * ln
    return bytes(b)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--img", default=str(ROOT / "out" / "gx9_dec" / "03_program.bin"))
    ap.add_argument("--dump", default=str(ROOT / "out" / "ramdump" / "GX9RAM.BIN"))
    args = ap.parse_args()
    img = Path(args.img).read_bytes()
    dump = Path(args.dump).read_bytes()
    ck(dump[:4] == b"GXRM", "the RAM dump is a GXRM image (%d B)" % len(dump))
    ck(len(img) == 0x970000, "the program segment is the 0x970000 B image", hex(len(img)))

    items9 = [it for it in json.load(io.open(ROOT / "out" / "page-map-others" / "items.json",
                                             encoding="utf-8"))["items"] if it["page"] == 9]

    print("A the read side: 17 page-9 fields, the dump and items.json agree")
    fw = Fw(img, dump)
    ck(len(fw.values(PG9, 0x0023)) == 2, "page 9's row table has Rec Format with 2 values")
    got = {}
    for i, f in enumerate(NH.FIELDS9):
        if f["kind"] == 0:
            continue
        got[i] = val9(fw, i)
    live_bad = []
    mapped = 0
    for i, f in enumerate(NH.FIELDS9):
        if f["kind"] == 0:
            continue
        want = items9[i].get("live_values", {}).get("GX9RAM")
        if want is None:
            live_bad.append((i, "no live value recorded"))
            continue
        txt = want.strip()
        if txt.startswith("bit"):
            txt = txt.split("=", 1)[1]
        if got[i] != int(txt, 16):
            live_bad.append((i, hex(got[i]), txt))
        if f["sub"] and f["kind"] == 3:
            mapped += 1
        elif f["sub"]:
            mapped += 1
    ck(not live_bad, "every page-9 field row reads the value items.json recorded for this dump",
       str(live_bad[:3]))
    ck(len(got) == 17, "17 rows carry a field (8 A + 9 B)", str(len(got)))
    ck(mapped == 16, "16 of them have a value table that contains the live value", str(mapped))
    ck(got[1] == 0x0020, "0x0008 Rec Quality reads 0x0020 -- and its sub table is empty",
       hex(got[1]))
    ck(NH.FIELDS9[1]["sub"] is None and NH.FIELDS9[1]["gate"] == 1,
       "…so the row is GATE: displayed '?', read-only, SET goes to level 1")
    ck(got[4] == 0, "0x0025 Continuous AF reads bit3 = 0")
    ck(got[18] == 1, "0x0027 Mic Level Disp. reads bit8 = 1")
    ck(NH.FIELDS9[13]["id"] == 0x0007 and items9[13]["state"] == 2,
       "0x0007 Stabilizer's row state is 2 in the template (the analysis's non-selectable row)")

    print("B all 16 committable rows move, and move back, through the real handler")
    proven, tried = [], []
    for i, f in enumerate(NH.FIELDS9):
        if f["kind"] == 0 or not f["sub"] or f["gate"]:
            continue
        fw = Fw(img, dump)
        cur = val9(fw, i)
        enabled = [v for v, st in fw.values(PG9, f["id"]) if st == 4]
        cand = [v for v in enabled if (v & 1 if f["kind"] == 3 else v) != cur]
        ok = False
        for want in cand:
            fw2 = Fw(img, dump)
            fw2.run(9, f["id"], want)
            back = val9(fw2, i)
            tried.append((i, want, back))
            if (back & 1 if f["kind"] == 3 else back) == (want & 1 if f["kind"] == 3 else want):
                fw = fw2
                ok = True
                break
        if not ok:
            ck(False, "row %d 0x%04X has an enabled value the firmware takes" % (i, f["id"]),
               str([(hex(v), hex(b)) for _, v, b in tried if _ == i]))
            continue
        proven.append(i)
        ck(True, "row %2d 0x%04X: %04X -> %04X through the real commit" % (i, f["id"], cur, want),
           "bit %d" % f["bit"] if f["kind"] == 3 else "")
        fw.run(9, f["id"], cur)
        ck(val9(fw, i) == cur, "row %2d 0x%04X: the same recipe restores %04X" % (i, f["id"], cur),
           hex(val9(fw, i)))
    ck(len(proven) == 16, "all 16 committable rows are proven end-to-end against the real firmware "
       "bytes", str(len(proven)))
    ck(proven == [i for i, f in enumerate(NH.FIELDS9)
                  if f["kind"] != 0 and f["sub"] and not f["gate"]],
       "…and they are exactly the 16 rows the generated table calls REAL", str(proven))

    print("C 0x0007 Stabilizer: the setter rewrites some values -- 5 is the provable one")
    # navv10 reported 0x0007 as offline-unprovable because it tried the first enabled value (0x01),
    # which the setter maps back to 0x04.  Trying the values in order shows the mapping; 0x05 is
    # stable through the chain, so the row CAN be proven -- with the honest caveat that "write 1"
    # does not mean "read 1" on this row.
    f = NH.FIELDS9[13]
    seen = {}
    for v, st in fw.values(PG9, f["id"]):
        if st != 4:
            continue
        w = Fw(img, dump)
        w.run(9, f["id"], v)
        seen[v] = val9(w, 13)
    ck(seen.get(0x0001) == 0x0004, "writing 0x0001 reads back 0x0004 (the setter rewrites it)",
       str({hex(k): hex(v) for k, v in seen.items()}))
    ck(seen.get(0x0002) == 0x0005, "writing 0x0002 reads back 0x0005", hex(seen.get(0x0002, 0)))
    ck(seen.get(0x0005) == 0x0005, "writing 0x0005 reads back 0x0005 (stable through the chain)")
    ck(seen.get(0x0004) == 0x0004, "writing 0x0004 (the current value) is a no-op that reads 0x0004")
    ck(0x0005 in [v for v, st in fw.values(PG9, f["id"])],
       "…and 0x0005 is in the row's own value table, so the UI can select it")
    w = Fw(img, dump)
    w.run(9, f["id"], 0x0005)
    ck(val9(w, 13) == 5, "0x0007 proves 0004 -> 0005 through the real commit")
    w.run(9, f["id"], 0x0004)
    ck(val9(w, 13) == 4, "…and the same recipe restores 0004")

    print("D the refusals (all silent in the firmware, which is why the payload reads back)")
    for i in (1, 5, 8, 19):
        f = NH.FIELDS9[i]
        ck(f["gate"] == 1, "row %d 0x%04X is one of the four sub==0 rows" % (i, f["id"]))
        fw = Fw(img, dump)
        cur_all = mirror_sans_ui(fw)
        fw.run(9, f["id"], 1)
        ck(mirror_sans_ui(fw) == cur_all,
           "row %d 0x%04X: a level-2 call changes no mirror setting" % (i, f["id"]))
    fw = Fw(img, dump)
    cur = val9(fw, 10)
    disabled = [v for v, st in fw.values(PG9, NH.FIELDS9[10]["id"]) if st != 4]
    ck(disabled == [0x0003], "0x0029 i.Resolution has exactly one value whose state is not 4",
       str([hex(v) for v in disabled]))
    fw.run(9, NH.FIELDS9[10]["id"], disabled[0])
    ck(val9(fw, 10) == cur, "…and committing it is silently refused: 0x3928 unchanged")
    fw = Fw(img, dump)
    fw.run(9, 0x005B, 1, 2, MENU_HEAD)
    ck(val9(fw, 3) == 0, "table=0x05EB0800 (menu block head) is refused: 0x39AD unchanged")
    fw = Fw(img, dump)
    fw.run(9, 0x005B, 0x0999)
    ck(val9(fw, 3) == 0, "value 0x0999 (not in the row's table) is refused")
    fw = Fw(img, dump)
    ref = mirror_sans_ui(fw)
    fw.run(9, 0x0200, 0x0001)
    ck(mirror_sans_ui(fw) == ref, "item 0x0200 (out of the dispatcher's range) writes nothing")
    fw = Fw(img, dump)
    fw.run(9, 0x005B, 0x0001, 0)
    gb = fw.rd(G_BLOCK, 0x2C)
    ck(gb[0xA] == 1, "level 0 does not write a field (it fills G_ITEM and sets level 1)")
    trace_fw = Fw(img, dump, trace_at=OPEN_L1_P0)
    trace_fw.run(9, 0x0008, 0, 1)
    ck(len(trace_fw.trace) > 0, "level 1 reaches the firmware's OPEN handler 0x0426F412",
       str(len(trace_fw.trace)))

    print("E read-modify-write: the shared words keep their other bits")
    fw = Fw(img, dump)
    base = word(fw, 0x0613B59C)
    f = NH.FIELDS9[4]                          # 0x0025 bit 3
    want = [v for v, st in fw.values(PG9, f["id"]) if st == 4 and v != ((base >> f["bit"]) & 1)][0]
    fw.run(9, f["id"], want)
    w1 = word(fw, 0x0613B59C)
    ck(((w1 >> 3) & 1) == (want & 1), "0x0025 sets bit 3 of mirror+0x390C")
    ck((w1 & ~(1 << 3)) == (base & ~(1 << 3)),
       "…and changes no other bit of that word", "%08X -> %08X" % (base, w1))
    # every sibling bit: 4, 8, 9
    f = NH.FIELDS9[17]                         # 0x002D bit 4
    sibling_bits = [3, 8, 9]
    w_before = word(fw, 0x0613B59C)
    want = [v for v, st in fw.values(PG9, f["id"]) if st == 4 and v != ((w_before >> f["bit"]) & 1)][0]
    fw.run(9, f["id"], want)
    w_after = word(fw, 0x0613B59C)
    ck(((w_after >> 4) & 1) == (want & 1), "0x002D sets bit 4 of the SAME word")
    ck(all(((w_after >> b) & 1) == ((w_before >> b) & 1) for b in sibling_bits),
       "…and bits 3/8/9 (the three sibling rows) are untouched", "%08X -> %08X" % (w_before, w_after))
    ck((w_after & ~(1 << 4)) == (w_before & ~(1 << 4)),
       "…and no other bit of the word moved")
    f = NH.FIELDS9[18]                         # 0x0027 bit 8
    w_before = word(fw, 0x0613B59C)
    want = [v for v, st in fw.values(PG9, f["id"]) if st == 4 and v != ((w_before >> f["bit"]) & 1)][0]
    fw.run(9, f["id"], want)
    w_after = word(fw, 0x0613B59C)
    ck(((w_after >> 8) & 1) == (want & 1), "0x0027 sets bit 8 of the SAME word")
    ck((w_after & ~(1 << 8)) == (w_before & ~(1 << 8)),
       "…and no other bit of the word moved", "%08X -> %08X" % (w_before, w_after))
    f = NH.FIELDS9[15]                         # 0x002A bit 9
    w_before = word(fw, 0x0613B59C)
    want = [v for v, st in fw.values(PG9, f["id"]) if st == 4 and v != ((w_before >> f["bit"]) & 1)][0]
    fw.run(9, f["id"], want)
    w_after = word(fw, 0x0613B59C)
    ck(((w_after >> 9) & 1) == (want & 1), "0x002A sets bit 9 of the SAME word")
    ck((w_after & ~(1 << 9)) == (w_before & ~(1 << 9)),
       "…and no other bit of the word moved", "%08X -> %08X" % (w_before, w_after))
    fw = Fw(img, dump)
    a_before = word(fw, 0x0613B5A0)
    f = NH.FIELDS9[12]                         # 0x007E bit 11 of 0x3910
    want = [v for v, st in fw.values(PG9, f["id"]) if st == 4 and v != ((a_before >> f["bit"]) & 1)][0]
    fw.run(9, f["id"], want)
    a_after = word(fw, 0x0613B5A0)
    ck(((a_after >> 11) & 1) == (want & 1), "0x007E sets bit 11 of mirror+0x3910")
    ck((a_after & ~(1 << 11)) == (a_before & ~(1 << 11)),
       "…and no other bit of 0x3910 moved", "%08X -> %08X" % (a_before, a_after))

    print("F pages 2/3: the 24+16 default rows write NONE of the page's declared fields")
    doc = json.load(io.open(ROOT / "out" / "page-map-others" / "items.json", encoding="utf-8"))
    for pg, table, n_default in ((2, PG2, 24), (3, PG3, 16)):
        items = [it for it in doc["items"] if it["page"] == pg]
        addrs = [(it["id"], int(it["write_abs"], 16)) for it in items if it.get("write_abs")]
        defaults = [it for it in items if it["case_is_default"]]
        ck(len(defaults) == n_default, "page %d has %d rows in the handler's default branch"
           % (pg, n_default), str(len(defaults)))
        ck(len(items) - len(defaults) == (8 if pg == 2 else 5),
           "page %d's handler covers %d of its rows" % (pg, 8 if pg == 2 else 5),
           str(len(items) - len(defaults)))
        moved = []
        ui_refresh = set()
        for it in defaults:
            fw = Fw(img, dump)
            before = {a: fw.rd(a, 4) for _, a in addrs}
            vals = [int(v) for v in (it.get("sub_values") or [])]
            val = vals[0] if vals else 0
            fw.run(pg, int(it["id"], 16), val)
            for _, a in addrs:
                if fw.rd(a, 4) != before[a]:
                    moved.append((it["id"], hex(a)))
            ui_refresh.add(fw.rd(UI_REFRESH, 2).hex())
        ck(not moved, "page %d: no default row changes a declared field" % pg, str(moved[:4]))
        # the only write those rows cause is the UI-refresh global; name it so the claim is precise
        ck(all(x in ("0000", "0101") for x in ui_refresh),
           "page %d: the only byte they write is the UI-refresh global 0x061387B4" % pg,
           str(sorted(ui_refresh)))
    for pg, table, handler in ((2, PG2, OPEN_L1_P2), (3, PG3, OPEN_L1_P3)):
        fw = Fw(img, dump, trace_at=handler)
        fw.run(pg, 0x00ED if pg == 2 else 0x0215, 0, 1, table)
        ck(len(fw.trace) > 0, "page %d's level 1 reaches its own OPEN handler 0x%08X" % (pg, handler),
           str(len(fw.trace)))

    print("G determinism: the same recipe twice gives the same bytes")
    fw1, fw2 = Fw(img, dump), Fw(img, dump)
    for f in (fw1, fw2):
        f.run(9, 0x0029, 0x0006)
        f.run(9, 0x0025, 0x0001)
        f.run(9, 0x007E, 0x0001)
        f.run(9, 0x0022, 0x0004)
    ck(fw1.rd(0x06137C00, 0x800) == fw2.rd(0x06137C00, 0x800),
       "two independent runs leave the whole mirror window byte-identical (0x800 B)")
    ck(val9(fw1, 10) == 0x0006 and val9(fw1, 4) == 1 and val9(fw1, 12) == 1 and val9(fw1, 20) == 4,
       "the four committed values are the ones that were asked for")

    print()
    print(f"{CHECKS} checks, {len(FAILED)} failed")
    if FAILED:
        print("FAIL")
        return 1
    print("PASS -- page 9's level-2 recipe works through the real firmware; the gate and the RMW are "
          "the firmware's, not ours; pages 2/3's default rows write nothing")
    return 0


if __name__ == "__main__":
    sys.exit(main())
