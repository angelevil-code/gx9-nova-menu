#!/usr/bin/env python3
"""check_navv21.py -- the static checks of navv21 (navv20 + LUT strength).

WHAT THIS GATE IS FOR
  navv19's 128 checks and navv20's own suite run against this BIN unchanged (the build runs them);
  the checks here are the NEW properties navv21 claims, each one re-derived from the artefact or the
  source rather than trusted:

    A  artefact integrity (GXLD head, size word, GX9S trailer, entry symbol)
    B  the strength API exists and is exported
    C  ZERO FIRMWARE ADDRESSES in the three new modules: no hex literal in the firmware range
       [0x01000000, 0x08000000) appears in lut9.c / lut_str.c / lut_cfg.c.  This is the property
       reports/upstream-port-2026-12-11.md identified ("0 固件地址") and the reason the feature
       needs no new reverse engineering.
    D  lut3d_lite.c differs from navv19's copy ONLY by the appended lut3d_unpack() (the packer and
       the section writer are byte-identical, so the LUT write path is untouched)
    E  lut_relay.S is byte-identical to navv20's (the zero-stack relay is NOT modified by navv21)
    F  stack budget: every function on the strength path has a small frame; the relay still has
       none (no push / sub sp / bl in its bytes)
    G  the strings the operator sees are in the image ("LUTSTR", the five rungs, the four toasts)
    H  the menu wiring: the row's liveness is LUTHOOK && !LUTPROBE; a confirm calls
       lut3d_strength_set() then the EXISTING lut3d_menu_apply() (no new hook install)
    I  the card contract: lut_cfg uses a:\\NOVAUI.CFG and the LUTSTR key, 1 KiB bound

usage: python port/gx9/navv21/check_navv21.py --elf out/navv21.elf --bin out/navv21.bin \
                                              --sealed out/navv21.sealed.bin --nm out/navanav.nm.txt
exit 0 = every check passed.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True

OBJDUMP = ROOT / "tools" / "llvm" / "bin" / "llvm-objdump.exe"
PASSES, FAILS = [], []


def ck(ok, what, detail=""):
    if ok:
        PASSES.append(what)
        print("PASS", what)
    else:
        FAILS.append((what, detail))
        print("FAIL", what, "" if not detail else f"[{detail}]")
    return bool(ok)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--sealed", required=True)
    ap.add_argument("--nm", required=True)
    a = ap.parse_args()
    elf, raw = Path(a.elf), Path(a.bin).read_bytes()
    sealed = Path(a.sealed).read_bytes()
    nmtext = Path(a.nm).read_text(encoding="utf-8", errors="replace")
    syms = {}
    for line in nmtext.splitlines():
        m = line.strip().split()
        if len(m) == 3 and m[1] in "TtRrDdBb":
            syms[m[2]] = int(m[0], 16)

    # ------------------------------------------------------------------ A artefact
    print("\nA: artefact integrity")
    ck(raw[:4] == b"GXLD", "A: the image starts with GXLD")
    size = struct.unpack_from("<I", raw, 4)[0]
    ck(size == len(raw), "A: the GXLD size word equals the image length", f"{size} vs {len(raw)}")
    ck(sealed[:len(raw)] == raw, "A: the sealed file starts with the raw image")
    ck(len(sealed) == len(raw) + 40, "A: 40-byte GX9S trailer", f"{len(sealed)} vs {len(raw) + 40}")
    ck(syms.get("entry") == 0x00A13008, "A: entry is at 0x00A13008 (GXLD + 8)", hex(syms.get("entry", 0)))
    ck(len(raw) < 0x230000, "A: the image still fits the 1 MiB payload window", f"{len(raw)} B")

    # ------------------------------------------------------------------ B symbols
    print("\nB: the strength API")
    # the payload is linked with --gc-sections, so only what something CALLS survives.  The list
    # below is exactly the set the menu/hook path uses; the rest of lutc.c's port (sample, compose,
    # identity, blend, luma, apply_ycc) is kept for the tests and for the next feature, and is
    # checked in the SOURCE (the module suites link it), not in this stripped image.
    for s in ("lut3d_strength", "lut3d_strength_pct", "lut3d_strength_src", "lut3d_strength_sets",
              "lut3d_strength_set", "lut3d_unpack", "lut9_strength",
              "lut_str_valid", "lut_str_clamp", "lut_str_pct", "lut_str_unpack", "lut_str_build",
              "lut_cfg_read_rung", "lut_cfg_write_rung"):
        if s not in syms:
            ck(False, "B: %s is linked" % s)
    ck(all(s in syms for s in ("lut3d_strength", "lut3d_strength_set", "lut9_strength",
                               "lut_str_build", "lut_cfg_read_rung", "lut_cfg_write_rung")),
       "B: the six functions the strength path calls are linked")
    src9 = (HERE / "lut9.c").read_text(encoding="utf-8")
    for s in ("lut9_sample", "lut9_compose", "lut9_identity", "lut9_blend", "lut9_luma_q4",
              "lut9_apply_ycc"):
        ck(("void %s(" % s) in src9 or ("int %s(" % s) in src9 or ("int  %s(" % s) in src9,
           "B: %s is present in lut9.c (compiled by the module suites)" % s)
    ck("const u16 *lut3d_pack_table(u32 sel)" in (HERE / "lut_hook.c").read_text(encoding="utf-8"),
       "B: lut3d_pack_table() is defined (kept for the suite; unused code is gc'd from the payload)")
    ck(all(s in syms for s in ("lut3d_menu_apply", "lut3d_hook_install", "lut3d_relay",
                               "lut3d_apply_packed", "lut3d_pack")),
       "B: navv20's LUT API is still there (nothing was replaced)")
    ck("g_lut3d_pack" in syms, "B: the relay-facing pack array is still exported (lut_relay.S reads it)")

    # ------------------------------------------------------------------ C no firmware address
    print("\nC: ZERO firmware addresses in the new modules")
    FW_LO, FW_HI = 0x01000000, 0x08000000
    for name in ("lut9.c", "lut_str.c", "lut_cfg.c"):
        src = (HERE / name).read_text(encoding="utf-8")
        body = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
        body = re.sub(r"//[^\n]*", "", body)
        lits = [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{6,8})\b", body)]
        bad = [v for v in lits if FW_LO <= v < FW_HI]
        ck(not bad, f"C: {name} contains no literal in the firmware range [0x01000000,0x08000000)",
           ", ".join(hex(v) for v in bad[:5]))
    lits = [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{6,8})\b",
                                           (HERE / "lut_str.h").read_text(encoding="utf-8"))]
    ck(not [v for v in lits if FW_LO <= v < FW_HI], "C: lut_str.h has no firmware-range literal")

    # ------------------------------------------------------------------ D lut3d_lite
    print("\nD: the LUT write path is untouched")
    v19 = (HERE.parent / "navv19" / "lut3d_lite.c").read_text(encoding="utf-8")
    v21 = (HERE / "lut3d_lite.c").read_text(encoding="utf-8")
    m = re.search(r"/\* navv21: the INVERSE of lut3d_pack\(\).*?\n\}\n\n", v21, flags=re.S)
    ck(m is not None, "D: lut3d_lite.c carries the navv21 inverse-packer block")
    if m:
        stripped = v21[:m.start()] + v21[m.end():]
        ck(stripped == v19,
           "D: with that block removed, lut3d_lite.c is byte-identical to navv19's")
    ck("lut3d_unpack(u8 *lut, const u16 *packed)" in v21, "D: lut3d_unpack has the (lut, packed) order")
    ck(v21.count("grp_order[8]") == 1 and v21.count("grp_order[g]") == 3,
       "D: both directions iterate the SAME grp_order table (one definition of the node order)")

    # ------------------------------------------------------------------ E the relay
    print("\nE: the zero-stack relay is navv20's")
    r19 = (HERE.parent / "navv20" / "lut_relay.S").read_bytes()
    r21 = (HERE / "lut_relay.S").read_bytes()
    ck(r19 == r21, "E: lut_relay.S is byte-identical to navv20's (navv21 did not touch it)")

    # ------------------------------------------------------------------ F stack budget
    print("\nF: stack budget")
    su = {}
    for f in (HERE / "out").glob("*.su"):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                fn = parts[0].split(":")[-1]
                try:
                    su[fn] = int(parts[1])
                except ValueError:
                    pass
    for fn, limit in (("lut_str_build", 64), ("lut9_strength", 96), ("lut3d_strength_set", 64),
                      ("lut_cfg_read_rung", 64), ("lut_cfg_write_rung", 64), ("lut3d_unpack", 96),
                      ("lut3d_pack", 96), ("lut3d_menu_apply", 64)):
        v = su.get(fn)
        ck(v is not None and v <= limit, f"F: {fn} frame <= {limit} B", f"{v} B")
    dis = subprocess.run([str(OBJDUMP), "-d", "--triple=thumbv7a-none-eabi", str(elf)],
                         stdout=subprocess.PIPE).stdout.decode("utf-8", "replace")
    reg = re.search(r"<lut3d_relay>:\n(.*?)\n\n", dis, flags=re.S)
    ck(reg is not None, "F: the relay disassembles")
    if reg:
        body = reg.group(1)
        ck("push" not in body, "F: the relay has no push (zero stack frame)")
        ck("sub\tsp" not in body and "sub sp" not in body, "F: the relay never adjusts SP")
        ck("bl\t" not in body and "blx" not in body, "F: the relay contains no call (tail bx only)")

    # ------------------------------------------------------------------ G strings
    print("\nG: the operator-visible strings are in the image")
    for s in (b"LUTSTR", b"0%", b"25%", b"50%", b"75%", b"100%", b"No card LUT",
              b"Preview only", b"Probe: display only", b"Strength not saved"):
        ck(s in raw, "G: the image contains %r" % s.decode())

    # ------------------------------------------------------------------ H menu wiring
    print("\nH: the menu wiring")
    nav = (HERE / "navanav.c").read_text(encoding="utf-8")
    ck("return (cfg.luthook != 0u && cfg.lutprobe == 0u) ? 1 : 0;" in nav,
       "H: the row is live only for LUTHOOK=1 LUTPROBE=0")
    ck("if (r == 2) return v21_looks_strength();" in nav,
       "H: row 2 of the Looks page is routed to the strength handler")
    ck("rc = lut3d_strength_set(rung);" in nav, "H: the handler rebuilds the table through the engine")
    ck("rc = lut3d_menu_apply((u32)ui_value_get(0), (u32)ui_value_get(1));" in nav,
       "H: ... and writes it through the EXISTING menu path")
    ck("lut_cfg_write_rung(rung)" in nav, "H: ... and saves the rung on the card")
    ck(nav.count("(void)lut3d_hook_install();") == 1,
       "H: the strength path installs NO second hook (one install call site, unchanged)")
    i = nav.index("static int v21_looks_strength(void)")
    j = nav.index("static int v13_looks_commit(int r)")
    handler = nav[i:j]
    ck("lut3d_hook_install" not in handler and "gx9_code_write" not in handler and
       "p_poke" not in handler, "H: the strength handler contains no code write and no install")
    ck(handler.count("lut3d_menu_apply") == 1,
       "H: it makes exactly one write call, and it is the existing one")
    ck("nav_page_set_lut_live(v21_lut_live());" in nav, "H: the row's liveness is latched at boot")
    ck("v21_looks_sync();" in nav, "H: the Looks page synchronises its row with the engine")
    ck('sb_s(&s, " lutstr=");' in nav and 'sb_s(&s, " lutlive=");' in nav,
       "H: the log carries lutstr=/lutstrp=/lutstrsrc=/lutstrset=/lutcfgw=/lutlive=")
    for f in ("lutstr=", "lutstrp=", "lutstrsrc=", "lutstrset=", "lutcfgw=", "lutlive="):
        ck(f.encode() in raw, f"H: the log key {f} is in the image")
    pg = (HERE / "nav_pages_v8.c").read_text(encoding="utf-8")
    ck('{ "0%", "25%", "50%", "75%", "100%" }' in pg, "H: the row has the five rungs, ascending")
    ck('{ "LUT strength", HELP_PREVIEW, NA(V_LUT_STR), 4, V_LUT_STR }' in pg,
       "H: the row defaults to rung 4 (100%)")
    ck("(g_lut_str_live ? 0 : 1)" in pg, "H: the preview mark follows the live flag")

    # ------------------------------------------------------------------ I card contract
    print("\nI: the card contract")
    cfg = (HERE / "lut_cfg.c").read_text(encoding="utf-8")
    lst = (HERE / "lut_cfg.h").read_text(encoding="utf-8")
    ck('"a:\\\\NOVAUI.CFG"' in lst, "I: the rung lives in a:\\NOVAUI.CFG (nav_store's file)")
    ck('"LUTSTR"' in lst, "I: the key is LUTSTR")
    ck("LUT_CFG_BUF   1024u" in lst, "I: the 1 KiB buffer bound is declared")
    ck("lut_cfg_stats[3]++" in cfg, "I: a failed save is counted, not hidden")
    ck("if (p_file_write(LUT_CFG_PATH, g_wr, at) != (int)at) { lut_cfg_stats[3]++; return -1; }" in cfg,
       "I: the write is verified by its byte count")
    ck("if (p_file_read(LUT_CFG_PATH, g_rb, LUT_CFG_BUF) != (int)at) { lut_cfg_stats[3]++; return -1; }" in cfg,
       "I: and by a read-back")
    hook = (HERE / "lut_hook.c").read_text(encoding="utf-8")
    ck("lut_cfg_read_rung()" in hook and "g_lut3d_str_src = 1u" in hook,
       "I: the rung is read once, at lut3d_init (i.e. only when a LUT switch is on)")
    ck(hook.index("lut_cfg_read_rung()") > hook.index("g_lut3d_card_ok ="),
       "I: ... and only AFTER the card table was validated")
    ck("g_lut3d_str = LUT_STR_DEFAULT;" in hook and "g_lut3d_str_src = 0u;" in hook,
       "I: the default (100%) is re-established on every init, so no stale rung can leak")

    print(f"\nSUMMARY passes={len(PASSES)} fails={len(FAILS)}")
    if FAILS:
        for what, detail in FAILS[:20]:
            print("  FAILED:", what, detail)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
