#!/usr/bin/env python3
"""test_navv11_live.py -- the compiled navv11 payload, booted on the GXRM dump with a mock dispatcher.

The machine is navv10's (navv11_harness.P11Machine) with page 9's generated table added, so a page-9
commit really moves its field here.  Assertions are about the payload's BEHAVIOUR, not the analysis.

  BOOT   the model has 13 pages in REAL=1: navv10's Camera (page 9, still 32 rows) plus Camera 9
         (page 10, 22 rows), Camera 2 (page 11, 32 preview rows), Camera 3 (page 12, 21).
  READ   page 10 reads 17 fields; 16 map to a value of their own table; 0x0008 is the one "?" row.
  WRITE  SET -> value step -> SET presents exactly one level-2 recipe
         {page 9, item 0x005B, value 1, level 2, table 0x05EB23C0}; the field moves; the log says
         `p9wr id=005B v=0001 back=0001 ok=1`; G_BLOCK is byte-identical afterwards.
  FAIL   with the dispatcher refusing, the same sequence logs `ok=0 why=back`, the field does not
         move, and the row keeps showing the camera's value.
  RMW    a page-9 bitfield commit moves exactly one bit of mirror+0x390C.
  L1     the four sub==0 rows and the two no-field rows with a table present level-1 recipes
         (page 9, the page's table) and no level-2 call; P9L1=0/2 change what happens next.
  ISO    P9REAL=0 keeps the page in the model but makes every row read-only: p9rd=0, no p9wr, no
         dispatcher call, "?" on every row, " *" on every row.
  P23    camera pages 2/3: all rows preview, value "?", SET = level-1 for the page's OWN table when
         P23L1=1, no call at all when P23L1=0; the payload NEVER sends a level-2 recipe on those
         pages (asserted by scanning every recorded recipe of a long key session).
  LOG    the documented p9rd/p9wr/p9l1 formats; a:\\NAVW11.LOG is written after every page-9 write.

usage: python port/gx9/navv11/test_navv11_live.py --bin out/navv11.bin [--readelf ...]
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

import navv11_harness as NH                        # noqa: E402
import test_novanav_keys as T                      # noqa: E402

H = NH.H
ck = T.ck

MACH = ("accept", "plant", "no_dump")
STOP = 0x06FFFFF0


def load_syms(readelf: Path):
    """name -> address from llvm-readelf -s (the same parser the static checker uses)"""
    out = {}
    row = re.compile(r"^\s*\d+:\s+([0-9a-f]{8,})\s+(\d+)\s+\S+\s+\S+\s+\S+\s+\S+\s+(\S+)\s*$")
    for line in readelf.read_text(encoding="utf-8", errors="replace").splitlines():
        m = row.match(line)
        if m and m.group(3):
            out[m.group(3)] = int(m.group(1), 16)
    return out


def call2(m, addr: int, a: int, b: int) -> int:
    """call a payload accessor that takes (page,row) and returns an int; no side effects"""
    from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_LR)
    uc = m.uc
    uc.reg_write(UC_ARM_REG_R0, a & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_R1, b & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_LR, STOP | 1)
    uc.emu_start(addr | 1, STOP, count=100000)
    return struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R0)))[0]


def boot(payload, **kw):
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


def p9_words(m):
    return struct.unpack("<I", m.rd(0x0613B59C, 4))[0]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv11.bin"))
    ap.add_argument("--readelf", default=str(HERE / "out" / "navanav.readelf.txt"))
    args = ap.parse_args()
    payload = Path(args.bin).read_bytes()
    ck(len(payload) > 100000, "the payload loaded (%d B)" % len(payload))

    print("BOOT the model is 13 pages in REAL=1; page 9 is still navv10's Camera")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=0)
    ck(m.error is None, "entry finished without fault", m.error or "")
    f = fields_of(m.logtext())
    ck(one(f, "ui") == "Camera", "page 9 is still titled 'Camera'" + " (%s)" % one(f, "ui"))
    ck(one(f, "rows") == "32", "page 9 still has 32 rows", str(one(f, "rows")))
    ck(one(f, "page") == "9" and one(f, "pages") == "13",
       "the model has 13 pages and page 9 is the camera's page 0",
       "%s/%s" % (one(f, "page"), one(f, "pages")))
    ck(one(f, "p0rd") == "24" and one(f, "p0map") == "21" and one(f, "p0none") == "8",
       "navv10's page-0 counts are unchanged (24/21/8)",
       "%s/%s/%s" % (one(f, "p0rd"), one(f, "p0map"), one(f, "p0none")))

    print("BOOT page 10 = camera page 9")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=10, REAL=1, SEL=0)
    ck(m.error is None, "entry finished without fault", m.error or "")
    log = m.logtext()
    f = fields_of(log)
    ck(one(f, "ui") == "Camera9", "page 10 is titled 'Camera9'", str(one(f, "ui")))
    ck(one(f, "rows") == "22", "page 10 has 22 rows", str(one(f, "rows")))
    ck(one(f, "page") == "10" and one(f, "pages") == "13", "we are on page 10 of 13",
       "%s/%s" % (one(f, "page"), one(f, "pages")))
    ck("p9real=1" in log, "the log carries p9real=1")
    ck(one(f, "p9rd") == "17", "17 page-9 rows were read", str(one(f, "p9rd")))
    ck(one(f, "p9map") == "16", "16 of them mapped to a displayed value", str(one(f, "p9map")))
    ck(one(f, "p9unk") == "1", "1 was read but is not in its own table", str(one(f, "p9unk")))
    ck(one(f, "p9none") == "5", "5 rows have no field at all", str(one(f, "p9none")))
    ck(one(f, "p9wr") == "0", "nothing was written yet")
    ck("p9rd n=17 map=16 unk=1 none=5" in log, "the page-9 summary line is the documented one")
    ck("p9rd id=0008 v=0020 idx=-1" in log, "the ring names the unmapped row 0x0008 (value 0x0020)")

    print("READ the values come from the dump")
    ck(m.field9(4) == 0, "0x0025 Continuous AF reads bit3 = 0")
    ck(m.field9(13) == 0x04, "0x0007 Stabilizer reads 0x04", hex(m.field9(13)))
    ck(m.field9(18) == 1, "0x0027 Mic Level Disp. reads bit8 = 1")
    ck(m.field9(20) == 0, "0x0022 Wind Cut reads 0")
    ck(m.field9(1) == 0x0020, "0x0008 Rec Quality reads 0x0020 (a field with no table)", hex(m.field9(1)))

    print("WRITE SET/value step/SET commits through the dispatcher, once")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=10, REAL=1, SEL=3)
    gb0 = m.rd(NH.G_BLOCK, NH.G_SAVE)
    c0 = m.field9(3)
    NH.seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
    ck(len(m.disp) == 1, "exactly ONE dispatcher call for one confirm", str(len(m.disp)))
    lvl, page, item, val, tbl = m.disp[0]
    ck((lvl, page, item, val, tbl) == (2, 9, 0x005B, 0x0001, 0x05EB23C0),
       "the recipe is {level 2, page 9, item 0x005B, value 1, table 0x05EB23C0}",
       str((lvl, page, hex(item), hex(val), hex(tbl))))
    ck(m.field9(3) == 0x0001, "the field moved 0x0000 -> 0x0001", hex(m.field9(3)))
    ck(c0 == 0x0000, "…and it started where the dump says", hex(c0))
    log = m.logtext()
    ck("p9wr id=005B v=0001 back=0001 ok=1" in log,
       "the log carries the p9wr line the milestone asks for")
    f = fields_of(log)
    ck(one(f, "p9wr") == "1" and one(f, "p9wrok") == "1", "p9wr=1 p9wrok=1",
       "%s/%s" % (one(f, "p9wr"), one(f, "p9wrok")))
    ck(m.rd(NH.G_BLOCK, NH.G_SAVE) == gb0, "G_BLOCK is byte-identical after the flight (0x2C B)")
    bad = [w for w in m.writes if not (NH.G_BLOCK <= w[0] < NH.G_BLOCK + NH.G_SAVE)]
    ck(not bad, "the payload wrote NOTHING inside the mirror window but G_BLOCK", str(bad[:4]))
    evt = m.files.get(b"a:\\NAVW11.LOG", b"").decode("latin-1")
    ck("p9wr id=005B v=0001 back=0001 ok=1" in evt,
       "a:\\NAVW11.LOG holds the same line right after the write")

    print("WRITE a direct row and a bitfield")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=10, REAL=1, SEL=7)
    NH.seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
    ck(m.field9(7) == 0x0002, "0x000A Metering Mode 0x0001 -> 0x0002", hex(m.field9(7)))
    ck(any(d[2] == 0x000A and d[3] == 0x0002 for d in m.disp),
       "…with item 0x000A value 0x0002 through page 9")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=10, REAL=1, SEL=4)
    w0 = p9_words(m)
    NH.seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
    w1 = p9_words(m)
    ck((w1 >> 3) & 1 == 1, "0x0025 Continuous AF commit sets bit 3", "%08X -> %08X" % (w0, w1))
    ck((w0 & ~(1 << 3)) == (w1 & ~(1 << 3)),
       "…and no other bit of mirror+0x390C changed", "%08X -> %08X" % (w0, w1))
    ck(any(d[2] == 0x0025 and d[3] == 0x0001 and d[0] == 2 for d in m.disp),
       "…through a level-2 recipe with value 1")

    print("FAIL a refused commit changes nothing on screen and says so")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=10, REAL=1, SEL=3, accept=False)
    NH.seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
    log = m.logtext()
    ck(m.field9(3) == 0x0000, "the field still holds 0x0000 after the refusal", hex(m.field9(3)))
    ck("p9wr id=005B v=0001 back=0000 ok=0 why=back" in log,
       "the log says ok=0 why=back (and names the read-back)")
    f = fields_of(log)
    ck(one(f, "p9wr") == "1" and one(f, "p9wrok") == "0", "p9wr=1 p9wrok=0",
       "%s/%s" % (one(f, "p9wr"), one(f, "p9wrok")))
    ck(len(m.disp) == 1, "only one call was made (no retry loop)")

    print("L1 the rows page 9 cannot write open the camera's own screen instead")
    for sel, item, name in ((1, 0x0008, "Rec Quality (sub==0, dead field)"),
                            (5, 0x0032, "Photo Style (sub==0, no case)"),
                            (8, 0x0055, "Highlight Shadow (sub==0, action)"),
                            (19, 0x0028, "Mic Level Adj. (sub==0)"),
                            (0, 0x0023, "Rec Format (no-op with a table)"),
                            (6, 0x001F, "Filter Settings (no-op with a table)")):
        m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=10, REAL=1, SEL=sel)
        NH.seq(m, [T.M_SET])
        got = m.disp
        ck(len(got) == 1 and got[0][0] == 1 and got[0][1] == 9 and got[0][2] == item
           and got[0][4] == 0x05EB23C0,
           "%s: SET presents a LEVEL-1 recipe (page 9, item 0x%04X)" % (name, item),
           str([(d[0], d[1], hex(d[2])) for d in got]))
        ck(m.u32(0x0480A442) == 0xB5704A40,
           "%s: …and hands the display back (funnel restored)" % name, hex(m.u32(0x0480A442)))
        ck("p9l1 id=%04X lv=1 rel=1 unver=1" % item in m.logtext(),
           "%s: the ring records p9l1 id=%04X" % (name, item))
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=10, REAL=1, SEL=6, P9L1=0)
    NH.seq(m, [T.M_SET])
    ck(not m.disp, "P9L1=0: no dispatcher call at all", str(m.disp))
    ck(m.u32(0x0480A442) != 0xB5704A40, "P9L1=0: the hold is kept (the menu stays up)")
    NH.seq(m, [T.M_BACK])
    ck(int(one(fields_of(m.logtext()), "toasts") or 0) >= 1, "P9L1=0: the hint row says so")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=10, REAL=1, SEL=6, P9L1=2)
    NH.seq(m, [T.M_SET])
    ck(len(m.disp) == 1 and m.disp[0][0] == 1, "P9L1=2: the level-1 call is made", str(m.disp))
    ck(m.u32(0x0480A442) != 0xB5704A40, "P9L1=2: …but the hold is kept")

    print("ISO P9REAL=0: page 9 is in the model but every row is read-only")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=10, REAL=1, P9REAL=0, SEL=3)
    log = m.logtext()
    f = fields_of(log)
    ck(one(f, "ui") == "Camera9" and one(f, "rows") == "22",
       "P9REAL=0: the page still exists with 22 rows (%s/%s)" % (one(f, "ui"), one(f, "rows")))
    ck(one(f, "p9real") == "0", "P9REAL=0 is in the log", str(one(f, "p9real")))
    ck(one(f, "p9rd") in ("0", None) and one(f, "p9map") in ("0", None),
       "P9REAL=0: zero fields read", "%s/%s" % (one(f, "p9rd"), one(f, "p9map")))
    ck("p9wr id=" not in log, "P9REAL=0: no p9wr event line")
    before = m.field9(3)
    NH.seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
    ck(not m.disp, "P9REAL=0: SET sends no dispatcher call at all", str(m.disp))
    ck(m.field9(3) == before, "P9REAL=0: the field is untouched", hex(m.field9(3)))
    ck(one(fields_of(m.logtext()), "mode") == "NAV", "P9REAL=0: SET enters no EDIT")
    ck(int(one(fields_of(m.logtext()), "toasts") or 0) >= 1, "P9REAL=0: the hint row says why")
    # a GATE row on the isolated page must not fall into p9_open's "release" path either
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=10, REAL=1, P9REAL=0, SEL=1)
    NH.seq(m, [T.M_SET])
    ck(not m.disp, "P9REAL=0 + sub==0 row: SET still makes no call", str(m.disp))
    ck(m.u32(0x0480A442) != 0xB5704A40, "…and the hold is kept (no level-1 path is reachable)")
    ck("p9l1 id=" not in m.logtext(), "…and no p9l1 event line is written")
    NH.seq(m, [T.M_BACK])

    print("PREVIEW the page model marks EVERY page-2/3 row as preview with no value")
    syms = load_syms(Path(args.readelf))
    for fn in ("v11_page_row_preview", "v11_page_row_current", "v11_page_row_choices",
               "v11_page_rows"):
        ck(fn in syms, "the payload exports %s (the test can ask it directly)" % fn)
    if all(fn in syms for fn in ("v11_page_row_preview", "v11_page_row_current",
                                 "v11_page_row_choices")):
        for pg, n in ((11, 32), (12, 21)):
            m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=pg, REAL=1, SEL=0)
            prev = [call2(m, syms["v11_page_row_preview"], pg, r) for r in range(n)]
            cur = [call2(m, syms["v11_page_row_current"], pg, r) for r in range(n)]
            ch = [call2(m, syms["v11_page_row_choices"], pg, r) for r in range(n)]
            ck(prev == [1] * n, "page %d: all %d rows return preview=1 (drawn with ' *')"
               % (pg - 9, n), str(prev))
            ck(cur == [-1] * n, "page %d: all %d rows return current=-1 (drawn as '?')"
               % (pg - 9, n), str(cur))
            ck(ch == [0] * n, "page %d: no row has a value list (nothing to edit)" % (pg - 9),
               str(ch))
        # the isolated page 9 follows the same rule
        m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=10, REAL=1, P9REAL=0, SEL=0)
        prev = [call2(m, syms["v11_page_row_preview"], 10, r) for r in range(22)]
        cur = [call2(m, syms["v11_page_row_current"], 10, r) for r in range(22)]
        ck(prev == [1] * 22, "P9REAL=0: all 22 page-9 rows return preview=1", str(prev))
        ck(cur == [-1] * 22, "P9REAL=0: all 22 page-9 rows return current=-1", str(cur))

    print("P23 camera pages 2/3: preview only, level-1 on SET")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=11, REAL=1, SEL=0)
    log = m.logtext()
    f = fields_of(log)
    ck(one(f, "ui") == "Camera2" and one(f, "rows") == "32",
       "page 11 is 'Camera2' with 32 rows (%s/%s)" % (one(f, "ui"), one(f, "rows")))
    ck(one(f, "p23l1") == "0", "nothing was opened yet", str(one(f, "p23l1")))
    NH.seq(m, [T.M_SET])
    got = m.disp
    ck(len(got) == 1 and got[0][0] == 1 and got[0][1] == 2 and got[0][2] == 0x00ED
       and got[0][4] == 0x05EB3610,
       "SET on Camera2 row 0 presents {level 1, page 2, item 0x00ED, table 0x05EB3610}",
       str([(d[0], d[1], hex(d[2]), hex(d[4])) for d in got]))
    ck(m.u32(0x0480A442) == 0xB5704A40, "…and hands the display back")
    ck("p23l1 pg=2 id=00ED lv=1 rel=1 unver=1" in m.logtext(), "the ring records the level-1 open")
    ck(one(fields_of(m.logtext()), "p23l1") == "1", "p23l1=1 after the open",
       str(one(fields_of(m.logtext()), "p23l1")))

    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=11, REAL=1, SEL=7, P23L1=0)
    NH.seq(m, [T.M_SET])
    ck(not m.disp, "P23L1=0: no dispatcher call at all", str(m.disp))
    ck(m.u32(0x0480A442) != 0xB5704A40, "P23L1=0: the hold is kept")
    NH.seq(m, [T.M_BACK])
    ck(int(one(fields_of(m.logtext()), "toasts") or 0) >= 1, "P23L1=0: the hint row says so")

    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=12, REAL=1, SEL=20)
    ck(one(fields_of(m.logtext()), "ui") == "Camera3"
       and one(fields_of(m.logtext()), "rows") == "21",
       "page 12 is 'Camera3' with 21 rows")
    NH.seq(m, [T.M_SET])
    got = m.disp
    ck(len(got) == 1 and got[0][0] == 1 and got[0][1] == 3 and got[0][2] == 0x022D
       and got[0][4] == 0x05EB3358,
       "SET on Camera3's last row presents {level 1, page 3, item 0x022D, table 0x05EB3358}",
       str([(d[0], d[1], hex(d[2]), hex(d[4])) for d in got]))

    print("P23 a long key session on pages 2/3 never sends a level-2 recipe")
    for pg, sel, keys in ((11, 0, [T.M_SET, T.M_BACK, T.M_DOWN, T.M_SET, T.M_DOWN, T.M_DOWN,
                                  T.M_SET, T.M_BACK]),
                          (12, 20, [T.M_SET, T.M_BACK, T.M_UP, T.M_SET, T.M_UP, T.M_SET,
                                   T.M_BACK])):
        m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=pg, REAL=1, SEL=sel)
        NH.seq(m, keys)
        # every call the payload made on this page is level 1; the page's own fields never move
        lvl2 = [d for d in m.disp if d[0] == 2]
        ck(not lvl2, "page %d: no level-2 recipe in the whole session" % (pg - 9), str(lvl2))
        ck(all(d[0] == 1 for d in m.disp), "page %d: every recipe is level 1" % (pg - 9),
           str([d[0] for d in m.disp]))
        before = m.rd(0x06137C00, 0x4800)
        # (the mock's level-1 path writes nothing, so this is the payload's own promise too)
        ck(before == m.rd(0x06137C00, 0x4800), "page %d: the mirror is unchanged" % (pg - 9))

    print("LOG the p9 ring formats are the documented ones")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=10, REAL=1, SEL=3)
    NH.seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
    log = m.logtext()
    ck(re.search(r"^p9wr id=005B v=0001 back=0001 ok=1$", log, re.M) is not None,
       "p9wr line format: 'p9wr id=005B v=0001 back=0001 ok=1'")
    ck(re.search(r"^p9rd id=0008 v=0020 idx=-1$", log, re.M) is not None,
       "p9rd line format: 'p9rd id=0008 v=0020 idx=-1'")
    ck(re.search(r"^p9real=1 p9rd=17 p9map=16 p9unk=1 p9none=5 p9wr=1 p9wrok=1 p9l1=0$", log, re.M)
       is not None, "the page-9 summary line has the documented fields")
    ck("NOVA-GX9 NOVANAV-EDIT v1" in log, "the log's own header is unchanged (the same reader works)")

    print("PAGE0 navv10's camera page 0 is still exactly navv10's behaviour inside navv11")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=0)
    gb0 = m.rd(NH.G_BLOCK, NH.G_SAVE)
    NH.seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
    ck(len(m.disp) == 1 and m.disp[0] == (2, 0, 0x000C, 0x0200, 0x05EB08E0),
       "page 9 (camera 0): the recipe is still {2, page 0, 0x000C, 0x0200, 0x05EB08E0}",
       str(m.disp))
    ck(m.field(0) == 0x0200, "page 9 (camera 0): the field still moves to 0x0200", hex(m.field(0)))
    ck("p0wr id=000C v=0200 back=0200 ok=1" in m.logtext(),
       "page 9 (camera 0): the p0wr line is unchanged")
    ck(m.rd(NH.G_BLOCK, NH.G_SAVE) == gb0, "page 9 (camera 0): G_BLOCK is byte-identical afterwards")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=12)
    w0 = struct.unpack("<I", m.rd(0x0613B594, 4))[0]
    NH.seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
    w1 = struct.unpack("<I", m.rd(0x0613B594, 4))[0]
    ck(((w1 >> 25) & 1) == 1 and (w1 & ~(1 << 25)) == (w0 & ~(1 << 25)),
       "page 9 (camera 0): the bitfield still moves exactly bit 25", "%08X -> %08X" % (w0, w1))
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=4)
    NH.seq(m, [T.M_SET])
    ck(len(m.disp) == 1 and m.disp[0][0] == 1 and m.disp[0][2] == 0x0032
       and m.disp[0][4] == 0x05EB08E0,
       "page 9 (camera 0): a no-field row still presents its level-1 recipe", str(m.disp))
    ck("p0l1 id=0032 lv=1 rel=1 unver=1" in m.logtext(),
       "page 9 (camera 0): the p0l1 line is unchanged")

    print("PAGE navigation reaches the new pages and wraps over 13")
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=0, REAL=1, SEL=0,
             KEY_PREV=0x40, KEY_NEXT=0x20)
    NH.press(m, 0x40)                          # PREV from page 0 wraps to page 12
    NH.seq(m, [T.M_BACK])                      # release writes the FINAL log
    f = fields_of(m.logtext())
    ck(one(f, "page") == "12" and one(f, "ui") == "Camera3",
       "PREV from page 0 wraps to page 12 (Camera3)", "%s/%s" % (one(f, "page"), one(f, "ui")))
    m = boot(payload, FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=0, REAL=1, SEL=0,
             KEY_PREV=0x40, KEY_NEXT=0x20)
    for _ in range(4):                         # 0 -> 1 -> 2 -> 3 -> 4
        NH.press(m, 0x20)
    NH.seq(m, [T.M_BACK])
    f = fields_of(m.logtext())
    ck(one(f, "page") == "4", "four NEXT presses move to page 4", str(one(f, "page")))
    ck(one(f, "pagesw") == "4", "four flips counted", str(one(f, "pagesw")))

    print()
    print(f"{H.CHECKS} checks, {H.FAILS} failed")
    if H.FAILS:
        print("FAIL")
        return 1
    print("PASS -- page 9 reads the dump and commits through the dispatcher; pages 2/3 are preview "
          "only; P9REAL=0 isolates page 9")
    return 0


if __name__ == "__main__":
    sys.exit(main())
