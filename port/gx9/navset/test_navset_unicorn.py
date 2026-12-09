#!/usr/bin/env python3
"""test_navset_unicorn.py -- run the REAL payload (out/GX9LDR_NAVSET.BIN) under unicorn against the
REAL GX9 firmware bytes and the REAL hardware RAM dump, and prove the whole contract.

What is emulated
----------------
  * the payload is the actual linked binary, executed instruction by instruction;
  * the camera RAM is the GXRM hardware dump (out/ramdump/GX9RAM.BIN): page 0's row table, the
    Aspect Ratio value table and the mirror field are the bytes the camera really had;
  * the dispatcher at 0x04270042 is replaced by a *mock* that implements the documented contract
    (level 0 -> validate the cursor against G_TBL, write G_ITEM, G_LEVEL=1; level 1 -> count;
    level 2 -> run the same gate 0x0413F8BE and, when it passes, write mirror+0x48C for item 0x0C).
    The mock records the EXACT G_BLOCK the payload presented at every call, so the poke order,
    level and table are audited from the camera side, not from the payload's own log.
  * a separate section runs the REAL firmware dispatcher bytes for level 0 and level 2 and shows
    the same facts (G_ITEM not G_VAL; mirror+0x48C moves only with the right table/value).  That
    part is emulation of the real code, NOT hardware.

Scenarios
  N0  the image: GXLD, entry, tokens, no display/hook constants.
  N1  L2SET absent (default 0): three level-0 reads, ZERO level-1/2 calls, G_BLOCK restored.
  N2  L2SET=0 card: same, cfgfile=1, l2 off line, no l2write.
  N3  the read semantics: G_VAL is untouched, G_ITEM follows the cursor (0xFFFF -> row 0,
      a planted 0x19 -> 0x0019) -- the correction the report states.
  N4  L2SET=1 happy path: v0=0x100, v1=0x200, write/readback/restore, l2ok=1, mirror back to 0x100.
  N5  L2SET=1 silent reject: the commit does nothing -> l2back take=0, restore ok, l2ok=0.
  N6  L2SET=1 mirror value not a legal state-4 value -> l2 skip, ZERO level-2 calls, l2ok=0.
  N7  L2SET=1 row 0x0C not state 4 -> l2 skip, ZERO level-2 calls, l2ok=0.
  N8  dispatcher prologue wrong -> gate match=0, NO call at all, done=1, why=0x31.
  N9  restore retried once: first restore swallowed -> 3 level-2 calls, l2restore try=1/2, l2ok=1.
  N10 restore fails twice -> 3 level-2 calls, l2ok=0, the changed value is logged, done=1.
  N11 the card with only NOVAHOLD.CFG -> cfgfile=2, L2SET defaults to 0.
  N12 determinism: two identical boots produce identical logs.
  N13 write audit: every camera write is one of the payload's G_BLOCK pokes, in recipe order.
  R*  the REAL firmware dispatcher (out/gx9_dec/03_program.bin) executed with the recipe state:
      level 0 writes G_ITEM and leaves G_VAL alone; level 2 with table 0x05EB08E0 + value 0x200
      moves mirror+0x48C 0x100 -> 0x200, while a wrong table / wrong value / out-of-range item
      leaves it alone; writing 0x100 back restores it.

usage: python port/gx9/navset/test_navset_unicorn.py [--bin out/GX9LDR_NAVSET.BIN]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "navprobe"))        # the proven probe harness (read-only use)
sys.path.insert(0, str(HERE))
import test_navprobe_unicorn as P                        # noqa: E402  (ProbeMachine + helpers)
from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_WRITE,
                     UcError)                             # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP,
                               UC_ARM_REG_R0)             # noqa: E402

PASS = 0
FAIL = 0
FAILS: list[str] = []

PROG = ROOT / "out" / "gx9_dec" / "03_program.bin"
GXRM = ROOT / "out" / "ramdump" / "GX9RAM.BIN"
TPL_ADDR, TPL_OFF, TPL_LEN = 0x0472E69C, 0x0472E69C - 0x03E80000, 0x28D7C

# the payload's constants (port/gx9/navset/navset.h)
DISPATCH = 0x04270042
G_BLOCK = 0x0613B0E0
G_PAGE, G_ITEM, G_VAL, G_LEVEL, G_TBL = (G_BLOCK + 0x0, G_BLOCK + 0x2, G_BLOCK + 0x4,
                                          G_BLOCK + 0xA, G_BLOCK + 0xC)
G_SAVE = 0x2C
PG0 = 0x05EB08E0
ASP_SUB = 0x05EB0E98
MIRROR = 0x06137C90
ASP = MIRROR + 0x48C
CURSOR = 0x05EC1A94
FW_WIN = (0x03E00000, 0x0A000000)

CFG_PATH = b"a:\\NAVSET.CFG"
CFG_ALT = b"a:\\NOVAHOLD.CFG"
LOG_PATH = b"a:\\NAVSET.LOG"

RECIPE = [(G_PAGE, 1, 0x00), (G_ITEM, 2, None), (G_VAL, 2, None), (G_LEVEL, 1, None),
          (G_TBL, 4, PG0)]


def ck(ok, what, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("  PASS %s" % what)
    else:
        FAIL += 1
        FAILS.append(what)
        print("  FAIL %s    %s" % (what, detail))
    return ok


def gxrm_blocks(path):
    d = path.read_bytes()
    if d[:4] != b"GXRM":
        raise SystemExit("%s is not a GXRM dump" % path)
    off, out = 16, []
    while off + 8 <= len(d):
        a, n = struct.unpack_from("<II", d, off)
        if n == 0 or n > 0x200000:
            break
        out.append((a, d[off + 8:off + 8 + n]))
        off += 8 + n
    return out


def planted(blocks, addr, ln):
    for base, data in blocks:
        if base <= addr and addr + ln <= base + len(data):
            return data[addr - base:addr - base + ln]
    return None


def field(line: str, key: str):
    import re
    m = re.search(r"\b%s=([0-9A-Fa-f]+)\b" % re.escape(key), line)
    return int(m.group(1), 16) if m else None


class NavMachine(P.ProbeMachine):
    """ProbeMachine (real RAM + FW window hooks) + the mock dispatcher.

    Mock options (all default to the happy path):
      mirror          initial u16 at mirror+0x48C (default 0x0100)
      cursor          u16 at 0x05EC1A96 (the row the level-0 branch picks; default 0xFFFF)
      accept          False = the level-2 gate 0x0413F8BE rejects (commit body never runs)
      ignore_restore_once  swallow the first write of the original value (restore retry path)
      ignore_all_restores  swallow every restore
      gblock          optional dict to plant G_BLOCK before the run
      page0_overrides optional {(row_index, 'state'|'sub'): value}
      prologue        optional u32 to plant at DISPATCH (the identity gate)
    """

    def __init__(self, payload, cfg, gxrm, tpl, mirror=0x0100, cursor=0xFFFF,
                 accept=True, ignore_restore_once=False, ignore_all_restores=False,
                 gblock=None, page0_overrides=None, prologue=None, terminator_bad=False):
        super().__init__(payload, cfg, gxrm, tpl, cfg_name=CFG_PATH)
        uc = self.uc
        self.mirror0 = mirror
        self.cursor = cursor
        self.accept = accept
        self.ignore_restore_once = ignore_restore_once
        self.ignore_all_restores = ignore_all_restores
        self.calls = []                 # (level,page,item,value,table) the payload presented
        self.gate_saw = []              # what the mock's gate saw on every level-2 call
        self.commits = []               # (item,value) the mock really applied
        self.level1 = 0
        self.level2 = 0
        self.writes2 = []               # (addr,size,value) of REAL payload stores
        self._ignored = 0

        # plant the starting state
        uc.mem_write(ASP, struct.pack("<H", mirror))
        uc.mem_write(CURSOR, struct.pack("<HHI", 0, 0xFFFF, PG0))
        uc.mem_write(CURSOR + 2, struct.pack("<H", cursor))
        gb = bytearray(G_SAVE)
        if gblock:
            gb[0] = gblock.get("page", 0)
            struct.pack_into("<H", gb, 2, gblock.get("item", 0))
            struct.pack_into("<H", gb, 4, gblock.get("value", 0))
            gb[0xA] = gblock.get("level", 0)
            struct.pack_into("<I", gb, 0xC, gblock.get("table", 0))
        uc.mem_write(G_BLOCK, bytes(gb))
        self.gb0 = bytes(gb)
        for (row, what), val in (page0_overrides or {}).items():
            a = PG0 + 8 * row + (2 if what == "state" else 4)
            if what == "state":
                uc.mem_write(a, bytes([val]))
            else:
                uc.mem_write(a, struct.pack("<I", val))
        if prologue is not None:
            uc.mem_write(DISPATCH, struct.pack("<I", prologue))
        else:
            uc.mem_write(DISPATCH, struct.pack("<I", 0x2DE9F041))   # the real prologue bytes
        if terminator_bad:
            uc.mem_write(PG0 + 8 * 32, struct.pack("<H", 0x0001))   # no 0xFFFF terminator

        uc.hook_add(UC_HOOK_MEM_WRITE, self._on_write2, begin=FW_WIN[0], end=FW_WIN[1] - 1)
        uc.hook_add(UC_HOOK_CODE, self._on_dispatch, begin=DISPATCH, end=DISPATCH + 3)

    # ---------------------------------------------------------------- helpers
    def u8(self, a):
        return self.rd(a, 1)[0]

    def poke16(self, a, v):
        self.uc.mem_write(a, struct.pack("<H", v & 0xFFFF))     # mock internals: no hook

    def poke8(self, a, v):
        self.uc.mem_write(a, bytes([v & 0xFF]))

    def _first_enabled_row(self, table):
        for i in range(64):
            a = table + 8 * i
            rid = self.u16(a)
            if rid == 0xFFFF:
                return None
            if self.u8(a + 2) in (2, 3, 4):
                return rid
        return None

    def _find_row(self, table, item):
        for i in range(64):
            a = table + 8 * i
            rid = self.u16(a)
            if rid == 0xFFFF:
                return None
            if rid == item:
                return rid, self.u8(a + 2), self.u8(a + 3), self.u32(a + 4)
        return None

    def _val_state(self, sub, value):
        if not sub:
            return None
        for k in range(64):
            a = sub + 8 * k
            vid = self.u16(a)
            if vid == 0xFFFF:
                return None
            if vid == value:
                return self.u16(a + 2) & 0xFF
        return None

    # ---------------------------------------------------------------- hooks
    def _on_write2(self, uc, access, addr, size, value, user):
        if FW_WIN[0] <= addr < FW_WIN[1]:
            self.writes2.append((addr, size, value))

    def _on_dispatch(self, uc, address, size, user):
        if (address & ~1) != DISPATCH:
            return
        level = self.u8(G_LEVEL)
        page = self.u8(G_PAGE)
        item = self.u16(G_ITEM)
        value = self.u16(G_VAL)
        table = self.u32(G_TBL)
        self.calls.append((level, page, item, value, table))
        ret = 0
        if level == 0:
            sel = self.u16(CURSOR + 2)
            row = self._find_row(table, sel)
            chosen = row[0] if (row and row[1] in (2, 3, 4)) else self._first_enabled_row(table)
            if chosen is None:
                chosen = 0xFFFF
            self.poke16(G_ITEM, chosen)          # 0x0413EE8C: r4-8 = G_ITEM
            self.poke8(G_LEVEL, 1)               # ... and G_LEVEL = 1
        elif level == 1:
            self.level1 += 1
        elif level == 2:
            self.level2 += 1
            row = self._find_row(table, item)
            ok = bool(self.accept) and table == PG0 and row is not None and row[1] == 4
            if ok:
                st = self._val_state(row[3], value)
                ok = (st == 4)
            self.gate_saw.append({"page": page, "item": item, "value": value,
                                  "level": level, "table": table, "ok": ok})
            if ok:
                if value == self.mirror0 and (self.ignore_all_restores or
                                              (self.ignore_restore_once and not self._ignored)):
                    self._ignored = 1                 # simulate a restore the firmware "lost"
                else:
                    self.poke16(ASP, value)           # 0x040163CE: strh r5,[mirror+0x48c]
                self.commits.append((item, value))
            ret = 1
        uc.reg_write(UC_ARM_REG_R0, ret)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    # ---------------------------------------------------------------- inspection
    def log(self):
        return bytes(self.files.get(LOG_PATH, b""))

    def asp(self):
        return self.u16(ASP)


def boot(binp, cfg, gxrm, tpl, **kw):
    m = NavMachine(binp, cfg, gxrm, tpl, **kw)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def logtext(m):
    return m.log().decode("latin-1")


def lines_with(text, prefix):
    return [ln for ln in text.splitlines() if ln.startswith(prefix)]


def read_hex(text, addr, want):
    """Rebuild a hex block the log printed as 32-byte [hex] lines."""
    out = bytearray()
    base = None
    for line in text.splitlines():
        if not line.startswith("[hex] "):
            if out:
                break
            continue
        a = int(line[6:14], 16)
        if a == addr and base is None:
            base = addr
        if base is None:
            continue
        if a != base + len(out):
            break
        out += bytes(int(x, 16) for x in line.split(":", 1)[1].split())
        if len(out) >= want:
            break
    return bytes(out[:want])


# ===========================================================================
# R. the REAL firmware dispatcher (emulated firmware bytes, not hardware)
# ===========================================================================
def real_dispatcher_tests():
    print("\nR the REAL firmware dispatcher at 0x04270042 (emulated firmware bytes)")
    prog = PROG.read_bytes()
    gx = gxrm_blocks(GXRM)
    low = 0x00000000

    def boot_real():
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.mem_map(low, 0x03E00000)
        uc.mem_map(0x03E00000, 0x03000000)
        uc.mem_map(0x06E00000, 0x01200000)
        uc.mem_map(0x08000000, 0x02000000)
        uc.mem_write(0x03E80000, prog)
        for a, b in gx:
            uc.mem_write(a, b)
        uc.reg_write(UC_ARM_REG_SP, 0x06F00000)
        uc.mem_write(CURSOR, struct.pack("<HHI", 0, 0xFFFF, PG0))
        return uc

    def run(uc, page, item, value, level, table):
        gb = bytearray(0x30)
        gb[0] = page
        struct.pack_into("<H", gb, 2, item)
        struct.pack_into("<H", gb, 4, value)
        gb[0xA] = level
        struct.pack_into("<I", gb, 0xC, table)
        uc.mem_write(G_BLOCK, bytes(gb))
        stop = 0x06FFFFF0
        uc.reg_write(UC_ARM_REG_LR, stop | 1)
        err = None
        try:
            uc.emu_start(DISPATCH | 1, stop, count=3_000_000)
        except UcError as exc:
            err = str(exc).split("(")[0]
        return err

    def state(uc):
        g = bytes(uc.mem_read(G_BLOCK, 0x30))
        return (struct.unpack_from("<H", g, 2)[0], struct.unpack_from("<H", g, 4)[0], g[0xA])

    # R1 level 0: G_ITEM follows the cursor; G_VAL is NOT touched
    uc = boot_real()
    uc.mem_write(CURSOR + 2, struct.pack("<H", 0x0019))
    uc.mem_write(G_VAL, struct.pack("<H", 0x5555))
    err = run(uc, 0, 0x03, 0x5555, 0, PG0)
    item, val, lvl = state(uc)
    ck(err is None, "R1 level 0 completes under the real bytes", str(err))
    ck(item == 0x0019, "R2 level 0 writes G_ITEM = the cursor id 0x0019 (not the poked 0x03)", hex(item))
    ck(val == 0x5555, "R3 level 0 leaves G_VAL untouched (0x5555) -- it is NOT the value getter", hex(val))
    ck(lvl == 1, "R4 level 0 sets G_LEVEL = 1", str(lvl))
    uc = boot_real()
    err = run(uc, 0, 0x03, 0, 0, PG0)                     # cursor stays 0xFFFF
    item, val, lvl = state(uc)
    ck(err is None and item == 0x000C, "R5 with cursor 0xFFFF the level-0 branch picks the first "
                                       "enabled row (0x0C)", "%s %s" % (err, hex(item)))
    ck(val == 0, "R6 ... and G_VAL is still untouched (0)", hex(val))

    # R7 level 2 with the right table/value: the firmware's own setter moves mirror+0x48C
    uc = boot_real()
    asp0 = struct.unpack("<H", uc.mem_read(ASP, 2))[0]
    err = run(uc, 0, 0x0C, 0x0200, 2, PG0)
    asp1 = struct.unpack("<H", uc.mem_read(ASP, 2))[0]
    ck(asp0 == 0x0100 and asp1 == 0x0200,
       "R7 level 2 (item 0x0C, value 0x200, table 0x05EB08E0) moves 0x0613811C 0x100 -> 0x200",
       "err=%s %04X->%04X" % (err, asp0, asp1))

    # R8 wrong table: silent reject (the gate finds no row), field unchanged
    uc = boot_real()
    err = run(uc, 0, 0x0C, 0x0200, 2, 0x05EB0800)
    asp = struct.unpack("<H", uc.mem_read(ASP, 2))[0]
    ck(err is None and asp == 0x0100,
       "R8 table=0x05EB0800 (menu block head, not the row table) is silently refused: field stays 0x100",
       "err=%s %04X" % (err, asp))

    # R9 wrong value: silent reject
    uc = boot_real()
    err = run(uc, 0, 0x0C, 0x0999, 2, PG0)
    asp = struct.unpack("<H", uc.mem_read(ASP, 2))[0]
    ck(err is None and asp == 0x0100, "R9 value 0x0999 (not in the row's table) is silently refused",
       "err=%s %04X" % (err, asp))

    # R10 out-of-range item: silent success, nothing written
    uc = boot_real()
    err = run(uc, 0, 0x0200, 0x0200, 2, PG0)
    asp = struct.unpack("<H", uc.mem_read(ASP, 2))[0]
    ck(err is None and asp == 0x0100, "R10 item 0x0200 is out of the dispatcher's range: silent, "
       "field stays 0x100", "err=%s %04X" % (err, asp))

    # R11 the restore really goes back (same recipe, the old value)
    uc = boot_real()
    run(uc, 0, 0x0C, 0x0200, 2, PG0)
    mid = struct.unpack("<H", uc.mem_read(ASP, 2))[0]
    run(uc, 0, 0x0C, 0x0100, 2, PG0)
    back = struct.unpack("<H", uc.mem_read(ASP, 2))[0]
    ck(mid == 0x0200 and back == 0x0100,
       "R11 writing 0x100 back with the same recipe restores 0x0613811C to 0x100",
       "%04X -> %04X" % (mid, back))


# ===========================================================================
# main
# ===========================================================================
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NAVSET.BIN"))
    a = ap.parse_args()
    binp = Path(a.bin).read_bytes()
    gx = gxrm_blocks(GXRM)
    tpl = PROG.read_bytes()[TPL_OFF:TPL_OFF + TPL_LEN]
    planted_g = dict(gx)
    print("test_navset_unicorn: payload %s (%d B), %d GXRM blocks, template %d B"
          % (Path(a.bin).name, len(binp), len(gx), len(tpl)))

    # ------------------------------------------------------------------ N0 image
    print("\nN0 the image")
    ck(binp[:4] == b"GXLD", "N0.1 GXLD header")
    ck(struct.unpack_from("<I", binp, 4)[0] == len(binp), "N0.2 size word == file length")
    for t in (b"[set] l2read item=", b"[set] l2write item=", b"[set] l2back item=",
              b"[set] l2restore item=", b"[set] l2ok=", b"[set] done=1"):
        ck(t in binp, "N0.3 token %r" % t.decode("latin-1"))
    for w in (0x0480A442, 0x03E9F098, 0x03E9F0C8):
        ck(struct.pack("<I", w) not in binp, "N0.4 display constant %08X absent" % w)

    cfg0 = b"# navset read-only\nPROBE=1\nSETTLE=0\n"
    cfg1 = b"# navset closed loop\nPROBE=1\nL2SET=1\nSETTLE=0\n"

    # ------------------------------------------------------------------ N1 default: read-only
    print("\nN1 L2SET absent (default 0)")
    m = boot(binp, cfg0, gx, tpl)
    txt = logtext(m)
    ck(len(m.calls) == 3, "N1.1 exactly three dispatcher calls (the three reads)", str(m.calls))
    ck(all(c[0] == 0 for c in m.calls), "N1.2 every call is level 0", str([c[0] for c in m.calls]))
    ck(m.level1 == 0 and m.level2 == 0, "N1.3 ZERO level-1 and level-2 calls", (m.level1, m.level2))
    ck(all(c[1] == 0 and c[4] == PG0 and c[3] == 0 for c in m.calls),
       "N1.4 every read presents page 0, table 0x05EB08E0, value 0", str(m.calls))
    ck(len(lines_with(txt, "[set] rd ")) == 3, "N1.5 three [set] rd lines")
    ck(all("level=1" in ln for ln in lines_with(txt, "[set] rd ")),
       "N1.6 each level-0 read returns with G_LEVEL=1")
    ck("valnz=0" in txt, "N1.7 the log states valnz=0 (level 0 does not fill G_VAL)")
    ck(any("l2 off=1" in ln for ln in txt.splitlines()), "N1.8 [set] l2 off=1 is logged")
    ck("[set] l2write" not in txt, "N1.9 no l2write line")
    ck(m.rd(G_BLOCK, G_SAVE) == m.gb0, "N1.10 G_BLOCK is back to the pre-run bytes")
    ck(any("gblock_restore ok=1" in ln for ln in txt.splitlines()),
       "N1.11 gblock_restore ok=1")
    ck("done=1 l2set=0 l2ok=0" in txt, "N1.12 done=1 l2set=0 l2ok=0")
    ck("logfail=0" in txt and "ovf=0" in txt, "N1.13 logfail=0, ovf=0")
    ck(set(m.files) == {CFG_PATH, LOG_PATH}, "N1.14 only the CFG and the LOG were written",
       str(list(m.files)))
    ck(len(m.log()) > 3000, "N1.15 the log is substantial (%d B)" % len(m.log()))

    # write audit: every payload store is a G_BLOCK poke, in recipe order
    exp = []
    for _ in range(3):
        exp += [(G_PAGE, 1), (G_ITEM, 2), (G_VAL, 2), (G_LEVEL, 1), (G_TBL, 4)]
    exp += [(G_PAGE, 1), (G_ITEM, 2), (G_VAL, 2), (G_LEVEL, 1), (G_TBL, 4)]   # restore_gblock
    got = [(a, s) for a, s, _v in m.writes2]
    ck(got == exp, "N1.16 the camera-side write audit is exactly 4 recipes (3 reads + the G_BLOCK "
       "restore), each page1,item2,value2,level1,table4", str(got[:8]))
    ck(all(G_BLOCK <= a < G_BLOCK + G_SAVE for a, _s, _v in m.writes2),
       "N1.17 every store is inside G_BLOCK..+0x2C")
    ck([v for a, _s, v in m.writes2 if a == G_TBL][:3] == [PG0, PG0, PG0],
       "N1.18 the three READ table pokes are the page 0 ROW TABLE 0x05EB08E0 (not 0x05EB0800)")
    ck([v for a, _s, v in m.writes2 if a == G_LEVEL] == [0, 0, 0, 0],
       "N1.19 level is 0 for the three reads and for the G_BLOCK restore")

    # the dumped G_BLOCK / page table really are the hardware bytes
    pre = read_hex(txt, G_BLOCK, G_SAVE)
    ck(pre == planted(gx, G_BLOCK, G_SAVE), "N1.20 the logged G_BLOCK hex equals the planted dump")
    pg = read_hex(txt, PG0, 0x100)
    ck(pg == planted(gx, PG0, 0x100), "N1.21 the logged page 0 table equals the planted dump")
    rows = lines_with(txt, "[set] row ")
    ck(len(rows) == 32, "N1.22 32 decoded rows", str(len(rows)))
    ck("id=000C st=4 ty=1 sub=05EB0E98 nv=4" in rows[0],
       "N1.23 row 0 decodes as Aspect Ratio (id 0x0C, 4 values)", rows[0] if rows else "")
    rd = lines_with(txt, "[set] rd ")
    items = [field(ln, "item") for ln in rd]
    ck(items == [0x0C, 0x03, 0x0C], "N1.24 the three reads are item 0x0C, 0x03 and row 0's id 0x0C",
       str(items))
    ck(all(field(ln, "item_after") == 0x0C for ln in rd),
       "N1.25 with cursor 0xFFFF every read lands on row 0 (0x0C) -- not on the poked item",
       str([field(ln, "item_after") for ln in rd]))
    ck(all(field(ln, "val") == 0 for ln in rd),
       "N1.26 G_VAL stays 0 after every level-0 call (the corrected read semantics)")
    ck(m.asp() == 0x0100, "N1.27 the Aspect Ratio field was never written (still 0x100)")
    (HERE / "out").mkdir(exist_ok=True)
    (HERE / "out" / "navset-readonly-unicorn.log").write_bytes(m.log())   # evidence for the report

    # ------------------------------------------------------------------ N2 L2SET=0 explicitly
    print("\nN2 L2SET=0 card")
    m = boot(binp, b"PROBE=1\nL2SET=0\nSETTLE=0\n", gx, tpl)
    txt = logtext(m)
    ck(m.level2 == 0 and m.level1 == 0, "N2.1 zero level-1/level-2 calls")
    ck("cfgfile=1" in txt, "N2.2 cfgfile=1 (NAVSET.CFG read)")
    ck("l2set=0" in lines_with(txt, "[set] cfg=")[0], "N2.3 the header says l2set=0")
    ck("l2 off=1" in txt and "[set] l2write" not in txt, "N2.4 l2 off=1 and no l2write")
    ck("done=1 l2set=0 l2ok=0" in txt, "N2.5 done=1 l2set=0 l2ok=0")

    # ------------------------------------------------------------------ N3 the read semantics
    print("\nN3 the level-0 read semantics (G_ITEM follows the cursor, G_VAL is not touched)")
    m = boot(binp, cfg0, gx, tpl, cursor=0x0019)
    txt = logtext(m)
    rd = lines_with(txt, "[set] rd ")
    ck(all(field(ln, "item_after") == 0x0019 for ln in rd),
       "N3.1 cursor 0x0019 -> every read lands on item 0x0019",
       str([field(ln, "item_after") for ln in rd]))
    ck(all(field(ln, "val") == 0 for ln in rd), "N3.2 G_VAL is still untouched (0)")
    ck(m.writes2 and [v for a, _s, v in m.writes2 if a == G_LEVEL] == [0, 0, 0, 0],
       "N3.3 the payload always pokes level=0 for the reads (and for the restore)")

    # ------------------------------------------------------------------ N4 happy closed loop
    print("\nN4 L2SET=1: read v0 -> write v1 -> read back -> restore")
    gb_start = {"page": 0, "item": 0x0002, "value": 0x1234, "level": 0, "table": PG0}
    m = boot(binp, cfg1, gx, tpl, gblock=gb_start)
    txt = logtext(m)
    lev = [c[0] for c in m.calls]
    ck(lev == [0, 0, 0, 2, 0, 2], "N4.1 call sequence is read x3, write v1, level-0 re-read, restore",
       str(lev))
    ck(m.level2 == 2, "N4.2 exactly two level-2 calls (write + restore)", str(m.level2))
    ck("l2read item=000C v0=0100" in txt, "N4.3 [set] l2read item=000C v0=0100")
    ck("l2write item=000C v1=0200" in txt, "N4.4 [set] l2write item=000C v1=0200")
    ck("l2back item=000C v1p=0200" in txt and "take=1" in lines_with(txt, "[set] l2back")[0],
       "N4.5 [set] l2back v1p=0200 take=1")
    ck("l2restore item=000C v0p=0100 try=1 ok=1" in txt, "N4.6 [set] l2restore v0p=0100 try=1 ok=1")
    ck("l2ok=1" in txt, "N4.7 [set] l2ok=1")
    ck(m.asp() == 0x0100, "N4.8 the camera-side field is back to 0x100", hex(m.asp()))
    ck(m.rd(G_BLOCK, G_SAVE) == m.gb0, "N4.9 G_BLOCK is back to the pre-run bytes (page/item/...)" )
    ck(m.commits == [(0x0C, 0x0200), (0x0C, 0x0100)],
       "N4.10 the mock saw the commit and the restore", str(m.commits))
    writes = [v for a, _s, v in m.writes2 if a == G_LEVEL]
    ck(writes == [0, 0, 0, 2, 0, 2, 0],
       "N4.11 the camera-side level history is 0,0,0,2,0,2,0 (reads, write, re-read, restore, "
       "G_BLOCK restore)", str(writes))
    ck([c[4] for c in m.calls if c[0] == 2] == [PG0, PG0],
       "N4.12 every level-2 call presents the ROW TABLE 0x05EB08E0")
    ck([c[3] for c in m.calls if c[0] == 2] == [0x0200, 0x0100],
       "N4.13 the level-2 values are v1 then v0")
    ck(all(c[2] == 0x0C for c in m.calls if c[0] == 2),
       "N4.14 every level-2 call presents item 0x0C")
    ck(any("gblock_restore ok=1" in ln for ln in txt.splitlines()), "N4.15 gblock_restore ok=1")
    (HERE / "out").mkdir(exist_ok=True)
    (HERE / "out" / "navset-loop-unicorn.log").write_bytes(m.log())       # evidence for the report

    # v1 is picked from the table, not hard-coded: with v0=0x300 it must be 0x100
    m = boot(binp, cfg1, gx, tpl, mirror=0x0300)
    txt = logtext(m)
    ck("l2read item=000C v0=0300" in txt, "N4.16 with v0=0x300 the read reports v0=0300")
    ck("l2write item=000C v1=0100" in txt, "N4.17 v1 is picked from the value table: 0x100 "
       "(the first state-4 value != v0), not hard-coded")
    ck("l2back item=000C v1p=0100" in txt and "take=1" in lines_with(txt, "[set] l2back")[0],
       "N4.18 the read-back shows 0x100 take=1")
    ck("l2restore item=000C v0p=0300 try=1 ok=1" in txt and "l2ok=1" in txt,
       "N4.19 restore puts 0x300 back and l2ok=1")

    # ------------------------------------------------------------------ N5 silent reject
    print("\nN5 L2SET=1 but the commit is silently refused (accept=False)")
    m = boot(binp, cfg1, gx, tpl, accept=False)
    txt = logtext(m)
    ck(m.level2 == 2, "N5.1 the payload still makes both level-2 calls (write + restore)", m.level2)
    ck("l2back item=000C v1p=0100" in txt and "take=0" in lines_with(txt, "[set] l2back")[0],
       "N5.2 l2back v1p=0100 take=0 (nothing changed)")
    ck("l2restore item=000C v0p=0100 try=1 ok=1" in txt, "N5.3 the restore still runs and is ok")
    ck("l2ok=0" in txt, "N5.4 l2ok=0")
    ck("done=1 l2set=1 l2ok=0" in txt, "N5.5 the flight walks to done=1")
    ck(m.asp() == 0x0100, "N5.6 the field never moved")

    # ------------------------------------------------------------------ N6 v0 gate
    print("\nN6 L2SET=1 but mirror+0x48C is not a legal state-4 value")
    m = boot(binp, cfg1, gx, tpl, mirror=0x0999)
    txt = logtext(m)
    ck(m.calls and all(c[0] == 0 for c in m.calls), "N6.1 only the three level-0 reads happen",
       str([c[0] for c in m.calls]))
    ck(m.level2 == 0, "N6.2 ZERO level-2 calls", m.level2)
    ck("reason=v0_not_state4" in txt, "N6.3 [set] l2 skip reason=v0_not_state4")
    ck("l2ok=0" in txt, "N6.4 l2ok=0")
    ck(m.asp() == 0x0999, "N6.5 the field was not touched")
    ck(m.rd(G_BLOCK, G_SAVE) == m.gb0, "N6.6 G_BLOCK restored")

    # ------------------------------------------------------------------ N7 row gate
    print("\nN7 L2SET=1 but row 0x0C is not state 4")
    m = boot(binp, cfg1, gx, tpl, page0_overrides={(0, "state"): 2})
    txt = logtext(m)
    ck(m.level2 == 0, "N7.1 ZERO level-2 calls", m.level2)
    ck("reason=row_state" in txt, "N7.2 [set] l2 skip reason=row_state")
    ck("l2ok=0" in txt, "N7.3 l2ok=0")

    # ------------------------------------------------------------------ N8 identity gate
    print("\nN8 the dispatcher prologue does not match")
    m = boot(binp, cfg1, gx, tpl, prologue=0x00000000)
    txt = logtext(m)
    ck(len(m.calls) == 0, "N8.1 NO dispatcher call at all", str(m.calls))
    ck("match=0" in lines_with(txt, "[set] gate dispatch=")[0], "N8.2 gate match=0")
    ck(not lines_with(txt, "[set] rd "), "N8.3 no read is attempted")
    ck("why=0x31" in txt, "N8.4 why=0x31")
    ck("done=1" in txt, "N8.5 done=1")
    ck(m.rd(G_BLOCK, G_SAVE) == m.gb0, "N8.6 G_BLOCK untouched")

    # ------------------------------------------------------------------ N9 restore retry
    print("\nN9 restore retried once (the first restore is swallowed)")
    m = boot(binp, cfg1, gx, tpl, ignore_restore_once=True)
    txt = logtext(m)
    ck(m.level2 == 3, "N9.1 three level-2 calls (write, restore, retry)", m.level2)
    rst = lines_with(txt, "[set] l2restore item=")
    ck(len(rst) == 2, "N9.2 two l2restore lines (each attempt is logged)", str(rst))
    ck("try=1 ok=0" in rst[0], "N9.3 first restore try=1 ok=0", rst[0])
    ck("try=2 ok=1" in rst[1], "N9.4 retry try=2 ok=1", rst[1])
    ck(m.asp() == 0x0100, "N9.5 the field is back to 0x100")
    ck("l2ok=1" in txt, "N9.6 l2ok=1 (the write was accepted and the value restored)")

    # ------------------------------------------------------------------ N10 restore fails twice
    print("\nN10 restore fails twice (both restores swallowed)")
    m = boot(binp, cfg1, gx, tpl, ignore_all_restores=True)
    txt = logtext(m)
    ck(m.level2 == 3, "N10.1 three level-2 calls", m.level2)
    rst = lines_with(txt, "[set] l2restore item=")
    ck("try=2 ok=0" in rst[-1], "N10.2 the retry also fails: try=2 ok=0", rst[-1])
    ck("l2ok=0" in txt, "N10.3 l2ok=0")
    ck(m.asp() == 0x0200, "N10.4 the changed value 0x200 is still there -- and logged")
    ck("done=1 l2set=1 l2ok=0" in txt, "N10.5 the flight still ends with done=1")
    ck(any("gblock_restore ok=1" in ln for ln in txt.splitlines()), "N10.6 G_BLOCK restored anyway")

    # ------------------------------------------------------------------ N11 cfg fallback / no cfg
    print("\nN11 config fallback and default")
    m = NavMachine(binp, None, gx, tpl)
    m.files[CFG_ALT] = bytearray(b"PROBE=1\nSETTLE=0\n")     # only the navprobe name on the card
    m.entry()
    txt = logtext(m)
    ck(m.error is None, "N11.1 no fault")
    ck("cfgfile=2" in txt, "N11.2 cfgfile=2 (NOVAHOLD.CFG fallback)")
    ck(m.level2 == 0, "N11.3 an old card config leaves L2SET at 0: no level-2 call")
    m = boot(binp, None, gx, tpl)
    txt = logtext(m)
    ck("cfgfile=0" in txt and "l2set=0" in txt, "N11.4 no CFG at all: cfgfile=0 and L2SET=0")
    ck(m.level2 == 0, "N11.5 no CFG -> no level-2 call")

    # ------------------------------------------------------------------ N12 determinism
    print("\nN12 determinism")
    m1 = boot(binp, cfg1, gx, tpl)
    m2 = boot(binp, cfg1, gx, tpl)
    ck(m1.log() == m2.log(), "N12.1 two identical boots produce identical logs")
    ck([c[0] for c in m1.calls] == [c[0] for c in m2.calls], "N12.2 and identical call sequences")

    # ------------------------------------------------------------------ N13 the whole audit
    print("\nN13 camera-side write audit for the closed loop")
    gb_start = {"page": 0, "item": 0x0002, "value": 0x1234, "level": 0, "table": PG0}
    m = boot(binp, cfg1, gx, tpl, gblock=gb_start)
    exp = []
    for _ in range(3):
        exp += [(G_PAGE, 1), (G_ITEM, 2), (G_VAL, 2), (G_LEVEL, 1), (G_TBL, 4)]
    exp += [(G_PAGE, 1), (G_ITEM, 2), (G_VAL, 2), (G_LEVEL, 1), (G_TBL, 4)]   # v1
    exp += [(G_PAGE, 1), (G_ITEM, 2), (G_VAL, 2), (G_LEVEL, 1), (G_TBL, 4)]   # level-0 re-read
    exp += [(G_PAGE, 1), (G_ITEM, 2), (G_VAL, 2), (G_LEVEL, 1), (G_TBL, 4)]   # restore v0
    exp += [(G_PAGE, 1), (G_ITEM, 2), (G_VAL, 2), (G_LEVEL, 1), (G_TBL, 4)]   # G_BLOCK restore
    got = [(a, s) for a, s, _v in m.writes2]
    ck(got == exp, "N13.1 seven recipes, each exactly page1,item2,value2,level1,table4",
       "%d vs %d" % (len(got), len(exp)))
    ck([v for a, _s, v in m.writes2 if a == G_TBL] == [PG0] * 7,
       "N13.2 all seven table pokes are the row table (the restore uses the saved page-0 row table)")
    ck([v for a, _s, v in m.writes2 if a == G_LEVEL] == [0, 0, 0, 2, 0, 2, 0],
       "N13.3 level history: level 2 only for the two commits")
    ck([v for a, _s, v in m.writes2 if a == G_VAL] == [0, 0, 0, 0x0200, 0, 0x0100, 0x1234],
       "N13.4 value history: 0 for reads, 0x200 for the write, 0x100 for the restore, 0x1234 back")
    ck(all(G_BLOCK <= a < G_BLOCK + G_SAVE for a, _s, _v in m.writes2),
       "N13.5 every store is inside G_BLOCK..+0x2C")
    ck(len(m.writes2) == 35, "N13.6 35 stores in total (7 recipes x 5)", len(m.writes2))

    # ------------------------------------------------------------------ N14 page-0 terminator gate
    print("\nN14 the page-0 table has no 0xFFFF terminator")
    m = boot(binp, cfg1, gx, tpl, terminator_bad=True)
    txt = logtext(m)
    ck(len(m.calls) == 0, "N14.1 NO dispatcher call (the table is not the one the model describes)",
       str(m.calls))
    ck("page0_done rows=32 term=0" in txt, "N14.2 page0_done reports term=0")
    ck(not lines_with(txt, "[set] rd "), "N14.3 no read is attempted")
    ck("why=0x35" in txt, "N14.4 why=0x35 (WHY_NODATA)")
    ck("done=1" in txt and m.rd(G_BLOCK, G_SAVE) == m.gb0,
       "N14.5 done=1 and G_BLOCK untouched")

    # ------------------------------------------------------------------ R real firmware
    real_dispatcher_tests()

    print("\ntest_navset_unicorn: %d passed, %d failed" % (PASS, FAIL))
    if FAILS:
        print("failed: " + ", ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
