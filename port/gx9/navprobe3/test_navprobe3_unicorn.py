#!/usr/bin/env python3
"""test_navprobe3_unicorn.py -- run the REAL payload (out/GX9LDR_NAVPROBE3.BIN) under unicorn
against the REAL GX9 firmware bytes and the REAL hardware RAM dump, and prove the v3 contract.

  N0  the image: GXLD header, entry at 0x00A13008, the 2-byte store helper, the list address, the
      page-0x15 view, the call edge, the log tokens, and the ABSENCE of the stub-slot constants
      (0x03E9F098 / 0x03E9F0C8) and of v2's 8-byte row writer.
  N1  MYMENU=0 (the default): the read-only block reads the list (23 x FFFF), page 0x15 (23 zero
      slots + the live F7 row), the G_BLOCK twin and the call edge BEFORE anything else; three
      samples at 3000/4000/5000 ms; nine blocks byte-identical to the hardware dump; the template
      comparisons exactly as the offline analysis says; **ZERO writes anywhere in the firmware
      window**; no mymenu_write line at all.
  N2  DUMPMENU=0: no samples, but the read-only block still runs and nothing is written.
  N3  MYMENU=1 REVERT=0: exactly ONE 2-byte store at 0x0613B9F4 value 0x0019, in the early phase;
      never a write to 0x05EB9660; the 500 ms re-check passes; the item stays.
  N4  MYMENU=1 REVERT=1: 2 stores (write + 0xFFFF), the list is back to FFFF, revert=ok.
  N5  the empty-list gate: a list whose head is not FFFF is refused (0x41) with zero writes; a list
      whose head is FFFF but a later item is not is refused too.  The early refusal DEFERS and the
      payload retries once after the dump (two refusal lines).
  N6  the source gate: page 0 no longer carries id 0x0019 -> refused (0x42) with zero writes.
  N7  the persistence gate: a patch word alive at the funnel -> refused (0x47) with zero writes.
  N8  the firmware rebuilds My Menu slot 0 within the 500 ms window -> the payload logs
      mymenu_slot=0019 state=4 type=1 sub=05EB5240, and the post view carries the real row.
  N9  the list is put back to FFFF before the 500 ms re-check -> mymenu_reset=1, ONE re-write, and
      the final item is 0x0019 again (3 stores in total).
  N10 somebody replaces the item with a foreign id -> mymenu_reset=0 ok=0, no re-write, and the
      revert REFUSES (0x45) instead of clobbering the foreign value.
  N11 the user opens the menu during the late watch -> the slot watchdog catches it (size-2 poll)
      and mymenu_slot is logged with at=watch.
  N12 MYMENU=1 DUMPMENU=0: the experiment still runs (write + re-check + revert), no samples.
  N13 WATCH=0 disables the wait but not the final list/slot read.
  N14 the call edge no longer matches the image: logged ok=0, not fatal, nothing written.
  N15 determinism: two identical boots produce identical logs.
  N16 HOLD is a real budget; SCANLO/SCANHI narrow the walk (the v1 read-only contract survives).
  N17 both shipped card CFGs (安全 = MYMENU=0, 我的菜单 = MYMENU=1 REVERT=1) parse and do what
      they say.

usage: python port/gx9/navprobe3/test_navprobe3_unicorn.py [--bin out/GX9LDR_NAVPROBE3.BIN]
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
sys.path.insert(0, str(HERE.parent / "novahold"))        # the proven harness (read-only import)
sys.path.insert(0, str(HERE))
import test_novahold_unicorn as H                        # noqa: E402
import parse_dump as P                                   # noqa: E402
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE   # noqa: E402

PASS = 0
FAIL = 0
FAILS: list[str] = []

GXRM = ROOT / "out" / "ramdump" / "GX9RAM.BIN"
PROG = ROOT / "out" / "gx9_dec" / "03_program.bin"
PROG_BASE = 0x03E80000
TPL_ADDR, TPL_OFF, TPL_LEN = 0x0472E69C, 0x0472E69C - 0x03E80000, 0x28D7C

MENU_LO, MENU_HI = 0x05EB0000, 0x05F00000
MYM, MYM_LEN, MYM_VIEW = 0x05EB9660, 0x100, 0xC0
MYL, MYL_BYTES = 0x0613B9F4, 0x2E
MYL_LINE = 0x0613B9C0
GB, GB_LEN = 0x0613B0E0, 0x2C
BLD, BLD_N = 0x0413E9D2, 6
BLD_WANT = bytes([0x01, 0x20, 0xF9, 0xF7, 0x7A, 0xFE])
P0TAB = 0x05EB08E0
SRC_ROW = 0x05EB0928            # page 0 row 9: 19 00 04 01 40 52 EB 05
REAL_ROW = bytes([0x19, 0x00, 0x04, 0x01, 0x40, 0x52, 0xEB, 0x05])
MRS = 0x0413E53A
PRE_SITES = [(0x0480A442, "funnel"), (0x041B4EE4, "publisher"),
             (0x0407F9AA, "applier"), (0x041B5C2C, "key")]
PRE_ORIG = {0x0480A442: 0xB5704A40, 0x041B4EE4: 0xB085B530,
            0x0407F9AA: 0xB0CEB510, 0x041B5C2C: 0xFA90F7FF}
PRE_PATCH = {0x0480A442: 0x9E29F694, 0x041B4EE4: 0x47702001,
             0x0407F9AA: 0xBB8DF61F, 0x041B5C2C: 0xBA5AF4E9}
FW_WIN = (0x03E00000, 0x0A000000)
FUNNEL, STUB_SLOT, STUB_VIS = 0x0480A442, 0x03E9F098, 0x03E9F0C8

CFG_SAFE = b"PROBE=1\nDUMPMENU=1\nHOOK=1\nDRAW=0\nINTACT=0\nREPAIR=0\nFRAMES=300\nHOLD=8000\n"
# the MYMENU scenarios are not about the 6 MiB scan: they use the shipped cards' narrow window
# (0x06130000..0x06140000, the range with hardware read-back evidence), which keeps the suite fast.
NARROW = b"SCANLO=0x06130000\nSCANHI=0x06140000\n"
CFG_MY0 = b"PROBE=1\nHOLD=8000\nMYMENU=1\nREVERT=0\n" + NARROW
CFG_MY1 = b"PROBE=1\nHOLD=8000\nMYMENU=1\nREVERT=1\n" + NARROW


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


def lines(log, prefix: str) -> list[str]:
    if isinstance(log, bytes):
        log = log.decode("latin-1")
    return [ln for ln in log.splitlines() if ln.startswith(prefix)]


def one(log, prefix: str) -> str:
    got = lines(log, prefix)
    return got[0] if got else ""


def planted_bytes(blocks, addr, ln):
    for base, data in blocks:
        if base <= addr and addr + ln <= base + len(data):
            return data[addr - base:addr - base + ln]
    return None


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


def items(line: str) -> list[int]:
    """'[probe] mylist=0019/FFFF/... (23)' -> the 23 u16 items."""
    body = line.split("=", 1)[1].split(" (", 1)[0]
    return [int(t, 16) for t in body.split("/")]


class ProbeMachine3(H.Machine):
    """The base firmware harness + the menu/data windows + a write audit + firmware simulation."""

    def __init__(self, payload, cfg, gxrm, tpl, mode=None):
        super().__init__(payload, cfg)
        uc = self.uc
        uc.mem_map(0x05E00000, 0x00100000)
        uc.mem_write(0x05E00000, bytes(0x100000))
        uc.mem_map(0x06000000, 0x00400000)
        uc.mem_write(0x06000000, bytes(0x400000))
        for base, data in gxrm:
            uc.mem_write(base, data)
        uc.mem_write(TPL_ADDR, tpl)
        self.prog = PROG.read_bytes()
        for a in (0x041B4EE4, 0x0407F9AA, 0x041B5C2C, MRS):
            uc.mem_write(a, self.prog[a - PROG_BASE:a - PROG_BASE + 4])
        uc.mem_write(BLD, self.prog[BLD - PROG_BASE:BLD - PROG_BASE + BLD_N])
        self.writes = []                    # (addr, size, value) in the firmware window
        self.reads = {"funnel": 0, "publisher": 0, "applier": 0, "key": 0, "menu": 0,
                      "mym": 0, "myl": 0, "bld": 0}
        self.mode = mode                    # None | 'rebuild' | 'rebuild_late' | 'reset' | 'foreign'
        self.my_written = 0
        self.nr_mym = 0
        self.nr_myl = 0
        self.sim = []                       # what the simulated firmware did
        uc.hook_add(UC_HOOK_MEM_WRITE, self._on_write, begin=FW_WIN[0], end=FW_WIN[1] - 1)
        for addr in PRE_ORIG:
            uc.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=addr, end=addr + 3)
        uc.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=MENU_LO, end=MENU_LO + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=MYM, end=MYM + MYM_LEN - 1)
        uc.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=MYL, end=MYL + 0x2F)
        uc.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=BLD, end=BLD + BLD_N - 1)

    # ---------------------------------------------------------------- hooks
    def _on_write(self, uc, access, addr, size, value, user):
        if FW_WIN[0] <= addr < FW_WIN[1]:
            self.writes.append((addr, size, value))
            if MYL <= addr < MYL + 2:
                self.my_written += 1

    def _on_read(self, uc, access, addr, size, value, user):
        for a, name in PRE_SITES:
            if a <= addr <= a + 3:
                self.reads[name] += 1
                return
        if BLD <= addr < BLD + BLD_N:
            self.reads["bld"] += 1
            return
        if MYL <= addr < MYL + 0x30:
            self.reads["myl"] += 1
            self._sim_myl(uc, size)
            return
        if MYM <= addr < MYM + MYM_LEN:
            self.reads["mym"] += 1
            self._sim_mym(uc, addr, size)
            return
        if MENU_LO <= addr <= MENU_LO + 0xFFF:
            self.reads["menu"] += 1

    def _sim_myl(self, uc, size):
        """The camera resets the list to empty / a foreign value between our write and the check.
        Only the RE-CHECK's 4-byte grab triggers it: mymenu_put's own 16-bit read-back must see
        what we wrote, or the payload would rightly refuse with 0x44."""
        if not self.my_written or size != 4:
            return
        self.nr_myl += 1
        if self.nr_myl != 1:
            return
        if self.mode == "reset":
            uc.mem_write(MYL, struct.pack("<H", 0xFFFF))
            self.sim.append(("reset_list", 0xFFFF))
        elif self.mode == "foreign":
            uc.mem_write(MYL, struct.pack("<H", 0x0042))
            self.sim.append(("foreign_list", 0x0042))

    def _sim_mym(self, uc, addr, size):
        """The firmware's builder copies the REAL page-0 row into My Menu slot 0."""
        if self.mode == "foreign_late" and self.my_written and size == 2 and addr == MYM:
            self.nr_mym += 1
            if self.nr_mym == 1:
                uc.mem_write(MYL, struct.pack("<H", 0x0042))
                self.sim.append(("foreign_list", 0x0042))
            return
        if not self.my_written or self.mode not in ("rebuild", "rebuild_late"):
            return
        if self.mode == "rebuild":
            # the 500 ms re-check reads slot 0 one byte at a time
            if size != 1 or addr != MYM:
                return
        else:
            # the late watch polls with one 16-bit read
            if size != 2 or addr != MYM:
                return
        self.nr_mym += 1
        if self.nr_mym != 1:
            return
        uc.mem_write(MYM, REAL_ROW)
        self.sim.append(("rebuild_slot0", REAL_ROW.hex()))

    # ---------------------------------------------------------------- inspection
    def mem(self, addr, n):
        return bytes(self.uc.mem_read(addr, n))

    def item0(self):
        return struct.unpack("<H", self.mem(MYL, 2))[0]

    def slot0(self):
        return self.mem(MYM, 8)

    def plant(self, addr, value, size=4):
        fmt = {1: "<B", 2: "<H", 4: "<I"}[size]
        self.uc.mem_write(addr, struct.pack(fmt, value))

    def plant_row(self, addr, row: bytes):
        self.uc.mem_write(addr, row)


def boot(payload, cfg, gxrm, tpl, **kw):
    m = ProbeMachine3(payload, cfg, gxrm, tpl, **kw)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def ref_scan(mem_all, lo, hi, item_max=0x200, level_max=3, tbl_lo=0x05EB0000,
             tbl_hi=0x05EC0000, segs=None):
    """The payload's G_BLOCK rule (probe.h), applied segment by segment exactly as the payload."""
    found = {}
    for s_lo, s_hi in (segs or [(0x06130000, 0x06140000), (0x05E00000, 0x05EB0000),
                                (0x05F00000, 0x06130000), (0x06140000, 0x06400000),
                                (0x05EB0000, 0x05F00000)]):
        s_lo = max(s_lo, lo)
        s_hi = min(s_hi, hi)
        if s_lo >= s_hi:
            continue
        s_lo = (s_lo + 3) & ~3
        for a in range(s_lo, s_hi - 0x28 + 1, 4):
            o = a - 0x05E00000
            page, item = struct.unpack_from("<HH", mem_all, o)
            if page != 0 or item >= item_max:
                continue
            if mem_all[o + 0x0A] > level_max:
                continue
            tbl = struct.unpack_from("<I", mem_all, o + 0x0C)[0]
            if not (tbl_lo <= tbl < tbl_hi):
                continue
            found[a] = (page, item, struct.unpack_from("<H", mem_all, o + 4)[0],
                        mem_all[o + 0x0A], tbl)
    return found


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NAVPROBE3.BIN"))
    a = ap.parse_args()
    binp = Path(a.bin).read_bytes()
    gxrm = gxrm_blocks(GXRM)
    tpl = PROG.read_bytes()[TPL_OFF:TPL_OFF + TPL_LEN]
    print("test_navprobe3_unicorn: payload %s (%d B), %d GXRM blocks, template %d B"
          % (Path(a.bin).name, len(binp), len(gxrm), len(tpl)))

    # ------------------------------------------------------------------ N0 the image
    print("\nN0 the image")
    ck(binp[:4] == b"GXLD", "N0.1 GXLD header")
    ck(struct.unpack_from("<I", binp, 4)[0] == len(binp), "N0.2 the size word equals the length")
    for word, name in ((MYM, "page 0x15"), (P0TAB, "page 0's table")):
        ck(struct.pack("<I", word) in binp,
           "N0.3 %08X (%s) is materialised" % (word, name))
    # 0x0613B9F4 / 0x0613B0E0 are built with movw/movt (no 32-bit literal): N1.14/N1.18 prove the
    # payload really reads them, and check_navprobe3.py D1 asserts the two half-words in the disasm.
    for word, name in ((STUB_SLOT, "the near-stub slot"), (STUB_VIS, "the OSDOFF trampoline")):
        ck(struct.pack("<I", word) not in binp,
           "N0.4 the stub constant %08X (%s) is NOT in the image" % (word, name))
    for tok in (b"[probe] mylist=", b"[probe] p15=", b"[probe] mymenu_write addr=",
                b"[probe] mymenu_recheck list=", b"[probe] mymenu_slot=", BLD_WANT):
        ck(tok in binp, "N0.5 %s is in the image" % tok[:26].hex())

    # ------------------------------------------------------------------ N1 MYMENU=0
    print("\nN1 MYMENU=0 (the default): read-only, the new evidence first, zero writes")
    m = boot(binp, CFG_SAFE, gxrm, tpl)
    log = m.log()
    (HERE / "out").mkdir(exist_ok=True)
    (HERE / "out" / "navprobe3-unicorn.log").write_bytes(log)
    d = P.parse_log(log.decode("latin-1"), path="unicorn")
    ck(set(m.files) == {H.CFG_PATH, H.LOG_PATH}, "N1.1 only the log file was written",
       str(list(m.files)))
    ck(bytes(m.files[H.CFG_PATH]) == CFG_SAFE, "N1.2 the CFG file is untouched")
    ck(m.writes == [], "N1.3 ZERO writes in the firmware window", str(m.writes[:4]))
    ck(not lines(log, "[probe] mymenu_write"), "N1.4 MYMENU=0 leaves no mymenu_write line")
    ck(m.reads["funnel"] == 1, "N1.5 the funnel is READ once (presit) and never executed",
       str(m.reads))
    ck(m.reads["publisher"] == 1 and m.reads["applier"] == 1 and m.reads["key"] == 1,
       "N1.6 the other three persistence sites are read exactly once", str(m.reads))
    want_pre = ("presit=0480A442:404A70B5,041B4EE4:30B585B0,0407F9AA:10B5CEB0,"
                "041B5C2C:FFF790FA")
    ck(want_pre in log.decode("latin-1"), "N1.7 the four sites read back as their ORIG words",
       one(log, "[probe] presit="))
    ck("presitcode=0480A442:0,041B4EE4:0,0407F9AA:0,041B5C2C:0" in log.decode("latin-1"),
       "N1.8 every persistence site classifies as 0 (clean)")
    ck("presit_clean=1 prev=0" in log.decode("latin-1"), "N1.9 presit_clean=1 prev=0")
    ck("mrs=0413E53A:70B5F2F7 orig=70B5F2F7 ok=1" in log.decode("latin-1"),
       "N1.10 MenuRefreshStates still matches the image (ok=1)")
    ck("mybuild=0413E9D2:0120F9F77AFE orig=0120F9F77AFE ok=1" in log.decode("latin-1"),
       "N1.11 the rebuild call edge still reads movs r0,#1; bl 0x041386CC",
       one(log, "[probe] mybuild="))
    ck(m.reads["myl"] >= 1 and m.reads["mym"] >= 1 and m.reads["bld"] == BLD_N,
       "N1.12 the list, page 0x15 and the 6 call-edge bytes were really READ", str(m.reads))
    myl = one(log, "[probe] mylist=")
    ck(len(items(myl)) == 23 and set(items(myl)) == {0xFFFF},
       "N1.13 mylist has 23 items, all 0xFFFF (the hardware dump's empty list)", myl[:60])
    ck(planted_bytes(gxrm, MYL, MYL_BYTES) is not None
       and d.named.get("mylist") == planted_bytes(gxrm, MYL, MYL_BYTES),
       "N1.14 the mylist byte view equals the planted hardware dump")
    pre = d.named.get("p15v_pre")
    ck(pre is not None and pre == planted_bytes(gxrm, MYM, MYM_VIEW),
       "N1.15 p15v_pre (0xC0) equals the planted page 0x15",
       pre.hex()[:24] if pre else "missing")
    if pre:
        ck(pre[0xB8:0xC0] == b"\xF7\x00\x04\x01\x00\x00\x00\x00",
           "N1.16 the live 0xF7 row is present at row 23 (+0xB8)", pre[0xB8:0xC0].hex(" "))
        ck(all(pre[i] == 0 for i in range(0xB8)), "N1.17 the 23 slots are all zero")
    gb = d.named.get("gblock")
    ck(gb is not None and gb == planted_bytes(gxrm, GB, GB_LEN),
       "N1.18 the G_BLOCK twin view equals the planted dump")
    ck("page=0000 item=0000 value=0000 level=0 table=00000000" in log.decode("latin-1"),
       "N1.19 the G_BLOCK decode line is there", one(log, "[probe] gblock "))
    idx_ro = [log.find(b"[probe] mylist="), log.find(b"[probe] p15="),
              log.find(b"[probe] gblock "), log.find(b"[probe] sample=1 ")]
    ck(all(0 <= idx_ro[i] < idx_ro[i + 1] for i in range(3)),
       "N1.20 the new read-only block is written BEFORE the first sample", str(idx_ro))
    ck([s["t"] for s in d.samples] == [3000, 4000, 5000],
       "N1.21 three samples at 3000/4000/5000 ms", str(d.samples))
    for name, addr, ln, _off in P.BLOCKS:
        got = P.block_bytes(d, name, addr)   # by NAME: the 0xC0 view precedes the 0x100 dump
        want = planted_bytes(gxrm, addr, ln)
        ck(got is not None and want is not None and got == want,
           "N1.22 %s (%08X): %d B byte-identical to the planted hardware dump"
           % (name, addr, ln), "got %s" % (len(got) if got else None))
    rep = P.analyse(d, tpl)
    win = {w["name"]: w for w in rep["windows"]}
    ck(win["pt0"]["same"] == 1024 and win["pt0"]["diff"] == 0,
       "N1.23 cmp 05EB0800: 1024/1024 against the ROM template")
    ck(win["pt1"]["same"] == 1024 and win["pt1"]["diff"] == 0,
       "N1.24 cmp 05EB2000: 1024/1024 against the ROM template")
    ck(d.cmps[0x05EB0000]["same"] == 1014 and d.cmps[0x05EB0000]["diff"] == 10,
       "N1.25 cmp 05EB0000: the live head differs in 10 of 1024 bytes")
    ck(rep["value_table"] and rep["value_table"]["count"] == 22,
       "N1.26 the value table still decodes to 22 rows")
    mem = m.mem(0x05E00000, 0x600000)
    ref = ref_scan(mem, 0x05E00000, 0x06400000)
    got = {int(x["addr"], 16): x for x in rep["matches"]}
    ck(set(got) == set(ref), "N1.27 the candidate addresses equal the Python re-implementation",
       "payload=%s ref=%s" % (sorted(hex(x) for x in got)[:6], sorted(hex(x) for x in ref)[:6]))
    ck(rep["problems"] == [], "N1.28 no integrity problems in the read-only log",
       str(rep["problems"][:3]))
    ck("done=1" in log.decode("latin-1"), "N1.29 the log ends with done=1")
    ck(len(log) < 0xC000, "N1.30 the log fits the payload's buffer (%d B)" % len(log))

    # ------------------------------------------------------------------ N2 DUMPMENU=0
    print("\nN2 DUMPMENU=0: no samples, but the read-only block still runs")
    m2 = boot(binp, b"PROBE=1\nDUMPMENU=0\n", gxrm, tpl)
    t2 = m2.log().decode("latin-1")
    ck(m2.reads["menu"] == 0, "N2.1 zero reads of the menu block", str(m2.reads["menu"]))
    ck("[probe] mylist=" in t2 and "[probe] p15=" in t2 and "[probe] gblock " in t2,
       "N2.2 the list / page 0x15 / G_BLOCK reads still happen")
    ck("presit=0480A442:404A70B5" in t2 and "skip=1" in t2 and "reason=0x31" in t2,
       "N2.3 the log carries presit and skip=1 reason=0x31")
    ck(m2.writes == [], "N2.4 no writes")

    # ------------------------------------------------------------------ N3 MYMENU=1 REVERT=0
    print("\nN3 MYMENU=1 REVERT=0: exactly one 2-byte store, the item stays")
    m3 = boot(binp, CFG_MY0, gxrm, tpl)
    t3 = m3.log().decode("latin-1")
    (HERE / "out" / "navprobe3-mymenu.log").write_bytes(m3.log())
    ck(m3.writes == [(MYL, 2, 0x0019)],
       "N3.1 exactly ONE write: 2 bytes at 0613B9F4 = 0x0019", str(m3.writes))
    ck(all(abs(addr - MYL) < 0x100 for addr, _s, _v in m3.writes) and
       all(size == 2 for _a, size, _v in m3.writes),
       "N3.2 no write outside the list item, and every write is 16-bit", str(m3.writes))
    ck("mymenu_src id=0019 idx=9 state=4 type=1 sub=05EB5240" in t3,
       "N3.3 the source row is page 0 row 9 = {0019,4,1,05EB5240}", one(t3, "[probe] mymenu_src"))
    ck("mymenu_write addr=0613B9F4 val=0019 readback=0019 ok=1" in t3,
       "N3.4 the write line shows the 2-byte store and its read-back",
       one(t3, "[probe] mymenu_write"))
    ck("mymenu_recheck list=0019/FFFF/" in one(t3, "[probe] mymenu_recheck")
       and "ok=1" in one(t3, "[probe] mymenu_recheck"),
       "N3.5 the 500 ms re-check reads the list back as ours",
       one(t3, "[probe] mymenu_recheck")[:72])
    ck(m3.item0() == 0x0019, "N3.6 the item is 0x0019 after the flight", hex(m3.item0()))
    ck(m3.slot0() == b"\0" * 8, "N3.7 page 0x15 was NEVER written (slot 0 is still zero)")
    ck("mymenu_revert=kept retry=0 readback=0019" in t3,
       "N3.8 REVERT=0 says the item stays", one(t3, "[probe] mymenu_revert"))
    ck("mymenu_writes=1 mymenu_rewrite=0 mymenu_reset=0 mymenu_slot_seen=0" in t3,
       "N3.9 the footer summarises: 1 store, no re-write, no reset",
       one(t3, "[probe] mymenu_writes="))

    # ------------------------------------------------------------------ N4 MYMENU=1 REVERT=1
    print("\nN4 MYMENU=1 REVERT=1: write then FFFF, the list is clean again")
    m4 = boot(binp, CFG_MY1, gxrm, tpl)
    t4 = m4.log().decode("latin-1")
    ck(len(m4.writes) == 2 and m4.writes[0] == (MYL, 2, 0x0019)
       and m4.writes[1] == (MYL, 2, 0xFFFF),
       "N4.1 two stores: 0x0019 then 0xFFFF, both 2 bytes at 0613B9F4", str(m4.writes))
    ck(m4.item0() == 0xFFFF, "N4.2 the list is back to 0xFFFF", hex(m4.item0()))
    ck("mymenu_revert=ok retry=0 readback=FFFF" in t4,
       "N4.3 the revert line says ok with the FFFF read-back", one(t4, "[probe] mymenu_revert"))
    ck("mylist_final=FFFF/FFFF/" in one(t4, "[probe] mylist_final="),
       "N4.4 the final list line is all FFFF", one(t4, "[probe] mylist_final=")[:40])
    ck(m4.slot0() == b"\0" * 8, "N4.5 page 0x15 is untouched")

    # ------------------------------------------------------------------ N5 the list gates
    print("\nN5 the empty-list gate (0x41) and the one deferred retry")
    m5 = ProbeMachine3(binp, CFG_MY1, gxrm, tpl)
    m5.uc.mem_write(MYL, struct.pack("<H", 0x0005))
    m5.entry()
    t5 = m5.log().decode("latin-1")
    ck("mymenu_refuse=0x41 reason=list_head_not_empty" in t5,
       "N5.1 a head item that is not 0xFFFF is refused (0x41)", one(t5, "[probe] mymenu_refuse"))
    ck(m5.writes == [], "N5.2 zero writes", str(m5.writes))
    ck(len(lines(t5, "[probe] mymenu_refuse")) == 2,
       "N5.3 the early refusal DEFERS and the payload retries once after the dump",
       str(lines(t5, "[probe] mymenu_refuse")))
    ck("mymenu_steps" not in t5, "N5.4 (sanity) no watch on a refusal")
    m5b = ProbeMachine3(binp, CFG_MY1, gxrm, tpl)
    m5b.uc.mem_write(MYL + 2 * 5, struct.pack("<H", 0x0002))   # item 5, not item 0
    m5b.entry()
    t5b = m5b.log().decode("latin-1")
    ck("mymenu_refuse=0x41 reason=list_not_empty" in t5b,
       "N5.5 an occupied item AFTER the head is refused too (a user's My Menu is never clobbered)",
       one(t5b, "[probe] mymenu_refuse"))
    ck(m5b.writes == [], "N5.6 zero writes", str(m5b.writes))

    # ------------------------------------------------------------------ N6 source gate
    print("\nN6 the source gate (0x42): id 0x0019 is not in page 0")
    m6 = ProbeMachine3(binp, CFG_MY1, gxrm, tpl)
    m6.uc.mem_write(SRC_ROW, struct.pack("<H", 0x0018))
    m6.entry()
    t6 = m6.log().decode("latin-1")
    ck("mymenu_refuse=0x42 reason=id_0019_absent_from_page0" in t6,
       "N6.1 refused with 0x42", one(t6, "[probe] mymenu_refuse"))
    ck(m6.writes == [] and m6.item0() == 0xFFFF,
       "N6.2 zero writes and the list is untouched", str(m6.writes))

    # ------------------------------------------------------------------ N7 persistence gate
    print("\nN7 the persistence gate (0x47): a patch word is alive at the funnel")
    m7 = ProbeMachine3(binp, CFG_MY1, gxrm, tpl)
    m7.plant(FUNNEL, PRE_PATCH[FUNNEL])
    m7.entry()
    t7 = m7.log().decode("latin-1")
    ck("presit=0480A442:94F6299E" in t7 and "0480A442:1" in one(t7, "[probe] presitcode="),
       "N7.1 the funnel reads as the known patch word and classifies as 1",
       one(t7, "[probe] presitcode="))
    ck("presite site=0480A442 name=swap_funnel val=94F6299E code=1 why=patch_alive" in t7,
       "N7.2 the per-site line says patch_alive")
    ck("mymenu_refuse=0x47 reason=persistence_site_not_clean" in t7,
       "N7.3 MYMENU=1 refuses to install on top (0x47)")
    ck(m7.writes == [] and m7.item0() == 0xFFFF,
       "N7.4 zero writes: the refusal is fail-closed", str(m7.writes))
    ck(len(lines(t7, "[probe] mymenu_refuse")) == 1,
       "N7.5 a permanent refusal is not retried")

    # ------------------------------------------------------------------ N8 the rebuild
    print("\nN8 the firmware rebuilds slot 0 within the 500 ms window -> the success signal")
    m8 = boot(binp, CFG_MY1, gxrm, tpl, mode="rebuild")
    t8 = m8.log().decode("latin-1")
    (HERE / "out" / "navprobe3-rebuild.log").write_bytes(m8.log())
    ck(m8.sim and m8.sim[0][0] == "rebuild_slot0",
       "N8.1 the simulator copied the real row into slot 0", str(m8.sim))
    ck("mymenu_slot=0019 state=4 type=1 sub=05EB5240 at=recheck" in t8,
       "N8.2 the payload logs the STRONGEST signal: id/state/type/sub of the real row",
       one(t8, "[probe] mymenu_slot="))
    ck("mymenu_slot_seen=1" in t8, "N8.3 the footer carries mymenu_slot_seen=1")
    d8 = P.parse_log(t8, path="rebuild")
    ck(d8.named.get("p15v_post") is not None and d8.named["p15v_post"][0:8] == REAL_ROW,
       "N8.4 the post view carries the row the firmware built",
       d8.named.get("p15v_post", b"")[0:8].hex())
    ck(m8.item0() == 0xFFFF and m8.writes == [(MYL, 2, 0x0019), (MYL, 2, 0xFFFF)],
       "N8.5 the payload reverted the LIST (2 stores) and never touched the slot",
       str(m8.writes))
    rep8 = P.analyse(d8, tpl)
    ck(rep8["problems"] == [], "N8.6 parse_dump finds no problem in the rebuild log",
       str(rep8["problems"][:3]))
    mm8 = rep8["mymenu"]
    ck(mm8 is not None and mm8["status"] == "applied"
       and mm8["slot"] is not None and mm8["slot"]["id"] == 0x0019
       and mm8["slot"]["sub"] == 0x05EB5240 and mm8["slot"]["at"] == "recheck",
       "N8.7 the parsed report names the built slot and when it was seen", str(mm8["slot"]))
    ck(mm8["revert"] is not None and mm8["revert"]["what"] == "ok"
       and mm8["revert"]["readback"] == 0xFFFF,
       "N8.8 the parsed report shows the clean revert", str(mm8["revert"]))
    ck(mm8.get("slot_at_entry") == "00 00 00 00 00 00 00 00" and not mm8.get("slot_stale"),
       "N8.9 slot 0 was EMPTY at entry, so the row is this flight's rebuild (causality)",
       str(mm8.get("slot_at_entry")))
    # negative control: a slot left over from an earlier flight must be called out, not credited
    mstale = ProbeMachine3(binp, CFG_MY1, gxrm, tpl)
    mstale.uc.mem_write(MYM, REAL_ROW)
    mstale.entry()
    dst = P.parse_log(mstale.log().decode("latin-1"), path="stale")
    repst = P.analyse(dst, tpl)
    ck(any("already held this row at ENTRY" in x for x in repst["problems"]),
       "N8.10 a leftover slot 0 is flagged as stale, not counted as a rebuild",
       str(repst["problems"][:2]))
    d0 = P.parse_log(boot(binp, CFG_SAFE, gxrm, tpl).log().decode("latin-1"), path="ro")
    rep0 = P.analyse(d0, tpl)
    ck(rep0["mymenu"] is not None and rep0["mymenu"]["status"] == "read_only"
       and rep0["mymenu"]["list_before"] is not None
       and set(rep0["mymenu"]["list_before"]) == {0xFFFF},
       "N8.9 a MYMENU=0 log parses as read_only with the 23 x FFFF list",
       str(rep0["mymenu"] and rep0["mymenu"]["status"]))

    # ------------------------------------------------------------------ N9 reset + rewrite
    print("\nN9 the list is reset to FFFF before the re-check -> reset=1 and ONE re-write")
    m9 = boot(binp, CFG_MY1, gxrm, tpl, mode="reset")
    t9 = m9.log().decode("latin-1")
    ck(m9.sim and m9.sim[0][0] == "reset_list", "N9.1 the simulator reset the list", str(m9.sim))
    ck("mymenu_reset=1 rewrite=1" in t9, "N9.2 mymenu_reset=1 and a single re-write",
       one(t9, "[probe] mymenu_reset="))
    ck([w[2] for w in m9.writes] == [0x0019, 0x0019, 0xFFFF],
       "N9.3 3 stores: install, ONE re-write, revert", str(m9.writes))
    ck("mymenu_rewrite=1 mymenu_reset=1" in t9,
       "N9.4 the footer agrees with the re-check", one(t9, "[probe] mymenu_writes="))

    # ------------------------------------------------------------------ N10 foreign list
    print("\nN10 somebody replaces the item with a foreign id -> never clobber it")
    ma = boot(binp, CFG_MY1, gxrm, tpl, mode="foreign")
    ta = ma.log().decode("latin-1")
    ck("mymenu_reset=0 ok=0 why=list_not_ours item0=0042" in ta,
       "N10.1 the re-check reports the foreign item and does NOT re-write",
       one(ta, "[probe] mymenu_reset=0"))
    ck(ma.item0() == 0x0042, "N10.2 the foreign value is still there", hex(ma.item0()))
    ck("mymenu_revert=skipped retry=0 readback=0042" in ta,
       "N10.3 the payload disarms and never attempts to write the foreign item",
       one(ta, "[probe] mymenu_revert"))
    ck(ma.writes == [(MYL, 2, 0x0019)],
       "N10.4 exactly one store: the install (no re-write, no revert)", str(ma.writes))
    ck("[hex] 0613B9F4: 42 00" in ta or "0613B9F4: 42 00" in ta,
       "N10.5 the log's own final list view shows the foreign 0042")
    mab = boot(binp, CFG_MY1, gxrm, tpl, mode="foreign_late")
    tab = mab.log().decode("latin-1")
    ck(mab.sim and mab.sim[0][0] == "foreign_list", "N10.6 the item changed during the watch",
       str(mab.sim))
    ck("mymenu_revert=refused retry=0 readback=0042" in tab,
       "N10.7 the revert REFUSES (0x45) when the item changed after the re-check",
       one(tab, "[probe] mymenu_revert"))
    ck(mab.writes == [(MYL, 2, 0x0019)] and mab.item0() == 0x0042,
       "N10.8 still exactly one store and the foreign value is intact", str(mab.writes))

    # ------------------------------------------------------------------ N11 late rebuild
    print("\nN11 the user opens the menu during the late watch -> at=watch")
    mb = boot(binp, CFG_MY1, gxrm, tpl, mode="rebuild_late")
    tb = mb.log().decode("latin-1")
    ck(mb.sim and mb.sim[0][0] == "rebuild_slot0", "N11.1 the simulator rebuilt during the watch",
       str(mb.sim))
    ck("mymenu_slot=0019 state=4 type=1 sub=05EB5240 at=watch" in tb,
       "N11.2 the late poll caught it", one(tb, "[probe] mymenu_slot="))
    ck("mymenu_late ok=1 steps=" in one(tb, "[probe] mymenu_late"),
       "N11.3 the late line reports the list still ours", one(tb, "[probe] mymenu_late"))
    ck("mymenu_slot_seen=1" in tb, "N11.4 the footer carries the success flag")

    # ------------------------------------------------------------------ N12 DUMPMENU=0 + MYMENU=1
    print("\nN12 MYMENU=1 DUMPMENU=0: the experiment still runs, no samples")
    mc = boot(binp, b"PROBE=1\nDUMPMENU=0\nMYMENU=1\nREVERT=1\n" + NARROW, gxrm, tpl)
    tc = mc.log().decode("latin-1")
    ck("mymenu_write addr=0613B9F4 val=0019 readback=0019 ok=1" in tc,
       "N12.1 the write happened", one(tc, "[probe] mymenu_write"))
    ck("mymenu_recheck list=0019/" in one(tc, "[probe] mymenu_recheck"),
       "N12.2 the 500 ms re-check ran", one(tc, "[probe] mymenu_recheck")[:48])
    ck("mymenu_revert=ok" in tc and mc.item0() == 0xFFFF,
       "N12.3 the revert ran and the list is FFFF again")
    ck("skip=1" in tc and "samples=0" in tc, "N12.4 no samples (DUMPMENU=0)")
    ck(len(mc.writes) == 2, "N12.5 exactly 2 stores", str(mc.writes))

    # ------------------------------------------------------------------ N13 WATCH=0
    print("\nN13 WATCH=0 disables the wait but not the final read")
    md = boot(binp, b"PROBE=1\nHOLD=8000\nMYMENU=1\nREVERT=1\nWATCH=0\n" + NARROW, gxrm, tpl)
    td = md.log().decode("latin-1")
    ck("mymenu_watch=1 ms=0 step=250" in td,
       "N13.1 the watch line says 0 ms", one(td, "[probe] mymenu_watch="))
    ck("mymenu_late ok=1 steps=0 found=0" in one(td, "[probe] mymenu_late"),
       "N13.2 no poll was made and the late read still happened",
       one(td, "[probe] mymenu_late"))
    ck(len(md.writes) == 2, "N13.3 write + revert still happen", str(md.writes))

    # ------------------------------------------------------------------ N14 call edge mismatch
    print("\nN14 the call edge no longer matches the image")
    me = ProbeMachine3(binp, CFG_SAFE, gxrm, tpl)
    me.uc.mem_write(BLD, b"\x00" * BLD_N)
    me.entry()
    te = me.log().decode("latin-1")
    ck("mybuild=0413E9D2:000000000000 orig=0120F9F77AFE ok=0" in te,
       "N14.1 the mismatch is logged (ok=0)", one(te, "[probe] mybuild="))
    ck("done=1" in te and me.writes == [], "N14.2 it is not fatal and still writes nothing")

    # ------------------------------------------------------------------ N15 determinism
    print("\nN15 determinism")
    mh = boot(binp, CFG_SAFE, gxrm, tpl)
    mi = boot(binp, CFG_SAFE, gxrm, tpl)
    ck(mh.log() == mi.log(), "N15.1 two identical boots produce identical logs")
    mj = boot(binp, CFG_MY1, gxrm, tpl)
    mk = boot(binp, CFG_MY1, gxrm, tpl)
    ck(mj.log() == mk.log(), "N15.2 the same for the MYMENU=1 flight")

    # ------------------------------------------------------------------ N16 budget + narrow scan
    print("\nN16 HOLD is a real budget; SCANLO/SCANHI narrow the walk")
    mf = boot(binp, b"PROBE=1\nHOLD=2500\n", gxrm, tpl)
    tf = mf.log().decode("latin-1")
    ck("samples_done=2" in tf and "cut=1" in tf,
       "N16.1 HOLD=2500 cuts the flight to 2 samples",
       [x for x in tf.splitlines() if x.startswith("[probe] samples_done")])
    ck("settle=1250" in tf, "N16.2 the settle was clamped to budget/2")
    lo, hi = 0x05EB0300, 0x05EB1000
    mg = boot(binp, b"PROBE=1\nHOLD=8000\nSCANLO=0x05EB0300\nSCANHI=0x05EB1000\n", gxrm, tpl)
    tg = mg.log().decode("latin-1")
    dg = P.parse_log(tg, path="narrow")
    rg = P.analyse(dg, tpl)
    refg = ref_scan(mg.mem(0x05E00000, 0x600000), lo, hi)
    ck({int(x["addr"], 16) for x in rg["matches"]} == set(refg),
       "N16.3 the candidate list is exactly the reference over the narrow window")
    ck("scan lo=05EB0300 hi=05EB1000" in tg and
       sum(x["hits"] for x in dg.segs) == len(rg["matches"]),
       "N16.4 the log carries the requested window and the segment hits add up")

    # ------------------------------------------------------------------ N17 shipped cards
    print("\nN17 the shipped card CFGs")
    safe = HERE / "card" / "GX9卡-探针v3-安全" / "NOVAHOLD.CFG"
    menu = HERE / "card" / "GX9卡-探针v3-我的菜单" / "NOVAHOLD.CFG"
    for path, want in ((safe, "mymenu=0"), (menu, "mymenu=1")):
        raw = path.read_bytes()
        ck(len(raw) < 511, "N17.1 %s is %d B (< the payload's 511)" % (path.parent.name, len(raw)))
        mm = boot(binp, raw, gxrm, tpl)
        tm = mm.log().decode("latin-1")
        ck(("mymenu=0" if want == "mymenu=0" else "mymenu=1 revert=1") in tm,
           "N17.2 %s parses to %s" % (path.parent.name, want), one(tm, "[probe] settle="))
        if want == "mymenu=0":
            ck(mm.writes == [], "N17.3 the 安全 card writes nothing", str(mm.writes))
            ck("scan lo=06130000 hi=06140000" in tm, "N17.4 the 安全 card uses the narrow scan")
        else:
            ck(mm.writes == [(MYL, 2, 0x0019), (MYL, 2, 0xFFFF)],
               "N17.5 the 我的菜单 card writes 0x0019 and puts 0xFFFF back", str(mm.writes))
            ck(mm.item0() == 0xFFFF, "N17.6 the list is clean after the flight")

    print("\ntest_navprobe3_unicorn: %d passed, %d failed" % (PASS, FAIL))
    if FAILS:
        print("failed: " + ", ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
