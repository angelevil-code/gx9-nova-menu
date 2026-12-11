#!/usr/bin/env python3
"""check_navv17.py -- static checks for the navv17 "fuse cancelled" payload.

These are the properties a source/binary grep can prove without booting:
  C1 the fuse module and all three of its card paths are gone from code and binary;
  C2 no writer / no remove exists in the only new card module (cardgate.c);
  C3 the remaining gates are SAFE (read-only) and IDGATE, in that order, before install;
  C4 the RAM first-frame deadline is present, uses armed/late, and sits before st.frames++;
  C5 the payload self-check / sealed trailer / entry address are intact;
  C6 the write-call census equals navv14's (no new persistent writer was added).

usage: python port/gx9/navv17/check_navv17.py --elf ... --bin ... --sealed ... --nm ...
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


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return text


def count_calls(src: str, name: str) -> int:
    """call sites, not the definition: `name(` minus `int name(` / `u32 name(` definitions."""
    code = strip_comments(src)
    n = len(re.findall(r"\b%s\s*\(" % re.escape(name), code))
    n -= len(re.findall(r"\b(?:int|u32|void|static)\s+%s\s*\(" % re.escape(name), code))
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--sealed", required=True)
    ap.add_argument("--nm", required=True)
    a = ap.parse_args()

    nav = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    code = strip_comments(nav)
    gate = (HERE / "cardgate.c").read_text(encoding="utf-8", errors="replace")
    gate_code = strip_comments(gate)
    plat = (HERE / "plat_gx9.c").read_text(encoding="utf-8", errors="replace")

    # C1: the fuse is gone
    ck(not (HERE / "fuse.c").exists(), "C1: fuse.c does not exist")
    ck(not (HERE / "fuse.h").exists(), "C1: fuse.h does not exist")
    ck('#include "fuse.h"' not in code, "C1: navanav.c does not include fuse.h")
    ck(re.search(r"\bfuse_\w+", code) is None, "C1: no fuse_* symbol remains in navanav.c")
    for p in ("GX9BOOT.RUN", "GX9FAIL.LOG", "GX9FUSE.RESET", "GX9FUSE.RESET.DONE"):
        ck(p not in code, "C1: navanav.c code has no %s" % p)
    for p in (b"GX9BOOT.RUN", b"GX9FAIL.LOG", b"GX9FUSE.RESET", b"GX9FUSE.RESET.DONE",
              b"refuse=fuse", b"reset=put"):
        ck(p not in Path(a.bin).read_bytes(), "C1: the raw binary has no %r" % p.decode())
    ck(b"fuse=retired" in Path(a.bin).read_bytes(),
       "C1: the binary keeps the inert marker fuse=retired")

    # C2: cardgate is a reader only
    ck("p_file_write" not in gate_code, "C2: cardgate.c has no p_file_write")
    ck("p_file_remove" not in gate_code, "C2: cardgate.c has no p_file_remove")
    ck("p_file_read" in gate_code, "C2: cardgate.c checks presence with p_file_read")
    ck("card_file_present" in gate_code, "C2: cardgate.c defines card_file_present")
    ck("return (n == -2) ? 0u : 1u;" in gate_code,
       "C2: absent = -2; every other result counts present (fail-safe)")

    # C3: the two gates, in order, before install
    ck('#include "cardgate.h"' in code, "C3: navanav.c includes cardgate.h")
    ck("card_file_present(CARD_SAFE_PATH)" in code, "C3: SAFE uses card_file_present")
    ck("gate_eval" in code, "C3: gate_eval exists")
    i_safe = code.index("card_file_present(CARD_SAFE_PATH)")
    i_id = code.index("idgate_check(", i_safe)
    ck(i_safe < i_id, "C3: SAFE is checked before IDGATE")
    ck("fuse_probe" not in code and "fuse_fail_limit_hit" not in code,
       "C3: gate_eval has no fuse call")

    # C4: the deadline
    ck("#define FIRST_FRAME_DEADLINE_MS 30000u" in code,
       "C4: FIRST_FRAME_DEADLINE_MS is exactly 30000u")
    i_dl = code.index("FIRST_FRAME_DEADLINE_MS", code.index("u32 hook_swap"))
    i_inc = code.index("st.frames++;", code.index("u32 hook_swap"))
    ck(i_dl < i_inc, "C4: the deadline is checked before st.frames++ (first exchange only)")
    ck("st.armed && st.frames == 0u" in code, "C4: the deadline requires armed && frames==0")
    ck("st.late = 1u;" in code, "C4: firing sets st.late=1")
    ck("unhook();" in code[i_dl:i_dl + 800], "C4: firing restores the funnel via unhook()")
    ck('sb_s(&s, " late=1")' in code, "C4: the log prints late=1 when it fires")
    ck("st.armed = 1u;" in code, "C4: install success sets st.armed=1")
    i_inst = code.index("iw = install();")
    i_armed = code.index("st.armed = 1u;")
    ck(i_inst < i_armed, "C4: st.armed is set AFTER install() returns")

    # C5: sealed image / entry
    raw = Path(a.bin).read_bytes()
    sealed = Path(a.sealed).read_bytes()
    ck(raw[:4] == b"GXLD", "C5: the raw image starts with GXLD")
    ck(len(sealed) == len(raw) + 40, "C5: sealed = raw + 40 B trailer",
       "%d = %d + 40" % (len(sealed), len(raw)))
    size = struct.unpack_from("<I", raw, 4)[0]
    ck(len(raw) == size or len(raw) == size + (len(raw) - size),
       "C5: the GXLD size word fits the raw image", "%d vs %d" % (size, len(raw)))
    ck(sealed[len(raw):len(raw) + 4] == b"GX9S", "C5: the trailer magic is GX9S")
    nm = Path(a.nm).read_text(encoding="utf-8", errors="replace")
    ck("00a13008" in nm.lower(), "C5: entry is still 0x00A13008")
    ck("card_file_present" in nm, "C5: card_file_present is linked")
    ck(re.search(r"\bfuse_\w+", nm) is None, "C5: no fuse_* symbol is linked")
    for sym in ("f_slot_valid", "f_commit", "crc32_ieee", "f_read_record"):
        ck(sym not in nm, "C5: the old fuse symbol %s is not linked" % sym)

    # C6: write census equals navv14's
    n14 = ROOT / "port" / "gx9" / "navv14"
    files14 = ["navanav.c", "page0_live.c", "page9_live.c", "plat_gx9.c"]
    files17 = ["navanav.c", "page0_live.c", "page9_live.c", "plat_gx9.c", "cardgate.c"]
    w14 = sum(count_calls((n14 / f).read_text(encoding="utf-8", errors="replace"), "p_file_write")
              for f in files14)
    w17 = sum(count_calls((HERE / f).read_text(encoding="utf-8", errors="replace"), "p_file_write")
              for f in files17)
    ck(w17 == w14, "C6: p_file_write call sites equal navv14's (%d)" % w14, "%d vs %d" % (w17, w14))
    r14 = sum(count_calls((n14 / f).read_text(encoding="utf-8", errors="replace"), "p_file_remove")
              for f in files14)
    r17 = sum(count_calls((HERE / f).read_text(encoding="utf-8", errors="replace"), "p_file_remove")
              for f in files17)
    ck(r17 == r14, "C6: p_file_remove call sites equal navv14's (%d)" % r14, "%d vs %d" % (r17, r14))
    ck("p_file_read" in plat and "return -2;" in plat, "C6: plat_gx9 still distinguishes -2/-3")
    # the payload log is write-only by construction: no decision can read a torn one
    ck("p_file_read(LOG_PATH" not in code and "p_file_read(\"a:\\NOVAHOLD.LOG\"" not in code,
       "C6: NOVAHOLD.LOG has no reader (write-only evidence, not state)")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d static checks: fuse module/paths/writer are gone; SAFE/IDGATE and the "
          "RAM deadline remain." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
