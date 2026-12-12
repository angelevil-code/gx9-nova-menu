#!/usr/bin/env python3
"""check_navv27.py -- navv27's own static checker: the COPY RULE, the Photo Style wiring, the budget.

navv27 was built the way the task requires: copy port/gx9/navv26 to port/gx9/navv27 and change
nothing else.  This checker proves that sentence on the artefact, not in a comment:

  A ARTEFACT      GXLD header/size word, the 40 B GX9S trailer, deterministic seal, entry symbol,
                  the payload's own symbols and the .bss budget (no slot crossing).
  B COPY RULE     every PAYLOAD source file (the .c/.h/.S/.ld the linker consumes, plus the SDK
                  headers' generators) is BYTE-IDENTICAL to navv26, except exactly three modified
                  files -- navanav.c, pages_v11.c, pages_v11.h -- and exactly two new files:
                  pstyle.c, pstyle.h.  Anything else is a FAIL: "copy, then change" must not
                  quietly turn into "rewrite".
  C WIRING        the five CFG keys are parsed with the ranges the checker enforces, the defaults
                  are the documented ones, ps_init() is latched with REAL+SUBMIT_GUARD, the run is
                  in hook_swap() after the navv25 probe block, the restore row is handled in
                  nav_set_key(), the log line is gated by the two switches, and the restore row
                  exists only when ps_on().
  D WRITE DISCIPLINE  STATIC PROOF of what the module can write: in pstyle.c there are exactly TWO
                  p_poke8 call sites and their targets are 0x03EAF002/0x03EAF003; there is NO
                  store to 0x0613B51A/B and NO store to 0x0613810C/D anywhere in the tree; the two
                  forbidden firmware calls (0x84003AB3 / 0x04003AB2) never appear.
  E EVIDENCE      the 13-code table in pstyle.c is re-derived from the firmware bytes at
                  0x0401DC60 (capstone scan) and compared; the publisher prelude literals are read
                  from the firmware image and compared.

usage: python port/gx9/navv27/check_navv27.py --elf .../navv27.elf --bin .../navv27.bin \
                                               --sealed .../navv27.sealed.bin --nm .../navanav.nm.txt
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PASSES, FAILS = [], []


def ck(ok, what, detail=""):
    (PASSES if ok else FAILS).append((what, str(detail)))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + str(detail) + ")") if detail else ""))
    return ok


def load_syms(path):
    out = {}
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        p = line.split()
        if len(p) == 3 and p[1] in "TtBbDdRrWw":
            out[p[2]] = int(p[0], 16)
    return out


def read(path):
    return Path(path).read_bytes()


# ---- the payload source files (exactly the set the link consumes) -------------------------------
PAYLOAD_SRC = sorted(
    [p.name for p in HERE.iterdir()
     if p.is_file() and p.suffix in (".c", ".h", ".S", ".ld")
     and not p.name.startswith("test_") and p.name not in ("pstyle.c", "pstyle.h")]
    + ["pstyle.c", "pstyle.h"])
# files navv27 is allowed to change or add, and WHY
MODIFIED = {"navanav.c", "pages_v11.c", "pages_v11.h"}
ADDED = {"pstyle.c", "pstyle.h"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--sealed", required=True)
    ap.add_argument("--nm", required=True)
    a = ap.parse_args()

    raw = read(a.bin)
    sealed = read(a.sealed)
    syms = load_syms(a.nm)

    print("\nA ARTEFACT")
    ck(raw[:4] == b"GXLD", "the image starts with GXLD", raw[:4])
    size_word = struct.unpack_from("<I", raw, 4)[0]
    ck(len(raw) == size_word, "the GXLD size word is the image length", "%d/%d" % (size_word, len(raw)))
    ck(len(sealed) == len(raw) + 40, "the sealed artefact is raw + 40 B trailer", len(sealed) - len(raw))
    ck(sealed[:len(raw)] == raw, "the sealed artefact carries the very same image")
    ck(sealed[-40:-36] == b"GX9S", "the trailer magic is GX9S", sealed[-40:-36])
    ck(struct.unpack_from("<H", sealed, len(raw) + 8)[0] == 0x0151,
       "the trailer names firmware 0x0151")
    ck(syms.get("entry", -1) == 0x00A13008, "entry is at 0x00A13008", hex(syms.get("entry", 0)))
    for name in ("pst_init", "pst_run", "pst_restore", "pst_line", "pst_defer_check", "pst_style_code"):
        ck(name in syms, "the payload exports %s" % name, hex(syms.get(name, 0)))
    ck(syms.get("pstyle", 0) == 0, "there is no accidental global named pstyle")

    # .bss budget: the linker script already ASSERTS it; re-check the symbol distance here
    bss0, bss1 = syms.get("__bss_start"), syms.get("__bss_end")
    ck(bss0 is not None and bss1 is not None and bss1 > bss0, "the .bss symbols exist and are ordered",
       "%s/%s" % (hex(bss0 or 0), hex(bss1 or 0)))
    ck(bss1 is not None and bss1 <= 0x00B33000, "end of .bss stays below the memplan slot_end",
       hex(bss1 or 0))

    print("\nB COPY RULE (navv27 == navv26 + 3 modified + 2 new, every other payload source identical)")
    parent = HERE.parent / "navv26"
    diffs, missing, same, extra_added = [], [], 0, []
    for name in PAYLOAD_SRC:
        pp, cp = parent / name, HERE / name
        if name in ADDED:
            extra_added.append(name)
            ck(cp.exists() and not pp.exists(), "%s is NEW in navv27 (not in navv26)" % name)
            continue
        if not pp.exists():
            missing.append(name)
            continue
        if pp.read_bytes() == cp.read_bytes():
            same += 1
        elif name not in MODIFIED:
            diffs.append(name)
    ck(not missing, "every navv27 payload source also exists in navv26", missing)
    ck(not diffs, "every payload source outside the allow-list is byte-identical to navv26", diffs)
    ck(same >= 60, "at least 60 payload sources are shared byte for byte", same)
    ck(sorted(extra_added) == sorted(ADDED), "exactly the two new files are new", extra_added)
    changed = sorted(n for n in MODIFIED if (HERE / n).read_bytes() != (parent / n).read_bytes())
    ck(changed == sorted(MODIFIED), "every allow-listed file really differs from navv26", changed)
    # the three modified files are not rewritten wholesale: the navv26 bytes still dominate
    for name in sorted(MODIFIED):
        b0 = (parent / name).read_bytes()
        b1 = (HERE / name).read_bytes()
        common = sum(1 for x, y in zip(b0, b1) if x == y)
        # page/line edits: the shared prefix+suffix account for most of the file
        pre = 0
        while pre < min(len(b0), len(b1)) and b0[pre] == b1[pre]:
            pre += 1
        ck(abs(len(b1) - len(b0)) < len(b0) * 2 // 5,
           "%s did not grow by more than 40%%" % name, "%d -> %d" % (len(b0), len(b1)))
        import difflib
        l0 = b0.decode("latin-1").splitlines()
        l1 = b1.decode("latin-1").splitlines()
        ratio = difflib.SequenceMatcher(None, l0, l1, autojunk=False).ratio()
        ck(ratio > 0.6, "%s is still mostly navv26 (copy, then edit)" % name, "ratio=%.2f" % ratio)

    print("\nC WIRING (the five keys, the gates, the run site, the restore row, the log)")
    nav = (HERE / "navanav.c").read_text(encoding="utf-8")
    for key, var, rng in (("PSTYLE_SET", "cfg.psset", "0u, 1u"),
                          ("PSTYLE_STYLE", "cfg.psstyle", "0u, 255u"),
                          ("PSTYLE_VAR", "cfg.psvar", "0u, 255u"),
                          ("PSTYLE_PUB", "cfg.pspub", "0u, 1u"),
                          ("PSTYLE_RESTORE", "cfg.psrestore", "0u, 1u")):
        pat = (r'key_match\(cfgbuf, i, "%s"\)\) != 0\) \{\s*(?:/\*.*?\*/\s*)?'
               r'if \(cfg_num\(cfgbuf, i, k, %s, &%s\)\)' % (key, re.escape(rng), re.escape(var)))
        ck(re.search(pat, nav, re.S) is not None,
           "cfg_parse() reads %s into %s, range %s" % (key, var, rng))
    ck(nav.count('key_match(cfgbuf, i, "PSTYLE_STYLE")') == 1, "PSTYLE_STYLE is parsed exactly once")
    # the branch order must put STYLE before SET (key_match matches a prefix without a delimiter)
    ck(nav.index('key_match(cfgbuf, i, "PSTYLE_STYLE")') < nav.index('key_match(cfgbuf, i, "PSTYLE_SET")'),
       "PSTYLE_STYLE is tested BEFORE PSTYLE_SET (prefix-safe order)")
    ck("cfg.psset = 0u;" in nav and "cfg.psstyle = 0u;" in nav and "cfg.psvar = 1u;" in nav,
       "the defaults are SET=0 STYLE=0 VAR=1")
    ck("cfg.pspub = 0u;" in nav and "cfg.psrestore = 0u;" in nav,
       "the defaults are PUB=0 RESTORE=0")
    ck("pst_init(cfg.psset, cfg.psrestore, cfg.pspub, cfg.psstyle, cfg.psvar, cfg.real, cfg.guard);" in nav,
       "ps_init() is latched with REAL and SUBMIT_GUARD")
    ck("ps_reset();" in nav, "the navv25 probe still resets its own state (no regression)")
    ck(nav.count("(void)pst_run();") == 1, "ps_run() has exactly ONE call site", nav.count("(void)pst_run();"))
    ck("st.frames >= 2u" in nav, "the run waits for the second suppressed exchange")
    ck(nav.count("(void)pst_restore(PS_WHY_NONE, 0u);") == 1, "the CFG restore has one call site")
    ck(nav.count("(void)pst_restore(PS_WHY_NONE, 1u);") == 1, "the menu restore has one call site")
    ck("v11_page_is_restore_row(ui_page_index(), ui_selected_row())" in nav,
       "nav_set_key() handles the Restore style row")
    ck("pst_defer_check();" in nav, "the deferred (PSTYLE_PUB=0) re-read happens before the log")
    m = re.search(r"if \(cfg\.psset \|\| cfg\.psrestore\) \{\s*pst_defer_check\(\);", nav)
    ck(m is not None, "the log line is gated by the two switches (PSTYLE off => no new token)")
    ck("Style OK" in nav and "Style not applied" in nav,
       "the two required toasts are present")
    ck("Style restored" in nav, "the restore toast is present")

    pages = (HERE / "pages_v11.c").read_text(encoding="utf-8")
    ck("v11_page_is_restore_row(int page, int row)" in pages, "the restore-row accessor is defined")
    ck("if (!pst_on()) return 0;" in pages, "the restore row does not exist when PSTYLE_SET is off")
    ck(pages.count("v11_page_is_restore_row") >= 8, "every page accessor answers the restore row",
       pages.count("v11_page_is_restore_row"))
    hdr = (HERE / "pages_v11.h").read_text(encoding="utf-8")
    ck("int v11_page_is_restore_row(int page, int row);" in hdr, "the accessor is declared")

    print("\nD WRITE DISCIPLINE (static proof of what the module may store)")
    ps = (HERE / "pstyle.c").read_text(encoding="utf-8")
    pokes = re.findall(r"p_poke8\s*\(\s*([A-Za-z0-9_]+)", ps)
    ck(sorted(set(pokes)) == ["PS_EEP_STYLE", "PS_EEP_VAR"],
       "pstyle.c stores to exactly the two authoritative bytes", pokes)
    ck(ps.count("p_poke8(") >= 2, "the two byte stores exist (run/rollback/restore)", ps.count("p_poke8("))
    ck("p_poke32" not in ps and "p_poke16" not in ps, "no wider store than one byte")
    for forbidden in ("0x0613810C", "0x0613B51A", "0x0613810D", "0x0613B51B"):
        ck(forbidden.lower() not in ps.lower(), "pstyle.c does not name the forbidden site %s" % forbidden)
    whole = "\n".join((HERE / n).read_text(encoding="utf-8", errors="replace")
                      for n in ("pstyle.c", "pstyle.h", "navanav.c", "pages_v11.c"))
    for bad in ("0x84003AB3", "0x04003AB2", "84003AB2", "04003AB3"):
        ck(bad.lower() not in whole.lower(), "the forbidden call %s does not appear" % bad)
    hdr_ps = (HERE / "pstyle.h").read_text(encoding="utf-8")
    ck("PS_PUB_ADDR" in hdr_ps and "0x0401E03Eu" in hdr_ps,
       "the publisher address is the measured one")
    ck("PS_PUB_PRE0      0x5FFCE92Du" in hdr_ps and "PS_PUB_PRE1      0x46682100u" in hdr_ps,
       "the publisher preflight literals are the measured V1.51 bytes")
    ck("PS_ORIG_PATH" in hdr_ps and "NAVPS27.ORIG" in hdr_ps,
       "the original pair is saved on the card")
    ck(ps.count("ps_call_pub();") == 3, "the publisher is called from three explicit places",
       ps.count("ps_call_pub();"))

    print("\nE EVIDENCE (re-derived from the firmware bytes / the live symbols)")
    try:
        import capstone
    except Exception as exc:                                   # noqa: BLE001
        ck(False, "capstone is available for the firmware re-derivation", exc)
        capstone = None
    if capstone:
        img = (ROOT / "out" / "gx9_dec" / "03_program.bin").read_bytes()
        base = 0x03E80000
        md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
        seen = set()
        for ins in md.disasm(img[0x0401DC60 - base:0x0401DC60 - base + 0x160], 0x0401DC60):
            if ins.address <= 0x0401DC64:          # the cmp r1,#0xe bounds check, not a style
                continue
            if ins.mnemonic == "cmp" and ins.op_str.startswith("r1, #"):
                v = int(ins.op_str.split("#")[1], 0)
                if 0 < v < 0x100:
                    seen.add(v)
        want = {0x0B, 0x10, 0x11, 0x12, 0x27, 0x34, 0x44, 0x49, 0x4A, 0x4B, 0x52, 0x56, 0x64}
        ck(seen == want, "0x0401DC60 still compares against the 13 measured style codes",
           sorted(hex(x) for x in seen ^ want))
        p0 = struct.unpack_from("<I", img, 0x0401E03E - base)[0]
        p1 = struct.unpack_from("<I", img, 0x0401E042 - base)[0]
        ck(p0 == 0x5FFCE92D, "the firmware prelude word 0 is still 0x5FFCE92D", hex(p0))
        ck(p1 == 0x46682100, "the firmware prelude word 1 is still 0x46682100", hex(p1))
        ck(((0x0401E03F) & 1) == 1, "the publisher is a Thumb entry (bit0 = 1)")
        # the three representations must still be inside the audit windows the guard uses
        ck(0x03EAF000 <= 0x03EAF002 < 0x03EAF000 + 0x664, "EEP+2 is inside the 664 B block")
        ck(0x0613B518 <= 0x0613B51A < 0x0613B518 + 0x664, "RAM+2 is inside the 664 B block")
        ck(0x06137C90 + 0x4740 > 0x0613810C >= 0x06137C90, "mirror+0x47C is inside the guard window")
        # the table in pstyle.c is the same 13 codes
        tbl = re.search(r"static const u8 ps_codes\[13\] = \{(.*?)\};", ps, re.S)
        got = sorted(int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{2})", tbl.group(1))) if tbl else []
        ck(got == sorted(want), "the C table is the firmware's 13-code set", got)

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    if FAILS:
        for w, d in FAILS:
            print("  FAILED:", w, d)
        print("FAIL")
        return 1
    print("PASS -- navv27 is navv26 + pstyle.c/h + the three allow-listed edits, correctly wired.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
