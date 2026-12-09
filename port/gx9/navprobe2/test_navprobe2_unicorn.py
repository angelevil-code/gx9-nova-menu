#!/usr/bin/env python3
"""test_navprobe2_unicorn.py -- run the REAL payload (out/GX9LDR_NAVPROBE2.BIN) under unicorn
against the REAL GX9 firmware bytes and the REAL hardware RAM dump, and prove the v2 contract.

  N0  the image: GXLD header, entry at 0x00A13008, both write helpers, the four persistence sites,
      the MenuRefreshStates address, the page-0x15 context windows, the v2 log tokens, and the
      ABSENCE of the stub-slot constants (0x03E9F098 / 0x03E9F0C8).
  N1  INJECT=0 (the default): the persistence check reads the four sites (code 0 everywhere) BEFORE
      the first sample; three samples at 3000/4000/5000 ms; all nine blocks byte-identical to
      out/ramdump/GX9RAM.BIN; the template comparisons exactly as the offline analysis says;
      the 22-row value table; the candidate list identical to a Python re-implementation of the
      rule; **ZERO writes anywhere in the firmware window**; no [inject] line at all.
  N2  DUMPMENU=0 reads no dump but still performs the 16-byte persistence read and logs skip=1.
  N3  INJECT=1 REVERT=0 writes exactly 3 aligned 32-bit stores in the v2 ORDER (+4 sub, +0
      state/type with id=0, +0 id), verified byte-for-byte by a unicorn write audit; the 500 ms
      re-check passes; the page-0x15 context windows are unchanged.
  N4  INJECT=1 REVERT=1 adds exactly 2 stores in the safe reverse order (+0 id/state/type, +4 sub)
      and restores the original 8 zero bytes.
  N5  the camera rewrites the state byte once -> the payload's re-check sees diff=0x04 and rewrites
      once (recheck=2, rewrite=1); the final row carries state=4 again.
  N6  the camera rewrites the state byte EVERY time -> at most 2 rewrites (recheck=3), then the
      payload stops, keeps sig_ok=1 (the signature excludes the state byte) and says state_ok=0.
  N7  the camera clears the id -> the re-check rewrites and the final id is 0x19 again.
  N8  the camera corrupts the sub -> match=0 on the immediate read-back, the re-check rewrites once.
  N9  presit code 1: an earlier patch word is alive at the funnel -> the log says patch_alive and
      INJECT=1 REFUSES to install on top (0x47) with zero writes.
  N10 presit code 2: an unknown word at the publisher -> code 2, same fail-closed refusal.
  N11 a MenuRefreshStates word that no longer matches the image is logged (mrs ok=0) but is not fatal.
  N12 the three v1 gates still refuse without writing (0x41 slot not zero, 0x42 sub out of range,
      0x43 bytes changed between the read and the write).
  N13 HOLD is a real budget; SCANLO/SCANHI narrow the walk.
  N14 the run is deterministic (two identical boots produce identical logs).
  N15 both shipped card CFGs (安全 = INJECT=0 narrow scan, 注入 = INJECT=1 REVERT=0) parse and do
      what they say.

usage: python port/gx9/navprobe2/test_navprobe2_unicorn.py [--bin out/GX9LDR_NAVPROBE2.BIN]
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
MENU_END = 0x05EB0000 + 0x28D7C
MYM, MYM_LEN = 0x05EB9660, 0x100
P15_PRE, P15_AFT, P15_LEN = 0x05EB9620, 0x05EB9760, 0x40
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
CFG_INJ0 = b"PROBE=1\nHOLD=8000\nINJECT=1\nREVERT=0\n"
CFG_INJ1 = b"PROBE=1\nHOLD=8000\nINJECT=1\nREVERT=1\n"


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


def row_sig(b: bytes) -> bytes:
    return bytes(b[0:2] + b[3:8])


def word(b: bytes) -> int:
    return struct.unpack_from("<I", b, 0)[0]


class ProbeMachine2(H.Machine):
    """The base firmware harness + the probe's RAM window + a write audit + camera-rewrite sim."""

    def __init__(self, payload, cfg, gxrm, tpl, rw_what=None, rw_at=0):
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
        self.writes = []                        # (addr, size, value)
        self.reads = {"funnel": 0, "publisher": 0, "applier": 0, "key": 0, "menu": 0, "mym": 0}
        self.byte_reads_mym = 0
        self.mym_flip_at = 0
        self.rw_what = rw_what                  # None | 'state' | 'id' | 'sub'
        self.rw_at = rw_at                      # 0 = every trigger, n = only the n-th
        self.rw_nr = 0
        self.rw_nw = 0
        uc.hook_add(UC_HOOK_MEM_WRITE, self._on_write, begin=FW_WIN[0], end=FW_WIN[1] - 1)
        for addr, name in PRE_SITES:
            uc.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=addr, end=addr + 3)
        uc.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=MENU_LO, end=MENU_LO + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=MYM, end=MYM + 7)

    def _on_write(self, uc, access, addr, size, value, user):
        if FW_WIN[0] <= addr < FW_WIN[1]:
            self.writes.append((addr, size, value))
            if MYM <= addr < MYM + 8:
                self.rw_nw += 1

    def _on_read(self, uc, access, addr, size, value, user):
        if FUNNEL <= addr <= FUNNEL + 3:
            self.reads["funnel"] += 1
        elif 0x041B4EE4 <= addr <= 0x041B4EE7:
            self.reads["publisher"] += 1
        elif 0x0407F9AA <= addr <= 0x0407F9AD:
            self.reads["applier"] += 1
        elif 0x041B5C2C <= addr <= 0x041B5C2F:
            self.reads["key"] += 1
        elif MYM <= addr <= MYM + 7:
            self.reads["mym"] += 1
            if size == 1:
                self.byte_reads_mym += 1
                if self.mym_flip_at and self.byte_reads_mym == self.mym_flip_at:
                    uc.mem_write(addr, b"\xAA")     # somebody else's write, between our reads
            self._camera_rewrite(uc, addr, size)
        elif MENU_LO <= addr <= MENU_LO + 0xFFF:
            self.reads["menu"] += 1

    def _camera_rewrite(self, uc, addr, size):
        """Simulate the camera changing the row between our write and our delayed re-check."""
        if self.rw_what is None or self.rw_nw < 3:
            return
        off = {"state": 2, "id": 0, "sub": 4}[self.rw_what]
        if addr != MYM + off or size != 1:
            return
        self.rw_nr += 1
        if self.rw_at and self.rw_nr != self.rw_at:
            return
        if self.rw_what == "state":
            uc.mem_write(MYM + 2, b"\x00")
        elif self.rw_what == "id":
            uc.mem_write(MYM, b"\x00\x00")
        else:
            uc.mem_write(MYM + 4, b"\xAA\xBB\xCC\xDD")

    def mem(self, addr, n):
        return bytes(self.uc.mem_read(addr, n))

    def plant(self, addr, value):
        self.uc.mem_write(addr, struct.pack("<I", value))


def boot(payload, cfg, gxrm, tpl, **kw):
    m = ProbeMachine2(payload, cfg, gxrm, tpl, **kw)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def ref_scan(mem_all, lo, hi, item_max=0x200, level_max=3, tbl_lo=0x05EB0000,
             tbl_hi=0x05EC0000, segs=None):
    """The payload's scan rule (probe.h), applied segment by segment exactly as the payload does."""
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
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NAVPROBE2.BIN"))
    a = ap.parse_args()
    binp = Path(a.bin).read_bytes()
    gxrm = gxrm_blocks(GXRM)
    tpl = PROG.read_bytes()[TPL_OFF:TPL_OFF + TPL_LEN]
    print("test_navprobe2_unicorn: payload %s (%d B), %d GXRM blocks, template %d B"
          % (Path(a.bin).name, len(binp), len(gxrm), len(tpl)))

    # ------------------------------------------------------------------ N0 the image
    print("\nN0 the image")
    ck(binp[:4] == b"GXLD", "N0.1 GXLD header")
    ck(struct.unpack_from("<I", binp, 4)[0] == len(binp), "N0.2 the size word equals the length")
    for word_v, name in ((FUNNEL, "the swap funnel (read for presit)"),
                         (MYM, "the My Menu row area")):
        ck(struct.pack("<I", word_v) in binp,
           "N0.3 %08X (%s) is materialised" % (word_v, name))
    disasm = HERE / "out" / "navprobe2.disasm.txt"
    txt = disasm.read_text(encoding="utf-8", errors="replace") if disasm.is_file() else ""
    for word_v, lo, hi, name in ((MRS, 0xE53A, 0x413, "MenuRefreshStates"),
                                 (P15_PRE, 0x9620, 0x5EB, "page 0x15 pre-context")):
        ck(("#0x%x" % lo) in txt and ("#0x%x" % hi) in txt,
           "N0.3 %08X (%s) is materialised (movw/movt)" % (word_v, name))
    for word_v, name in ((STUB_SLOT, "the near-stub slot"), (STUB_VIS, "the OSDOFF trampoline")):
        ck(struct.pack("<I", word_v) not in binp,
           "N0.4 the stub constant %08X (%s) is NOT in the image" % (word_v, name))
    for tok in (b"[probe] presit=", b"[probe] presitcode=", b"[probe] mrs=",
                b"[inject] inject_seq=sub,statetype,id", b"[inject] inject_final="):
        ck(tok in binp, "N0.5 %r is in the image" % tok.decode("latin-1"))

    # ------------------------------------------------------------------ N1 read-only flight
    print("\nN1 INJECT=0 (the default): read-only, presit first, three samples, real bytes")
    m = boot(binp, CFG_SAFE, gxrm, tpl)
    log = m.log()
    (HERE / "out").mkdir(exist_ok=True)
    (HERE / "out" / "navprobe2-unicorn.log").write_bytes(log)   # evidence for the report
    ck(set(m.files) == {H.CFG_PATH, H.LOG_PATH}, "N1.1 only the log file was written",
       str(list(m.files)))
    ck(bytes(m.files[H.CFG_PATH]) == CFG_SAFE, "N1.2 the CFG file is untouched")
    ck(m.writes == [], "N1.3 ZERO writes in the firmware window", str(m.writes[:4]))
    ck(not lines(log, "[inject]"), "N1.4 INJECT=0 leaves no [inject] line at all")
    ck(m.reads["funnel"] == 1, "N1.5 the funnel is READ once (presit) and never executed",
       str(m.reads))
    ck(m.reads["publisher"] == 1 and m.reads["applier"] == 1 and m.reads["key"] == 1,
       "N1.6 each of the other three persistence sites is read exactly once", str(m.reads))
    want_pre = "presit=0480A442:404A70B5,041B4EE4:30B585B0,0407F9AA:10B5CEB0,041B5C2C:FFF790FA"
    ck(want_pre in log.decode("latin-1"), "N1.7 the four sites read back as their ORIG words",
       one(log, "[probe] presit="))
    ck("presitcode=0480A442:0,041B4EE4:0,0407F9AA:0,041B5C2C:0" in log.decode("latin-1"),
       "N1.8 every persistence site classifies as 0 (clean)")
    ck("presit_clean=1 prev=0" in log.decode("latin-1"), "N1.9 presit_clean=1 prev=0")
    ck("mrs=0413E53A:70B5F2F7 orig=70B5F2F7 ok=1" in log.decode("latin-1"),
       "N1.10 MenuRefreshStates still matches the image (ok=1)")
    idx_pre = log.find(b"[probe] presit=")
    idx_s1 = log.find(b"[probe] sample=1 ")
    ck(0 <= idx_pre < idx_s1, "N1.11 the presit block is written BEFORE the first sample",
       "%d vs %d" % (idx_pre, idx_s1))
    d = P.parse_log(log.decode("latin-1"), path="unicorn")
    for name, addr, ln, _off in P.BLOCKS:
        got = d.blocks.get(addr)
        want = planted_bytes(gxrm, addr, ln)
        ck(got is not None and want is not None and got == want,
           "N1.12 %s (%08X): %d B byte-identical to the planted hardware dump"
           % (name, addr, ln), "got %s" % (len(got) if got else None))
    for name, addr in (("p15_pre", P15_PRE), ("p15_aft", P15_AFT)):
        blk = d.named.get(name)
        ck(blk is not None and blk == planted_bytes(gxrm, addr, P15_LEN),
           "N1.13 %s (%08X) matches the planted RAM" % (name, addr),
           blk.hex() if blk else "missing")
    ck([s["t"] for s in d.samples] == [3000, 4000, 5000],
       "N1.14 three samples at 3000/4000/5000 ms", str(d.samples))
    rep = P.analyse(d, tpl)
    win = {w["name"]: w for w in rep["windows"]}
    ck(win["pt0"]["same"] == 1024 and win["pt0"]["diff"] == 0,
       "N1.15 cmp 05EB0800: 1024/1024 against the ROM template")
    ck(win["pt1"]["same"] == 1024 and win["pt1"]["diff"] == 0,
       "N1.16 cmp 05EB2000: 1024/1024 against the ROM template")
    ck(d.cmps[0x05EB0000]["same"] == 1014 and d.cmps[0x05EB0000]["diff"] == 10,
       "N1.17 cmp 05EB0000: the live head differs in 10 of 1024 bytes")
    vt = rep["value_table"]
    ck(vt["count"] == 22 and vt["hist"] == {"0104": 21, "0102": 1},
       "N1.18 value table: 22 rows, flags {0104: 21, 0102: 1}", str(vt and vt["hist"]))
    mem = m.mem(0x05E00000, 0x600000)
    ref = ref_scan(mem, 0x05E00000, 0x06400000)
    got = {int(x["addr"], 16): x for x in rep["matches"]}
    ck(set(got) == set(ref), "N1.19 the candidate addresses equal the Python re-implementation",
       "payload=%s ref=%s" % (sorted(hex(x) for x in got)[:6], sorted(hex(x) for x in ref)[:6]))
    ck(all(int(x["item"], 16) == ref[int(x["addr"], 16)][1] and
           int(x["table"], 16) == ref[int(x["addr"], 16)][4] for x in rep["matches"]),
       "N1.20 every candidate's item/value/level/table matches the reference")
    ck(rep["problems"] == [], "N1.21 no integrity problems in the read-only log",
       str(rep["problems"][:3]))
    ck("done=1" in log.decode("latin-1"), "N1.22 the log ends with done=1")
    ck(len(log) < 0xB000, "N1.23 the log fits the payload's buffer (%d B)" % len(log))

    # ------------------------------------------------------------------ N2 DUMPMENU=0
    print("\nN2 DUMPMENU=0: no dump, but the 16-byte persistence read still happens")
    m2 = boot(binp, b"PROBE=1\nDUMPMENU=0\n", gxrm, tpl)
    t2 = m2.log().decode("latin-1")
    ck(m2.reads["menu"] == 0, "N2.1 zero reads of the menu block", str(m2.reads))
    ck("presit=0480A442:404A70B5" in t2 and "skip=1" in t2 and "reason=0x31" in t2,
       "N2.2 the log carries presit and skip=1 reason=0x31")
    ck(m2.writes == [], "N2.3 no writes")
    m2i = boot(binp, b"PROBE=1\nDUMPMENU=0\nINJECT=1\nREVERT=1\n", gxrm, tpl)
    t2i = m2i.log().decode("latin-1")
    ck("[inject] revert=skipped" in t2i and m2i.writes == [],
       "N2.4 INJECT=1 + DUMPMENU=0 still takes the release path (revert=skipped, zero writes)")

    # ------------------------------------------------------------------ N3 INJECT=1 REVERT=0
    print("\nN3 INJECT=1 REVERT=0: three stores in the v2 order, the row stays")
    m3 = boot(binp, CFG_INJ0, gxrm, tpl)
    t3 = m3.log().decode("latin-1")
    (HERE / "out" / "navprobe2-inject.log").write_bytes(m3.log())   # evidence for the report
    sub = word(m3.mem(0x05EB0928 + 4, 4))
    w3 = [(addr - MYM, size, value) for addr, size, value in m3.writes]
    ck(len(w3) == 3 and [x[0] for x in w3] == [4, 0, 0],
       "N3.1 exactly 3 stores, in the order +4 (sub), +0 (state/type), +0 (id)", str(w3))
    ck([x[2] for x in w3] == [sub, 0x01040000, 0x01040019],
       "N3.2 the three values: sub, {id=0,state=4,type=1}, {id=0x19,state=4,type=1}", str(w3))
    ck("inject_wseq=+04:%08X,+00:01040000,+00:01040019" % sub in t3,
       "N3.3 the payload's own write audit shows the same order", one(t3, "[inject] inject_wseq="))
    ck(m3.mem(MYM, 8) == struct.pack("<HBB", 0x19, 4, 1) + struct.pack("<I", sub),
       "N3.4 the row is {19 00 04 01 sub} after the flight", m3.mem(MYM, 8).hex(" "))
    ck("inject_recheck=1 inject_rewrite=0" in t3 and
       "inject_final=%s sig_ok=1 state_ok=1 id_ok=1" %
       ("19 00 04 01 %02X %02X %02X %02X" % (sub & 0xFF, (sub >> 8) & 0xFF,
                                             (sub >> 16) & 0xFF, (sub >> 24) & 0xFF)) in t3,
       "N3.5 one delayed re-check, no rewrite, signature and state both good",
       one(t3, "[inject] inject_final="))
    post = P.parse_log(t3, path="inject").named.get("mymenu_post")
    pre_blk = P.parse_log(t3, path="inject").named.get("mymenu")
    d3 = P.parse_log(t3, path="inject")
    diff = [i for i in range(MYM_LEN) if post[i] != pre_blk[i]] if post and pre_blk else []
    ck(post is not None and post[0:8] == m3.mem(MYM, 8) and all(i < 8 for i in diff),
       "N3.6 the post dump differs from the pristine page only inside the 8-byte row", str(diff[:6]))
    ck(d3.named.get("p15_pre_post") == d3.named.get("p15_pre") and
       d3.named.get("p15_aft_post") == d3.named.get("p15_aft"),
       "N3.7 the 0x40-byte windows around page 0x15 are unchanged by the injection")
    ck(m3.reads["funnel"] == 1, "N3.8 the funnel is still only read (never executed)",
       str(m3.reads))

    # ------------------------------------------------------------------ N4 INJECT=1 REVERT=1
    print("\nN4 INJECT=1 REVERT=1: two more stores in the reverse order, slot restored")
    m4 = boot(binp, CFG_INJ1, gxrm, tpl)
    t4 = m4.log().decode("latin-1")
    w4 = [(addr - MYM, size, value) for addr, size, value in m4.writes]
    ck(len(w4) == 5 and [x[0] for x in w4] == [4, 0, 0, 0, 4],
       "N4.1 5 stores: install + restore, id/state/type first and sub last", str(w4))
    ck([x[2] for x in w4[3:]] == [0, 0], "N4.2 the restore writes the original zero words")
    ck(m4.mem(MYM, 8) == b"\0" * 8, "N4.3 the slot is all zero again", m4.mem(MYM, 8).hex(" "))
    ck("revert=ok retry=0" in t4 and "readback=00 00 00 00 00 00 00 00" in t4,
       "N4.4 the log says revert=ok and shows the zero read-back", one(t4, "[inject] revert="))

    # ------------------------------------------------------------------ N5 state rewritten once
    print("\nN5 MenuRefreshStates rewrites state once -> one rewrite, final state good")
    m5 = boot(binp, CFG_INJ1, gxrm, tpl, rw_what="state", rw_at=2)
    t5 = m5.log().decode("latin-1")
    (HERE / "out" / "navprobe2-recheck.log").write_bytes(m5.log())  # evidence for the report
    ck(len(m5.writes) == 8, "N5.1 3 install + 3 rewrite + 2 restore stores", str(len(m5.writes)))
    ck("recheck round=1 diff=0x00000004 sig=1 state_ok=0" in t5,
       "N5.2 the re-check saw exactly the state byte changed", one(t5, "[inject] recheck round=1"))
    ck("rewrite=1 why=diff:0x00000004" in t5, "N5.3 one rewrite, reason = the state byte")
    ck("inject_recheck=2 inject_rewrite=1" in t5 and "sig_ok=1 state_ok=1 id_ok=1" in t5,
       "N5.4 recheck=2, rewrite=1, final signature and state good")

    # ------------------------------------------------------------------ N6 state rewritten always
    print("\nN6 MenuRefreshStates rewrites state every time -> 2 rewrites then stop")
    m6 = boot(binp, CFG_INJ1, gxrm, tpl, rw_what="state", rw_at=0)
    t6 = m6.log().decode("latin-1")
    ck("inject_recheck=3 inject_rewrite=2" in t6,
       "N6.1 exactly 3 re-checks and the documented 2 rewrites (bounded)", one(t6, "[inject] inject_recheck="))
    ck("inject_final=19 00 00 01" in t6 and "sig_ok=1 state_ok=0 id_ok=1" in t6,
       "N6.2 signature still says the row is OURS, state_ok=0 says the camera owns +2",
       one(t6, "[inject] inject_final="))
    ck(len(m6.writes) == 11, "N6.3 11 stores total: bounded, no infinite loop", str(len(m6.writes)))
    ck("revert=ok" in t6 and m6.mem(MYM, 8) == b"\0" * 8,
       "N6.4 after the bounded retries, REVERT=1 still restores the slot")

    # ------------------------------------------------------------------ N7 id cleared
    print("\nN7 the camera clears the id -> the re-check rewrites it")
    m7 = boot(binp, CFG_INJ1, gxrm, tpl, rw_what="id", rw_at=1)
    t7 = m7.log().decode("latin-1")
    ck("recheck round=1 diff=0x00000001 sig=0" in t7 and "inject_recheck=2 inject_rewrite=1" in t7,
       "N7.1 the re-check saw the id gone, rewrote once", one(t7, "[inject] recheck round=1"))
    ck("inject_final=19 00 04 01" in t7 and "id_ok=1" in t7,
       "N7.2 the final id is 0x19 again", one(t7, "[inject] inject_final="))

    # ------------------------------------------------------------------ N8 sub corrupted
    print("\nN8 the camera corrupts the sub -> read-back mismatch, the re-check rewrites")
    m8 = boot(binp, CFG_INJ1, gxrm, tpl, rw_what="sub", rw_at=1)
    t8 = m8.log().decode("latin-1")
    ck("match=0" in one(t8, "[inject] wrote="),
       "N8.1 the immediate state-excluded read-back says match=0", one(t8, "[inject] wrote="))
    ck("diff=0x000000F0" in t8 and "inject_recheck=2 inject_rewrite=1" in t8,
       "N8.2 the re-check saw the 4 sub bytes and rewrote once")
    ck("sig_ok=1" in one(t8, "[inject] inject_final="), "N8.3 the final signature is good")

    # ------------------------------------------------------------------ N9 presit code 1
    print("\nN9 presit code 1: a previous patch word is alive at the funnel")
    m9 = ProbeMachine2(binp, CFG_INJ1, gxrm, tpl)
    m9.plant(FUNNEL, PRE_PATCH[FUNNEL])
    m9.entry()
    t9 = m9.log().decode("latin-1")
    ck("presit=0480A442:94F6299E" in t9 and "0480A442:1" in one(t9, "[probe] presitcode="),
       "N9.1 the funnel reads as the known patch word and classifies as 1",
       one(t9, "[probe] presitcode="))
    ck("presite site=0480A442 name=swap_funnel val=94F6299E code=1 why=patch_alive" in t9,
       "N9.2 the per-site line says patch_alive")
    ck("presit_clean=0 prev=1" in t9, "N9.3 presit_clean=0 prev=1")
    ck("refuse=0x47 reason=persistence_site_not_clean" in t9,
       "N9.4 INJECT=1 refuses to install on top (0x47)")
    ck(m9.writes == [], "N9.5 zero writes: the refusal really is fail-closed", str(m9.writes))

    # ------------------------------------------------------------------ N10 presit code 2
    print("\nN10 presit code 2: an unknown word at the publisher")
    ma = ProbeMachine2(binp, CFG_INJ1, gxrm, tpl)
    ma.plant(0x041B4EE4, 0x12345678)
    ma.entry()
    ta = ma.log().decode("latin-1")
    ck("041B4EE4:2" in one(ta, "[probe] presitcode=") and "code=2 why=other" in ta,
       "N10.1 the publisher classifies as 2 (other)", one(ta, "[probe] presitcode="))
    ck("refuse=0x47" in ta and ma.writes == [],
       "N10.2 the same fail-closed refusal (0x47), zero writes", str(ma.writes))

    # ------------------------------------------------------------------ N11 MRS mismatch
    print("\nN11 MenuRefreshStates no longer matches the image")
    mb = ProbeMachine2(binp, CFG_SAFE, gxrm, tpl)
    mb.plant(MRS, 0x00000000)
    mb.entry()
    tb = mb.log().decode("latin-1")
    ck("mrs=0413E53A:00000000 orig=70B5F2F7 ok=0" in tb,
       "N11.1 the mismatch is logged (ok=0)", one(tb, "[probe] mrs="))
    ck("done=1" in tb and mb.writes == [], "N11.2 it is not fatal and still writes nothing")

    # ------------------------------------------------------------------ N12 the old gates
    print("\nN12 the three v1 gates still refuse with zero writes")
    mc = ProbeMachine2(binp, CFG_INJ1, gxrm, tpl)
    mc.uc.mem_write(MYM, b"\x01" + b"\0" * 7)
    mc.entry()
    tc = mc.log().decode("latin-1")
    ck("refuse=0x41" in tc and mc.writes == [],
       "N12.1 a slot that is not all zero is refused (0x41), zero writes", str(mc.writes))
    md = ProbeMachine2(binp, CFG_INJ1, gxrm, tpl)
    md.uc.mem_write(0x05EB0928 + 4, struct.pack("<I", 0x12345678))
    md.entry()
    td = md.log().decode("latin-1")
    ck("refuse=0x42" in td and md.writes == [],
       "N12.2 a sub outside the menu block is refused (0x42), zero writes", str(md.writes))
    me = ProbeMachine2(binp, CFG_INJ1, gxrm, tpl)
    me.mym_flip_at = 9
    me.entry()
    te = me.log().decode("latin-1")
    ck("refuse=0x43" in te and me.writes == [],
       "N12.3 bytes that changed between the read and the write are refused (0x43)",
       str(me.writes))
    ck(me.mem(MYM, 1) == b"\xAA", "N12.4 the foreign byte was left alone")

    # ------------------------------------------------------------------ N13 budget + narrow scan
    print("\nN13 HOLD is a real budget; SCANLO/SCANHI narrow the walk")
    mf = boot(binp, b"PROBE=1\nHOLD=2500\n", gxrm, tpl)
    tf = mf.log().decode("latin-1")
    ck("samples_done=2" in tf and "cut=1" in tf,
       "N13.1 HOLD=2500 cuts the flight to 2 samples", [x for x in tf.splitlines()
                                                        if x.startswith("[probe] samples_done")])
    ck("settle=1250" in tf, "N13.2 the settle was clamped to budget/2")
    lo, hi = 0x05EB0300, 0x05EB1000
    mg = boot(binp, b"PROBE=1\nHOLD=8000\nSCANLO=0x05EB0300\nSCANHI=0x05EB1000\n", gxrm, tpl)
    tg = mg.log().decode("latin-1")
    dg = P.parse_log(tg, path="narrow")
    rg = P.analyse(dg, tpl)
    refg = ref_scan(mg.mem(0x05E00000, 0x600000), lo, hi)
    ck({int(x["addr"], 16) for x in rg["matches"]} == set(refg),
       "N13.3 the candidate list is exactly the reference over the narrow window")
    ck("scan lo=05EB0300 hi=05EB1000" in tg and
       sum(x["hits"] for x in dg.segs) == len(rg["matches"]),
       "N13.4 the log carries the requested window and the segment hits add up")

    # ------------------------------------------------------------------ N14 determinism
    print("\nN14 determinism")
    mh = boot(binp, CFG_SAFE, gxrm, tpl)
    mi = boot(binp, CFG_SAFE, gxrm, tpl)
    ck(mh.log() == mi.log(), "N14.1 two identical boots produce identical logs")

    # ------------------------------------------------------------------ N15 shipped cards
    print("\nN15 the shipped card CFGs")
    safe = HERE / "card" / "GX9卡-探针v2-安全" / "NOVAHOLD.CFG"
    inj = HERE / "card" / "GX9卡-探针v2-注入" / "NOVAHOLD.CFG"
    for path, want_inj, want_rev in ((safe, "inject=0", "revert=1"),
                                     (inj, "inject=1", "revert=0")):
        raw = path.read_bytes()
        ck(len(raw) < 511, "N15.1 %s is %d B (< the payload's 511)" % (path.parent.name, len(raw)))
        mj = boot(binp, raw, gxrm, tpl)
        tj = mj.log().decode("latin-1")
        ck(want_inj in tj and want_rev in tj,
           "N15.2 %s parses to %s %s" % (path.parent.name, want_inj, want_rev),
           one(tj, "[probe] settle="))
        if want_inj == "inject=0":
            ck(mj.writes == [], "N15.3 the 安全 card writes nothing", str(mj.writes))
            ck("scan lo=06130000 hi=06140000" in tj, "N15.4 the 安全 card uses the narrow scan")
        else:
            ck(len(mj.writes) == 3, "N15.5 the 注入 card writes exactly the 3 install stores",
               str(len(mj.writes)))
            ck(mj.mem(MYM, 2) == b"\x19\x00", "N15.6 the 注入 card leaves the row in place")

    print("\ntest_navprobe2_unicorn: %d passed, %d failed" % (PASS, FAIL))
    if FAILS:
        print("failed: " + ", ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
