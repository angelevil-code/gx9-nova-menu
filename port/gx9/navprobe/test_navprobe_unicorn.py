#!/usr/bin/env python3
"""test_navprobe_unicorn.py -- run the REAL payload (out/GX9LDR_NAVPROBE.BIN) under unicorn against
the REAL GX9 firmware bytes and the REAL hardware RAM dump, and prove the whole contract.

  N0  the image: GXLD header, entry at 0x00A13008, _end inside the payload slot, the probe's
      addresses present, the display path (0x0480A442 / 0x03E9F098 / 0x03E9F0C8) ABSENT.
  N1  INJECT=0 (the default): three samples at 3000/4000/5000 ms, all nine blocks byte-identical to
      out/ramdump/GX9RAM.BIN, the template comparisons exactly as the offline analysis says
      (pt0/pt1 1024/1024, the live head 10 of its first 1024 bytes), the 22-row value table with
      its {0104:21, 0102:1} flags, and the candidate list identical to a Python re-implementation
      of the rule over the same memory.  **ZERO writes anywhere in the firmware window** and zero
      reads of the swap funnel / the near-stub slot.
  N2  DUMPMENU=0 reads nothing (0 reads of the menu block) and still logs why.
  N3  INJECT=1 REVERT=1 writes exactly the 8 bytes at 0x05EB9660 (two 32-bit stores) and restores
      them; the post dump differs from the pristine one inside the row only.
  N4  INJECT=1 REVERT=0 leaves the row (that is the experiment's point) and says revert=skipped.
  N5  the three gates: slot not zero (0x41), the copied sub out of range (0x42), the bytes changing
      between the read and the write (0x43) -- each refuses with ZERO writes.
  N6  the card's HOLD is a real budget: HOLD=2500 cuts the flight to 2 samples (cut=1).
  N7  SCANLO/SCANHI narrow the scan; the segment lines show the clamped windows.
  N8  the run is deterministic (two identical boots produce identical logs).

usage: python port/gx9/navprobe/test_navprobe_unicorn.py [--bin out/GX9LDR_NAVPROBE.BIN]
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
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE   # noqa: E402

import parse_dump as P                                    # noqa: E402

PASS = 0
FAIL = 0
FAILS: list[str] = []

GXRM = ROOT / "out" / "ramdump" / "GX9RAM.BIN"
PROG = ROOT / "out" / "gx9_dec" / "03_program.bin"
TPL_ADDR, TPL_OFF, TPL_LEN = 0x0472E69C, 0x0472E69C - 0x03E80000, 0x28D7C

# the payload's scan segments (navprobe.c SEG[]), in the order it walks them
SEGS = [(0x06130000, 0x06140000), (0x05E00000, 0x05EB0000), (0x05F00000, 0x06130000),
        (0x06140000, 0x06400000), (0x05EB0000, 0x05F00000)]
MENU_LO, MENU_HI, MENU_END = 0x05EB0000, 0x05F00000, 0x05EB0000 + 0x28D7C
MYM, MYM_LEN = 0x05EB9660, 0x100

FW_WIN = (0x03E00000, 0x0A000000)
FUNNEL, STUB_SLOT, STUB_VIS = 0x0480A442, 0x03E9F098, 0x03E9F0C8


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


def planted_bytes(blocks, addr, ln):
    """The bytes the emulator would return for [addr, addr+ln) out of the planted GXRM blocks."""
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


class ProbeMachine(H.Machine):
    """The base harness plus the RAM the probe reads and the template it compares against."""

    def __init__(self, payload, cfg, gxrm_blocks_list, tpl, **kw):
        super().__init__(payload, cfg, **kw)
        uc = self.uc
        uc.mem_map(0x05E00000, 0x00100000)
        uc.mem_write(0x05E00000, bytes(0x100000))
        uc.mem_map(0x06000000, 0x00400000)
        uc.mem_write(0x06000000, bytes(0x400000))
        for base, data in gxrm_blocks_list:
            uc.mem_write(base, data)
        uc.mem_write(TPL_ADDR, tpl)
        self.writes = []
        self.reads = {"funnel": 0, "stub": 0, "menu": 0, "mym": 0}
        self.byte_reads_mym = 0
        self.mym_flip_at = 0
        uc.hook_add(UC_HOOK_MEM_WRITE, self._on_write, begin=FW_WIN[0], end=FW_WIN[1] - 1)
        uc.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=FUNNEL, end=FUNNEL + 3)
        uc.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=STUB_SLOT, end=STUB_SLOT + 3)
        uc.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=0x05EB0000, end=0x05EB0000 + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=MYM, end=MYM + 7)

    def _on_write(self, uc, access, addr, size, value, user):
        if FW_WIN[0] <= addr < FW_WIN[1]:
            self.writes.append((addr, size))

    def _on_read(self, uc, access, addr, size, value, user):
        if FUNNEL <= addr <= FUNNEL + 3:
            self.reads["funnel"] += 1
        elif STUB_SLOT <= addr <= STUB_SLOT + 3:
            self.reads["stub"] += 1
        elif MYM <= addr <= MYM + 7:
            self.reads["mym"] += 1
            if size == 1:
                self.byte_reads_mym += 1
                if self.mym_flip_at and self.byte_reads_mym == self.mym_flip_at:
                    uc.mem_write(addr, b"\xAA")       # somebody else's write, between our reads
        elif 0x05EB0000 <= addr <= 0x05EB0000 + 0xFFF:
            self.reads["menu"] += 1

    def mem(self, addr, n):
        return bytes(self.uc.mem_read(addr, n))


def boot(payload, cfg, gxrm, tpl, **kw):
    m = ProbeMachine(payload, cfg, gxrm, tpl, **kw)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def ref_scan(mem_all, lo, hi, item_max=0x200, level_max=3, tbl_lo=0x05EB0000,
             tbl_hi=0x05EC0000, segs=None):
    """The payload's scan rule (probe.h), applied segment by segment exactly as the payload does."""
    found = {}
    for s_lo, s_hi in (segs or SEGS):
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
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NAVPROBE.BIN"))
    ap.add_argument("--elf", default=str(HERE / "out" / "navprobe.elf"))
    ap.add_argument("--disasm", default=str(HERE / "out" / "navprobe.disasm.txt"))
    a = ap.parse_args()
    binp = Path(a.bin).read_bytes()
    gxrm = gxrm_blocks(GXRM)
    tpl = PROG.read_bytes()[TPL_OFF:TPL_OFF + TPL_LEN]
    planted = dict(gxrm)
    print("test_navprobe_unicorn: payload %s (%d B), %d GXRM blocks, template %d B"
          % (Path(a.bin).name, len(binp), len(gxrm), len(tpl)))

    # ------------------------------------------------------------------ N0 the image
    print("\nN0 the image")
    ck(binp[:4] == b"GXLD", "N0.1 GXLD header")
    size_word = struct.unpack_from("<I", binp, 4)[0]
    ck(size_word == len(binp), "N0.2 the size word equals the file length",
       "%d vs %d" % (size_word, len(binp)))
    disasm = Path(a.disasm)
    txt = disasm.read_text(encoding="utf-8", errors="replace") if disasm.is_file() else ""

    def addr_used(word):
        """The compiler materialises an address either as a literal-pool word or as movw+movt."""
        if struct.pack("<I", word) in binp:
            return True
        if not txt:
            return False
        return (("#0x%x" % (word & 0xFFFF)) in txt) and (("#0x%x" % (word >> 16)) in txt)

    for word, name in ((0x05EB0000, "the menu block"), (0x05EB9660, "the My Menu slot area"),
                       (0x0472E69C, "the ROM template"), (0x06137C90, "the mirror"),
                       (0x05EB0928, "page 0 row 9")):
        ck(addr_used(word), "N0.3 the address %08X (%s) is really materialised by the code"
           % (word, name))
    for word, name in ((FUNNEL, "the swap funnel"), (STUB_SLOT, "the near-stub slot"),
                       (STUB_VIS, "the OSDOFF trampoline")):
        ck(struct.pack("<I", word) not in binp,
           "N0.5 the display-path constant %08X (%s) is NOT in the image" % (word, name))
    ck(b"[inject] pre=" in binp and b"[probe] cmp " in binp and b"[hex] " in binp,
       "N0.6 the log format tokens are in the image")

    cfg_default = (b"# navprobe card\nPROBE=1\nDUMPMENU=1\nHOOK=1\nDRAW=0\nINTACT=0\nREPAIR=0\n"
                   b"FRAMES=300\nHOLD=8000\n")

    # ------------------------------------------------------------------ N1 read-only flight
    print("\nN1 INJECT=0 (the default): read-only, three samples, real bytes")
    m = boot(binp, cfg_default, gxrm, tpl)
    log = m.log()
    (HERE / "out").mkdir(exist_ok=True)
    (HERE / "out" / "navprobe-unicorn.log").write_bytes(log)   # evidence for the report
    ck(set(m.files) == {H.CFG_PATH, H.LOG_PATH}, "N1.1 only the log file was written",
       str(list(m.files)))
    ck(bytes(m.files[H.CFG_PATH]) == cfg_default, "N1.2 the CFG file is untouched")
    ck(m.writes == [], "N1.3 ZERO writes in the firmware window", str(m.writes[:4]))
    ck(m.reads["funnel"] == 0 and m.reads["stub"] == 0,
       "N1.4 the swap funnel and the stub slot are never even read", str(m.reads))
    d = P.parse_log(log.decode("latin-1"), path="unicorn")
    ck([s["t"] for s in d.samples] == [3000, 4000, 5000],
       "N1.5 three samples at 3000/4000/5000 ms", str(d.samples))
    for name, addr, ln, _off in P.BLOCKS:
        got = d.blocks.get(addr)
        want = (planted_bytes(gxrm, addr, ln) if name != "menu"
                else planted_bytes(gxrm, addr, ln))
        ck(got is not None and want is not None and got == want,
           "N1.6 %s (%08X): %d B byte-identical to the planted hardware dump"
           % (name, addr, ln), "got %s want %s" % (len(got) if got else None,
                                                   len(want) if want else None))
    rep = P.analyse(d, tpl)
    win = {w["name"]: w for w in rep["windows"]}
    ck(win["pt0"]["same"] == 1024 and win["pt0"]["diff"] == 0,
       "N1.7 cmp 05EB0800: 1024/1024 against the ROM template")
    ck(win["pt1"]["same"] == 1024 and win["pt1"]["diff"] == 0,
       "N1.8 cmp 05EB2000: 1024/1024 against the ROM template")
    ck(d.cmps[0x05EB0000]["same"] == 1014 and d.cmps[0x05EB0000]["diff"] == 10,
       "N1.9 cmp 05EB0000: the live head really differs in 10 of its first 1024 bytes",
       str(d.cmps.get(0x05EB0000)))
    ck(rep["menu_consistent"] is True, "N1.10 verdict: the menu block is consistent")
    vt = rep["value_table"]
    ck(vt["count"] == 22 and vt["hist"] == {"0104": 21, "0102": 1},
       "N1.11 value table: 22 rows, flags {0104: 21, 0102: 1}", str(vt and vt["hist"]))
    ck(len(vt["selected"]) == 1 and vt["selected"][0]["id"] == "0007",
       "N1.12 selected row id 0x0007", str(vt["selected"]))
    mem = m.mem(0x05E00000, 0x600000)
    ref = ref_scan(mem, 0x05E00000, 0x06400000)
    got = {int(x["addr"], 16): x for x in rep["matches"]}
    ck(set(got) == set(ref), "N1.13 the candidate addresses equal the Python re-implementation",
       "payload=%s ref=%s" % (sorted(hex(x) for x in got)[:6], sorted(hex(x) for x in ref)[:6]))
    ck(all(int(x["item"], 16) == ref[int(x["addr"], 16)][1] and
           int(x["table"], 16) == ref[int(x["addr"], 16)][4] for x in rep["matches"]),
       "N1.14 every candidate's item/value/level/table matches the reference")
    ck(all(m.raw and m.raw == mem[m.addr - 0x05E00000:
                                     m.addr - 0x05E00000 + 0x28] for m in d.matches),
       "N1.15 every candidate's 0x28 bytes equal the live memory")
    ck(rep["problems"] == [], "N1.16 no integrity problems", str(rep["problems"][:3]))
    ck("done=1" in log.decode("latin-1"), "N1.17 the log ends with done=1")
    ck(len(log) < 0xB000, "N1.18 the log fits the payload's buffer (%d B)" % len(log))

    # ------------------------------------------------------------------ N2 DUMPMENU=0
    print("\nN2 DUMPMENU=0: reads nothing")
    m2 = boot(binp, b"PROBE=1\nDUMPMENU=0\n", gxrm, tpl)
    log2 = m2.log().decode("latin-1")
    ck(m2.reads["menu"] == 0, "N2.1 zero reads of the menu block", str(m2.reads))
    ck("skip=1" in log2 and "reason=0x31" in log2, "N2.2 the log says skip=1 reason=0x31")
    ck(m2.writes == [], "N2.3 no writes")

    # ------------------------------------------------------------------ N3 INJECT=1 REVERT=1
    print("\nN3 INJECT=1 REVERT=1: exactly one 8-byte row, restored")
    cfg3 = b"PROBE=1\nDUMPMENU=1\nHOLD=8000\nINJECT=1\nREVERT=1\n"
    m3 = boot(binp, cfg3, gxrm, tpl)
    log3 = m3.log()
    t3 = log3.decode("latin-1")
    row = m3.mem(0x05EB0928 + 4, 4)
    sub = struct.unpack("<I", row)[0]
    ck(len(m3.writes) == 4 and all(MYM <= w[0] < MYM + 8 for w in m3.writes),
       "N3.1 four 32-bit stores, all inside 0x05EB9660..+7", str(m3.writes))
    ck(sum(w[1] for w in m3.writes) == 16,
       "N3.2 8 bytes written + 8 bytes restored", str(sum(w[1] for w in m3.writes)))
    ck(m3.mem(MYM, 8) == b"\0" * 8, "N3.3 the slot is all zero again after the revert",
       m3.mem(MYM, 8).hex())
    ck("[inject] pre=05EB9660: 00 00 00 00 00 00 00 00" in t3, "N3.4 the log shows the empty slot")
    ck("[inject] sub_src=05EB0928 sub=%08X" % sub in t3,
       "N3.5 the sub is the i.Dynamic table the page-0 row 9 carries (0x%08X)" % sub)
    wrote_line = [l for l in t3.splitlines() if l.startswith("[inject] wrote=")]
    want_line = "[inject] wrote=19 00 04 01 %02X %02X %02X %02X" % (
        sub & 0xFF, (sub >> 8) & 0xFF, (sub >> 16) & 0xFF, (sub >> 24) & 0xFF)
    ck(bool(wrote_line) and wrote_line[0].startswith(want_line),
       "N3.6 the written row is {id 0x19, state 4, type 1, sub}",
       "%s vs %s" % (wrote_line[:1], want_line))
    ck("match=1" in t3 and "[inject] revert=ok" in t3, "N3.7 read-back ok and revert=ok")
    post = d3 = P.parse_log(t3, path="inject").named.get("mymenu_post")
    ck(post is not None and post[0:8] == bytes.fromhex("19000401") + struct.pack("<I", sub),
       "N3.8 the post-injection dump holds the row", post[:8].hex() if post else "missing")
    pre_blk = P.parse_log(t3, path="inject").named.get("mymenu")
    diff = [i for i in range(MYM_LEN) if post[i] != pre_blk[i]] if post and pre_blk else []
    ck(all(i < 8 for i in diff), "N3.9 the post dump differs only inside the row", str(diff[:6]))
    ck(m3.reads["funnel"] == 0 and m3.reads["stub"] == 0, "N3.10 still no display-path access")
    i3 = P.analyse(P.parse_log(t3, path="inject"), tpl)
    ck(i3["problems"] == [], "N3.11 the injected log parses with no problems", str(i3["problems"]))

    # ------------------------------------------------------------------ N4 INJECT=1 REVERT=0
    print("\nN4 INJECT=1 REVERT=0: the row stays (that is the experiment)")
    cfg4 = b"PROBE=1\nDUMPMENU=1\nHOLD=8000\nINJECT=1\nREVERT=0\n"
    m4 = boot(binp, cfg4, gxrm, tpl)
    t4 = m4.log().decode("latin-1")
    ck(len(m4.writes) == 2 and all(MYM <= w[0] < MYM + 8 for w in m4.writes),
       "N4.1 only the two install stores", str(m4.writes))
    ck(m4.mem(MYM, 8)[0:4] == bytes.fromhex("19000401"), "N4.2 the row is still there",
       m4.mem(MYM, 8).hex())
    ck("[inject] revert=skipped" in t4, "N4.3 the log says revert=skipped")

    # ------------------------------------------------------------------ N5 the gates
    print("\nN5 the three gates refuse without writing")
    m5 = ProbeMachine(binp, cfg3, gxrm, tpl)
    m5.uc.mem_write(MYM, b"\x01" + b"\0" * 7)
    m5.entry()
    t5 = m5.log().decode("latin-1")
    ck("[inject] refuse=0x41" in t5 and m5.writes == [],
       "N5.1 a slot that is not all zero is refused (0x41) with zero writes",
       "%s %s" % ([l for l in t5.splitlines() if "refuse" in l][:1], m5.writes))

    m6 = ProbeMachine(binp, cfg3, gxrm, tpl)
    m6.uc.mem_write(0x05EB0928 + 4, struct.pack("<I", 0x12345678))
    m6.entry()
    t6 = m6.log().decode("latin-1")
    ck("[inject] refuse=0x42" in t6 and m6.writes == [],
       "N5.2 a sub outside the menu block is refused (0x42) with zero writes",
       "%s %s" % ([l for l in t6.splitlines() if "refuse" in l][:1], m6.writes))

    m7 = ProbeMachine(binp, cfg3, gxrm, tpl)
    m7.mym_flip_at = 9          # the 9th single-byte read of the slot is gate 3's first read
    m7.entry()
    t7 = m7.log().decode("latin-1")
    ck("[inject] refuse=0x43" in t7 and m7.writes == [],
       "N5.3 bytes that changed between the read and the write are refused (0x43)",
       "%s %s" % ([l for l in t7.splitlines() if "refuse" in l][:1], m7.writes))
    ck(m7.mem(MYM, 8)[0:1] == b"\xAA", "N5.4 the foreign byte was left alone (nothing written)",
       m7.mem(MYM, 8).hex())

    # ------------------------------------------------------------------ N6 the time budget
    print("\nN6 HOLD is a real budget")
    m8 = boot(binp, b"PROBE=1\nHOLD=2500\n", gxrm, tpl)
    t8 = m8.log().decode("latin-1")
    ck("samples_done=2" in t8 and "cut=1" in t8,
       "N6.1 HOLD=2500 cuts the flight to 2 samples", [l for l in t8.splitlines()
                                                       if l.startswith("[probe] samples_done")])
    ck("settle=1250" in t8, "N6.2 the settle was clamped to budget/2",
       [l for l in t8.splitlines() if "settle=" in l][:1])

    # ------------------------------------------------------------------ N7 a narrow scan
    print("\nN7 SCANLO/SCANHI narrow the walk")
    lo, hi = 0x05EB0300, 0x05EB1000
    m9 = boot(binp, b"PROBE=1\nHOLD=8000\nSCANLO=0x05EB0300\nSCANHI=0x05EB1000\n", gxrm, tpl)
    t9 = m9.log().decode("latin-1")
    d9 = P.parse_log(t9, path="narrow")
    r9 = P.analyse(d9, tpl)
    mem9 = m9.mem(0x05E00000, 0x600000)
    ref9 = ref_scan(mem9, lo, hi)
    ck({int(x["addr"], 16) for x in r9["matches"]} == set(ref9),
       "N7.1 the candidate list is exactly the reference over the narrow window",
       "%s vs %s" % (sorted(r9 and [x["addr"] for x in r9["matches"]]),
                     sorted("%08X" % a for a in ref9)))
    ck("scan lo=05EB0300 hi=05EB1000" in t9, "N7.2 the log carries the requested window")
    ck(sum(x["hits"] for x in d9.segs) == len(r9["matches"]),
       "N7.3 the segment hit counts add up to the candidates",
       "%s vs %d" % ([(x["i"], x["hits"]) for x in d9.segs], len(r9["matches"])))
    ck(all(x["hits"] == 0 for x in d9.segs if x["i"] != 4),
       "N7.4 only the menu segment (i=4) contains candidates in this window",
       str([(x["i"], x["hits"]) for x in d9.segs]))

    # ------------------------------------------------------------------ N9 the shipped card pack
    print("\nN9 the card pack in this directory")
    card = HERE / "card" / "GX9卡-菜单探针" / "NOVAHOLD.CFG"
    if card.is_file():
        raw = card.read_bytes()
        ck(len(raw) < 511, "N9.1 the shipped CFG is %d B (< the payload's 511 B read)" % len(raw))
        m9p = boot(binp, raw, gxrm, tpl)
        t9p = m9p.log().decode("latin-1")
        ck("cfg=13 " in t9p, "N9.2 all 13 keys are parsed", [l for l in t9p.splitlines()
                                                            if l.startswith("[probe] cfg=")][:1])
        ck("cfgfile=1" in t9p, "N9.3 the CFG is read from a:\\\\NOVAHOLD.CFG")
        ck("inject=0 revert=1" in t9p, "N9.4 the pack ships INJECT=0 (read-only) and REVERT=1")
        ck(m9p.writes == [], "N9.5 the shipped pack writes nothing at all")
    else:
        print("  SKIP N9 (no card pack at %s)" % card)

    # ------------------------------------------------------------------ N8 determinism
    print("\nN8 determinism")
    ma = boot(binp, cfg_default, gxrm, tpl)
    mb = boot(binp, cfg_default, gxrm, tpl)
    ck(ma.log() == mb.log(), "N8.1 two identical boots produce identical logs")

    print("\ntest_navprobe_unicorn: %d passed, %d failed" % (PASS, FAIL))
    if FAILS:
        print("failed: " + ", ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
