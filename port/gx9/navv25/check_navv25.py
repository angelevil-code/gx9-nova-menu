#!/usr/bin/env python3
"""check_navv25.py -- static checks for the navv25 payload (navv23 + PSTYLE_PROBE + the 4th region).

These are the properties a source/binary inspection can prove WITHOUT booting:
  C1  the sealed image / GXLD head / GX9S trailer / entry address are intact;
  C2  the guard is INERT when SUBMIT_GUARD=0 (navv23's property, unchanged);
  C3  the five guard steps are in the promised order (navv23, unchanged);
  C4  the mask comes from the compiled field tables (navv23, unchanged);
  C5  the guard's three limits exist (navv23, unchanged);
  C6  the log surface, INCLUDING navv25's a:\\NAVPS.LOG and its "no effect" wording;
  C7  all SIX CFG switches are parsed and latched (navv23's three + navv25's three);
  C8  the measurement round is intact (navv23);
  C9  the .bss grew by the fourth region and the probe's own buffers, and nothing else;
  C10 PSTYLE_PROBE is a bench flight: it needs REAL=1 AND SUBMIT_GUARD=1, it uses the SAME
      G_BLOCK + p_call(0x04270043) recipe, its two submits are guarded with an EMPTY mask, the
      completion handshake (+0x14) and the rejection ledger are read BEFORE the guard restores or
      rolls anything back, and the payload writes NEITHER 0x061293F8 NOR 0x061387B4 (no code hook,
      no firmware-state store);
  C11 the fourth region is OFF by default: the snapshot/diff functions return/no-op when the
      latch is 0, no log token is printed when PSTYLE_PROBE=0, and no NAVPS file exists.

usage: python port/gx9/navv25/check_navv25.py --elf ... --bin ... --sealed ... --nm ...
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
SG_MENU, SG_MENU_LEN = 0x05EB0000, 0x9800
# navv23's .bss, from port/gx9/navv23/out/navanav.size.txt (the pinned parent)
NAVV23_BSS = 385189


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


def sizes_from_readelf():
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
    ck(len(sealed) > 250000, "the image carries the navv23 guard + the navv25 probe",
       "%d B" % len(sealed))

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
    field_addr = re.findall(r"0x06138[0-9A-Fa-f]{3}u?", sg) + re.findall(r"0x0613B[0-9A-Fa-f]{3}u?",
                                                                         sg)
    ck(not field_addr, "submit_guard.c contains no hand-written field address", str(field_addr))
    sg_hdr = read("submit_guard.h")
    ck("SG_WIN      0x06137C90u" in sg_hdr and "SG_EEP      0x03EAF000u" in sg_hdr
       and "SG_CTR      0x03E9F100u" in sg_hdr,
       "the three setting regions are named once, in the header")

    # ==========================================================================================
    print("\nC5 the guard's three limits")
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
    print("\nC6 the log surface (navv23's + navv25's)")
    for s in (b"NAVGUARD.LOG", b"NAVPS.LOG", b"Rolled back\x00", b"Rollback failed\x00",
              b"guard=", b"p0gd ", b"p9gd ", b"PS probe: no effect", b"PS probe: ok",
              b"pstyle=no effect", b"pscrit psflag=", b"psprobe=1"):
        ck(s in sealed, "the image contains %r" % s)
    ck('" guard="' in p0 and '" guard="' in p9, "both page writers print guard=")
    ck('" rb="' in p0 and 'sg_rb_name(grb)' in p0, "the p0wr line prints rb=ok|fail")
    ck("sgmax=" in nav and "sgside=" in nav and "sgctr=" in nav and "sgok=" in nav,
       "the summary carries the guard census fields")

    # ==========================================================================================
    print("\nC7 the CFG switches")
    for key in ("SUBMIT_GUARD", "GUARD_WIN", "GUARD_MEASURE",
                "PSTYLE_PROBE", "PSTYLE_ITEM", "PSTYLE_VALUE"):
        ck('"%s"' % key in nav, "navanav.c parses %s" % key)
    ck("sg_set_win((int)cfg.gwin)" in nav and "sg_set_on((int)cfg.guard)" in nav
       and "sg_set_measure(" in nav and "sg_set_menu(" in nav,
       "the four guard/probe switches are latched together, before the first page build")
    ck(nav.index("sg_set_on((int)cfg.guard)") < nav.index("key_setup()"),
       "the latch runs before key_setup()/the page model")
    ck("sg_reset();" in nav and "ps_reset();" in nav, "the counters are reset per flight")
    ck("cfg.psprobe = 0u;" in nav, "PSTYLE_PROBE defaults to 0 (navv23 byte for byte)")
    ck("cfg.psitem = 0x001Fu;" in nav, "PSTYLE_ITEM defaults to 0x001F (the reachable item)")
    ck("cfg.psvalue = 0u;" in nav, "PSTYLE_VALUE defaults to 0 (the neutral accepted value)")
    ck("if (cfg_num(cfgbuf, i, k, 0u, 0xFFFFu, &cfg.psitem))" in nav,
       "PSTYLE_ITEM is range-checked against 0xFFFF")
    ck("if (cfg_num(cfgbuf, i, k, 0u, 0xFFFFu, &cfg.psvalue))" in nav,
       "PSTYLE_VALUE is range-checked against 0xFFFF")

    # ==========================================================================================
    print("\nC8 the measurement round (navv23, unchanged)")
    ck("SG_MLOG_MAX" in sg_hdr and "sg_mlog_flush" in sg, "the round's log buffer + flush exist")
    ck("sg_measure_round" in sg and "!sg_on_v || !sg_meas_v || sg_meas_ran" in sg,
       "the round runs once, and only with both switches")
    ck("sg_measure_base()" in sg and "sg_measure_residual()" in sg,
       "the round takes a before-image and re-snapshots at the end")
    ck("round=" in sg and "residual=" in sg, "the round line carries round=/residual=")
    ck("sg_measure_arm" in p0 and "sg_measure_disarm" in p0 and "sg_measure_arm" in p9,
       "both pages restore with the same guarded path")
    ck(re.search(r"if \(cfg\.gmeasure && cfg\.real && !sg_measure_done\(\)", nav) is not None,
       "navanav.c triggers the round at the 2nd suppressed exchange")

    # ==========================================================================================
    print("\nC9 sizes")
    sz = sizes_from_readelf()
    data_sz = sz.get(".data", 0)
    bss_sz = sz.get(".bss", 0)
    ck(0 < data_sz <= 0x2000, ".data is inside its 8 KiB slot", "%d B" % data_sz)
    need = SG_MENU_LEN          # navv23 already carries its three snapshot images
    extra = bss_sz - NAVV23_BSS
    ck(extra >= need, "the .bss grew by the fourth region on top of navv23's three images",
       "%d B vs %d needed" % (extra, need))
    ck(extra <= need + 12000, "and not by much more (probe log + summary buffers only)",
       "%d B total (+%d)" % (bss_sz, extra))
    ck(bss_sz < 0xB33000 - 0x00A521A8, "the .bss stays inside the payload slot",
       "%d B" % bss_sz)
    ck(need + 2000 <= extra <= need + 4000,
       "the growth is the fourth region + ~2.5 KiB of probe state (log/summary/counters)",
       "+%d" % extra)

    # ==========================================================================================
    print("\nC10 PSTYLE_PROBE: the fourth region and the no-code-hook recipe")
    ck("SG_MENU       0x05EB0000u" in sg_hdr, "the fourth region starts at 0x05EB0000")
    ck("SG_MENU_LEN   0x9800u" in sg_hdr, "the fourth region covers 0x9800 bytes")
    ck(SG_MENU + SG_MENU_LEN == 0x05EB9800, "the fourth region ends at 0x05EB9800 (arithmetic)")
    ck("SG_PS_MAXDIFF 0x100u" in sg_hdr, "the first-submit derived-diff cap is 0x100 (127 < 256)")
    ck("static u8  sg_menu[SG_MENU_LEN];" in sg, "the fourth region has its own snapshot buffer")
    ck(re.search(r"void sg_menu_snap\(void\)\s*\{\s*u32 k;\s*if \(!sg_menu_v\) return;", sg)
       is not None, "sg_menu_snap() is a no-op when the region is disabled")
    ck(re.search(r"u32 sg_menu_diff\(void\)\s*\{\s*u32 k, n = 0u;\s*if \(!sg_menu_v\) return 0u;", sg)
       is not None, "sg_menu_diff() returns 0 when the region is disabled")
    ck("sg_menu_rebase()" in sg and "for (k = 0u; k < SG_MENU_LEN; k++) sg_menu[k] = p_peek8(SG_MENU + k);"
       in sg, "the baseline is re-read between the two submits")
    ck("if (!sg_menu_on() || ps_ran) return 0;" in sg,
       "the probe runs at most once and only when armed")
    ck(re.search(r"sg_set_menu\(\(cfg\.guard && cfg\.real && cfg\.psprobe\) \? 1 : 0\);", nav)
       is not None, "the probe cannot arm without REAL=1 AND SUBMIT_GUARD=1")
    ck(re.search(r"if \(sg_menu_on\(\) && cfg\.real && !ps_probe_done\(\) && st\.frames >= 2u",
                 nav) is not None,
       "the probe triggers at the 2nd suppressed exchange, once per flight")
    ck("ps_probe_run((u16)cfg.psitem, (u16)cfg.psvalue)" in nav,
       "the trigger uses the card's PSTYLE_ITEM/PSTYLE_VALUE")
    ck('"PS probe: no effect"' in nav and '"PS probe: ok"' in nav,
       "the screen says ok / no effect")
    ck("if (!ps_log_n) return 0u;" in sg, "no NAVPS file is written when the probe did not run")
    ck("if (!sg_menu_on()) return \"\";" in sg,
       "no psprobe= token is printed when the region is disabled")
    ck("if (cfg.psprobe) {" in nav and "ps_report_line()" in nav,
       "the summary prints the probe line only when the card asks for it")
    # the recipe: G_BLOCK fields + p_call(0x04270043), and an EMPTY mask
    fn = re.search(r"u32 p0_l2_submit_hs\(u16 item, u16 value\)\s*\{(.*?)\n\}", p0, re.S)
    ck(fn is not None, "p0_l2_submit_hs() exists")
    fbody = fn.group(1) if fn else ""
    ck("p_poke16(P0_GBLOCK + 0x2u, item)" in fbody
       and "p_poke16(P0_GBLOCK + 0x4u, value)" in fbody
       and "p_poke8 (P0_GBLOCK + 0xau, 2u)" in fbody
       and "p_poke32(P0_GBLOCK + 0xcu, P0_ROW_TABLE)" in fbody,
       "it fills the SAME G_BLOCK fields the commit path fills")
    ck("p_call(P0_FW_DISPATCH | 1u, 0u, 0u, 0u, 0u)" in fbody,
       "it calls the verified dispatcher (0x04270043), nothing else")
    ck("for (i = 0; i < (u32)sizeof gp; i++) b[i] = 0u;" in fbody,
       "the guard mask is EMPTY: every setting-region byte is a side write")
    ck(fbody.index("p0_l2_rej_v = (u32)p_peek16(SG_PS_REJ);") < fbody.index("sg_end()"),
       "the rejection ledger is read BEFORE the guard's rollback")
    ck(fbody.index("hs = (u32)p_peek8(P0_GBLOCK + 0x14u);") < fbody.rindex("p0_gb_save[i]"),
       "the completion handshake is read BEFORE G_BLOCK is restored")
    ck(fbody.index("p_poke8 (P0_GBLOCK + 0x14u, 0u);") < fbody.index("p_call(P0_FW_DISPATCH"),
       "the handshake is cleared BEFORE the submit (so one run is observable)")
    ck("u32 p0_l2_last_rej(void)" in p0, "the pre-rollback ledger has an accessor")
    ck("ps_apply(void) { return ps_case(); }" in sg,
       "psapply is derived from pscase (the +0x14 path necessarily ran bl 0x0413E53A)")
    ck("ps_flag0_v == 0u && ps_flag1_v == 1u && ps_flag2_v == 1u" in sg,
       "the success criterion requires the psflag 0->1 receipt")
    ck("ps_reg1_v <= SG_PS_MAXDIFF && ps_reg2_v == 0u" in sg,
       "the success criterion is idempotence: first <= 0x100, second == 0")
    ck("ps_win() == 0u && ps_eep() == 0u && ps_ctr() == 0u && ps_mir() == 0u" in sg,
       "the success criterion requires zero setting-region bytes")
    # no code hook / no firmware state store
    ck("gx9_code_write" not in sg and "smpsync" not in sg.lower(),
       "the probe module patches NO firmware code")
    ck("0x84003AB3" not in read("submit_guard.c") + read("page0_live.c") + read("navanav.c")
       and "0x04003AB2" not in read("submit_guard.c") + read("page0_live.c") + read("navanav.c"),
       "the known-crash 0x84003AB3 path appears nowhere")
    ck("p_poke32(SG_PS_FLAG" not in sg and "p_poke16(SG_PS_REJ" not in sg
       and "p_poke32(SG_PS_FLAG" not in p0 and "p_poke16(SG_PS_REJ" not in p0,
       "the payload never writes the receipt or the rejection ledger")
    ck('p_file_write("a:\\\\NAVPS.LOG"' in read("submit_guard.c"),
       "a:\\NAVPS.LOG is written by the probe module")

    # ==========================================================================================
    print("\nC11 the fourth region is OFF by default")
    ck('PSTYLE_PROBE=0 is' in read("submit_guard.h")
       or "PSTYLE_PROBE=0" in read("submit_guard.h"),
       "the header documents the OFF default")
    ck("static int sg_menu_v;" in sg,
       "the latch is a single static flag (0 = no snapshot, no log, no file)")
    ck(sg.count("if (!sg_menu_v) return") >= 3,
       "all three fourth-region entry points short-circuit when disabled")
    ck(sg.count('"psprobe=1 pst="') == 1, "psprobe= is spelled once, in ps_report_line()")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d static checks: navv25 adds the fourth audit region and the PSTYLE probe as an "
          "explicit bench flight, with the SAME guarded G_BLOCK + p_call recipe and no code hook."
          % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
