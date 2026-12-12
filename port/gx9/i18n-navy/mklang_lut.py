#!/usr/bin/env python3
"""mklang_lut.py -- build the navv19 Chinese pack PLUS the navv21..navv33 LUT/release copy.

WHY ANOTHER WRAPPER (same pattern as mklang_navy.py):
  * port/gx9/cjk/mklang.py is the generator of record for every payload build.  Changing it, or
    changing port/gx9/cjk/lang/en.txt / zh.txt, would change the packs pinned by the PROTECTED
    navv4/navv5/navv8/... builds.  So the shared files stay byte-identical and the extra English
    keys + Chinese lines live in i18n-navy/.
  * the 122-entry pack (out/NOVALANG_NAVV19_ZH.BIN, sha256 a566cc28...10a9f) is an INPUT of this
    wrapper: the new pack must keep all 122 entries and only ADD.  This wrapper does not modify
    them.
  * the new keys are navv21's strength/probe toasts, navv22's release notice + exit row, and
    navv32/33's multi-LUT slot row/values/toasts.  They are listed in lang_extra_lut.txt (FNV keys,
    byte-for-byte the C literals) and translated in lang_zh_lut.txt (grouped by @font).

BASELINE MODE: `python mklang_lut.py --base122 out/...` rebuilds the 122-entry pack through this
same code path (en.txt + navv9 extras + navy extras; zh.txt + navv9 + navy).  Its sha256 must be
a566cc281c90853b3445e1e69c6e93bde727113d1b9b1c196d2a89fe44410a9f (= out/NOVALANG_NAVV19_ZH.BIN);
verify_lut.py asserts that.  If the baseline does not match, this wrapper is not a faithful
extension and the new pack is not evidence.

usage: python port/gx9/i18n-navy/mklang_lut.py [--base122] [out/NOVALANG_NAVV34_ZH.BIN]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CJK = HERE.parent / "cjk"
NAVV9 = HERE.parent / "navv9"
sys.path.insert(0, str(CJK))
sys.dont_write_bytecode = True

import mklang  # noqa: E402  (port/gx9/cjk/mklang.py, read-only)

BASE_ENGLISH = mklang.english            # captured before the override
BASE_PARSE = mklang.parse                # captured before the override

# navv9's inputs -- the 86-entry pack the navv19 lineage ships, byte for byte.
NAVV9_EXTRA = NAVV9 / "lang_extra_v8.txt"
NAVV9_ZH = NAVV9 / "lang_zh_v8.txt"

# 2026-12-11's additions (36 entries): the navv18/navv19 camera/LUT/whitelist copy.
NAVY_EXTRA = HERE / "lang_extra_navy.txt"
NAVY_ZH = HERE / "lang_zh_navy.txt"

# this pack's additions (23 entries): navv21 strength/probe, navv22 release notice, navv32/33 slots.
LUT_EXTRA = HERE / "lang_extra_lut.txt"
LUT_ZH = HERE / "lang_zh_lut.txt"

BASE122 = "--base122" in sys.argv
# navv34's i18n_pack_v8.c is byte-identical to navv19's (md5 f708e5d6...), whose LANG_MAX is
# 128 KiB, not the shared 64 KiB: the pack must fit the buffer the payload actually reads, or
# i18n_pack_load() rejects the whole block and the UI stays English.  Keep equal to
# port/gx9/navv34/i18n_pack_v8.c:48.
LANG_MAX = 128 * 1024


def _lines(path: Path) -> list[str]:
    out: list[str] = []
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.rstrip("\n")
        if line and not line.startswith("#"):
            out.append(mklang.unesc(line))
    return out


def english():
    """en.txt + navv9's extra keys + navy's 36 + (unless --base122) lut's 23."""
    out = list(BASE_ENGLISH())
    out.extend(_lines(NAVV9_EXTRA))
    out.extend(_lines(NAVY_EXTRA))
    if not BASE122:
        out.extend(_lines(LUT_EXTRA))
    return out


def parse(path):
    """shared parser + navv9's lines + navy's + (unless --base122) lut's, merged into one zh entry."""
    meta, tr, unsure = BASE_PARSE(path)
    if os.path.basename(path) == "zh.txt":
        for extra in (NAVV9_ZH, NAVY_ZH, LUT_ZH):
            if BASE122 and extra == LUT_ZH:
                continue
            if not extra.exists():
                continue
            _m, t2, u2 = BASE_PARSE(str(extra))
            dup = sorted(set(t2) & set(tr))
            if dup:
                sys.exit("%s: duplicate English key already translated: %r" % (extra.name, dup[:4]))
            tr.update(t2)
            unsure.extend(u2)
    return meta, tr, unsure


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = args[0] if args else str(HERE.parents[2] / "out" / "NOVALANG_NAVV34_ZH.BIN")
    mklang.english = english
    mklang.parse = parse
    mklang.LANG_MAX = LANG_MAX
    sys.argv = ["mklang_lut.py", out]
    print("mklang_lut.py: LANG_MAX %d B (navv34 i18n_pack_v8.c), catalogue = en.txt + %s + %s%s, "
          "zh = zh.txt + %s + %s%s" % (
              LANG_MAX, NAVV9_EXTRA.name, NAVY_EXTRA.name,
              "" if BASE122 else " + " + LUT_EXTRA.name,
              NAVV9_ZH.name, NAVY_ZH.name, "" if BASE122 else " + " + LUT_ZH.name))
    return mklang.main()


if __name__ == "__main__":
    raise SystemExit(main())
