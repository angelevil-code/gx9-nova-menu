#!/usr/bin/env python3
"""mklang_navy.py -- build the navv19 Chinese pack WITH the navv18..navv22 UI copy added.

WHY A WRAPPER (same pattern as navv8/navv9's mklang_v8.py):
  * port/gx9/cjk/mklang.py is the generator of record for every payload build.  Changing it, or
    changing port/gx9/cjk/lang/en.txt / zh.txt, would change the pack sha256 pinned by the
    PROTECTED navv4/navv5/navv8/navv9..navv19 builds.  So the shared files stay byte-identical and
    the extra English keys + Chinese lines live here.
  * navv9's mklang_v8.py already merged navv9's 41 extra Chinese lines (the 86-entry pack,
    sha256 7a5365dd...).  Those lines are an INPUT of this wrapper: the new pack must keep all 86
    entries and only ADD.  This wrapper does not modify them.
  * the navy catalogue is a str-ct list of English SOURCE strings exactly as the C strings are
    spelled (FNV-1a lookup keys).  lang_zh_navy.txt holds one Chinese line per key, grouped by the
    font the renderer draws it in (@font).

BASELINE MODE: `python mklang_navy.py --base-only out/...` rebuilds navv9's 86-entry pack through
this same code path.  Its sha256 must be 7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f
(= out/NOVALANG_NAVV19.BIN); verify_navy.py asserts that.  If baseline does not match, this wrapper
is not a faithful reconstruction and the new pack is not evidence.

usage: python port/gx9/i18n-navy/mklang_navy.py [--base-only] [out/NOVALANG_NAVV19_ZH.BIN]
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

# navv9's inputs -- the 86-entry pack navv19 ships, byte for byte.
NAVV9_EXTRA = NAVV9 / "lang_extra_v8.txt"
NAVV9_ZH = NAVV9 / "lang_zh_v8.txt"

# this pack's additions
NAVY_EXTRA = HERE / "lang_extra_navy.txt"
NAVY_ZH = HERE / "lang_zh_navy.txt"

BASE_ONLY = "--base-only" in sys.argv
# navv19's i18n_pack_v8.c uses LANG_MAX = 128 KiB (not the shared 64 KiB): the pack must fit the
# buffer the payload actually reads, or i18n_pack_load() rejects the whole block and the UI stays
# English.  Keep this equal to port/gx9/navv19/i18n_pack_v8.c:36.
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
    """en.txt + navv9's extra keys + (unless --base-only) this pack's extra keys."""
    out = list(BASE_ENGLISH())
    out.extend(_lines(NAVV9_EXTRA))
    if not BASE_ONLY:
        out.extend(_lines(NAVY_EXTRA))
    return out


def parse(path):
    """shared parser + navv9's lines + this pack's lines (merged into the zh entry)."""
    meta, tr, unsure = BASE_PARSE(path)
    if os.path.basename(path) == "zh.txt":
        for extra in (NAVV9_ZH, NAVY_ZH):
            if BASE_ONLY and extra == NAVY_ZH:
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
    out = args[0] if args else str(HERE / "out" / "NOVALANG_NAVV19_ZH.BIN")
    mklang.english = english
    mklang.parse = parse
    mklang.LANG_MAX = LANG_MAX
    sys.argv = ["mklang_navy.py", out]
    print("mklang_navy.py: LANG_MAX %d B (navv19 i18n_pack_v8.c), catalogue = en.txt + %s%s, "
          "zh = zh.txt + %s%s" % (LANG_MAX, NAVV9_EXTRA.name,
                                  "" if BASE_ONLY else " + " + NAVY_EXTRA.name,
                                  NAVV9_ZH.name, "" if BASE_ONLY else " + " + NAVY_ZH.name))
    return mklang.main()


if __name__ == "__main__":
    raise SystemExit(main())
