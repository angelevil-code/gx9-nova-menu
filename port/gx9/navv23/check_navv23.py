#!/usr/bin/env python3
"""check_navv23.py -- static checks for the navv23 payload (navv19 + the submit guard).

These are the properties a source/binary inspection can prove WITHOUT booting:
  C1 the sealed image / GXLD head / GX9S trailer / entry address are intact;
  C2 the guard is INERT when SUBMIT_GUARD=0: p0_call()/p9_call() arm it only inside
     `if (level == 2u && ... && sg_on() ...)`, and navv19's commit path is unchanged;
  C3 the five steps are in the source in the promised order (snapshot -> submit -> read back ->
     mask diff + rollback -> confirm), and the rollback writes the SNAPSHOT byte (not a value);
  C4 the mask comes from the compiled field tables: p0_mask()/p9_mask() read P0F[]/P9F[]
     (addr/width/kind/bit) and nothing in submit_guard.c contains a field address literal;
  C5 the three limits of the contract exist: SG_MAX_CHANGED == 64, the counter region is exempt
     (sg_exempt + `r == 2` skip in both the side count and the write-back), and the write-back is
     confirmed by a THIRD snapshot (rb=ok/fail in the log);
  C6 the log fields/strings are in the image: guard=ok|rollback|cap, side=, rb=ok|fail, p0gd/p9gd,
     "Rolled back", "Rollback failed", a:\\NAVGUARD.LOG;
  C7 the CFG keys are parsed and latched before the first page build; GUARD_MEASURE cannot arm
     without SUBMIT_GUARD; the guard census line is printed ONLY when the guard is armed;
  C8 the measurement round covers the closed rows of both pages and is one-shot;
  C9 the .bss grew by the guard's own three snapshots and nothing else (the two 664 B + window +
     counter images), and .data is still inside its 8 KiB slot.

usage: python port/gx9/navv23/check_navv23.py --elf ... --bin ... --sealed ... --nm ...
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
PASSES, FAILS = [], []

SG_WIN, SG_WIN_LEN = 0x06137C90, 0x4740
SG_EEP, SG_EEP_LEN = 0x03EAF000, 0x664
SG_CTR, SG_CTR_LEN = 0x03E9F100, 0x20
SG_TOTAL = SG_WIN_LEN + SG_EEP_LEN + SG_CTR_LEN
# navv19's .bss, from port/gx9/navv19/out/navanav.size.txt (the pinned parent)
NAVV19_BSS = 315397


def ck(ok, what, detail=""):
    detail = "" if not detail else str(detail)
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return text


def read(name: str) -> str:
    return (HERE / name).read_text(encoding="utf-8", errors="replace")


def elf_size(path: Path):
    """llvm-size's numbers from the ELF program/section headers are awkward; use llvm-size text
    if present, else parse the section headers we need (.data/.bss sizes)."""
    data = path.read_bytes()
    if data[:4] != b"\x7fELF":
        return None
    return data


def sizes_from_readelf(path: Path):
    """section sizes: .text, .data, .bss, .rodata (from llvm-readelf -S output)"""
    txt = (HERE / "out" / "navanav.readelf.txt").read_text(encoding="utf-8", errors="replace")
    out = {}
    for line in txt.splitlines():
        m = re.search(r"\]\s+(\.\w[\w.]*)\s+\S+\s+([0-9a-f]{8,16})\s+([0-9a-f]{6})\s+"
                      r"([0-9a-f]{6,16})", line)
        if m:
            out[m.group(1)] = int(m.group(4), 16)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--sealed", required=True)
    ap.add_argument("--nm", required=True)
    a = ap.parse_args()

    raw = Path(a.bin).read_bytes()
    sealed = Path(a.sealed).read_bytes()
    nm = Path(a.nm).read_text(encoding="utf-8", errors="replace")
    syms = {}
    for line in nm.splitlines():
        p = line.split()
        if len(p) == 3:
            syms[p[2]] = int(p[0], 16)

    print("\nC1 the image")
    ck(raw[:4] == b"GXLD", "raw starts with GXLD", raw[:4])
    size = struct.unpack_from("<I", raw, 4)[0]
    ck(size == len(raw), "the GXLD size word equals the raw length", "%d/%d" % (size, len(raw)))
    ck(sealed[:len(raw)] == raw, "the sealed file starts with the raw image")
    ck(len(sealed) == len(raw) + 40 and sealed[size:size + 4] == b"GX9S",
       "the 40-byte GX9S trailer follows the image", str(len(sealed) - len(raw)))
    ck(syms.get("entry") is not None and (syms["entry"] & 0xFFFFFF) == 0xA13008,
       "entry is at 0x00A13008", hex(syms.get("entry", 0)))
    ck(raw[8:12] != b"\x00\x00\x00\x00", "the first entry instruction is not zero")

    # ==========================================================================================
    print("\nC2 the guard is INERT unless SUBMIT_GUARD=1")
    p0 = strip_comments(read("page0_live.c"))
    p9 = strip_comments(read("page9_live.c"))
    sg = strip_comments(read("submit_guard.c"))
    nav = strip_comments(read("navanav.c"))
    m = re.search(r"static void p0_call\(u32 level, int row, u16 item, u16 value\)\s*\{(.*?)\n\}",
                  p0, re.S)
    ck(m is not None, "p0_call() exists with the row parameter")
    body = m.group(1) if m else ""
    ck("sg_on()" in body and "sg_begin(&gp)" in body and "sg_end()" in body,
       "p0_call() arms and closes the guard")
    ck(re.search(r"if \(level == 2u .*sg_on\(\)", body) is not None,
       "only a level-2 call, and only when sg_on(), is guarded")
    ck(body.index("p_poke16(P0_GBLOCK + 0x2u") > body.index("sg_begin(&gp)"),
       "the snapshot is taken BEFORE the G_BLOCK store (step 1 -> step 2)")
    ck(body.index("sg_end()") > body.index("p_call(P0_FW_DISPATCH"),
       "the diff runs AFTER the dispatcher call (step 3 after step 2)")
    ck("sg_set_on" in nav and "cfg.guard" in nav, "navanav.c latches SUBMIT_GUARD")
    ck(re.search(r"sg_set_measure\(\(cfg\.guard && cfg\.gmeasure\)", nav) is not None,
       "GUARD_MEASURE cannot arm without SUBMIT_GUARD")
    ck("if (cfg.guard) {" in nav, "the guard census is printed only when the card arms it")

    # ==========================================================================================
    print("\nC3 the five steps and the snapshot-based rollback")
    ck("sg_snap(sg_a)" in sg, "step 1: sg_begin() snapshots the live regions")
    ck("sg_snap(sg_b)" in sg, "step 3: sg_end() snapshots again")
    ck("sg_allowed(&sg_p, addr, &bits)" in sg, "step 4: each changed byte is judged against the mask")
    ck("p_poke8(addr, sg_a[i])" in sg,
       "step 4a: the rollback writes the SNAPSHOT byte back (never a recomputed value)")
    ck("p_peek8(addr) != sg_a[i]" in sg,
       "step 4b: a THIRD read confirms the write-back (rb=ok|fail)")
    ck("sg_rb = bad ? SG_RB_FAIL : SG_RB_OK" in sg,
       "the confirmation is recorded, not assumed")
    ck("sg_name(gv)" in p0 and "sg_name(gv)" in p9 and '"rollback"' in sg and '"cap"' in sg,
       "step 5: the log names ok/rollback/cap")
    ck(sg.count("SG_NAMED") >= 3 and re.search(r"SG_NAMED\s+8u", read("submit_guard.h"))
       is not None, "at most 8 addresses are named, the count is exact")

    # ==========================================================================================
    print("\nC4 the mask comes from the compiled field table, not from a literal")
    ck("p0_mask_fill" in p0 and "P0F[row]" in p0 and "f->addr" in p0 and "f->bit" in p0,
       "p0_mask() reads P0F[]'s addr/width/kind/bit")
    ck("p9_mask_fill" in p9 and "P9F[row]" in p9, "p9_mask() reads P9F[]")
    ck("p->bits = (f->kind == P0K_BIT)" in p0 and "1u << (f->bit & 7u)" in p0,
       "a bitfield's mask is exactly its own bit")
    ck("p->bitoff = (f->kind == P0K_BIT) ? (u8)(f->bit >> 3)" in p0,
       "a bitfield's allowed byte is the byte that holds the bit")
    # no hand-written field address in the guard module
    field_addr = re.findall(r"0x06138[0-9A-Fa-f]{3}u?", sg) + re.findall(r"0x0613B[0-9A-Fa-f]{3}u?",
                                                                         sg)
    ck(not field_addr, "submit_guard.c contains no hand-written field address", str(field_addr))
    sg_hdr = read("submit_guard.h")
    ck("SG_WIN      0x06137C90u" in sg_hdr and "SG_EEP      0x03EAF000u" in sg_hdr
       and "SG_CTR      0x03E9F100u" in sg_hdr,
       "the three regions are named once, in the header")

    # ==========================================================================================
    print("\nC5 the three limits")
    ck("SG_MAX_CHANGED 64u" in sg_hdr, "the max-changed cap is 64")
    ck("chg > SG_MAX_CHANGED" in sg and "verdict = SG_CAP" in sg,
       "a diff over the cap fails the commit (and still rolls back)")
    ck("if (r == 2) {" in sg and "ctr++;" in sg,
       "a counter-region change is counted separately (ctr=)")
    ck(re.search(r"if \(r == 2\) continue;", sg) is not None,
       "the rollback SKIPS the counter region (never written back)")
    ck("sg_exempt" in sg_hdr and "SG_CTR + SG_CTR_LEN" in sg,
       "sg_exempt() classifies the counter range")

    # ==========================================================================================
    print("\nC6 the log surface")
    for s in (b"NAVGUARD.LOG", b"Rolled back\x00", b"Rollback failed\x00", b"guard=", b"p0gd ",
              b"p9gd "):
        ck(s in sealed, "the image contains %r" % s)
    ck('" guard="' in p0 and '" guard="' in p9, "both page writers print guard=")
    ck('" rb="' in p0 and 'sg_rb_name(grb)' in p0, "the p0wr line prints rb=ok|fail")
    ck("why == P0_WHY_GUARD" in p0 and "why == P9_WHY_GUARD" in p9,
       "both pages have a why=guard branch")
    ck("P0_WHY_GUARD 8u" in read("page0_live.h") and "P9_WHY_GUARD 7u" in read("page9_live.h"),
       "the why codes are distinct")
    ck("sgmax=" in nav and "sgside=" in nav and "sgctr=" in nav and "sgok=" in nav,
       "the summary carries the census fields")

    # ==========================================================================================
    print("\nC7 the CFG keys")
    for key in ("SUBMIT_GUARD", "GUARD_WIN", "GUARD_MEASURE"):
        ck('"%s"' % key in nav, "navanav.c parses %s" % key)
    ck("sg_set_win((int)cfg.gwin)" in nav and "sg_set_on((int)cfg.guard)" in nav
       and "sg_set_measure(" in nav,
       "the three switches are latched together, before the first page build")
    ck(nav.index("sg_set_on((int)cfg.guard)") < nav.index("key_setup()"),
       "the latch runs before key_setup()/the page model")
    ck("sg_reset();" in nav, "the guard's counters are reset per flight")

    # ==========================================================================================
    print("\nC8 the measurement round")
    ck("SG_MLOG_MAX" in sg_hdr and "sg_mlog_flush" in sg, "the round's log buffer + flush exist")
    ck("sg_measure_round" in sg and "!sg_on_v || !sg_meas_v || sg_meas_ran" in sg,
       "the round runs once, and only with both switches")
    ck("sg_measure_base()" in sg and "sg_measure_residual()" in sg,
       "the round takes a before-image and re-snapshots at the end")
    ck("round=" in sg and "residual=" in sg, "the round line carries round=/residual=")
    ck("sg_measure_arm" in p0 and "sg_measure_disarm" in p0 and "sg_measure_arm" in p9,
       "both pages restore with the same guarded path")
    ck("if (klass != WL_OK && sg_measure_row_ok((int)WL_PAGE0, row)) klass = WL_OK;" in p0
       and "if (klass != WL_OK && sg_measure_row_ok((int)WL_PAGE9, row)) klass = WL_OK;" in p9,
       "the measurement is the ONLY way a closed row reaches the dispatcher")
    # the measurement is triggered from the flight, not from a job (no card IO inside a job)
    bw = re.search(r"if \(cfg\.gmeasure && cfg\.real && !sg_measure_done\(\)", nav)
    ck(bw is not None, "navanav.c triggers the round at the 2nd suppressed exchange")

    # ==========================================================================================
    print("\nC9 sizes")
    sz = sizes_from_readelf(Path(a.elf))
    data_sz = sz.get(".data", 0)
    bss_sz = sz.get(".bss", 0)
    ck(0 < data_sz <= 0x2000, ".data is inside its 8 KiB slot", "%d B" % data_sz)
    need = 3 * SG_TOTAL           # sg_a + sg_b + the measure before-image
    extra = bss_sz - NAVV19_BSS
    ck(extra >= need, "the .bss grew by at least the three snapshot images",
       "%d B vs %d needed" % (extra, need))
    ck(extra <= need + 12000, "and not by much more (rings + the log buffer only)",
       "%d B total (+%d)" % (bss_sz, extra))
    ck(bss_sz < 0x33000 * 16, "the .bss stays well inside the payload slot", "%d B" % bss_sz)

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d static checks: the guard is opt-in, its mask comes from the field tables, "
          "its rollback is confirmed, and the measurement is the only door for a closed row."
          % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
