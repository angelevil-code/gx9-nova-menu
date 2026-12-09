#!/usr/bin/env python3
"""test_navv10_live.py -- the payload itself, booted on a real GXRM dump with a mock dispatcher.

Everything here runs the compiled navv10 image (out/navv10.bin) under unicorn on the hardware RAM
dump, with the camera's mirror window planted and a dispatcher that RECORDS the recipe the payload
presents and can refuse like the firmware does.  So these are assertions about the payload's
behaviour, not about the analysis:

  BOOT   page 9 exists in real mode, is called "Camera", has 32 rows, and the menu counts 10 pages.
  READ   the 24 field rows are read from the dump; 21 map to a value of their own table, 3 do not
         (0x02/0x7C have no table at all, 0x1A holds 0x08 which its table does not list); the three
         unmapped rows are drawn as "?" and are READ-ONLY (a SET on one enters no EDIT).
  WRITE  SET -> value step -> SET presents exactly one level-2 recipe
         {page 0, item 0x0C, value 0x0200, level 2, table 0x05EB08E0}, the field moves, the log says
         `p0wr id=000C v=0200 back=0200 ok=1`, and G_BLOCK is byte-identical afterwards.
  FAIL   with the dispatcher refusing (the firmware's own silent-reject path), the same key sequence
         logs `ok=0 why=back`, the FIELD DOES NOT CHANGE, and the row keeps showing the camera's
         value (not the one that was refused).
  RMW    a bitfield commit moves exactly one bit of the shared word.
  L1     the nine sub==0 rows and the no-field rows present a level-1 recipe (the firmware's OPEN
         handler) and no level-2 call; P0L1=0/2 change what happens next (toast / keep the hold).
  LOG    the ring lines carry the documented fields, and a flight that wrote nothing has no p0wr.
  PAGE   PREV from page 1 wraps to the camera page; the 32-row list scrolls.

usage: python port/gx9/navv10/test_navv10_live.py --bin out/navv10.bin [--readelf out/navanav.readelf.txt]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv10_harness as NH                        # noqa: E402
import test_novanav_keys as T                      # noqa: E402

H = NH.H
ck = T.ck

FRAME_MAP = (0x09A00000, 0x00800000)


MACH = ("accept", "plant", "no_dump")


def boot(payload, **kw):
    """boot with the card's measured key masks; the machine alone takes accept/plant/no_dump"""
    mach = {k: kw.pop(k) for k in list(kw) if k in MACH}
    return NH.boot(payload, T.keyed_cfg(**kw), **mach)


def fields_of(text):
    out = {}
    for line in text.splitlines():
        for tok in line.split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                if k and (k[0].isalpha() or k[0] == "_"):
                    out.setdefault(k, []).append(v)
    return out


def one(f, key, idx=0):
    v = f.get(key)
    return v[idx] if v else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv10.bin"))
    ap.add_argument("--readelf", default=str(HERE / "out" / "navanav.readelf.txt"))
    args = ap.parse_args()
    payload = Path(args.bin).read_bytes()
    ck(len(payload) > 100000, "the payload loaded (%d B)" % len(payload))

    print("BOOT the camera page is the menu's page 9 in real mode")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=0)
    ck(m.error is None, "entry finished without fault", m.error or "")
    log = m.logtext()
    f = fields_of(log)
    ck(one(f, "ui") == "Camera", "the page title is 'Camera'", str(one(f, "ui")))
    ck(one(f, "rows") == "32", "the page has 32 rows", str(one(f, "rows")))
    ck(one(f, "page") == "9" and one(f, "pages") == "10", "the model has 10 pages and we are on 9",
       "%s/%s" % (one(f, "page"), one(f, "pages")))
    ck("real=1" in log, "the log carries the real=1 marker")
    ck(one(f, "p0rd") == "24", "24 rows were read", str(one(f, "p0rd")))
    ck(one(f, "p0map") == "21", "21 of them mapped to a displayed value", str(one(f, "p0map")))
    ck(one(f, "p0unk") == "3", "3 were read but are not in their own table", str(one(f, "p0unk")))
    ck(one(f, "p0none") == "8", "8 rows have no field at all", str(one(f, "p0none")))
    ck("p0wr=0" in log, "nothing was written yet")

    print("READ the values come from the dump, and the unmapped rows say so")
    for line, item, raw in (("p0rd id=0002 v=012C idx=-1", 0x0002, 0x012C),
                            ("p0rd id=001A v=0008 idx=-1", 0x001A, 0x0008),
                            ("p0rd id=007C v=0000 idx=-1", 0x007C, 0x0000)):
        ck(line in log, "the ring names the unmapped row: %s" % line)
    ck(m.field(0) == 0x0100, "Aspect Ratio reads 0x0100 (4:3) from the hardware dump", hex(m.field(0)))
    ck(m.field(2) == 0x0000, "Quality reads 0x0000 (FINE)", hex(m.field(2)))
    ck(m.field(9) == 0x0005, "i.Dynamic reads 0x0005 (AUTO)", hex(m.field(9)))
    ck(m.field(10) == 0x0000, "i.Resolution reads 0x0000", hex(m.field(10)))
    ck(m.field(12) == 0, "Red-Eye reads bit 25 = 0")

    print("READ-ONLY a row whose value is not in its own table cannot be edited")
    m13 = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=13)
    NH.seq(m13, [T.M_SET, T.M_BACK])
    f13 = fields_of(m13.logtext())
    ck(one(f13, "mode") == "NAV", "SET on 0x1A (value 0x08, not in its table) enters no EDIT")
    ck(one(f13, "edits") == "0", "…and no value step happened")
    ck(int(one(f13, "toasts") or 0) >= 1, "…the hint row said why (toasts=)", str(one(f13, "toasts")))
    ck(one(f13, "p0wr") == "0", "…and nothing was written")

    print("WRITE SET/value step/SET commits through the dispatcher, once")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=0)
    gb0 = m.rd(NH.G_BLOCK, NH.G_SAVE)
    c0 = NH.read_field(m, 0)
    NH.seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
    ck(len(m.disp) == 1, "exactly ONE dispatcher call for one confirm", str(len(m.disp)))
    lvl, page, item, val, tbl = m.disp[0]
    ck((lvl, page, item, val, tbl) == (2, 0, 0x000C, 0x0200, 0x05EB08E0),
       "the recipe is {level 2, page 0, item 0x000C, value 0x0200, table 0x05EB08E0}",
       str((lvl, page, hex(item), hex(val), hex(tbl))))
    ck(NH.read_field(m, 0) == 0x0200, "the field moved 0x0100 -> 0x0200", hex(NH.read_field(m, 0)))
    ck(c0 == 0x0100, "…and it started where the dump says", hex(c0))
    log = m.logtext()
    ck("p0wr id=000C v=0200 back=0200 ok=1" in log,
       "the log carries the page0wr line the milestone asks for")
    f = fields_of(log)
    ck(one(f, "p0wr") == "1" and one(f, "p0wrok") == "1", "p0wr=1 p0wrok=1",
       "%s/%s" % (one(f, "p0wr"), one(f, "p0wrok")))
    ck(m.rd(NH.G_BLOCK, NH.G_SAVE) == gb0, "G_BLOCK is byte-identical after the flight (0x2C B)")
    bad = [w for w in m.writes if not (NH.G_BLOCK <= w[0] < NH.G_BLOCK + NH.G_SAVE)]
    ck(not bad, "the payload wrote NOTHING inside the mirror window but G_BLOCK", str(bad[:4]))
    evt = m.files.get(b"a:\\NAVW10.LOG", b"").decode("latin-1")
    ck("p0wr id=000C v=0200 back=0200 ok=1" in evt,
       "a:\\NAVW10.LOG holds the same line right after the write")

    print("WRITE a second row, and a bitfield")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=23)
    NH.seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
    # 0x12's table is {1,2,3}; the dump holds 3 (index 2), so one DOWN wraps the list back to 0x0001
    ck(NH.read_field(m, 23) == 0x0001, "Self Timer (0x12) 0x0003 -> 0x0001 (the list wraps)",
       hex(NH.read_field(m, 23)))
    ck(any(d[2] == 0x0012 and d[3] == 0x0001 for d in m.disp), "…with item 0x0012 value 0x0001")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=12)
    w0 = m.rd(0x0613B594, 4)
    NH.seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
    w1 = m.rd(0x0613B594, 4)
    a, b = struct.unpack("<I", w0)[0], struct.unpack("<I", w1)[0]
    ck((b >> 25) & 1 == 1, "Red-Eye (0x18) commit sets bit 25", "%08X -> %08X" % (a, b))
    ck((a & ~(1 << 25)) == (b & ~(1 << 25)),
       "…and no other bit of mirror+0x3904 changed", "%08X -> %08X" % (a, b))
    ck(any(d[2] == 0x0018 and d[3] == 0x0001 and d[0] == 2 for d in m.disp),
       "…through a level-2 recipe with value 0x0001")

    print("FAIL a refused commit changes nothing on screen and says so")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=0, accept=False)
    NH.seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
    log = m.logtext()
    ck(NH.read_field(m, 0) == 0x0100, "the field still holds 0x0100 after the refusal",
       hex(NH.read_field(m, 0)))
    ck("p0wr id=000C v=0200 back=0100 ok=0 why=back" in log,
       "the log says ok=0 why=back (and names the read-back)")
    f = fields_of(log)
    ck(one(f, "p0wr") == "1" and one(f, "p0wrok") == "0", "p0wr=1 p0wrok=0",
       "%s/%s" % (one(f, "p0wr"), one(f, "p0wrok")))
    ck(len(m.disp) == 1, "only one call was made (no retry loop)")

    print("L1 the rows navv10 cannot write open the camera's own screen instead")
    for sel, item, name in ((1, 0x0002, "Picture Size (sub==0)"),
                            (22, 0x007C, "4K PHOTO (sub==0)"),
                            (4, 0x0032, "Photo Style (no field)"),
                            (11, 0x0046, "Flash (action row)"),
                            (5, 0x001F, "Filter Settings (no-op with a table)")):
        m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=sel)
        NH.seq(m, [T.M_SET])
        got = m.disp
        ck(len(got) == 1 and got[0][0] == 1 and got[0][2] == item and got[0][4] == 0x05EB08E0,
           "%s: SET presents a LEVEL-1 recipe (item 0x%04X)" % (name, item),
           str([(d[0], hex(d[2])) for d in got]))
        ck(m.u32(0x0480A442) == 0xB5704A40,
           "%s: …and hands the display back (funnel restored)" % name, hex(m.u32(0x0480A442)))
        ck("p0l1 id=%04X lv=1 rel=1 unver=1" % item in m.logtext(),
           "%s: the ring records p0l1 id=%04X" % (name, item))
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=4, P0L1=0)
    NH.seq(m, [T.M_SET])
    ck(not m.disp, "P0L1=0: no dispatcher call at all", str(m.disp))
    ck(m.u32(0x0480A442) != 0xB5704A40, "P0L1=0: the hold is kept (the menu stays up)")
    NH.seq(m, [T.M_BACK])              # P0L1=0 keeps the hold, so release it to get the final log
    ck(int(one(fields_of(m.logtext()), "toasts") or 0) >= 1, "P0L1=0: the hint row says so")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=4, P0L1=2)
    NH.seq(m, [T.M_SET])
    ck(len(m.disp) == 1 and m.disp[0][0] == 1, "P0L1=2: the level-1 call is made", str(m.disp))
    ck(m.u32(0x0480A442) != 0xB5704A40, "P0L1=2: …but the hold is kept")

    print("PAGE the camera page is reachable with the card's page keys, and its list scrolls")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=0, REAL=1, SEL=0,
             KEY_PREV=0x40, KEY_NEXT=0x20)      # the card's page-key masks
    NH.press(m, 0x40)                          # KEY_PREV: page 0 -> page 9 (the model wraps)
    for _ in range(5):                         # walk down the 32-row list
        NH.press(m, T.M_DOWN)
    NH.seq(m, [T.M_BACK])                      # the final log is written on release
    f = fields_of(m.logtext())
    ck(one(f, "page") == "9", "PREV from page 1 wraps to the camera page", str(one(f, "page")))
    ck(one(f, "pagesw") == "1", "…and it is counted as a page flip", str(one(f, "pagesw")))
    ck(one(f, "ui") == "Camera", "…the page that is up is the camera page", str(one(f, "ui")))
    ck(one(f, "sel") == "5", "five DOWN presses moved the selection to row 5", str(one(f, "sel")))
    ck(int(one(f, "scrolls") or 0) >= 1, "the 4-row window scrolled (scrolls>=1)", str(one(f, "scrolls")))

    print("LOG the ring formats are the documented ones")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=0)
    NH.seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
    log = m.logtext()
    ck(re.search(r"^p0wr id=000C v=0200 back=0200 ok=1$", log, re.M) is not None,
       "p0wr line format: 'p0wr id=000C v=0200 back=0200 ok=1'")
    ck(re.search(r"^p0rd id=0002 v=012C idx=-1$", log, re.M) is not None,
       "p0rd line format: 'p0rd id=0002 v=012C idx=-1'")
    ck(re.search(r"^real=1 p0rd=24 p0map=21 p0unk=3 p0none=8 p0wr=1 p0wrok=1 p0l1=0$", log, re.M)
       is not None, "the summary line has the documented fields")
    ck("NOVA-GX9 NOVANAV-EDIT v1" in log, "the log's own header is unchanged (the same reader works)")

    print()
    print(f"{H.CHECKS} checks, {H.FAILS} failed")
    if H.FAILS:
        print("FAIL")
        return 1
    print("PASS -- the camera page reads the dump, commits through the dispatcher and reports honestly")
    return 0


if __name__ == "__main__":
    sys.exit(main())
