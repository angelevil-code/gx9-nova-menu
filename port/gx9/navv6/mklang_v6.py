#!/usr/bin/env python3
"""mklang_v6.py -- build navv6's a:\\NOVALANG.BIN with the shared mklang.py, plus navv6's own
English catalogue (lang_extra.txt).

Why a wrapper instead of editing the shared generator:
  * mklang.py lives in port/gx9/cjk/ and is the generator of record for the OTHER payloads;
    changing it (or lang/en.txt) would change navv4's / navv5's NOVALANG.BIN sha256 and their
    builds pin that byte for byte.  navv6 must not touch them.
  * mklang.py decides "is this English key real?" from port/gx9/cjk/lang/en.txt.  navv6's new
    menu labels are real upstream camera strings (natmenu_table.inc) and two of the strings are
    navv6 product strings; none of them is in en.txt.  Without the catalogue they would be dropped
    as STALE and the Chinese UI would fall back to English.
  * the same wrapper is where navv6 raises the pack buffer ceiling, if the translations need it:
    i18n_pack_v6.c's LANG_MAX and mklang.LANG_MAX must agree, so both are set from here.

usage: python port/gx9/navv6/mklang_v6.py [out/NOVALANG.BIN]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CJK = HERE.parent / "cjk"
sys.path.insert(0, str(CJK))
sys.dont_write_bytecode = True

import mklang  # noqa: E402  (port/gx9/cjk/mklang.py, read-only)

EXTRA = HERE / "lang_extra.txt"
_BASE_ENGLISH = mklang.english        # the shared catalogue, captured before the override

# navv6's payload copy of i18n_pack.c uses this ceiling; keep the two in step.  navv5's shared copy
# uses 64 KiB, which navv6's longer pack would cross, so navv6 raises BOTH halves here.
LANG_MAX = 128 * 1024


def english():
    """en.txt's catalogue + lang_extra.txt, in the same unescape form mklang parses.

    mklang.english() reads port/gx9/cjk/lang/en.txt; this returns that list plus navv6's extras.
    The order does not matter (callers build sets / count coverage)."""
    out = _BASE_ENGLISH()
    if EXTRA.exists():
        for line in EXTRA.read_text(encoding="utf-8").splitlines():
            line = line.rstrip("\n")
            if line and not line.startswith("#"):
                out.append(mklang.unesc(line))
    return out


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = args[0] if args else str(HERE / "out" / "NOVALANG.BIN")
    mklang.english = english
    mklang.LANG_MAX = LANG_MAX
    sys.argv = ["mklang_v6.py", out]
    print("mklang_v6.py: LANG_MAX %d B (i18n_pack_v6.c), catalogue = en.txt + %s" % (LANG_MAX, EXTRA.name))
    return mklang.main()


if __name__ == "__main__":
    raise SystemExit(main())
